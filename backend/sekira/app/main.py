"""App composition root: wires FastAPI app with auth, error handlers, request_id."""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import FastAPI, Request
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

    # Middleware stack (registered outermost-last; request_id must be outermost
    # so its contextvar is set before CSRF and route handlers run).
    # Registration order below: 1) CsrfMiddleware, 2) request_id
    # → actual execution: request_id first (outermost), then CsrfMiddleware.
    request_logger = logging.getLogger("sekira.request")

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next: Any) -> Any:
        new_request_id()
        started = time.perf_counter()
        response = await call_next(request)
        request_logger.info(
            "request",
            extra={
                "request_id": current_request_id(),
                "method": request.method,
                "path": request.url.path,  # never query string/body/headers
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )
        return response

    app.add_middleware(CsrfMiddleware, session_store=session_store)
    app.add_middleware(AuthMiddleware, session_store=session_store)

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

    return app
