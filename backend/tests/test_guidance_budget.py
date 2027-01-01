"""Tests for issue #34: Leader guidance, budget ledger, pause/resume/stuck."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from sekira.app.config import Settings
from sekira.app.main import create_app
from sekira.modules.mission.application import BudgetService, MissionService
from sekira.modules.mission.domain import BudgetValidator, GuidanceValidator
from sekira.platform.contracts.errors import BudgetExceededError, InvalidRequestError
from sekira.platform.persistence.db import Database
from sekira.platform.persistence.models import EventRow


@pytest.fixture()
def client(settings: Settings, database: Database) -> TestClient:
    return TestClient(create_app(settings))


def _login(client: TestClient) -> dict[str, str]:
    resp = client.post("/auth/session", json={"password": "correct-password"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _create_mission(client: TestClient, headers: dict[str, str], **budget: Any) -> str:
    body: dict[str, Any] = {
        "name": f"Mission {uuid4().hex[:8]}",
        "objective": {
            "objective_id": f"obj_{uuid4().hex[:12]}",
            "title": "Reach internal app",
            "exit_condition": {"kind": "fact", "predicate": "has_access", "args": ["app"]},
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
        "budget": budget or {"max_turns": 5, "max_actions": 10},
        "seed": 42,
        "attack_version": "v20",
    }
    resp = client.post("/api/v1/missions", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    mission_id = str(resp.json()["mission_id"])
    resp = client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=headers)
    assert resp.status_code == 200, resp.text
    return mission_id


def _start(client: TestClient, headers: dict[str, str], mission_id: str) -> None:
    resp = client.post(f"/api/v1/missions/{mission_id}/start", headers=headers)
    assert resp.status_code == 200, resp.text


def _events(database: Database, mission_id: str) -> list[EventRow]:
    with database.session() as session:
        return list(
            session.execute(
                select(EventRow).where(EventRow.mission_id == mission_id).order_by(EventRow.seq)
            ).scalars()
        )


def _guidance_body(summary: str = "Focus on the staging service") -> dict[str, Any]:
    return {
        "content": {
            "summary": summary,
            "hints": ["check the banner"],
            "constraints": ["read-only recon"],
        },
        "applies_to": ["objective:primary"],
    }


def test_guidance_recorded_with_actor_and_listed_without_bypassing_scope(
    client: TestClient, database: Database
) -> None:
    headers = _login(client)
    mission_id = _create_mission(client, headers)
    _start(client, headers, mission_id)
    before = client.get(f"/api/v1/missions/{mission_id}/scope", headers=headers).json()

    resp = client.post(
        f"/api/v1/missions/{mission_id}/guidance",
        json=_guidance_body(),
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["guidance_id"].startswith("guid_")
    assert data["actor"]["kind"] == "leader"
    assert data["content"]["summary"] == "Focus on the staging service"
    assert data["applies_to"] == ["objective:primary"]

    listed = client.get(f"/api/v1/missions/{mission_id}/guidance", headers=headers)
    assert listed.status_code == 200, listed.text
    assert [g["guidance_id"] for g in listed.json()["guidance"]] == [data["guidance_id"]]

    # Guidance is context only: scope and status are not mutated.
    after = client.get(f"/api/v1/missions/{mission_id}/scope", headers=headers).json()
    assert after["scope_version"] == before["scope_version"]
    assert after["rules"] == before["rules"]
    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()
    assert state["status"] == "RUNNING"

    events = _events(database, mission_id)
    guidance_events = [e for e in events if e.type == "guidance.recorded"]
    assert len(guidance_events) == 1
    payload = guidance_events[0].payload
    assert payload["guidance_id"] == data["guidance_id"]
    assert payload["actor"]["kind"] == "leader"
    assert payload["status_before"] == payload["status_after"] == "RUNNING"


def test_guidance_validation_and_authorization(client: TestClient, database: Database) -> None:
    headers = _login(client)
    mission_id = _create_mission(client, headers)
    _start(client, headers, mission_id)

    client.cookies.clear()
    unauthenticated = client.post(f"/api/v1/missions/{mission_id}/guidance", json=_guidance_body())
    assert unauthenticated.status_code == 401

    for bad in (
        {},
        {"content": {}},
        {"content": {"summary": "   "}},
        {"content": {"summary": "x", "unknown": "y"}},
        {"content": {"summary": "x"}, "applies_to": "not-a-list"},
    ):
        resp = client.post(f"/api/v1/missions/{mission_id}/guidance", json=bad, headers=headers)
        assert resp.status_code == 400, f"{bad}: {resp.text}"
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"

    # Validator is pure and rejects non-structured guidance.
    with pytest.raises(InvalidRequestError):
        GuidanceValidator.validate({"content": "plain string"})
    assert not any(e.type == "guidance.recorded" for e in _events(database, mission_id))


def test_stuck_only_leaves_via_valid_guidance(client: TestClient, database: Database) -> None:
    headers = _login(client)
    mission_id = _create_mission(client, headers)
    _start(client, headers, mission_id)
    with database.transaction() as session:
        MissionService().mark_stuck(
            session, mission_id=mission_id, leader_id="leader_1", reason="repeat_rate"
        )
    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()
    assert state["status"] == "STUCK"

    # resume endpoint must not open STUCK → RUNNING.
    resume = client.post(f"/api/v1/missions/{mission_id}/resume", headers=headers)
    assert resume.status_code == 409
    assert resume.json()["error"]["code"] == "STATE_CONFLICT"

    # Invalid guidance also does not open the transition.
    invalid = client.post(
        f"/api/v1/missions/{mission_id}/guidance",
        json={"content": {"summary": ""}},
        headers=headers,
    )
    assert invalid.status_code == 400
    assert (
        client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()["status"]
        == "STUCK"
    )

    ok = client.post(
        f"/api/v1/missions/{mission_id}/guidance",
        json=_guidance_body("Try the alternate ingress path"),
        headers=headers,
    )
    assert ok.status_code == 201, ok.text
    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()
    assert state["status"] == "RUNNING"

    events = _events(database, mission_id)
    types = [e.type for e in events]
    assert "guidance.recorded" in types
    last_status = [e for e in events if e.type == "mission.status_changed"][-1]
    assert last_status.payload["from"] == "STUCK"
    assert last_status.payload["to"] == "RUNNING"
    assert last_status.payload["cause"] == "guidance"


def test_pause_records_request_and_guidance_is_paused_context(
    client: TestClient, database: Database
) -> None:
    headers = _login(client)
    mission_id = _create_mission(client, headers)
    _start(client, headers, mission_id)

    pause = client.post(f"/api/v1/missions/{mission_id}/pause", headers=headers)
    assert pause.status_code == 200, pause.text
    assert pause.json()["status"] == "PAUSED"
    pause_event = [e for e in _events(database, mission_id) if e.type == "mission.status_changed"][
        -1
    ]
    assert pause_event.payload["pause_requested"] is True

    # Guidance while PAUSED is recorded as context and keeps PAUSED.
    guidance = client.post(
        f"/api/v1/missions/{mission_id}/guidance",
        json=_guidance_body("Prioritize host discovery"),
        headers=headers,
    )
    assert guidance.status_code == 201, guidance.text
    assert (
        client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()["status"]
        == "PAUSED"
    )

    # Second pause is an illegal transition.
    assert client.post(f"/api/v1/missions/{mission_id}/pause", headers=headers).status_code == 409

    resume = client.post(f"/api/v1/missions/{mission_id}/resume", headers=headers)
    assert resume.status_code == 200, resume.text
    assert resume.json()["status"] == "RUNNING"
    types = [e.type for e in _events(database, mission_id)]
    assert "guidance.recorded" in types
    assert not any(t.startswith("turn.") or t.startswith("checkpoint.") for t in types)


def test_budget_ledger_get_update_events_and_no_negative(
    client: TestClient, database: Database
) -> None:
    headers = _login(client)
    mission_id = _create_mission(
        client,
        headers,
        max_turns=2,
        max_time_seconds=60,
        max_tokens=100,
        max_actions=3,
        max_sandboxes=1,
    )
    budget = client.get(f"/api/v1/missions/{mission_id}/budget", headers=headers)
    assert budget.status_code == 200, budget.text
    ledger = budget.json()
    assert ledger["budget_id"].startswith("bud_")
    assert ledger["limits"]["max_turns"] == 2
    assert ledger["used"] == {
        "turns": 0,
        "time_seconds": 0,
        "tokens": 0,
        "actions": 0,
        "sandboxes": 0,
    }
    assert ledger["exhausted"] is False
    assert any(e.type == "budget.updated" for e in _events(database, mission_id))

    service = BudgetService()
    with database.transaction() as session:
        updated = service.record_usage(
            session,
            leader_id="leader_1",
            mission_id=mission_id,
            usage={"turns": 1, "tokens": 40, "actions": 2},
            reason="turn_finished",
        )
    assert updated["used"]["turns"] == 1
    assert updated["remaining"]["turns"] == 1
    assert updated["exhausted"] is False

    with database.transaction() as session:
        exhausted = service.record_usage(
            session,
            leader_id="leader_1",
            mission_id=mission_id,
            usage={"turns": 1, "tokens": 60, "actions": 1},
        )
    assert exhausted["used"]["turns"] == 2
    assert exhausted["exhausted"] is True
    assert "turns_exhausted" in exhausted["exhausted_limits"]

    # Negative usage is rejected and leaves ledger untouched.
    with pytest.raises(InvalidRequestError), database.transaction() as session:
        service.record_usage(
            session,
            leader_id="leader_1",
            mission_id=mission_id,
            usage={"turns": -1},
        )
    # Exceeding a limit is rejected atomically (no partial update, no event).
    event_count_before = len(
        [e for e in _events(database, mission_id) if e.type == "budget.updated"]
    )
    with pytest.raises(BudgetExceededError), database.transaction() as session:
        service.record_usage(
            session,
            leader_id="leader_1",
            mission_id=mission_id,
            usage={"turns": 1},
        )
    after = client.get(f"/api/v1/missions/{mission_id}/budget", headers=headers).json()
    assert after["used"]["turns"] == 2
    assert after["used"]["tokens"] == 100
    assert (
        len([e for e in _events(database, mission_id) if e.type == "budget.updated"])
        == event_count_before
    )
    with database.session() as session:
        stop = service.stop_decision(session, mission_id=mission_id)
    assert stop["exhausted"] is True
    assert "tokens_exhausted" in stop["exhausted_limits"]


def test_budget_endpoint_requires_leader_auth(client: TestClient) -> None:
    headers = _login(client)
    mission_id = _create_mission(client, headers)
    client.cookies.clear()
    resp = client.get(f"/api/v1/missions/{mission_id}/budget")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHENTICATED"


def test_budget_validator_pure_checks() -> None:
    limits = BudgetValidator.normalize_limits({"max_turns": 1})
    assert limits["max_turns"] == 1
    assert limits["max_actions"] == 1000
    with pytest.raises(InvalidRequestError):
        BudgetValidator.normalize_limits({"max_turns": 0})
    with pytest.raises(InvalidRequestError):
        BudgetValidator.normalize_limits({"unknown": 1})
    with pytest.raises(InvalidRequestError):
        BudgetValidator.validate_delta({"turns": -2})
    used = BudgetValidator.zero_usage()
    used["turns"] = 1
    assert BudgetValidator.stop_reasons(limits, used) == ["turns_exhausted"]
    with pytest.raises(BudgetExceededError):
        BudgetValidator.check_capacity(limits, used, {"turns": 1})
