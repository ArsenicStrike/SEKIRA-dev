"""Auth router: Leader session login/logout, step-up re-auth, CSRF middleware (issue #26).

Wired into `create_app` in main.py. Uses the PostgresSessionStore and
PostgresReauthStore created in main.py so multi-process deployments share
sessions and single-use re-auth tokens. The in-memory re-auth store remains
only as a test/direct-factory fallback.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Cookie, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request as _StarletteRequest
from starlette.responses import Response as _StarletteResponse

from sekira.app.config import Settings
from sekira.platform.contracts.errors import UnauthenticatedError, make_envelope
from sekira.platform.observability.request_id import current_request_id
from sekira.platform.security import (
    ReauthTokenStore,
    SessionRecord,
    SessionStore,
    build_bearer_token,
    build_csrf_token,
    build_reauth_token,
    new_session_id,
    verify_leader_password,
)

SESSION_COOKIE = "sekira_session"
CSRF_COOKIE = "sekira_csrf"
BEARER_PREFIX = "Bearer "
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _now() -> datetime:
    return datetime.now(UTC)


class InMemoryReauthStore:
    """Single-use, short-TTL re-auth token store (in-process test fallback)."""

    def __init__(self) -> None:
        self._tokens: dict[str, tuple[str, int, bool]] = {}

    def issue(self, token: str, leader_id: str, expires_at_unix: int) -> None:
        self._tokens[token] = (leader_id, expires_at_unix, False)

    def consume(self, token: str, leader_id: str) -> bool:
        record = self._tokens.get(token)
        if record is None or record[2]:
            return False
        if record[0] != leader_id:
            return False  # token bound to issuing leader; reject other leaders
        if time.time() > record[1]:
            return False
        self._tokens[token] = (leader_id, record[1], True)
        return True


class _Body(BaseModel):
    password: str = ""


class _ReauthCheckBody(BaseModel):
    re_auth_token: str = ""


def _resolve_session(request: Request, session_store: SessionStore) -> SessionRecord | None:
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith(BEARER_PREFIX):
        return session_store.get_by_token(authorization[len(BEARER_PREFIX) :].strip())
    session_cookie = request.cookies.get(SESSION_COOKIE, "")
    if session_cookie:
        return session_store.get(session_cookie)
    return None


def create_auth_router(
    settings: Settings,
    session_store: SessionStore,
    reauth_store: ReauthTokenStore | None = None,
) -> APIRouter:
    cfg = settings
    _reauth_store: ReauthTokenStore = reauth_store or InMemoryReauthStore()
    router = APIRouter(tags=["auth"])

    # ------------------------------------------------------------------ login

    @router.post("/auth/session")
    async def login(request: Request, body: _Body) -> Any:
        if not verify_leader_password(cfg.leader_password.get_secret_value(), body.password):
            raise UnauthenticatedError("invalid Leader credentials", {"reason": "bad_password"})

        session_id = new_session_id()
        leader_id = f"leader_{cfg.leader_username}"
        request.state.audit_actor = leader_id
        now = _now()
        expires = now + timedelta(seconds=cfg.session_ttl_seconds)
        token = build_bearer_token(cfg.session_secret.get_secret_value(), leader_id, session_id)
        csrf = build_csrf_token(cfg.session_secret.get_secret_value(), session_id)
        session_store.create(
            SessionRecord(
                session_id=session_id,
                leader_id=leader_id,
                token=token,
                csrf_token=csrf,
                created_at=now,
                expires_at=expires,
            )
        )
        response = JSONResponse(
            {
                "leader_id": leader_id,
                "token": token,
                "csrf_token": csrf,
                "expires_at": expires.isoformat(timespec="seconds"),
            }
        )
        _set_session_cookies(response, session_id, csrf, cfg)
        return response

    # ------------------------------------------------------------------ session

    @router.get("/auth/session")
    async def get_session(
        session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Any:
        if not session:
            raise UnauthenticatedError("no active session")
        record = session_store.get(session)
        if record is None:
            raise UnauthenticatedError("session not found or expired")
        return {
            "leader_id": record.leader_id,
            "expires_at": record.expires_at.isoformat(timespec="seconds"),
        }

    # ------------------------------------------------------------------ logout

    @router.delete("/auth/session", status_code=204)
    async def logout(
        request: Request,
        session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> _StarletteResponse:
        if session:
            record = session_store.get(session)
            if record is not None:
                request.state.audit_actor = record.leader_id
            session_store.revoke(session)
        response = JSONResponse(status_code=204, content=None)
        response.delete_cookie(SESSION_COOKIE)
        response.delete_cookie(CSRF_COOKIE)
        return response

    # ------------------------------------------------------------------ reauth

    @router.post("/auth/reauth")
    async def reauth(request: Request, body: _Body) -> Any:
        if not verify_leader_password(cfg.leader_password.get_secret_value(), body.password):
            raise UnauthenticatedError(
                "invalid Leader credentials", {"reason": "reauth_bad_password"}
            )
        # re-auth is a step-up: requires an active session (cookie or bearer)
        record = _resolve_session(request, session_store)
        if record is None:
            raise UnauthenticatedError("re-auth requires an active session")
        leader_id = record.leader_id
        request.state.audit_actor = leader_id
        token = build_reauth_token(
            cfg.session_secret.get_secret_value(),
            leader_id,
            cfg.reauth_token_ttl_seconds,
        )
        expires_unix = int(_now().timestamp()) + cfg.reauth_token_ttl_seconds
        _reauth_store.issue(token, leader_id, expires_unix)
        return {
            "re_auth_token": token,
            "expires_at": (_now() + timedelta(seconds=cfg.reauth_token_ttl_seconds)).isoformat(
                timespec="seconds"
            ),
        }

    # ----------------------------------------------------------- reauth check

    @router.post("/auth/reauth/check")
    async def reauth_check(request: Request, body: _ReauthCheckBody) -> Any:
        record = _resolve_session(request, session_store)
        if record is None:
            raise UnauthenticatedError("reauth check requires an active session")
        request.state.audit_actor = record.leader_id
        valid = _reauth_store.consume(body.re_auth_token, record.leader_id)
        return {"valid": valid}

    # ------------------------------------------- require_leader_session helper
    # Exposed for route dependencies; the global AuthMiddleware already
    # authenticates /api/v1 requests from session cookie or bearer token.

    def require_leader_session(
        session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
        authorization: str = "",
    ) -> SessionRecord:
        if authorization.startswith(BEARER_PREFIX):
            record = session_store.get_by_token(authorization[len(BEARER_PREFIX) :].strip())
        elif session:
            record = session_store.get(session)
        else:
            record = None
        if record is None:
            raise UnauthenticatedError("no valid Leader session or bearer token")
        return record

    return router


def _set_session_cookies(
    response: JSONResponse,
    session_id: str,
    csrf: str,
    settings: Settings,
) -> None:
    secure = settings.cookie_secure
    response.set_cookie(
        SESSION_COOKIE,
        session_id,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=settings.session_ttl_seconds,
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=settings.session_ttl_seconds,
    )


# ---------------------------------------------------------------------------
# CSRF middleware: cookie-authenticated mutations must carry X-CSRF-Token
# Bearer-authenticated requests are exempt (automation path).
# ---------------------------------------------------------------------------


class CsrfMiddleware(BaseHTTPMiddleware):
    """Rejects cookie-authenticated mutating requests without a valid CSRF header."""

    def __init__(self, app: Any, session_store: SessionStore) -> None:
        super().__init__(app)
        self._session_store = session_store

    async def dispatch(
        self, request: _StarletteRequest, call_next: RequestResponseEndpoint
    ) -> _StarletteResponse:
        path = request.url.path
        # auth endpoints and health are exempt
        if path.startswith("/auth/") or path == "/health":
            return await call_next(request)

        if request.method in MUTATING_METHODS:
            bearer = request.headers.get("Authorization", "")
            if bearer.startswith(BEARER_PREFIX):
                record = self._session_store.get_by_token(bearer[len(BEARER_PREFIX) :].strip())
                if record is None:
                    req_id = current_request_id()
                    return JSONResponse(
                        status_code=401,
                        content=make_envelope(
                            "UNAUTHENTICATED",
                            "invalid or expired bearer token",
                            req_id,
                        ).to_body(),
                    )
                request.state.session_record = record
                return await call_next(request)  # bearer = automation, no CSRF needed
            session_cookie = request.cookies.get(SESSION_COOKIE, "")
            if not session_cookie:
                return await call_next(request)  # no cookie → will 401 at route level
            record = self._session_store.get(session_cookie)
            if record is not None:
                csrf_header = request.headers.get("X-CSRF-Token", "")
                if csrf_header != record.csrf_token:
                    req_id = current_request_id()
                    return JSONResponse(
                        status_code=403,
                        content=make_envelope(
                            "FORBIDDEN",
                            "CSRF token missing or invalid",
                            req_id,
                            details={"reason": "csrf_mismatch"},
                        ).to_body(),
                    )
                request.state.session_record = record
        return await call_next(request)


# ---------------------------------------------------------------------------
# Auth middleware: every non-exempt path requires a valid Leader session
# (cookie) or bearer token. Runs before route handlers, after CSRF check.
# ---------------------------------------------------------------------------

EXEMPT_PREFIXES = ("/auth/", "/health")


class AuthMiddleware(BaseHTTPMiddleware):
    """401 UNAUTHENTICATED for any mutating/read API path without credentials."""

    def __init__(self, app: Any, session_store: SessionStore) -> None:
        super().__init__(app)
        self._session_store = session_store

    async def dispatch(
        self, request: _StarletteRequest, call_next: RequestResponseEndpoint
    ) -> _StarletteResponse:
        path = request.url.path
        if any(path.startswith(prefix) for prefix in EXEMPT_PREFIXES):
            return await call_next(request)

        bearer = request.headers.get("Authorization", "")
        if bearer.startswith(BEARER_PREFIX):
            record = self._session_store.get_by_token(bearer[len(BEARER_PREFIX) :].strip())
            if record is None:
                return _unauthorized(request, "invalid or expired bearer token")
            request.state.session_record = record
            return await call_next(request)

        session_cookie = request.cookies.get(SESSION_COOKIE, "")
        if session_cookie:
            record = self._session_store.get(session_cookie)
            if record is None:
                return _unauthorized(request, "invalid or expired session cookie")
            request.state.session_record = record
            return await call_next(request)

        return _unauthorized(request, "no credentials provided")


def _unauthorized(request: _StarletteRequest, reason: str) -> _StarletteResponse:
    req_id = current_request_id()
    return JSONResponse(
        status_code=401,
        content=make_envelope(
            "UNAUTHENTICATED",
            reason,
            req_id,
            details={"reason": reason},
        ).to_body(),
    )
