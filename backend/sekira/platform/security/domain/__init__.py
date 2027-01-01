"""Pure security domain: token construction, CSRF, re-auth token logic.

No framework/DB imports allowed here (import boundary rule).
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from typing import Protocol

from sekira.platform.persistence.ulid import new_id

# --- token primitives ------------------------------------------------------


def _sign(payload: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def build_bearer_token(secret: str, leader_id: str, nonce: str = "") -> str:
    """Bearer token: `b.<base64(leader_id)>.<nonce>.<hmac>`.

    A per-session nonce keeps concurrent sessions from colliding on the
    database unique token constraint; empty nonce keeps deterministic form.
    """
    import base64

    payload = base64.urlsafe_b64encode(leader_id.encode()).rstrip(b"=").decode()
    signed = f"{payload}.{nonce}"
    return f"b.{payload}.{nonce}.{_sign(signed.encode(), secret)}"


def build_csrf_token(secret: str, session_id: str) -> str:
    import base64

    payload = f"csrf.{session_id}"
    signature = _sign(payload.encode(), secret)[:32]
    return f"{base64.urlsafe_b64encode(session_id.encode()).decode()}.{signature}"


def build_reauth_token(secret: str, leader_id: str, ttl_seconds: int) -> str:
    """Single-use re-auth token: `r.<leader_b64>.<expiry_unix>.<nonce>.<hmac>`.

    The random nonce guarantees two step-up requests in the same second do not
    collide in the single-use store. The raw token is never logged or placed in
    a URL query string.
    """
    import base64
    from datetime import UTC, datetime

    expiry = int(datetime.now(UTC).timestamp()) + ttl_seconds
    nonce = new_id("rea")
    payload = f"{leader_id}.{expiry}.{nonce}"
    signature = _sign(payload.encode(), secret)[:32]
    leader_b64 = base64.urlsafe_b64encode(leader_id.encode()).decode()
    return f"r.{leader_b64}.{expiry}.{nonce}.{signature}"


@dataclass(frozen=True)
class ReauthToken:
    token: str
    leader_id: str
    expires_at_unix: int
    used: bool = False


def new_session_id() -> str:
    return new_id("ses")


# --- password verification -------------------------------------------------


def verify_leader_password(configured: str, provided: str) -> bool:
    """Constant-time comparison; fail-closed on mismatch or empty."""
    if not configured or not provided:
        return False
    return hmac.compare_digest(configured, provided)


# --- CSRF guard ------------------------------------------------------------


class CsrfGuard:
    """Pure CSRF check for cookie-based mutations.

    Bearer-authenticated requests bypass this guard entirely.
    """

    def __init__(self, guard_token: str, header_value: str | None) -> None:
        self._guard_token = guard_token
        self._header_value = header_value

    def is_valid(self) -> bool:
        if not self._guard_token:
            return False
        if self._header_value is None:
            return False
        return hmac.compare_digest(self._guard_token, self._header_value)


# --- re-auth token store (port) --------------------------------------------


class ReauthTokenStore(Protocol):
    """Port for single-use re-auth token storage. Fail-closed on absence."""

    def issue(self, token: str, leader_id: str, expires_at_unix: int) -> None: ...

    def consume(self, token: str, leader_id: str) -> bool:
        """Return True if token valid and unused; mark it used. False otherwise."""
        ...


class LoginError(Exception):
    """Raised on failed login; mapped to 401 UNAUTHENTICATED by the API layer."""
