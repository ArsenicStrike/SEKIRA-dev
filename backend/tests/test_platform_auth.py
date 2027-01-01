"""Tests for issue #26: platform base — error envelope, Leader session auth, CSRF, re-auth."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from sekira.app.config import Settings
from sekira.app.main import create_app


@pytest.fixture()
def client(settings: Settings, database) -> TestClient:
    return TestClient(create_app(settings))


# --- config additions ------------------------------------------------------


def test_settings_expose_leader_credentials_and_reauth_ttl(settings: Settings) -> None:
    assert hasattr(settings, "leader_username")
    assert hasattr(settings, "leader_password")
    assert settings.reauth_token_ttl_seconds <= 900
    assert settings.session_ttl_seconds >= 3600


# --- error envelope ----------------------------------------------------------


def test_unauthenticated_request_returns_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/missions")
    assert response.status_code == 401
    body = response.json()
    assert set(body) == {"error"}
    error = body["error"]
    for key in ("code", "message", "request_id", "retryable"):
        assert key in error, f"missing {key} in error envelope"
    assert error["code"] == "UNAUTHENTICATED"
    assert error["retryable"] is False


def test_unknown_route_returns_not_found_or_unauth_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/nonexistent")
    assert response.status_code in (401, 404)
    error = response.json()["error"]
    assert error["code"] in ("UNAUTHENTICATED", "NOT_FOUND")


# --- Leader session endpoints ----------------------------------------------


def test_login_sets_http_only_session_and_csrf_cookies(client: TestClient) -> None:
    response = client.post("/auth/session", json={"password": "correct-password"})
    assert response.status_code == 200
    body = response.json()
    assert set(body) >= {"leader_id", "token", "csrf_token", "expires_at"}
    set_cookie = response.headers.get("set-cookie", "")
    assert "sekira_session" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "sekira_csrf" in set_cookie


def test_login_with_wrong_password_returns_401(client: TestClient) -> None:
    response = client.post("/auth/session", json={"password": "wrong"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_get_session_requires_active_session(client: TestClient) -> None:
    response = client.get("/auth/session")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_logout_clears_session(client: TestClient) -> None:
    client.post("/auth/session", json={"password": "correct-password"})
    response = client.delete("/auth/session")
    assert response.status_code in (200, 204)
    response = client.get("/auth/session")
    assert response.status_code == 401


def test_get_session_returns_leader_id_when_authenticated(client: TestClient) -> None:
    client.post("/auth/session", json={"password": "correct-password"})
    response = client.get("/auth/session")
    assert response.status_code == 200
    assert "leader_id" in response.json()


# --- CSRF --------------------------------------------------------------------


def test_cookie_mutation_without_csrf_token_rejected(client: TestClient) -> None:
    client.post("/auth/session", json={"password": "correct-password"})
    # cookie-authenticated POST without X-CSRF-Token header → 403 FORBIDDEN
    response = client.post("/api/v1/missions", json={})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_bearer_token_mutation_not_blocked_by_csrf(client: TestClient) -> None:
    login = client.post("/auth/session", json={"password": "correct-password"})
    bearer = login.json()["token"]
    headers = {"Authorization": f"Bearer {bearer}"}
    # bearer-authenticated mutation must not be blocked by CSRF (403 FORBIDDEN
    # with reason=csrf_mismatch). Empty body → mission create raises
    # SCOPE_VIOLATION (403, different code) — the key assertion is that the
    # failure is a domain error, not a CSRF/auth rejection.
    response = client.post("/api/v1/missions", json={}, headers=headers)
    error = response.json()["error"]
    assert error.get("details", {}).get("reason") != "csrf_mismatch"
    assert error["code"] in ("SCOPE_VIOLATION", "VALIDATION_ERROR")


def test_cookie_mutation_with_csrf_token_passes_csrf_check(client: TestClient) -> None:
    login = client.post("/auth/session", json={"password": "correct-password"})
    csrf = login.json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    # cookie + valid CSRF header passes the CSRF check; empty body then
    # fails mission creation with a domain error, NOT a CSRF rejection.
    response = client.post("/api/v1/missions", json={}, headers=headers)
    error = response.json()["error"]
    assert error.get("details", {}).get("reason") != "csrf_mismatch"
    assert error["code"] in ("SCOPE_VIOLATION", "VALIDATION_ERROR")


# --- re-auth step-up ---------------------------------------------------------


def test_reauth_issues_single_use_token_with_short_ttl(client: TestClient) -> None:
    client.post("/auth/session", json={"password": "correct-password"})
    response = client.post("/auth/reauth", json={"password": "correct-password"})
    assert response.status_code == 200
    body = response.json()
    assert "re_auth_token" in body
    assert "expires_at" in body
    expires = _parse_ts(body["expires_at"])
    delta = (expires - datetime.now(UTC)).total_seconds()
    assert 0 < delta <= 900, f"re-auth token TTL {delta}s exceeds cap"


def test_reauth_token_is_single_use(client: TestClient) -> None:
    client.post("/auth/session", json={"password": "correct-password"})
    first = client.post("/auth/reauth", json={"password": "correct-password"})
    token = first.json()["re_auth_token"]
    assert token  # token issued
    # consume via check endpoint (kill-switch endpoint is Phase B)
    use1 = client.post("/auth/reauth/check", json={"re_auth_token": token})
    assert use1.json()["valid"] is True
    use2 = client.post("/auth/reauth/check", json={"re_auth_token": token})
    assert use2.json()["valid"] is False, "re-auth token must be single-use"


def test_reauth_requires_active_session(client: TestClient) -> None:
    # No session yet → reauth must fail
    response = client.post("/auth/reauth", json={"password": "correct-password"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_reauth_with_wrong_password(client: TestClient) -> None:
    client.post("/auth/session", json={"password": "correct-password"})
    response = client.post("/auth/reauth", json={"password": "wrong"})
    assert response.status_code == 401


# helpers --------------------------------------------------------------------


def _parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
