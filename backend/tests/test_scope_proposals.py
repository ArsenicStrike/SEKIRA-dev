"""Tests for issue #32: scope proposal + approval atomik + expiry/invalidation.

RED phase — these tests fail until ScopeProposalService + ApprovalService +
migration 0003 + REST endpoints exist.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from sekira.app.config import Settings
from sekira.app.main import create_app
from sekira.platform.persistence.db import Database
from sekira.platform.security.application import PostgresSessionStore


@pytest.fixture()
def client(settings: Settings, database: Database) -> TestClient:
    app = create_app(settings)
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
    assert resp.status_code == 200, f"reauth: {resp.status_code} {resp.text}"
    return str(resp.json()["re_auth_token"])


def _create_scoped_mission(client: TestClient) -> tuple[str, dict[str, str]]:
    """Create a mission and validate it to SCOPED (scope_version=0 active)."""
    headers = _bearer(client)
    body: dict[str, Any] = {
        "name": f"Mission {uuid4().hex[:8]}",
        "objective": {
            "objective_id": f"obj_{uuid4().hex[:12]}",
            "title": "Achieve access to internal app",
            "exit_condition": {"kind": "fact", "predicate": "has_access", "args": ["internal-app"]},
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
    resp = client.post("/api/v1/missions", json=body, headers=headers)
    assert resp.status_code in (200, 201, 202), f"create: {resp.status_code} {resp.text}"
    mission_id = resp.json()["mission_id"]

    resp = client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=headers)
    assert resp.status_code == 200, f"validate: {resp.status_code} {resp.text}"
    return mission_id, headers


def _proposal_body(mission_id: str, base_scope_version: int = 0) -> dict[str, Any]:
    return {
        "base_scope_version": base_scope_version,
        "diff": [
            {
                "op": "add",
                "rule": {
                    "scope_id": f"scop_{uuid4().hex[:12]}",
                    "kind": "allow",
                    "target_type": "domain",
                    "value": "staging.example.com",
                    "ports": [8080],
                },
            }
        ],
        "rationale": "planner identified additional in-scope target",
    }


# --- 1. create proposal ------------------------------------------------------


def test_create_proposal_writes_event_and_status(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)
    body = _proposal_body(mission_id)

    resp = client.post(f"/api/v1/missions/{mission_id}/scope/proposals", json=body, headers=headers)
    assert resp.status_code in (200, 201, 202), f"create proposal: {resp.status_code} {resp.text}"
    data = resp.json()
    assert data["status"] == "PENDING"
    assert data["requested_by"]["kind"] == "leader"
    assert data["base_scope_version"] == 0

    # Event scope.proposal.created written
    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()
    assert state["state_version"] > 1  # validate + proposal.created events


# --- 2. list proposals -------------------------------------------------------


def test_list_proposals_returns_created(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)
    client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=_proposal_body(mission_id),
        headers=headers,
    )
    resp = client.get(f"/api/v1/missions/{mission_id}/scope/proposals", headers=headers)
    assert resp.status_code == 200, f"list proposals: {resp.status_code} {resp.text}"
    items = resp.json()["proposals"]
    assert len(items) == 1
    assert items[0]["status"] == "PENDING"


# --- 3. approve is atomic: scope_version bumped + rules active -------------


def test_approve_bumps_scope_version_and_increments(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=_proposal_body(mission_id),
        headers=headers,
    )
    pid = resp.json()["proposal_id"]

    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid}/approve",
        json={"re_auth_token": _reauth(client, headers)},
        headers=headers,
    )
    assert resp.status_code == 200, f"approve: {resp.status_code} {resp.text}"
    data = resp.json()
    assert data["status"] == "APPROVED"
    assert data["scope_version"] == 1

    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()
    assert state["scope_version"] == 1


# --- 4. approve requires auth (401 without bearer) --------------------------


def test_approve_requires_auth(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=_proposal_body(mission_id),
        headers=headers,
    )
    pid = resp.json()["proposal_id"]

    # No bearer token. TestClient retains the session cookie from _login,
    # so the CSRF middleware returns 403 (cookie mutation without CSRF
    # header); a fully fresh client would get 401. Either way the handler
    # is not reached.
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid}/approve",
        json={"re_auth_token": "bogus"},
    )
    assert resp.status_code in (401, 403), f"unauthed approve: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body["error"]["code"] in ("UNAUTHENTICATED", "FORBIDDEN")


# --- 5. reject updates status, no scope_version bump ------------------------


def test_reject_updates_status_no_scope_bump(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=_proposal_body(mission_id),
        headers=headers,
    )
    pid = resp.json()["proposal_id"]

    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid}/reject",
        json={"reason": "out of RoE", "re_auth_token": _reauth(client, headers)},
        headers=headers,
    )
    assert resp.status_code == 200, f"reject: {resp.status_code} {resp.text}"
    data = resp.json()
    assert data["status"] == "REJECTED"

    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()
    assert state["scope_version"] == 0  # not bumped


# --- 6. base_scope_version drift → 409 --------------------------------------


def test_approve_with_drifted_base_version_returns_409(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)

    # Create proposal at base_scope_version=0, approve it → scope_version becomes 1
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=_proposal_body(mission_id, base_scope_version=0),
        headers=headers,
    )
    pid1 = resp.json()["proposal_id"]
    client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid1}/approve",
        json={"re_auth_token": _reauth(client, headers)},
        headers=headers,
    )

    # Creating a proposal whose base_scope_version != current is rejected
    # up-front (409 STATE_CONFLICT), so no stale row is written. Approving
    # it is impossible; the drift guard is at create time.
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=_proposal_body(mission_id, base_scope_version=0),
        headers=headers,
    )
    assert resp.status_code == 409, f"stale create: {resp.status_code} {resp.text}"
    assert resp.json()["error"]["code"] == "STATE_CONFLICT"


# --- 7. double-approve → 409 ------------------------------------------------


def test_double_approve_returns_409(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=_proposal_body(mission_id),
        headers=headers,
    )
    pid = resp.json()["proposal_id"]

    resp1 = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid}/approve",
        json={"re_auth_token": _reauth(client, headers)},
        headers=headers,
    )
    assert resp1.status_code == 200

    resp2 = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid}/approve",
        json={"re_auth_token": _reauth(client, headers)},
        headers=headers,
    )
    assert resp2.status_code == 409, f"double-approve: {resp2.status_code} {resp2.text}"
    assert resp2.json()["error"]["code"] == "STATE_CONFLICT"


# --- 8. approve after reject → 409 ------------------------------------------


def test_approve_after_reject_returns_409(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=_proposal_body(mission_id),
        headers=headers,
    )
    pid = resp.json()["proposal_id"]

    client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid}/reject",
        json={"reason": "no", "re_auth_token": _reauth(client, headers)},
        headers=headers,
    )
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid}/approve",
        json={"re_auth_token": _reauth(client, headers)},
        headers=headers,
    )
    assert resp.status_code == 409, f"approve-after-reject: {resp.status_code} {resp.text}"
    assert resp.json()["error"]["code"] == "STATE_CONFLICT"


# --- 9. approve applies diff: new rule active in /scope ----------------------


def test_approve_makes_new_rule_active(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=_proposal_body(mission_id),
        headers=headers,
    )
    pid = resp.json()["proposal_id"]
    client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid}/approve",
        json={"re_auth_token": _reauth(client, headers)},
        headers=headers,
    )

    resp = client.get(f"/api/v1/missions/{mission_id}/scope", headers=headers)
    assert resp.status_code == 200, f"get scope: {resp.status_code} {resp.text}"
    scope_data = resp.json()
    assert scope_data["scope_version"] == 1
    rules = scope_data["rules"]
    assert any(r.get("value") == "staging.example.com" for r in rules), (
        "new rule not in active scope after approve"
    )


# --- 10. expired proposal cannot be approved → 409 --------------------------


def test_expired_proposal_cannot_be_approved(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)
    body = _proposal_body(mission_id)
    body["expires_at"] = "2026-12-31T00:00:00+00:00"
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=body,
        headers=headers,
    )
    pid = resp.json()["proposal_id"]

    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid}/approve",
        json={"re_auth_token": _reauth(client, headers)},
        headers=headers,
    )
    assert resp.status_code == 409, f"expired approve: {resp.status_code} {resp.text}"
    assert resp.json()["error"]["code"] == "STATE_CONFLICT"


# --- 11. generic /approvals/{aid}/decision endpoint (for #33) ---------------


def test_generic_approvals_decision_endpoint(client: TestClient) -> None:
    mission_id, headers = _create_scoped_mission(client)
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals",
        json=_proposal_body(mission_id),
        headers=headers,
    )
    assert resp.json()["proposal_id"]

    resp = client.get(f"/api/v1/missions/{mission_id}/approvals", headers=headers)
    assert resp.status_code == 200, f"list approvals: {resp.status_code} {resp.text}"
    approval_id = resp.json()["approvals"][0]["approval_id"]

    resp = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={
            "decision": "approve",
            "reason": "ok",
            "re_auth_token": _reauth(client, headers),
        },
        headers=headers,
    )
    assert resp.status_code == 200, f"generic decision: {resp.status_code} {resp.text}"
    assert resp.json()["status"] == "APPROVED"
    assert resp.json()["scope_version"] == 1
