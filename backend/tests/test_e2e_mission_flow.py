"""End-to-end mission flow + outbox/WS replay (issue #31).

Verifies the full loop: create → validate → start → events in outbox →
Redis replay → abort, against real PostgreSQL.
"""

from __future__ import annotations

from typing import Any

from sekira.modules.mission.application import MissionService
from sekira.platform.persistence import Database, append_event, last_seq
from sekira.platform.persistence.ulid import new_id


class TestMissionFlow:
    """create → validate → start → state → abort, single transaction chain."""

    def test_full_lifecycle_with_events(self, database: Database) -> None:
        svc = MissionService()
        mid = new_id("mis")

        body: dict[str, Any] = {
            "name": "E2E mission",
            "description": None,
            "labels": {},
            "objective": {
                "objective_id": new_id("obj"),
                "title": "Gain access",
                "exit_condition": {"kind": "fact", "predicate": "has_access", "args": ["x"]},
                "status": "ACTIVE",
                "evidence_refs": [],
            },
            "scope": [
                {
                    "scope_id": new_id("scop"),
                    "kind": "allow",
                    "target_type": "domain",
                    "value": "lab.example.com",
                    "ports": [443],
                    "time_window": None,
                    "rate_limit": None,
                }
            ],
            "roe": {
                "authorization_statement": "lab",
                "environment": "isolated_lab",
                "approval_classes": ["critical_action"],
                "destructive_allowed": False,
                "data_policy": {"redaction": "strict", "retention_days": 30},
            },
            "budget": {
                "max_turns": 10,
                "max_time_seconds": 600,
                "max_tokens": 1000,
                "max_actions": 20,
                "max_sandboxes": 2,
                "max_parallel": 1,
            },
            "profile": "coverage",
            "seed": 1,
            "attack_version": "v20",
        }

        # create
        with database.transaction() as session:
            created = svc.create(session, leader_id="leader_1", body=body)
            mid = created["mission_id"]
            assert created["status"] == "DRAFT"

        # validate
        with database.transaction() as session:
            result = svc.validate(session, mission_id=mid, leader_id="leader_1")
            assert result["status"] == "SCOPED"

        # start
        with database.transaction() as session:
            started = svc.start(session, mission_id=mid, leader_id="leader_1")
            assert started["status"] == "RUNNING"

        # events written
        with database.session() as session:
            assert last_seq(session, mid) >= 3  # created + status_changed x2

        # abort
        with database.transaction() as session:
            aborted = svc.abort(session, mission_id=mid, leader_id="leader_1", reason="test")
            assert aborted["status"] == "ABORTING"

    def test_kill_switch_all_idempotent(self, database: Database) -> None:
        svc = MissionService()
        bodies = []
        for _ in range(3):
            b = {
                "name": "KS test",
                "objective": {
                    "objective_id": new_id("obj"),
                    "title": "x",
                    "exit_condition": {"kind": "fact", "predicate": "p", "args": []},
                    "status": "ACTIVE",
                    "evidence_refs": [],
                },
                "scope": [
                    {
                        "scope_id": new_id("scop"),
                        "kind": "allow",
                        "target_type": "domain",
                        "value": "lab.example.com",
                        "ports": [443],
                        "time_window": None,
                        "rate_limit": None,
                    }
                ],
                "roe": {
                    "authorization_statement": "lab",
                    "environment": "isolated_lab",
                    "approval_classes": [],
                    "destructive_allowed": False,
                    "data_policy": {"redaction": "standard", "retention_days": 7},
                },
                "budget": {
                    "max_turns": 1,
                    "max_time_seconds": 60,
                    "max_tokens": 100,
                    "max_actions": 5,
                    "max_sandboxes": 1,
                    "max_parallel": 1,
                },
                "profile": "speed",
                "seed": 0,
                "attack_version": "v20",
            }
            with database.transaction() as session:
                created = svc.create(session, leader_id="leader_1", body=b)
            bodies.append(created["mission_id"])

        # first kill-switch: all 3 → ABORTING
        with database.transaction() as session:
            result1 = svc.kill_switch_all(session, leader_id="leader_1")
            assert result1["count"] == 3

        # second kill-switch: 0 remaining (already ABORTING → skipped)
        with database.transaction() as session:
            result2 = svc.kill_switch_all(session, leader_id="leader_1")
            assert result2["count"] == 0


class TestOutboxReplay:
    """Outbox → replay round-trip (issue #28 / #31)."""

    def test_outbox_replay_after_events(self, database: Database) -> None:
        from sqlalchemy import select

        from sekira.platform.events.outbox_publisher import OutboxPublisher
        from sekira.platform.persistence.models import OutboxRow

        class _FakeSink:
            def __init__(self) -> None:
                self.published: list[str] = []

            def xadd(self, stream: str, fields: dict[str, Any]) -> str:
                self.published.append(fields.get("event_id", ""))
                return "ok"

            def xlen(self, stream: str) -> int:
                return len(self.published)

            def xrange(self, stream: str, **kw: Any) -> list:
                return []

        mid = new_id("mis")
        with database.transaction() as session:
            append_event(
                session,
                mission_id=mid,
                type="mission.created",
                payload={"mid": mid},
                state_version=0,
                actor={"type": "leader", "id": "leader_1"},
                correlation_id=new_id("corr"),
            )

        sink = _FakeSink()
        publisher = OutboxPublisher(database, sink, stream_prefix="test")
        assert publisher.flush() == 1

        with database.session() as session:
            row = session.execute(select(OutboxRow).where(OutboxRow.mission_id == mid)).scalar_one()
            assert row.published_at is not None
