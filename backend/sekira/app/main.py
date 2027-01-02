"""App composition root: wires FastAPI app with auth, error handlers, request_id."""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from sekira import __version__
from sekira.app.auth import (
    MUTATING_METHODS,
    AuthMiddleware,
    CsrfMiddleware,
    create_auth_router,
)
from sekira.app.config import Settings, get_settings
from sekira.app.redaction import ResponseRedactionMiddleware
from sekira.platform.contracts.errors import SekiraDomainError, make_envelope
from sekira.platform.observability.logging_redaction import install_redacting_filter
from sekira.platform.observability.request_id import current_request_id, new_request_id
from sekira.platform.persistence.audit import record_mutation_audit
from sekira.platform.security.application import (
    PostgresReauthStore,
    PostgresSessionStore,
)
from sekira.platform.security.redaction import (
    query_has_credentials,
    redact_sensitive_data,
    redact_text,
)


def _envelope_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    retryable: bool = False,
) -> JSONResponse:
    req_id = current_request_id()
    return JSONResponse(
        status_code=status_code,
        content=make_envelope(
            code, message, req_id, retryable=retryable, details=details
        ).to_body(),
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

    # --- knowledge library startup validation (issue #37) -----------------
    from sekira.modules.knowledge import (
        KnowledgeService,
        load_default_tool_catalog,
        validate_tool_allowlist,
    )

    knowledge = KnowledgeService()
    tool_catalog = load_default_tool_catalog()
    tool_allowlist = validate_tool_allowlist(cfg.tool_allowlist, tool_catalog)
    app.state.knowledge = knowledge
    app.state.tool_catalog = tool_catalog
    app.state.tool_allowlist = tool_allowlist
    if cfg.attack_pack_path is not None:
        with database.session() as session:
            tx = session.begin()
            try:
                imported = knowledge.import_pack(
                    session,
                    source=cfg.attack_pack_path,
                    expected_checksum=cfg.attack_pack_checksum,
                    imported_by="startup",
                )
                active = knowledge.get_active_metadata(session)
                knowledge.validate_catalog_against_pack(
                    session,
                    tool_catalog=tool_catalog,
                    attack_version=active["attack_version"] if active else None,
                )
                tx.commit()
            except Exception:
                if tx.is_active:
                    tx.rollback()
                raise
        logging.getLogger("sekira").info(
            "attack pack validated at startup",
            extra={
                "attack_version": imported["attack_version"],
                "attack_checksum": imported["checksum"],
                "created": imported.get("created"),
            },
        )

    # Middleware stack: Starlette treats the last-added middleware as
    # outermost. Register CSRF + Auth first, then response redaction, then
    # request_id last so the contextvar is set before auth/CSRF/route handlers.
    request_logger = logging.getLogger("sekira.request")
    audit_logger = logging.getLogger("sekira.audit")
    for logger_name in ("sekira", "sekira.request", "sekira.audit"):
        install_redacting_filter(logging.getLogger(logger_name))
    app.add_middleware(CsrfMiddleware, session_store=session_store)
    app.add_middleware(AuthMiddleware, session_store=session_store)
    app.add_middleware(ResponseRedactionMiddleware)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next: Any) -> Any:
        request_id = new_request_id()
        started = time.perf_counter()

        def _finish(response: Any) -> Any:
            record = getattr(request.state, "session_record", None)
            explicit_actor = getattr(request.state, "audit_actor", None)
            if isinstance(explicit_actor, str) and explicit_actor:
                actor_kind = "leader" if explicit_actor.startswith("leader_") else "system"
                actor_id = explicit_actor
            elif record is not None:
                actor_kind = "leader"
                actor_id = str(getattr(record, "leader_id", "unknown"))
            else:
                actor_kind = "anonymous"
                actor_id = "unknown"
            client = request.client
            ip = client.host if client is not None else None
            status_code = response.status_code
            result = (
                "success"
                if status_code < 400
                else ("client_error" if status_code < 500 else "server_error")
            )
            audit_fields = {
                "request_id": request_id,
                "method": request.method,
                "path": redact_text(request.url.path),
                "status": status_code,
                "result": result,
                "actor_kind": actor_kind,
                "actor": actor_id,
                "ip": ip,
            }
            request_logger.info(
                "request",
                extra={
                    **audit_fields,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            if request.method.upper() not in MUTATING_METHODS:
                return response
            audit_logger.info("mutation_audit", extra=audit_fields)
            if getattr(request.state, "audit_recorded_request_id", None) == request_id:
                return response
            mission_id = request.path_params.get("mission_id")
            try:
                with database.transaction() as audit_session:
                    record_mutation_audit(
                        audit_session,
                        request_id=request_id,
                        actor_kind=actor_kind,
                        actor_id=actor_id,
                        method=request.method,
                        path=request.url.path,
                        ip=ip,
                        status_code=status_code,
                        result=result,
                        mission_id=str(mission_id) if mission_id else None,
                    )
            except Exception:
                logging.getLogger("sekira").exception(
                    "mutation audit persistence failed", extra={"request_id": request_id}
                )
                return _envelope_response(
                    503,
                    "DEPENDENCY_UNAVAILABLE",
                    "mutation audit unavailable; request rejected fail-closed",
                    retryable=True,
                )
            return response

        if query_has_credentials(request.query_params):
            response = _envelope_response(
                400,
                "VALIDATION_ERROR",
                "credentials are not allowed in the query string",
                {"reason": "credential_in_query"},
            )
            return _finish(response)
        response = await call_next(request)
        return _finish(response)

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
        safe_errors: list[dict[str, Any]] = []
        for error in exc.errors()[:5]:
            cleaned = {
                key: value for key, value in error.items() if key not in {"input", "url", "ctx"}
            }
            redacted = redact_sensitive_data(cleaned)
            safe_errors.append(redacted if isinstance(redacted, dict) else {})
        return _envelope_response(
            400, "VALIDATION_ERROR", "request validation failed", {"errors": safe_errors}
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

    app.include_router(create_mission_router(reauth_store, knowledge=knowledge))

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
