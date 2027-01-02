"""Tests for issue #27: mission state machine, scope validator, API lifecycle."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from sekira.app.config import Settings
from sekira.app.main import create_app
from sekira.platform.contracts.errors import ScopeViolation, StateConflictError
from sekira.platform.persistence.db import Database
from sekira.platform.security.application import PostgresSessionStore


@pytest.fixture()
def client(settings: Settings, database: Database) -> TestClient:
    app = create_app(settings)
    # ponytail: swap in-memory session store for Postgres so auth works in
    # integration tests that need a real DB.
    app.state.session_store = PostgresSessionStore(str(settings.database_url))
    return TestClient(app)


def _login(client: TestClient) -> dict[str, str]:
    resp = client.post("/auth/session", json={"password": "correct-password"})
    assert resp.status_code == 200
    return resp.json()


def _bearer(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {_login(client)['token']}"}


def _reauth(client: TestClient, headers: dict[str, str]) -> str:
    resp = client.post("/auth/reauth", json={"password": "correct-password"}, headers=headers)
    assert resp.status_code == 200, resp.text
    return str(resp.json()["re_auth_token"])


def _valid_create_body() -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    return {
        "name": "Test mission",
        "description": None,
        "labels": {},
        "objective": {
            "objective_id": f"obj_{uuid4().hex[:12]}",
            "parent_id": None,
            "title": "Achieve access to internal app",
            "description": None,
            "exit_condition": {
                "kind": "fact",
                "predicate": "has_access",
                "args": ["internal-app"],
            },
            "status": "ACTIVE",
            "evidence_refs": [],
            "created_at": now,
            "updated_at": now,
        },
        "scope": [
            {
                "scope_id": f"scop_{uuid4().hex[:12]}",
                "kind": "allow",
                "target_type": "domain",
                "value": "lab.example.com",
                "ports": [443],
                "time_window": None,
                "rate_limit": None,
                "scope_version": 0,
            }
        ],
        "roe": {
            "authorization_statement": "authorized lab access",
            "environment": "isolated_lab",
            "approval_classes": ["scope_proposal", "trusted_session", "critical_action"],
            "destructive_allowed": False,
            "data_policy": {"redaction": "strict", "retention_days": 30},
        },
        "budget": {
            "max_turns": 50,
            "max_time_seconds": 3600,
            "max_tokens": 100000,
            "max_actions": 200,
            "max_sandboxes": 4,
            "max_parallel": 2,
        },
        "profile": "coverage",
        "seed": 42,
        "attack_version": "v20",
    }


def _login_and_create(client: TestClient) -> tuple[str, dict[str, str]]:
    body = _valid_create_body()
    resp = client.post("/api/v1/missions", json=body, headers=_bearer(client))
    assert resp.status_code in (200, 201, 202), f"create failed: {resp.status_code} {resp.text}"
    mission_id = resp.json()["mission_id"]
    return mission_id, _bearer(client)


# --- B1: domain state machine (pure, no API) -------------------------------


def test_state_machine_rejects_illegal_transition() -> None:
    from sekira.modules.mission.domain import MissionState

    with pytest.raises(StateConflictError):
        MissionState.transition("DRAFT", "RUNNING")


def test_state_machine_allows_validate_then_start() -> None:
    from sekira.modules.mission.domain import MissionState

    assert MissionState.transition("DRAFT", "SCOPED") == "SCOPED"
    assert MissionState.transition("SCOPED", "RUNNING") == "RUNNING"
    assert MissionState.transition("RUNNING", "PAUSED") == "PAUSED"
    assert MissionState.transition("PAUSED", "RUNNING") == "RUNNING"
    assert MissionState.transition("RUNNING", "ABORTING") == "ABORTING"
    assert MissionState.transition("ABORTING", "ABORTED") == "ABORTED"
    assert MissionState.transition("RUNNING", "STUCK") == "STUCK"
    assert MissionState.transition("STUCK", "RUNNING") == "RUNNING"
    assert MissionState.transition("RUNNING", "COMPLETED") == "COMPLETED"
    assert MissionState.transition("RUNNING", "FAILED") == "FAILED"
    assert MissionState.transition("RUNNING", "WAITING_APPROVAL") == "WAITING_APPROVAL"
    assert MissionState.transition("WAITING_APPROVAL", "RUNNING") == "RUNNING"


def test_terminal_states_have_no_outgoing_transitions() -> None:
    from sekira.modules.mission.domain import MissionState

    for terminal in ("COMPLETED", "FAILED", "ABORTED"):
        with pytest.raises(StateConflictError):
            MissionState.transition(terminal, "RUNNING")


# --- B1: scope validator (pure) ---------------------------------------------


def test_scope_validator_deny_beats_allow() -> None:
    from sekira.modules.mission.domain import ScopeValidator

    rules = [
        {
            "kind": "allow",
            "target_type": "domain",
            "value": "lab.example.com",
            "ports": None,
            "time_window": None,
            "rate_limit": None,
        },
        {
            "kind": "deny",
            "target_type": "domain",
            "value": "lab.example.com",
            "ports": None,
            "time_window": None,
            "rate_limit": None,
        },
    ]
    assert ScopeValidator.is_in_scope(rules, "domain", "lab.example.com") is False


def test_scope_validator_unknown_target_type_rejected() -> None:
    from sekira.modules.mission.domain import ScopeValidator

    rules = [
        {
            "kind": "allow",
            "target_type": "mainframe",
            "value": "x",
            "ports": None,
            "time_window": None,
            "rate_limit": None,
        },
    ]
    with pytest.raises(ScopeViolation):
        ScopeValidator.validate_rules(rules)


def test_scope_validator_requires_at_least_one_allow() -> None:
    from sekira.modules.mission.domain import ScopeValidator

    with pytest.raises(ScopeViolation):
        ScopeValidator.validate_rules([])


def test_scope_validator_rejects_conflicting_allow_deny_same_target() -> None:
    from sekira.modules.mission.domain import ScopeValidator

    rules = [
        {
            "kind": "allow",
            "target_type": "domain",
            "value": "a.com",
            "ports": None,
            "time_window": None,
            "rate_limit": None,
        },
        {
            "kind": "deny",
            "target_type": "domain",
            "value": "a.com",
            "ports": None,
            "time_window": None,
            "rate_limit": None,
        },
    ]
    with pytest.raises(ScopeViolation):
        ScopeValidator.validate_rules(rules)  # must fail: deny wins → conflict


def test_scope_validator_rejects_bad_port() -> None:
    from sekira.modules.mission.domain import ScopeValidator

    rules = [
        {
            "kind": "allow",
            "target_type": "ip",
            "value": "10.0.0.1",
            "ports": [99999],
            "time_window": None,
            "rate_limit": None,
        },
    ]
    with pytest.raises(ScopeViolation):
        ScopeValidator.validate_rules(rules)


def test_scope_validator_rejects_bad_rate_limit() -> None:
    from sekira.modules.mission.domain import ScopeValidator

    rules = [
        {
            "kind": "allow",
            "target_type": "domain",
            "value": "a.com",
            "ports": None,
            "time_window": None,
            "rate_limit": "0/s",
        },
    ]
    with pytest.raises(ScopeViolation):
        ScopeValidator.validate_rules(rules)


# --- B2/B3: API lifecycle -----------------------------------------------------


def test_create_mission_returns_draft(client: TestClient) -> None:
    body = _valid_create_body()
    resp = client.post("/api/v1/missions", json=body, headers=_bearer(client))
    assert resp.status_code in (200, 201, 202)
    data = resp.json()
    assert data["mission_id"].startswith("mis_")
    assert data["status"] == "DRAFT"
    assert data["state_version"] == 0


def test_validate_mission_moves_draft_to_scoped(client: TestClient) -> None:
    mission_id, hdrs = _login_and_create(client)
    resp = client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=hdrs)
    assert resp.status_code in (200, 202)
    data = resp.json()
    assert data["status"] == "SCOPED"
    assert data["valid"] is True


def test_validate_dry_run_does_not_change_status(client: TestClient) -> None:
    mission_id, hdrs = _login_and_create(client)
    resp = client.post(
        f"/api/v1/missions/{mission_id}/validate",
        json={"dry_run": True},
        headers=hdrs,
    )
    assert resp.status_code in (200, 202)
    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=hdrs).json()
    assert state["status"] == "DRAFT"


def test_start_requires_scoped(client: TestClient) -> None:
    mission_id, hdrs = _login_and_create(client)
    resp = client.post(f"/api/v1/missions/{mission_id}/start", json={}, headers=hdrs)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "STATE_CONFLICT"


def test_pause_running_mission(client: TestClient) -> None:
    mission_id, hdrs = _login_and_create(client)
    client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=hdrs)
    client.post(f"/api/v1/missions/{mission_id}/start", json={}, headers=hdrs)
    resp = client.post(f"/api/v1/missions/{mission_id}/pause", json={}, headers=hdrs)
    assert resp.status_code in (200, 202)
    assert resp.json()["status"] == "PAUSED"


def test_get_state_returns_state_version(client: TestClient) -> None:
    mission_id, hdrs = _login_and_create(client)
    client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=hdrs)
    resp = client.get(f"/api/v1/missions/{mission_id}/state", headers=hdrs)
    assert resp.status_code == 200
    assert resp.json()["state_version"] >= 1


def test_abort_writes_kill_switch_event(client: TestClient) -> None:
    mission_id, hdrs = _login_and_create(client)
    client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=hdrs)
    client.post(f"/api/v1/missions/{mission_id}/start", json={}, headers=hdrs)
    resp = client.post(
        f"/api/v1/missions/{mission_id}/abort",
        json={"reason": "test", "re_auth_token": _reauth(client, hdrs)},
        headers=hdrs,
    )
    assert resp.status_code in (200, 202)
    assert resp.json()["status"] in ("ABORTING", "ABORTED")


def test_kill_switch_scope_all_terminates_all_non_terminal(client: TestClient) -> None:
    _, hdrs = _login_and_create(client)
    body = _valid_create_body()
    m1 = client.post("/api/v1/missions", json=body, headers=hdrs).json()["mission_id"]
    body2 = _valid_create_body()
    m2 = client.post("/api/v1/missions", json=body2, headers=hdrs).json()["mission_id"]

    client.post(f"/api/v1/missions/{m1}/validate", json={}, headers=hdrs)
    client.post(f"/api/v1/missions/{m1}/start", json={}, headers=hdrs)
    client.post(f"/api/v1/missions/{m2}/validate", json={}, headers=hdrs)
    client.post(f"/api/v1/missions/{m2}/start", json={}, headers=hdrs)

    resp = client.post(
        "/api/v1/kill-switch",
        json={"scope": "all", "reason": "test", "re_auth_token": _reauth(client, hdrs)},
        headers=hdrs,
    )
    assert resp.status_code in (200, 202)

    for mid in (m1, m2):
        state = client.get(f"/api/v1/missions/{mid}/state", headers=hdrs).json()
        assert state["status"] in ("ABORTING", "ABORTED"), f"mission {mid} not aborted"


def test_kill_switch_idempotent(client: TestClient) -> None:
    _, hdrs = _login_and_create(client)
    body = _valid_create_body()
    mid = client.post("/api/v1/missions", json=body, headers=hdrs).json()["mission_id"]
    client.post(f"/api/v1/missions/{mid}/validate", json={}, headers=hdrs)
    client.post(f"/api/v1/missions/{mid}/start", json={}, headers=hdrs)

    r1 = client.post(
        "/api/v1/kill-switch",
        json={"scope": "all", "reason": "test", "re_auth_token": _reauth(client, hdrs)},
        headers=hdrs,
    )
    r2 = client.post(
        "/api/v1/kill-switch",
        json={"scope": "all", "reason": "test", "re_auth_token": _reauth(client, hdrs)},
        headers=hdrs,
    )
    assert r1.status_code in (200, 202)
    assert r2.status_code in (200, 202)
    state = client.get(f"/api/v1/missions/{mid}/state", headers=hdrs).json()
    assert state["status"] in ("ABORTING", "ABORTED")


def test_mission_without_valid_scope_cannot_become_scoped(client: TestClient) -> None:
    body = _valid_create_body()
    body["scope"] = []  # empty → invalid
    resp = client.post("/api/v1/missions", json=body, headers=_bearer(client))
    # Mission can be created in DRAFT but validate must fail
    if resp.status_code in (200, 201, 202):
        mid = resp.json()["mission_id"]
        vresp = client.post(f"/api/v1/missions/{mid}/validate", json={}, headers=_bearer(client))
        assert vresp.status_code in (400, 422)
