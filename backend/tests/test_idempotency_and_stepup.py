"""Regression tests for Idempotency-Key replay and abort/kill-switch step-up."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from sekira.app.config import Settings
from sekira.app.main import create_app
from sekira.platform.persistence.db import Database
from sekira.platform.persistence.models import EventRow


@pytest.fixture()
def client(settings: Settings, database: Database) -> TestClient:
    return TestClient(create_app(settings))


def _headers(client: TestClient) -> dict[str, str]:
    resp = client.post("/auth/session", json={"password": "correct-password"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _reauth(client: TestClient, headers: dict[str, str]) -> str:
    resp = client.post("/auth/reauth", json={"password": "correct-password"}, headers=headers)
    assert resp.status_code == 200, resp.text
    return str(resp.json()["re_auth_token"])


def _body(name: str = "Idem") -> dict[str, Any]:
    return {
        "name": name,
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


def _create_running(client: TestClient, headers: dict[str, str]) -> str:
    resp = client.post("/api/v1/missions", json=_body(), headers=headers)
    assert resp.status_code == 201, resp.text
    mission_id = str(resp.json()["mission_id"])
    assert (
        client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=headers).status_code
        == 200
    )
    assert (
        client.post(f"/api/v1/missions/{mission_id}/start", json={}, headers=headers).status_code
        == 200
    )
    return mission_id


def test_create_mission_idempotency_replays_without_duplicate_mission_or_event(
    client: TestClient, database: Database
) -> None:
    headers = {**_headers(client), "Idempotency-Key": "idem-create-1"}
    body = _body("Replay me")

    first = client.post("/api/v1/missions", json=body, headers=headers)
    second = client.post("/api/v1/missions", json=body, headers=headers)

    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert second.json() == first.json()

    mission_id = first.json()["mission_id"]
    listed = client.get("/api/v1/missions", headers=headers).json()["missions"]
    assert [m["mission_id"] for m in listed] == [mission_id]
    with database.session() as session:
        created_events = session.scalar(
            select(func.count())
            .select_from(EventRow)
            .where(EventRow.mission_id == mission_id, EventRow.type == "mission.created")
        )
    assert created_events == 1


def test_idempotency_key_reuse_with_different_payload_conflicts(
    client: TestClient,
) -> None:
    headers = {**_headers(client), "Idempotency-Key": "idem-conflict"}
    first = client.post("/api/v1/missions", json=_body("First"), headers=headers)
    assert first.status_code == 201

    second = client.post("/api/v1/missions", json=_body("Second"), headers=headers)
    assert second.status_code == 409, second.text
    error = second.json()["error"]
    assert error["code"] == "STATE_CONFLICT"
    assert error["details"]["reason"] == "idempotency_conflict"


def test_abort_replay_does_not_reconsume_step_up_or_duplicate_events(
    client: TestClient, database: Database
) -> None:
    headers = _headers(client)
    mission_id = _create_running(client, headers)
    token = _reauth(client, headers)
    payload = {"reason": "stop", "re_auth_token": token}
    idem_headers = {**headers, "Idempotency-Key": "idem-abort-1"}

    first = client.post(f"/api/v1/missions/{mission_id}/abort", json=payload, headers=idem_headers)
    # Same single-use token would fail a second execution; replay must return stored response.
    second = client.post(f"/api/v1/missions/{mission_id}/abort", json=payload, headers=idem_headers)

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert second.json() == first.json()
    with database.session() as session:
        kill_events = session.scalar(
            select(func.count())
            .select_from(EventRow)
            .where(EventRow.mission_id == mission_id, EventRow.type == "kill_switch.activated")
        )
    assert kill_events == 1


def test_abort_and_kill_switch_require_step_up(client: TestClient) -> None:
    headers = _headers(client)
    mission_id = _create_running(client, headers)

    abort = client.post(
        f"/api/v1/missions/{mission_id}/abort", json={"reason": "no token"}, headers=headers
    )
    assert abort.status_code == 403, abort.text
    assert abort.json()["error"]["code"] == "STEP_UP_REQUIRED"
    assert abort.json()["error"]["details"]["reason"] == "reauth_required"

    kill = client.post(
        "/api/v1/kill-switch", json={"scope": "all", "reason": "no token"}, headers=headers
    )
    assert kill.status_code == 403, kill.text
    assert kill.json()["error"]["code"] == "STEP_UP_REQUIRED"

    # An invalid token is rejected and does not abort the mission.
    kill = client.post(
        "/api/v1/kill-switch",
        json={"scope": "all", "reason": "bad token", "re_auth_token": "bogus"},
        headers=headers,
    )
    assert kill.status_code == 403
    assert kill.json()["error"]["details"]["reason"] == "reauth_invalid"
    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()
    assert state["status"] == "RUNNING"


def test_kill_switch_global_with_step_up_aborts_running_and_returns_contract_shape(
    client: TestClient,
) -> None:
    headers = _headers(client)
    mission_id = _create_running(client, headers)
    resp = client.post(
        "/api/v1/kill-switch",
        json={
            "scope": "all",
            "reason": "emergency",
            "re_auth_token": _reauth(client, headers),
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["aborted_mission_ids"] == [mission_id]
    state = client.get(f"/api/v1/missions/{mission_id}/state", headers=headers).json()
    assert state["status"] == "ABORTING"
