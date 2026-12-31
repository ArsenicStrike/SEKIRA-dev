from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import IntegrityError

from sekira.modules.mission.adapters.models import MissionRow
from sekira.platform.persistence import (
    IdempotencyConflict,
    append_event,
    lookup_idempotency,
    store_idempotency,
    verify_event_chain,
)
from sekira.platform.persistence.db import Database
from sekira.platform.persistence.models import EventRow, OutboxRow

ACTOR = {"kind": "leader", "id": "leader_1"}
NOW = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)


def make_mission(session, mission_id: str = "mis_1") -> None:
    session.add(
        MissionRow(
            mission_id=mission_id,
            name="Lab mission",
            description=None,
            labels={},
            status="DRAFT",
            state_version=0,
            scope_version=0,
            roe={},
            budget={},
            profile="coverage",
            seed=42,
            attack_version="v20",
            last_event_seq=0,
            created_at=NOW,
            updated_at=NOW,
        )
    )
    session.flush()


def test_state_event_outbox_atomic_rollback(database: Database) -> None:
    with pytest.raises(RuntimeError), database.transaction() as session:
        make_mission(session)
        append_event(
            session,
            mission_id="mis_1",
            type="mission.created",
            payload={"mission_id": "mis_1"},
            state_version=1,
            actor=ACTOR,
            correlation_id="mis_1",
            causation_id="req_1",
            event_id="evt_1",
            occurred_at=NOW,
        )
        raise RuntimeError("simulate crash before commit")

    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(MissionRow)) == 0
        assert session.scalar(select(func.count()).select_from(EventRow)) == 0
        assert session.scalar(select(func.count()).select_from(OutboxRow)) == 0

    with database.transaction() as session:
        make_mission(session)
        append_event(
            session,
            mission_id="mis_1",
            type="mission.created",
            payload={"mission_id": "mis_1"},
            state_version=1,
            actor=ACTOR,
            correlation_id="mis_1",
            causation_id="req_1",
            event_id="evt_1",
            occurred_at=NOW,
        )

    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(MissionRow)) == 1
        assert session.scalar(select(func.count()).select_from(EventRow)) == 1
        assert session.scalar(select(func.count()).select_from(OutboxRow)) == 1


def test_event_hash_chain_and_monotonic_sequence(database: Database) -> None:
    with database.transaction() as session:
        make_mission(session)
        records = [
            append_event(
                session,
                mission_id="mis_1",
                type="mission.created",
                payload={"n": 1},
                state_version=1,
                actor=ACTOR,
                correlation_id="mis_1",
                event_id=f"evt_{i}",
                occurred_at=NOW,
            )
            for i in range(1, 4)
        ]
    assert [record.seq for record in records] == [1, 2, 3]
    assert records[0].prev_event_hash is None
    assert records[1].prev_event_hash == records[0].event_hash
    assert records[2].prev_event_hash == records[1].event_hash
    assert all(record.event_hash.startswith("sha256:") for record in records)

    with database.session() as session:
        assert verify_event_chain(session, "mis_1") == []
        assert session.scalar(select(func.count()).select_from(OutboxRow)) == 3
        outbox_seqs = list(session.execute(select(OutboxRow.seq).order_by(OutboxRow.seq)).scalars())
        assert outbox_seqs == [1, 2, 3]

    # Tamper is detected in a separate transaction and then restored.
    with database.transaction() as session:
        session.execute(text("UPDATE events SET payload = '{\"n\": 99}'::jsonb WHERE seq = 2"))
    with database.session() as session:
        errors = verify_event_chain(session, "mis_1")
        assert any("event_hash mismatch at seq 2" in error for error in errors)

    with database.transaction() as session:
        session.execute(text("UPDATE events SET payload = '{\"n\": 1}'::jsonb WHERE seq = 2"))
    with database.session() as session:
        assert verify_event_chain(session, "mis_1") == []


def test_database_rejects_duplicate_mission_sequence(database: Database) -> None:
    with database.transaction() as session:
        make_mission(session)
        append_event(
            session,
            mission_id="mis_1",
            type="mission.created",
            payload={},
            state_version=1,
            actor=ACTOR,
            correlation_id="mis_1",
            event_id="evt_1",
            occurred_at=NOW,
        )
    with pytest.raises(IntegrityError), database.transaction() as session:
        session.execute(
            text(
                "INSERT INTO events (event_id, mission_id, seq, type, version, "
                "occurred_at, actor, causation_id, correlation_id, state_version, "
                "payload, prev_event_hash, event_hash) VALUES "
                "(:event_id, 'mis_1', 1, 'mission.created', 1, now(), '{}'::jsonb, "
                "NULL, 'mis_1', 1, '{}'::jsonb, NULL, "
                "'sha256:0000000000000000000000000000000000000000000000000000000000000000')"
            ),
            {"event_id": "evt_dup"},
        )


def test_idempotency_replay_returns_same_response_without_new_event(
    database: Database,
) -> None:
    request_hash = "sha256:" + "a" * 64
    key = "idem-key-1"

    def handle() -> dict[str, object]:
        with database.transaction() as session:
            existing = lookup_idempotency(session, key, request_hash)
            if existing is not None:
                return existing.response_body
            make_mission(session)
            append_event(
                session,
                mission_id="mis_1",
                type="mission.created",
                payload={"mission_id": "mis_1"},
                state_version=1,
                actor=ACTOR,
                correlation_id="mis_1",
                event_id="evt_1",
                occurred_at=NOW,
            )
            body: dict[str, object] = {"mission_id": "mis_1", "state_version": 1}
            store_idempotency(
                session,
                key=key,
                request_hash=request_hash,
                mission_id="mis_1",
                status_code=201,
                response_body=body,
            )
            return body

    assert handle() == handle()
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(EventRow)) == 1
        stored = lookup_idempotency(session, key, request_hash)
        assert stored is not None and stored.status_code == 201

    with pytest.raises(IdempotencyConflict), database.session() as session:
        lookup_idempotency(session, key, "sha256:" + "b" * 64)


def test_alembic_downgrade_and_upgrade_roundtrip(repo_root: Path, database_url: str) -> None:
    base_url = database_url.rsplit("/", 1)[0]
    temp_db = f"sekira_test_mig_{uuid.uuid4().hex[:8]}"
    admin = create_engine(f"{base_url}/postgres", isolation_level="AUTOCOMMIT", future=True)
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{temp_db}"'))
        temp_url = f"{base_url}/{temp_db}"
        config = Config(str(repo_root / "alembic.ini"))
        config.set_main_option("script_location", str(repo_root / "migrations"))
        previous = os.environ.get("SEKIRA_DATABASE_URL")
        os.environ["SEKIRA_DATABASE_URL"] = temp_url
        try:
            command.upgrade(config, "head")
            command.downgrade(config, "base")
            command.upgrade(config, "head")
        finally:
            if previous is None:
                os.environ.pop("SEKIRA_DATABASE_URL", None)
            else:
                os.environ["SEKIRA_DATABASE_URL"] = previous
    finally:
        with admin.connect() as connection:
            connection.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid()"
                ),
                {"name": temp_db},
            )
            connection.execute(text(f'DROP DATABASE IF EXISTS "{temp_db}"'))
        admin.dispose()
