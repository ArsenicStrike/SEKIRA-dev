"""Tests for issue #33: step-up re-auth, REST/WS approval decisions, binding."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from sekira.app.auth import InMemoryReauthStore
from sekira.app.config import Settings
from sekira.app.main import create_app
from sekira.app.ws import create_ws_gateway
from sekira.modules.mission.application import ScopeService
from sekira.platform.contracts.errors import (
    PersistedStateConflict,
    StateConflictError,
    StepUpRequiredError,
)
from sekira.platform.persistence.db import Database
from sekira.platform.persistence.mission_models import ApprovalRow
from sekira.platform.persistence.models import AuditLogRow, EventRow
from sekira.platform.persistence.ulid import new_id
from sekira.platform.security.application import PostgresReauthStore


@pytest.fixture()
def client(settings: Settings, database: Database) -> TestClient:
    return TestClient(create_app(settings))


def _login(client: TestClient) -> dict[str, Any]:
    resp = client.post("/auth/session", json={"password": "correct-password"})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _headers(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {_login(client)['token']}"}


def _reauth(client: TestClient, headers: dict[str, str]) -> str:
    resp = client.post("/auth/reauth", json={"password": "correct-password"}, headers=headers)
    assert resp.status_code == 200, resp.text
    return str(resp.json()["re_auth_token"])


def _scoped_mission(client: TestClient, headers: dict[str, str]) -> str:
    body: dict[str, Any] = {
        "name": f"Mission {uuid4().hex[:8]}",
        "objective": {
            "objective_id": f"obj_{uuid4().hex[:12]}",
            "title": "Achieve access to internal app",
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
        "budget": {"max_turns": 50},
        "seed": 42,
        "attack_version": "v20",
    }
    resp = client.post("/api/v1/missions", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    mission_id = str(resp.json()["mission_id"])
    resp = client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=headers)
    assert resp.status_code == 200, resp.text
    return mission_id


def _proposal(
    client: TestClient,
    headers: dict[str, str],
    mission_id: str,
    *,
    base_scope_version: int = 0,
    expires_at: str | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "base_scope_version": base_scope_version,
        "diff": [
            {
                "op": "add",
                "rule": {
                    "scope_id": f"scop_{uuid4().hex[:12]}",
                    "kind": "allow",
                    "target_type": "domain",
                    "value": f"extra-{uuid4().hex[:6]}.example.com",
                    "ports": [8443],
                },
            }
        ],
        "rationale": "additional lab target",
    }
    if expires_at is not None:
        body["expires_at"] = expires_at
    resp = client.post(f"/api/v1/missions/{mission_id}/scope/proposals", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _events(database: Database, mission_id: str) -> list[EventRow]:
    with database.session() as session:
        return list(
            session.execute(
                select(EventRow).where(EventRow.mission_id == mission_id).order_by(EventRow.seq)
            ).scalars()
        )


def test_scope_decision_requires_single_use_step_up_token(
    client: TestClient, database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    headers = _headers(client)
    mission_id = _scoped_mission(client, headers)
    proposal = _proposal(client, headers, mission_id)
    approval_id = proposal["approval_id"]
    pid = proposal["proposal_id"]

    caplog.set_level("INFO")
    missing = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"decision": "approve", "reason": "ok"},
        headers=headers,
    )
    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "STEP_UP_REQUIRED"
    assert (
        client.get(f"/api/v1/missions/{mission_id}/scope", headers=headers).json()["scope_version"]
        == 0
    )

    token = _reauth(client, headers)
    ok = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"decision": "approve", "reason": "ok", "re_auth_token": token},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "APPROVED"
    assert ok.json()["scope_version"] == 1
    assert token not in caplog.text

    # Token is single-use: a fresh pending proposal cannot reuse it.
    proposal2 = _proposal(client, headers, mission_id, base_scope_version=1)
    reused = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{proposal2['proposal_id']}/approve",
        json={"re_auth_token": token},
        headers=headers,
    )
    assert reused.status_code == 403
    assert reused.json()["error"]["code"] == "STEP_UP_REQUIRED"
    assert pid  # silence unused


def test_approval_decision_replay_is_409(client: TestClient, database: Database) -> None:
    headers = _headers(client)
    mission_id = _scoped_mission(client, headers)
    proposal = _proposal(client, headers, mission_id)
    approval_id = proposal["approval_id"]
    token = _reauth(client, headers)
    first = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"decision": "approve", "reason": "ok", "re_auth_token": token},
        headers=headers,
    )
    assert first.status_code == 200, first.text

    replay = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"decision": "approve", "reason": "again", "re_auth_token": token},
        headers=headers,
    )
    assert replay.status_code == 409, replay.text
    assert replay.json()["error"]["code"] == "STATE_CONFLICT"
    decided = [e for e in _events(database, mission_id) if e.type == "approval.decided"]
    assert len(decided) == 1


def test_rest_proposal_and_generic_paths_emit_identical_events(
    client: TestClient,
) -> None:
    headers = _headers(client)
    mid_a = _scoped_mission(client, headers)
    prop_a = _proposal(client, headers, mid_a)
    resp_a = client.post(
        f"/api/v1/missions/{mid_a}/scope/proposals/{prop_a['proposal_id']}/approve",
        json={"re_auth_token": _reauth(client, headers), "reason": "ok"},
        headers=headers,
    )
    assert resp_a.status_code == 200, resp_a.text

    mid_b = _scoped_mission(client, headers)
    prop_b = _proposal(client, headers, mid_b)
    resp_b = client.post(
        f"/api/v1/approvals/{prop_b['approval_id']}/decision",
        json={"decision": "approve", "re_auth_token": _reauth(client, headers), "reason": "ok"},
        headers=headers,
    )
    assert resp_b.status_code == 200, resp_b.text

    types_a = [e.type for e in _events(client.app.state.database, mid_a)]
    types_b = [e.type for e in _events(client.app.state.database, mid_b)]
    assert types_a == types_b
    assert types_a[-4:] == [
        "approval.decided",
        "approval.consumed",
        "scope.proposal.decided",
        "scope.changed",
    ]
    assert resp_a.json()["status"] == resp_b.json()["status"] == "APPROVED"
    assert resp_a.json()["scope_version"] == resp_b.json()["scope_version"] == 1


def test_state_change_invalidates_pending_approval_and_proposal(
    client: TestClient, database: Database
) -> None:
    headers = _headers(client)
    mission_id = _scoped_mission(client, headers)
    assert client.post(f"/api/v1/missions/{mission_id}/start", headers=headers).status_code == 200
    proposal = _proposal(client, headers, mission_id)
    pause = client.post(f"/api/v1/missions/{mission_id}/pause", headers=headers)
    assert pause.status_code == 200, pause.text

    approvals = client.get(f"/api/v1/missions/{mission_id}/approvals", headers=headers).json()[
        "approvals"
    ]
    assert approvals[0]["status"] == "INVALIDATED"
    proposals = client.get(
        f"/api/v1/missions/{mission_id}/scope/proposals", headers=headers
    ).json()["proposals"]
    assert proposals[0]["status"] == "INVALIDATED"
    assert any(e.type == "approval.invalidated" for e in _events(database, mission_id))

    decision = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{proposal['proposal_id']}/approve",
        json={"re_auth_token": _reauth(client, headers)},
        headers=headers,
    )
    assert decision.status_code == 409
    assert decision.json()["error"]["code"] == "STATE_CONFLICT"


def test_expired_proposal_persists_expiry_and_events(
    client: TestClient, database: Database
) -> None:
    headers = _headers(client)
    mission_id = _scoped_mission(client, headers)
    past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    proposal = _proposal(client, headers, mission_id, expires_at=past)

    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{proposal['proposal_id']}/approve",
        json={"re_auth_token": _reauth(client, headers)},
        headers=headers,
    )
    assert resp.status_code == 409, resp.text
    proposals = client.get(
        f"/api/v1/missions/{mission_id}/scope/proposals", headers=headers
    ).json()["proposals"]
    approvals = client.get(f"/api/v1/missions/{mission_id}/approvals", headers=headers).json()[
        "approvals"
    ]
    assert proposals[0]["status"] == "EXPIRED"
    assert approvals[0]["status"] == "EXPIRED"
    types = [e.type for e in _events(database, mission_id)]
    assert "approval.expired" in types
    assert "scope.proposal.expired" in types


def test_reauth_token_store_enforces_ttl_and_single_use(database_url: str) -> None:
    store = PostgresReauthStore(database_url)
    try:
        past = int(time.time()) - 5
        store.issue("expired-token", "leader_x", past)
        assert store.consume("expired-token", "leader_x") is False

        future = int(time.time()) + 120
        store.issue("valid-token", "leader_x", future)
        assert store.consume("valid-token", "leader_x") is True
        assert store.consume("valid-token", "leader_x") is False
    finally:
        store.dispose()


def test_action_approval_binding_consume_and_invalidation(
    client: TestClient, database: Database, settings: Settings
) -> None:
    headers = _headers(client)
    mission_id = _scoped_mission(client, headers)
    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()
    mission_version = state["state_version"]
    service = ScopeService()
    now = datetime.now(UTC)

    def insert_approval(fingerprint: str, expires_at: datetime | None = None) -> str:
        approval_id = new_id("apr")
        with database.transaction() as session:
            session.add(
                ApprovalRow(
                    approval_id=approval_id,
                    mission_id=mission_id,
                    subject_type="action",
                    subject_id=new_id("act"),
                    proposal_id=None,
                    status="PENDING",
                    decision=None,
                    action_fingerprint=fingerprint,
                    risk_class="critical" if fingerprint == "fp-critical" else None,
                    state_version=mission_version,
                    requested_by={"kind": "planner", "id": "planner_1"},
                    reason=None,
                    expires_at=expires_at,
                    consumed_at=None,
                    created_at=now,
                )
            )
        return approval_id

    approval_id = insert_approval("fp-1")
    with database.transaction() as session:
        result = service.approval_decision(
            session,
            leader_id="leader_1",
            approval_id=approval_id,
            decision="approve",
            reason="reviewed",
            action_fingerprint="fp-1",
        )
        assert result["approval_status"] == "DECIDED"
    with database.transaction() as session:
        consumed = service.consume_approval(
            session, leader_id="leader_1", approval_id=approval_id, action_fingerprint="fp-1"
        )
        assert consumed["consumed_at"] is not None
    with pytest.raises(StateConflictError), database.transaction() as session:
        service.consume_approval(
            session, leader_id="leader_1", approval_id=approval_id, action_fingerprint="fp-1"
        )

    stale_id = insert_approval("fp-2")
    with database.session() as session:
        tx = session.begin()
        with pytest.raises(PersistedStateConflict):
            service.approval_decision(
                session,
                leader_id="leader_1",
                approval_id=stale_id,
                decision="approve",
                reason="wrong fingerprint",
                action_fingerprint="fp-other",
            )
        tx.commit()
    with database.session() as session:
        row = session.get(ApprovalRow, stale_id)
        assert row is not None and row.status == "INVALIDATED"
    assert any(
        e.type == "approval.invalidated" and e.payload["approval_id"] == stale_id
        for e in _events(database, mission_id)
    )


def test_ws_approval_decision_requires_step_up_and_matches_rest(
    client: TestClient, database: Database
) -> None:
    headers = _headers(client)
    leader = _login(client)
    leader_id = str(leader["leader_id"])
    mission_id = _scoped_mission(client, headers)
    proposal = _proposal(client, headers, mission_id)
    approval_id = proposal["approval_id"]

    reauth = InMemoryReauthStore()
    gateway = create_ws_gateway(database, reauth)
    missing = gateway.handle_approval_decision(
        leader_id=leader_id,
        request_id="req_missing",
        command={"approval_id": approval_id, "decision": "approve", "reason": "ok"},
    )
    assert missing["kind"] == "error"
    assert missing["error"]["code"] == "STEP_UP_REQUIRED"

    reauth.issue("ws-token-1", leader_id, int(time.time()) + 120)
    ok = gateway.handle_approval_decision(
        leader_id=leader_id,
        request_id="req_ok",
        command={
            "approval_id": approval_id,
            "decision": "approve",
            "reason": "ok",
            "re_auth_token": "ws-token-1",
        },
    )
    assert ok["kind"] == "event"
    assert ok["type"] == "approval.decided"
    with database.session() as session:
        audit = session.get(AuditLogRow, "req_ok")
        assert audit is not None
        assert audit.actor_kind == "leader"
        assert audit.actor_id == leader_id
        assert audit.method == "WS"
        assert audit.result == "success"
        assert audit.mission_id == mission_id
        decided_event = session.execute(
            select(EventRow).where(
                EventRow.mission_id == mission_id,
                EventRow.type == "approval.decided",
            )
        ).scalar_one()
        assert decided_event.actor["request_id"] == "req_ok"
    proposals = client.get(
        f"/api/v1/missions/{mission_id}/scope/proposals", headers=headers
    ).json()["proposals"]
    assert proposals[0]["status"] == "APPROVED"
    assert (
        client.get(f"/api/v1/missions/{mission_id}/scope", headers=headers).json()["scope_version"]
        == 1
    )

    # Reused WS token is rejected before touching another approval.
    proposal2 = _proposal(client, headers, mission_id, base_scope_version=1)
    replay = gateway.handle_approval_decision(
        leader_id=leader_id,
        request_id="req_reuse",
        command={
            "approval_id": proposal2["approval_id"],
            "decision": "deny",
            "reason": "no",
            "re_auth_token": "ws-token-1",
        },
    )
    assert replay["kind"] == "error"
    assert replay["error"]["code"] == "STEP_UP_REQUIRED"


def test_require_step_up_helper_rejects_invalid() -> None:
    # sanity check for the explicit domain error mapping
    error = StepUpRequiredError("need step-up", {"reason": "reauth_required"})
    assert error.status_code == 403
    assert error.code == "STEP_UP_REQUIRED"


def test_critical_action_approval_requires_step_up_over_rest(
    client: TestClient, database: Database
) -> None:
    headers = _headers(client)
    mission_id = _scoped_mission(client, headers)
    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()
    now = datetime.now(UTC)
    approval_id = new_id("apr")
    with database.transaction() as session:
        session.add(
            ApprovalRow(
                approval_id=approval_id,
                mission_id=mission_id,
                subject_type="action",
                subject_id=new_id("act"),
                proposal_id=None,
                status="PENDING",
                decision=None,
                action_fingerprint="fp-critical",
                risk_class="critical",
                state_version=state["state_version"],
                requested_by={"kind": "planner", "id": "planner_1"},
                reason=None,
                expires_at=None,
                consumed_at=None,
                created_at=now,
            )
        )
    denied = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"decision": "approve", "reason": "ok"},
        headers=headers,
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "STEP_UP_REQUIRED"
