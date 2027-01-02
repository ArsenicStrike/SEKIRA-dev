"""Regression tests for issue #36: audit, redaction, masking, query secrets."""

from __future__ import annotations

import io
import json
import logging
from typing import Any
from uuid import uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import select

from sekira.app.config import Settings
from sekira.app.main import create_app
from sekira.platform.contracts.errors import make_envelope
from sekira.platform.observability.logging_redaction import RedactingLogFilter
from sekira.platform.persistence import (
    Database,
    append_event,
    verify_event_chain,
)
from sekira.platform.persistence.models import AuditLogRow, EventRow
from sekira.platform.security.redaction import (
    REDACTED,
    apply_sensitivity_masking,
    is_secret_ref,
    make_secret_ref,
    mask_for_sensitivity,
    query_has_credentials,
    redact_sensitive_data,
    redact_text,
    validate_secret_ref,
)


@pytest.fixture()
def client(settings: Settings, database: Database) -> TestClient:
    return TestClient(create_app(settings))


def _headers(client: TestClient) -> dict[str, str]:
    resp = client.post("/auth/session", json={"password": "correct-password"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _mission_body(name: str = "Audit mission", **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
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
    body.update(extra)
    return body


# ---------------------------------------------------------------- unit redaction


def test_redacts_common_secret_patterns_in_text() -> None:
    samples = [
        ("host password=supersecret1", "supersecret1"),
        ('json {"password": "quoted secret value"}', "quoted secret value"),
        ('json {"re_auth_token": "rea_123456"}', "rea_123456"),
        ("Authorization: Bearer abc.def.ghi", "abc.def.ghi"),
        ('header "Authorization": "Bearer json.bearer.token"', "json.bearer.token"),
        ("Cookie: sekira_session=sessionsecret", "sessionsecret"),
        ("api_key=sk-live-1234567890", "sk-live-1234567890"),
        ("stripe sk_live_1234567890abcdef", "sk_live_1234567890abcdef"),
        ("token: tok_123456789", "tok_123456789"),
        ("key AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
        ("jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signature123", "signature123"),
    ]
    for raw, secret in samples:
        redacted = redact_text(raw)
        assert secret not in redacted, (raw, redacted)
        assert REDACTED in redacted


def test_redact_sensitive_data_recursively_and_preserves_budget_tokens() -> None:
    payload = {
        "password": "hunter2",
        "nested": {
            "api_key": "sk-abcdef123456",
            "authorization": "Bearer secret-token-value",
            "secret_ref": "secretref://vault/lab/db",
        },
        "list": [{"cookie": "sid=abc"}, {"note": "token=abc123"}],
        "max_tokens": 1000,
        "used_tokens": 42,
    }
    payload["token_budget"] = 99
    payload["max_tokens"] = 1000
    redacted = redact_sensitive_data(payload)
    assert redacted["password"] == REDACTED
    assert redacted["token_budget"] == 99
    assert redacted["nested"]["api_key"] == REDACTED
    assert redacted["nested"]["authorization"] == REDACTED
    assert redacted["nested"]["secret_ref"] == "secretref://vault/lab/db"
    assert redacted["list"][0]["cookie"] == REDACTED
    assert "abc123" not in redacted["list"][1]["note"]
    assert redacted["max_tokens"] == 1000
    assert redacted["used_tokens"] == 42
    assert redact_text("token_budget=100 max_tokens=200 tokens=3") == (
        "token_budget=100 max_tokens=200 tokens=3"
    )


def test_secret_reference_validation_and_generation() -> None:
    ref = make_secret_ref("vault", "lab/db-password")
    assert ref == "secretref://vault/lab/db-password"
    assert is_secret_ref(ref)
    assert validate_secret_ref(ref) == ref
    assert not is_secret_ref("raw-password")
    for bad in ("secretref://", "secretref://UPPER/key", "vault://x/y", "secretref://a/space key"):
        assert not is_secret_ref(bad)
    with pytest.raises(ValueError):
        make_secret_ref("bad provider", "key")


def test_sensitivity_masking_roles() -> None:
    restricted = {"sensitivity": "restricted", "note": "leader-only", "id": "x_1"}
    assert apply_sensitivity_masking(restricted, role="leader")["note"] == "leader-only"
    as_runner = apply_sensitivity_masking(restricted, role="benchmark-runner")
    assert as_runner["note"] == REDACTED
    assert as_runner["id"] == "x_1"

    secret = {"sensitivity": "secret-redacted", "note": "never-show"}
    assert apply_sensitivity_masking(secret, role="leader")["note"] == REDACTED
    assert mask_for_sensitivity({"token": "raw"}, sensitivity="restricted")["token"] == REDACTED

    internal = {"sensitivity": "internal", "note": "visible"}
    assert apply_sensitivity_masking(internal, role="benchmark-runner")["note"] == "visible"


def test_query_credentials_detected() -> None:
    assert query_has_credentials({"token": "x"})
    assert query_has_credentials({"re_auth_token": "x"})
    assert query_has_credentials({"api-key": "x"})
    assert query_has_credentials({"password": "x"})
    assert not query_has_credentials({"since_seq": "1", "types": "mission.created"})


def test_error_envelope_redacts_message_and_details() -> None:
    envelope = make_envelope(
        "VALIDATION_ERROR",
        "rejected password=hunter2",
        "req_1",
        details={"authorization": "Bearer secret", "note": "token=abc"},
    ).to_body()
    encoded = json.dumps(envelope)
    assert "hunter2" not in encoded
    assert "secret" not in encoded
    assert "abc" not in encoded


# ---------------------------------------------------------------- logging


def test_logging_filter_redacts_message_extras_and_traceback() -> None:
    logger = logging.getLogger("sekira.test.redaction")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logger.addHandler(handler)
    logger.addFilter(RedactingLogFilter())
    logger.info("incoming password=hunter2", extra={"authorization": "Bearer abc.def"})
    try:
        raise RuntimeError("cookie: sekira_session=supersecret")
    except RuntimeError:
        logger.exception("failed Bearer another.secret")
    logged = stream.getvalue()
    for secret in ("hunter2", "abc.def", "supersecret", "another.secret"):
        assert secret not in logged
    assert REDACTED in logged
    logger.removeHandler(handler)
    logger.filters.clear()


def test_query_string_credentials_rejected_and_not_logged(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="sekira.request")
    headers = _headers(client)
    secret = "query-secret-value-123"
    response = client.get(f"/api/v1/missions?token={secret}", headers=headers)
    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"]["reason"] == "credential_in_query"
    assert secret not in response.text
    assert secret not in caplog.text
    assert request_log_records(caplog)  # access log still emitted without query


def request_log_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "sekira.request"]


# ---------------------------------------------------------------- audit + events


def test_mutation_audit_and_event_share_request_id_actor_ip(
    client: TestClient, database: Database
) -> None:
    headers = _headers(client)
    response = client.post("/api/v1/missions", json=_mission_body(), headers=headers)
    assert response.status_code == 201, response.text
    mission_id = response.json()["mission_id"]

    with database.session() as session:
        audit = session.execute(
            select(AuditLogRow).where(
                AuditLogRow.method == "POST", AuditLogRow.path == "/api/v1/missions"
            )
        ).scalar_one()
        event = session.execute(
            select(EventRow).where(
                EventRow.mission_id == mission_id, EventRow.type == "mission.created"
            )
        ).scalar_one()

    assert audit.status_code == 201
    assert audit.result == "success"
    assert audit.actor_kind == "leader"
    assert audit.actor_id == "leader_leader"
    assert audit.ip  # TestClient supplies a peer address
    assert audit.request_id.startswith("req_")
    assert event.actor["id"] == audit.actor_id
    assert event.actor["request_id"] == audit.request_id


def test_failed_mutation_is_still_audited(client: TestClient, database: Database) -> None:
    headers = _headers(client)
    response = client.post("/api/v1/missions", json={}, headers=headers)
    assert response.status_code in (400, 403), response.text
    with database.session() as session:
        audit = session.execute(
            select(AuditLogRow).where(
                AuditLogRow.path == "/api/v1/missions",
                AuditLogRow.status_code == response.status_code,
            )
        ).scalar_one()
    assert audit.result == "client_error"
    assert audit.actor_id == "leader_leader"


def test_event_payload_redaction_hash_chain_and_ws_message(database: Database) -> None:
    mission_id = f"mis_{uuid4().hex[:12]}"
    with database.transaction() as session:
        record = append_event(
            session,
            mission_id=mission_id,
            type="mission.created",
            payload={
                "password": "hunter2",
                "api_key": "sk-live-1234567890",
                "note": "Authorization: Bearer raw.tok.en",
                "secret_ref": "secretref://vault/lab/db",
            },
            state_version=0,
            actor={"kind": "leader", "id": "leader_1", "request_id": "req_test"},
            correlation_id="corr_test",
        )
    assert record.payload["password"] == REDACTED
    assert "hunter2" not in json.dumps(record.to_contract())
    assert "raw.tok.en" not in json.dumps(record.to_contract())
    assert record.payload["secret_ref"] == "secretref://vault/lab/db"

    with database.session() as session:
        row = session.execute(
            select(EventRow).where(EventRow.event_id == record.event_id)
        ).scalar_one()
        ws = row.to_ws_message()
        assert verify_event_chain(session, mission_id) == []
    assert "hunter2" not in json.dumps(ws)
    assert "raw.tok.en" not in json.dumps(ws)


# ---------------------------------------------------------------- API redaction


def test_api_responses_and_db_redact_secrets(client: TestClient, database: Database) -> None:
    headers = _headers(client)
    secret = "supersecret-token-xyz"
    created = client.post(
        "/api/v1/missions",
        json=_mission_body(name=f"mission password={secret}"),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    mission_id = created.json()["mission_id"]

    listed = client.get("/api/v1/missions", headers=headers)
    assert listed.status_code == 200
    assert secret not in listed.text
    assert REDACTED in listed.text

    validate = client.post(f"/api/v1/missions/{mission_id}/validate", json={}, headers=headers)
    assert validate.status_code == 200
    start = client.post(f"/api/v1/missions/{mission_id}/start", json={}, headers=headers)
    assert start.status_code == 200
    guidance = client.post(
        f"/api/v1/missions/{mission_id}/guidance",
        json={
            "content": {
                "summary": f"Use Bearer {secret}",
                "hints": [f"password={secret}"],
                "constraints": [],
            },
            "applies_to": [],
        },
        headers=headers,
    )
    assert guidance.status_code == 201, guidance.text
    assert secret not in guidance.text
    assert REDACTED in guidance.text

    with database.session() as session:
        event = session.execute(
            select(EventRow).where(
                EventRow.mission_id == mission_id, EventRow.type == "guidance.recorded"
            )
        ).scalar_one()
    assert secret not in json.dumps(event.payload)


def test_validation_error_does_not_echo_secret_input(client: TestClient) -> None:
    secret = "echoed-secret-value"
    response = client.post("/auth/session", json={"password": [secret]})
    assert response.status_code == 400
    assert secret not in response.text
    errors = response.json()["error"]["details"]["errors"]
    assert all("input" not in error for error in errors)


def test_response_middleware_masks_secret_redacted_sensitivity(
    settings: Settings, database: Database
) -> None:
    app = create_app(settings)

    @app.get("/api/v1/_test/secret-object")
    async def secret_object(request: Request) -> dict[str, Any]:
        return {
            "sensitivity": "secret-redacted",
            "note": "never-return-this",
            "token": "raw-token",
            "id": "ev_1",
        }

    client = TestClient(app)
    headers = _headers(client)
    response = client.get("/api/v1/_test/secret-object", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["note"] == REDACTED
    assert body["token"] == REDACTED
    assert "never-return-this" not in response.text
    assert "raw-token" not in response.text
