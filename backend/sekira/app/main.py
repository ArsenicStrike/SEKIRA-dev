"""App composition root: wires FastAPI app with auth, error handlers, request_id."""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from sekira import __version__
from sekira.app.auth import AuthMiddleware, CsrfMiddleware, create_auth_router
from sekira.app.config import Settings, get_settings
from sekira.platform.contracts.errors import SekiraDomainError, make_envelope
from sekira.platform.observability.request_id import current_request_id, new_request_id
from sekira.platform.security.application import (
    PostgresReauthStore,
    PostgresSessionStore,
)


def _envelope_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    req_id = current_request_id()
    return JSONResponse(
        status_code=status_code,
        content=make_envelope(code, message, req_id, details=details).to_body(),
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory; fails fast if required configuration is absent."""

    cfg = settings or get_settings()
    docs_enabled = cfg.environment != "production"
    app = FastAPI(
        title="SEKIRA API",
        version=__version__,
        docs_url="/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.settings = cfg
    from sekira.platform.persistence.db import Database

    database = Database(str(cfg.database_url))
    app.state.database = database
    session_store = PostgresSessionStore(str(cfg.database_url))
    reauth_store = PostgresReauthStore(str(cfg.database_url))
    app.state.session_store = session_store
    app.state.reauth_store = reauth_store

    # Middleware stack: Starlette treats the last-added middleware as
    # outermost. Register CSRF + Auth first, then request_id last so the
    # contextvar is set before auth/CSRF/route handlers run.
    request_logger = logging.getLogger("sekira.request")
    app.add_middleware(CsrfMiddleware, session_store=session_store)
    app.add_middleware(AuthMiddleware, session_store=session_store)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next: Any) -> Any:
        new_request_id()
        started = time.perf_counter()
        response = await call_next(request)
        record = getattr(request.state, "session_record", None)
        actor = getattr(record, "leader_id", None)
        client = request.client
        status_code = response.status_code
        result = (
            "success"
            if status_code < 400
            else ("client_error" if status_code < 500 else "server_error")
        )
        request_logger.info(
            "request",
            extra={
                "request_id": current_request_id(),
                "method": request.method,
                "path": request.url.path,  # never query string/body/headers
                "status": status_code,
                "result": result,
                "actor": actor,
                "ip": client.host if client is not None else None,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )
        return response

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "sekira", "version": __version__}

    # --- exception handlers: map domain errors to error envelope ----------
    @app.exception_handler(SekiraDomainError)
    async def domain_error_handler(request: Request, exc: SekiraDomainError) -> JSONResponse:
        return _envelope_response(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _envelope_response(
            400, "VALIDATION_ERROR", "request validation failed", {"errors": exc.errors()[:5]}
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logging.getLogger("sekira").exception(
            "unhandled error", extra={"request_id": current_request_id()}
        )
        return _envelope_response(500, "INTERNAL_ERROR", "internal server error")

    from starlette.exceptions import HTTPException as StarletteHTTPException

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return _envelope_response(404, "NOT_FOUND", "resource not found")
        if exc.status_code == 405:
            return _envelope_response(405, "METHOD_NOT_ALLOWED", "method not allowed")
        if exc.status_code in (401, 403):
            return _envelope_response(
                exc.status_code,
                "UNAUTHENTICATED" if exc.status_code == 401 else "FORBIDDEN",
                exc.detail or "",
            )
        return _envelope_response(exc.status_code, "INTERNAL_ERROR", str(exc.detail))

    # --- auth router (issue #26) ------------------------------------------
    app.include_router(create_auth_router(cfg, session_store, reauth_store))

    # --- mission router (issue #27) ---------------------------------------
    from sekira.app.api import create_mission_router

    app.include_router(create_mission_router(reauth_store))

    # --- WebSocket event gateway (issue #28) ------------------------------
    from sekira.app.auth import SESSION_COOKIE
    from sekira.app.ws import create_ws_gateway

    def _origin_allowed(origin: str) -> bool:
        allowed = {str(o).rstrip("/") for o in cfg.allowed_origins}
        return origin.rstrip("/") in allowed

    def _ws_session(websocket: WebSocket) -> Any:
        store = app.state.session_store
        authorization = websocket.headers.get("authorization", "")
        if authorization.startswith("Bearer "):
            return store.get_by_token(authorization[len("Bearer ") :].strip())
        session_cookie = websocket.cookies.get(SESSION_COOKIE, "")
        if session_cookie:
            return store.get(session_cookie)
        return None

    @app.websocket("/ws/v1/missions/{mission_id}")
    async def mission_websocket(websocket: WebSocket, mission_id: str) -> None:
        origin = websocket.headers.get("origin")
        if origin and not _origin_allowed(origin):
            await websocket.accept()
            await websocket.close(code=4403)
            return
        record = _ws_session(websocket)
        if record is None:
            await websocket.accept()
            await websocket.close(code=4401)
            return
        from sekira.platform.persistence.mission_models import MissionRow

        with database.session() as session:
            exists = session.get(MissionRow, mission_id) is not None
        if not exists:
            await websocket.accept()
            await websocket.close(code=4403)
            return
        gateway = create_ws_gateway(database, app.state.reauth_store)
        await gateway.wire_socket(
            websocket,
            mission_id=mission_id,
            credential={"leader_id": record.leader_id, "mission_id": mission_id},
            stream_prefix="sekira:missions",
        )

    return app
