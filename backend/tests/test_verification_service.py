"""Tests for issue #39: verdict persistence, event emission, scope invalidation hook."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from sekira.app.config import Settings
from sekira.app.main import create_app
from sekira.modules.verification import (
    ActionCandidate,
    CascadeRunner,
    VerificationService,
    invalidate_scope_caches,
)
from sekira.modules.verification.domain import (
    V0Structural,
    V1PolicyScope,
    V2Precondition,
    V3Preflight,
)
from sekira.platform.contracts import validate_definition
from sekira.platform.persistence.db import Database
from sekira.platform.persistence.models import EventRow
from sekira.platform.persistence.verification_models import VerdictRow


@pytest.fixture()
def client(settings: Settings, database: Database) -> TestClient:
    return TestClient(create_app(settings))


def _auth(client: TestClient) -> dict[str, str]:
    resp = client.post("/auth/session", json={"password": "correct-password"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _create_scoped_mission(client: TestClient, headers: dict[str, str]) -> str:
    body: dict[str, Any] = {
        "name": f"Verification {uuid4().hex[:8]}",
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
    resp = client.post("/api/v1/missions", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    mission_id = str(resp.json()["mission_id"])
    resp = client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=headers)
    assert resp.status_code == 200, resp.text
    return mission_id


def _rules() -> list[dict[str, Any]]:
    return [
        {
            "kind": "allow",
            "target_type": "domain",
            "value": "lab.example.com",
            "ports": [443],
            "time_window": None,
            "rate_limit": None,
        }
    ]


def _action(**overrides: Any) -> ActionCandidate:
    base: dict[str, Any] = {
        "action_id": "act_1",
        "action_type": "probe_tcp",
        "target_type": "domain",
        "target_value": "lab.example.com",
        "args": {"port": 443},
        "state_version": 1,
        "scope_version": 0,
        "fingerprint": "sha256:" + "ab" * 32,
        "risk": "low",
        "tool": "nmap",
        "tool_args": {},
    }
    base.update(overrides)
    return ActionCandidate(**base)


def test_pre_check_persists_verdict_and_emits_event(client: TestClient, database: Database) -> None:
    headers = _auth(client)
    mission_id = _create_scoped_mission(client, headers)
    service = VerificationService(registered_tools={"nmap"}, sandbox_available=True)

    with database.transaction() as session:
        result = service.pre_check(
            session,
            mission_id=mission_id,
            action=_action(),
            scope_rules=_rules(),
            state_version=1,
            scope_version=0,
            evidence_refs=["evd_1"],
            latency_ms=12,
        )

    validate_definition("Verdict", result)
    assert result["verdict"] == "PASS"
    assert result["layer"] == "V3"
    assert result["code"] == "ALL_LAYERS_PASSED"
    assert result["action_id"] == "act_1"
    assert result["verification_id"].startswith("vd_")
    assert result["evidence_refs"] == ["evd_1"]
    assert result["latency_ms"] == 12

    with database.session() as session:
        row = session.get(VerdictRow, result["verification_id"])
        assert row is not None
        assert row.mission_id == mission_id
        assert row.phase == "pre"
        assert row.attempt_id is None
        assert row.verdict == "PASS"
        events = list(
            session.execute(
                select(EventRow)
                .where(EventRow.mission_id == mission_id, EventRow.type == "verification.completed")
                .order_by(EventRow.seq)
            ).scalars()
        )
    assert len(events) == 1
    payload = events[0].payload
    assert payload["verification_id"] == result["verification_id"]
    assert payload["action"]["action_id"] == "act_1"
    assert payload["phase"] == "pre"
    assert payload["verdict"] == "PASS"
    assert payload["layer"] == "V3"
    assert payload["code"] == "ALL_LAYERS_PASSED"

    with database.session() as session:
        listed = VerificationService.list_verdicts(session, mission_id=mission_id)
    assert [item["verification_id"] for item in listed] == [result["verification_id"]]


def test_pre_check_reject_is_persisted_with_contract_code(
    client: TestClient, database: Database
) -> None:
    headers = _auth(client)
    mission_id = _create_scoped_mission(client, headers)
    service = VerificationService(registered_tools={"nmap"}, sandbox_available=True)

    with database.transaction() as session:
        result = service.pre_check(
            session,
            mission_id=mission_id,
            action=_action(target_value="out.example.com"),
            scope_rules=_rules(),
            state_version=1,
            scope_version=0,
        )

    validate_definition("Verdict", result)
    assert result["verdict"] == "REJECT"
    assert result["layer"] == "V1"
    assert result["code"] == "SCOPE_TARGET_NOT_ALLOWED"
    assert result["retryable"] is False

    with database.session() as session:
        row = session.get(VerdictRow, result["verification_id"])
        assert row is not None and row.verdict == "REJECT"


def test_scope_approval_invalidates_active_verification_cache(client: TestClient) -> None:
    headers = _auth(client)
    mission_id = _create_scoped_mission(client, headers)

    runner = CascadeRunner(
        v0=V0Structural(registered_tools=frozenset({"nmap"})),
        v1=V1PolicyScope(scope_rules=_rules()),
        v2=V2Precondition(),
        v3=V3Preflight(sandbox_available=True),
    )
    assert runner.run(_action(), state_version=1, scope_version=0).verdict == "PASS"

    proposal_body = {
        "base_scope_version": 0,
        "diff": [
            {
                "op": "add",
                "rule": {
                    "scope_id": f"scop_{uuid4().hex[:12]}",
                    "kind": "allow",
                    "target_type": "domain",
                    "value": "extra.example.com",
                    "ports": [8443],
                },
            }
        ],
        "rationale": "additional target",
    }
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals", json=proposal_body, headers=headers
    )
    assert resp.status_code == 201, resp.text
    pid = resp.json()["proposal_id"]
    reauth = client.post(
        "/auth/reauth", json={"password": "correct-password"}, headers=headers
    ).json()["re_auth_token"]
    resp = client.post(
        f"/api/v1/missions/{mission_id}/scope/proposals/{pid}/approve",
        json={"re_auth_token": reauth},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text

    # Hook already cleared the cache, so a second invalidation removes nothing.
    assert invalidate_scope_caches(0) == 0


def test_direct_invalidation_clears_active_runner_cache() -> None:
    runner = CascadeRunner(
        v0=V0Structural(registered_tools=frozenset({"nmap"})),
        v1=V1PolicyScope(scope_rules=_rules()),
        v2=V2Precondition(),
        v3=V3Preflight(sandbox_available=True),
    )
    runner.run(_action(), state_version=1, scope_version=0)
    assert invalidate_scope_caches(0) == 1
    assert invalidate_scope_caches(0) == 0
