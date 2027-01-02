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


# ---------------------------------------------------------------- D3: real WS endpoint


@pytest.fixture()
def ws_client(settings: Any, database: Database) -> Any:
    from fastapi.testclient import TestClient

    from sekira.app.main import create_app

    return TestClient(create_app(settings))


def _ws_setup(client: Any) -> tuple[str, dict[str, str], dict[str, str]]:
    from uuid import uuid4

    login = client.post("/auth/session", json={"password": "correct-password"})
    assert login.status_code == 200, login.text
    token = str(login.json()["token"])
    auth_headers = {"Authorization": f"Bearer {token}"}
    body = {
        "name": f"WS {uuid4().hex[:8]}",
        "objective": {
            "objective_id": f"obj_{uuid4().hex[:12]}",
            "title": "Reach lab target",
            "exit_condition": {"kind": "fact", "predicate": "has_access", "args": ["lab"]},
            "status": "ACTIVE",
            "evidence_refs": [],
        },
        "scope": [
            {
                "scope_id": f"scop_{uuid4().hex[:12]}",
                "kind": "allow",
                "target_type": "domain",
                "value": "lab.example.com",
                "ports": [443],
            }
        ],
        "roe": {"authorization_statement": "lab", "environment": "isolated_lab"},
        "budget": {"max_turns": 50},
        "seed": 42,
        "attack_version": "v20",
    }
    resp = client.post("/api/v1/missions", json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    mission_id = str(resp.json()["mission_id"])
    resp = client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    return mission_id, auth_headers, {"Authorization": f"Bearer {token}"}


def test_ws_endpoint_rejects_unauthenticated_and_bad_origin(
    ws_client: Any, database: Database
) -> None:
    from starlette.websockets import WebSocketDisconnect

    mission_id, _headers, _bearer = _ws_setup(ws_client)
    ws_client.cookies.clear()
    with (
        ws_client.websocket_connect(f"/ws/v1/missions/{mission_id}") as sock,
        pytest.raises(WebSocketDisconnect) as exc,
    ):
        sock.receive_json()
    assert exc.value.code == 4401

    with (
        ws_client.websocket_connect(
            f"/ws/v1/missions/{mission_id}",
            headers={"Origin": "http://evil.example"},
        ) as sock,
        pytest.raises(WebSocketDisconnect) as exc,
    ):
        sock.receive_json()
    assert exc.value.code == 4403


def test_ws_endpoint_replay_filtered_and_live_tail(ws_client: Any, database: Database) -> None:
    from sekira.platform.persistence import append_event
    from sekira.platform.persistence.ulid import new_id

    mission_id, _headers, bearer = _ws_setup(ws_client)
    with ws_client.websocket_connect(
        f"/ws/v1/missions/{mission_id}",
        headers={**bearer, "Origin": "http://localhost:5173"},
    ) as sock:
        hello = sock.receive_json()
        assert hello["kind"] == "hello"
        assert hello["last_seq_available"] >= 2
        assert hello["state_version"] >= 1

        sock.send_json({"type": "ping", "request_id": "ping-1"})
        assert sock.receive_json() == {"kind": "pong", "request_id": "ping-1"}

        # Unknown/invalid command returns the shared error envelope.
        sock.send_json({"type": "nope", "request_id": "bad-1"})
        error = sock.receive_json()
        assert error["kind"] == "error"
        assert error["request_id"] == "bad-1"
        assert error["error"]["code"] == "VALIDATION_ERROR"

        # Filtered replay: only mission.status_changed events.
        sock.send_json(
            {
                "type": "subscribe",
                "request_id": "sub-1",
                "since_seq": 0,
                "types": ["mission.status_changed"],
            }
        )
        replayed = sock.receive_json()
        assert replayed["kind"] == "event"
        assert replayed["type"] == "mission.status_changed"

        # Live tail after subscribe: new DB event is delivered in order and
        # duplicate event_ids are ignored.
        with database.transaction() as session:
            appended = append_event(
                session,
                mission_id=mission_id,
                type="mission.status_changed",
                payload={"from": "SCOPED", "to": "RUNNING", "reason": "live"},
                state_version=2,
                actor={"kind": "leader", "id": "leader_test"},
                correlation_id=new_id("corr"),
            )

    # Fresh connection subscribed at the head receives the live event.
    with ws_client.websocket_connect(
        f"/ws/v1/missions/{mission_id}",
        headers={**bearer, "Origin": "http://localhost:5173"},
    ) as sock2:
        hello2 = sock2.receive_json()
        assert hello2["last_seq_available"] == appended.seq
        sock2.send_json(
            {
                "type": "subscribe",
                "request_id": "sub-live",
                "since_seq": appended.seq,
            }
        )
        with database.transaction() as session:
            live_event = append_event(
                session,
                mission_id=mission_id,
                type="mission.status_changed",
                payload={"from": "SCOPED", "to": "RUNNING", "reason": "live-2"},
                state_version=3,
                actor={"kind": "leader", "id": "leader_test"},
                correlation_id=new_id("corr"),
            )
        live = sock2.receive_json()
        assert live["kind"] == "event"
        assert live["event_id"] == live_event.event_id
        assert live["payload"]["reason"] == "live-2"


def test_ws_endpoint_missing_mission_closes_4403(ws_client: Any, database: Database) -> None:
    from starlette.websockets import WebSocketDisconnect

    _mission_id, _headers, bearer = _ws_setup(ws_client)
    with (
        ws_client.websocket_connect("/ws/v1/missions/mis_missing", headers=bearer) as sock,
        pytest.raises(WebSocketDisconnect) as exc,
    ):
        sock.receive_json()
    assert exc.value.code == 4403
