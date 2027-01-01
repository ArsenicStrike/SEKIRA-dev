"""Tests for issue #28: outbox publisher (Redis) + WebSocket gateway."""

from __future__ import annotations

from typing import Any

import pytest

from sekira.platform.persistence import Database


class FakeRedis:
    """Minimal Redis Streams fake for outbox publisher tests.

    ponytail: real Redis integration happens in CI (#31); this fake
    verifies the publisher contract (stream name, message shape, dedup,
    mark-published) without a live Redis.
    """

    def __init__(self) -> None:
        self.streams: dict[str, list[dict[str, str]]] = {}

    def xadd(self, stream: str, fields: dict[str, Any]) -> str:
        entry: list[dict[str, str]] = self.streams.setdefault(stream, [])
        record = {"id": f"{len(entry)}-0", **{k: str(v) for k, v in fields.items()}}
        entry.append(record)
        return record["id"]

    def xlen(self, stream: str) -> int:
        return len(self.streams.get(stream, []))

    def xrange(
        self, stream: str, start: str = "-", end: str = "+", count: int | None = None
    ) -> list[tuple[str, dict[str, str]]]:
        items = self.streams.get(stream, [])
        if count:
            items = items[:count]
        return [(r["id"], {k: v for k, v in r.items() if k != "id"}) for r in items]


@pytest.fixture()
def fake_redis() -> FakeRedis:
    return FakeRedis()


# ---------------------------------------------------------------- D1: outbox publisher


def test_publisher_publishes_unpublished_events_to_redis(
    database: Database, fake_redis: FakeRedis
) -> None:
    from sekira.platform.events.outbox_publisher import OutboxPublisher

    # seed two events via append_event
    from sekira.platform.persistence import append_event
    from sekira.platform.persistence.ulid import new_id

    mid = new_id("mis")
    with database.transaction() as session:
        append_event(
            session,
            mission_id=mid,
            type="mission.created",
            payload={"mission_id": mid},
            state_version=0,
            actor={"kind": "leader", "id": "leader_1"},
            correlation_id=new_id("corr"),
        )
        append_event(
            session,
            mission_id=mid,
            type="mission.status_changed",
            payload={"from": "DRAFT", "to": "SCOPED"},
            state_version=1,
            actor={"kind": "leader", "id": "leader_1"},
            correlation_id=new_id("corr"),
        )

    publisher = OutboxPublisher(database, fake_redis, stream_prefix="sekira:missions")
    published = publisher.flush()
    assert published == 2
    assert fake_redis.xlen(f"{stream_name(mid)}") == 2


def test_publisher_is_idempotent_on_republish(database: Database, fake_redis: FakeRedis) -> None:
    from sekira.platform.events.outbox_publisher import OutboxPublisher
    from sekira.platform.persistence import append_event
    from sekira.platform.persistence.ulid import new_id

    mid = new_id("mis")
    with database.transaction() as session:
        append_event(
            session,
            mission_id=mid,
            type="mission.created",
            payload={},
            state_version=0,
            actor={"kind": "leader", "id": "leader_1"},
            correlation_id=new_id("corr"),
        )

    publisher = OutboxPublisher(database, fake_redis, stream_prefix="sekira:missions")
    first = publisher.flush()
    second = publisher.flush()
    assert first == 1
    assert second == 0  # already published → 0 new
    assert fake_redis.xlen(stream_name(mid)) == 1


def test_publisher_records_redis_failure_without_losing_events(
    database: Database,
) -> None:
    """Redis down → publisher raises, outbox rows stay unpublished (no data loss)."""
    from sekira.platform.events.outbox_publisher import OutboxPublisher
    from sekira.platform.persistence import append_event
    from sekira.platform.persistence.ulid import new_id

    class DeadRedis:
        def xadd(self, *a, **k) -> Any:
            raise ConnectionError("redis down")

        def xlen(self, *a, **k) -> int:
            raise ConnectionError("redis down")

        def xrange(self, *a, **k):
            raise ConnectionError("redis down")

    mid = new_id("mis")
    with database.transaction() as session:
        append_event(
            session,
            mission_id=mid,
            type="mission.created",
            payload={},
            state_version=0,
            actor={"kind": "leader", "id": "leader_1"},
            correlation_id=new_id("corr"),
        )

    publisher = OutboxPublisher(database, DeadRedis(), stream_prefix="sekira:missions")
    with pytest.raises(ConnectionError):
        publisher.flush()

    # event still unpublished
    from sqlalchemy import select

    from sekira.platform.persistence import OutboxRow

    with database.session() as session:
        row = session.execute(select(OutboxRow).where(OutboxRow.mission_id == mid)).scalar_one()
        assert row.published_at is None


# ---------------------------------------------------------------- D2: WS gateway


def stream_name(mission_id: str) -> str:
    return f"sekira:missions:{mission_id}"


def test_ws_gateway_rejects_wrong_mission_credentials(database: Database) -> None:
    from sekira.app.ws import create_ws_gateway

    gateway = create_ws_gateway(database)
    # credential for mission A, connecting to mission B → 4403
    ok, close_code = gateway.authenticate(
        mission_id="mis_b",
        credential={"leader_id": "leader_1", "mission_id": "mis_a"},
    )
    assert ok is False
    assert close_code == 4403


def test_ws_gateway_hello_message_shape(database: Database) -> None:
    from sekira.app.ws import create_ws_gateway

    gateway = create_ws_gateway(database)
    hello = gateway.build_hello(mission_id="mis_1", last_seq=42, state_version=7, stream_epoch="1")
    assert hello == {
        "kind": "hello",
        "last_seq_available": 42,
        "state_version": 7,
        "stream_epoch": "1",
    }


def test_ws_gateway_replay_since_seq_from_event_log(database: Database) -> None:
    from sekira.app.ws import create_ws_gateway
    from sekira.platform.persistence import append_event
    from sekira.platform.persistence.ulid import new_id

    mid = new_id("mis")
    with database.transaction() as session:
        for i, etype in enumerate(
            ("mission.created", "mission.status_changed", "mission.status_changed")
        ):
            append_event(
                session,
                mission_id=mid,
                type=etype,
                payload={"i": i},
                state_version=i + 1,
                actor={"kind": "leader", "id": "leader_1"},
                correlation_id=new_id("corr"),
            )

    gateway = create_ws_gateway(database)
    events = gateway.replay_events(mid, since_seq=1)
    assert [e["seq"] for e in events] == [2, 3]
    assert all(e["event_id"] for e in events)


def test_ws_gateway_error_envelope_shape(database: Database) -> None:
    from sekira.app.ws import create_ws_gateway

    gateway = create_ws_gateway(database)
    msg = gateway.build_error(
        request_id="req_1", code="SESSION_BUSY", message="busy", retryable=True
    )
    assert msg == {
        "kind": "error",
        "request_id": "req_1",
        "error": {
            "code": "SESSION_BUSY",
            "message": "busy",
            "request_id": "req_1",
            "retryable": True,
        },
    }


def test_ws_gateway_dedup_by_event_id(database: Database) -> None:
    from sekira.app.ws import create_ws_gateway

    gateway = create_ws_gateway(database)
    dedup = gateway.make_deduplicator()
    assert dedup.seen("evt_1") is False
    assert dedup.seen("evt_1") is True
    assert dedup.seen("evt_2") is False
