"""REST API adapter: mission lifecycle + kill switch (issue #27).

Framework-facing layer. Imports application + domain, never the reverse.
Mutations accept `Idempotency-Key` (api.md §1): a replay returns the stored
response without re-running side effects; reuse with a different payload is
`409 STATE_CONFLICT` (details.reason = idempotency_conflict).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any, cast

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from sekira.app.auth import InMemoryReauthStore
from sekira.modules.knowledge import KnowledgeService
from sekira.modules.mission.application import (
    BudgetService,
    GuidanceService,
    MissionService,
    ScopeService,
)
from sekira.platform.contracts.errors import (
    InvalidRequestError,
    NotFoundError,
    PersistedStateConflict,
    StateConflictError,
    StepUpRequiredError,
)
from sekira.platform.observability.request_id import current_request_id
from sekira.platform.persistence import (
    IdempotencyConflict,
    lookup_idempotency,
    record_mutation_audit,
    store_idempotency,
)
from sekira.platform.persistence.db import Database
from sekira.platform.persistence.models import EventRow
from sekira.platform.security import ReauthTokenStore
from sekira.platform.security.redaction import redact_sensitive_data


class AnyBody(BaseModel):
    """Catch-all body for endpoints whose payload shape varies (dry_run flag, etc.)."""

    model_config = {"extra": "allow"}

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump()


def _request_hash(request: Request, raw_body: bytes) -> str:
    """Stable hash of method + path + canonical body (re_auth_token excluded)."""
    canonical: str
    try:
        parsed = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        if isinstance(parsed, dict):
            cleaned = {k: v for k, v in parsed.items() if k != "re_auth_token"}
            canonical = json.dumps(cleaned, sort_keys=True, separators=(",", ":"))
        else:
            canonical = json.dumps(parsed, sort_keys=True, separators=(",", ":"))
    except Exception:
        canonical = raw_body.decode("utf-8", errors="replace")
    payload = f"{request.method}\n{request.url.path}\n{canonical}".encode()
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _mission_id_for(result: dict[str, Any], request: Request) -> str | None:
    path_mission = request.path_params.get("mission_id")
    if isinstance(path_mission, str) and path_mission:
        return path_mission
    value = result.get("mission_id")
    return str(value) if value is not None else None


def _audit_actor(request: Request) -> tuple[str, str]:
    explicit = getattr(request.state, "audit_actor", None)
    if isinstance(explicit, str) and explicit:
        return ("leader" if explicit.startswith("leader_") else "system", explicit)
    record = getattr(request.state, "session_record", None)
    if record is not None:
        return ("leader", str(getattr(record, "leader_id", "unknown")))
    return ("anonymous", "unknown")


def _record_audit_in_tx(
    session: Session,
    request: Request,
    *,
    status_code: int,
    mission_id: str | None,
) -> None:
    actor_kind, actor_id = _audit_actor(request)
    client = request.client
    record_mutation_audit(
        session,
        request_id=current_request_id(),
        actor_kind=actor_kind,
        actor_id=actor_id,
        method=request.method,
        path=request.url.path,
        ip=client.host if client is not None else None,
        status_code=status_code,
        result="success",
        mission_id=mission_id,
    )


async def _run_mutation(
    request: Request,
    db: Database,
    *,
    status_code: int = 200,
    operation: Callable[[Session], dict[str, Any]],
) -> Any:
    """Execute a write use case with optional Idempotency-Key replay semantics."""
    key = request.headers.get("Idempotency-Key")
    raw_body = await request.body()
    request_hash = _request_hash(request, raw_body)

    if not key:
        with db.session() as session:
            tx = session.begin()
            try:
                result = operation(session)
                _record_audit_in_tx(
                    session,
                    request,
                    status_code=status_code,
                    mission_id=_mission_id_for(result, request),
                )
                tx.commit()
                request.state.audit_recorded_request_id = current_request_id()
                return result
            except PersistedStateConflict:
                if tx.is_active:
                    tx.commit()
                raise
            except Exception:
                if tx.is_active:
                    tx.rollback()
                raise

    if len(key) > 256:
        raise InvalidRequestError(
            "Idempotency-Key too long (max 256)", {"reason": "idempotency_key_invalid"}
        )

    lock_key = f"idempotency:{key}"
    with db.engine.connect() as lock_conn:
        lock_conn.execute(text("SELECT pg_advisory_lock(hashtext(:k))"), {"k": lock_key})
        try:
            with db.session() as session:
                tx = session.begin()
                try:
                    existing = lookup_idempotency(session, key, request_hash)
                    if existing is not None:
                        tx.rollback()
                        return JSONResponse(
                            status_code=existing.status_code,
                            content=existing.response_body,
                        )
                    result = operation(session)
                    mission_id = _mission_id_for(result, request)
                    stored_body = redact_sensitive_data(result)
                    store_idempotency(
                        session,
                        key=key,
                        request_hash=request_hash,
                        mission_id=mission_id,
                        status_code=status_code,
                        response_body=stored_body,
                    )
                    _record_audit_in_tx(
                        session,
                        request,
                        status_code=status_code,
                        mission_id=mission_id,
                    )
                    tx.commit()
                    request.state.audit_recorded_request_id = current_request_id()
                    return result
                except PersistedStateConflict:
                    # Domain expiry/invalidation side effects must be committed.
                    if tx.is_active:
                        tx.commit()
                    raise
                except IdempotencyConflict:
                    if tx.is_active:
                        tx.rollback()
                    raise StateConflictError(
                        "Idempotency-Key already used with a different request payload",
                        {"reason": "idempotency_conflict"},
                    ) from None
                except Exception:
                    if tx.is_active:
                        tx.rollback()
                    raise
        finally:
            lock_conn.execute(text("SELECT pg_advisory_unlock(hashtext(:k))"), {"k": lock_key})
            lock_conn.commit()


def create_mission_router(
    reauth_store: ReauthTokenStore | None = None,
    *,
    knowledge: KnowledgeService | None = None,
) -> APIRouter:
    service = MissionService()
    knowledge_service = knowledge or KnowledgeService()
    scope_service = ScopeService()
    guidance_service = GuidanceService()
    budget_service = BudgetService()
    _reauth_store: ReauthTokenStore = reauth_store or InMemoryReauthStore()
    router = APIRouter(prefix="/api/v1", tags=["missions"])

    def _db(request: Request) -> Database:
        return cast(Database, request.app.state.database)

    def _leader(request: Request) -> str:
        record = getattr(request.state, "session_record", None)
        return record.leader_id if record is not None else "unknown"

    async def _body(request: Request) -> dict[str, Any]:
        try:
            raw = await request.json()
        except Exception:
            return {}
        return raw if isinstance(raw, dict) else {}

    def _require_step_up(request: Request, raw: dict[str, Any]) -> None:
        token = raw.get("re_auth_token")
        if not isinstance(token, str) or not token:
            raise StepUpRequiredError(
                "re_auth_token required for this sensitive decision",
                {"reason": "reauth_required"},
            )
        leader = _leader(request)
        if not _reauth_store.consume(token, leader):
            raise StepUpRequiredError(
                "re_auth_token is invalid, expired, or already used",
                {"reason": "reauth_invalid"},
            )

    # ------------------------------------------------------------------ list

    @router.get("/missions")
    async def list_missions(request: Request) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            items = service.list_missions(session)
        return {"missions": items, "next_cursor": None}

    # ------------------------------------------------------------------ create

    @router.post("/missions", status_code=201)
    async def create_mission(request: Request) -> Any:
        db = _db(request)
        body = await _body(request)

        def op(session: Session) -> dict[str, Any]:
            versions = knowledge_service.list_versions(session)
            known = (
                frozenset(str(item["attack_version"]) for item in versions) if versions else None
            )
            return service.create(
                session,
                leader_id=_leader(request),
                body=body,
                known_attack_versions=known,
            )

        return await _run_mutation(request, db, status_code=201, operation=op)

    # ------------------------------------------------------------------ detail

    @router.get("/missions/{mission_id}")
    async def get_mission(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            state = service.get_state(session, mission_id=mission_id)
        return state

    # ------------------------------------------------------------------ state

    @router.get("/missions/{mission_id}/state")
    async def get_mission_state(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            return service.get_state(session, mission_id=mission_id)

    # ---------------------------------------------------------------- validate

    @router.post("/missions/{mission_id}/validate")
    async def validate_mission(request: Request, mission_id: str) -> Any:
        db = _db(request)
        raw = await _body(request)
        dry_run = bool(raw.get("dry_run", False))
        return await _run_mutation(
            request,
            db,
            status_code=200,
            operation=lambda session: service.validate(
                session,
                mission_id=mission_id,
                leader_id=_leader(request),
                dry_run=dry_run,
            ),
        )

    # ------------------------------------------------------------------- start

    @router.post("/missions/{mission_id}/start")
    async def start_mission(request: Request, mission_id: str) -> Any:
        db = _db(request)
        return await _run_mutation(
            request,
            db,
            status_code=200,
            operation=lambda session: service.start(
                session, mission_id=mission_id, leader_id=_leader(request)
            ),
        )

    # ------------------------------------------------------------------- pause

    @router.post("/missions/{mission_id}/pause")
    async def pause_mission(request: Request, mission_id: str) -> Any:
        db = _db(request)
        return await _run_mutation(
            request,
            db,
            status_code=200,
            operation=lambda session: service.pause(
                session, mission_id=mission_id, leader_id=_leader(request)
            ),
        )

    # ------------------------------------------------------------------ resume

    @router.post("/missions/{mission_id}/resume")
    async def resume_mission(request: Request, mission_id: str) -> Any:
        db = _db(request)
        return await _run_mutation(
            request,
            db,
            status_code=200,
            operation=lambda session: service.resume(
                session, mission_id=mission_id, leader_id=_leader(request)
            ),
        )

    # ------------------------------------------------------------------ guidance

    @router.post("/missions/{mission_id}/guidance", status_code=201)
    async def record_guidance(request: Request, mission_id: str) -> Any:
        db = _db(request)
        raw = await _body(request)
        return await _run_mutation(
            request,
            db,
            status_code=201,
            operation=lambda session: guidance_service.record(
                session,
                leader_id=_leader(request),
                mission_id=mission_id,
                body=raw,
            ),
        )

    @router.get("/missions/{mission_id}/guidance")
    async def list_guidance(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            return {"guidance": guidance_service.list_guidance(session, mission_id=mission_id)}

    # -------------------------------------------------------------------- budget

    @router.get("/missions/{mission_id}/budget")
    async def get_budget(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            return budget_service.get_budget(session, mission_id=mission_id)

    # ------------------------------------------------------------------- abort

    @router.post("/missions/{mission_id}/abort")
    async def abort_mission(request: Request, mission_id: str) -> Any:
        db = _db(request)
        raw = await _body(request)
        reason = str(raw.get("reason") or "")

        def op(session: Session) -> dict[str, Any]:
            _require_step_up(request, raw)
            return service.abort(
                session, mission_id=mission_id, leader_id=_leader(request), reason=reason
            )

        return await _run_mutation(request, db, status_code=200, operation=op)

    # -------------------------------------------------------- scope proposals

    @router.get("/missions/{mission_id}/scope")
    async def get_scope(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            return scope_service.get_scope(session, mission_id=mission_id)

    @router.get("/missions/{mission_id}/scope/proposals")
    async def list_scope_proposals(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            return {"proposals": scope_service.list_proposals(session, mission_id=mission_id)}

    @router.post("/missions/{mission_id}/scope/proposals", status_code=201)
    async def create_scope_proposal(request: Request, mission_id: str) -> Any:
        db = _db(request)
        raw = await _body(request)
        return await _run_mutation(
            request,
            db,
            status_code=201,
            operation=lambda session: scope_service.create_proposal(
                session,
                leader_id=_leader(request),
                mission_id=mission_id,
                body=raw,
            ),
        )

    @router.post("/missions/{mission_id}/scope/proposals/{pid}/approve")
    async def approve_scope_proposal(request: Request, mission_id: str, pid: str) -> Any:
        db = _db(request)
        raw = await _body(request)
        reason = str(raw.get("reason") or "")

        def op(session: Session) -> dict[str, Any]:
            proposal = scope_service.get_proposal(session, mission_id=mission_id, proposal_id=pid)
            if proposal["status"] == "PENDING":
                _require_step_up(request, raw)
            return scope_service.decide_proposal(
                session,
                leader_id=_leader(request),
                mission_id=mission_id,
                proposal_id=pid,
                approve=True,
                reason=reason,
            )

        return await _run_mutation(request, db, status_code=200, operation=op)

    @router.post("/missions/{mission_id}/scope/proposals/{pid}/reject")
    async def reject_scope_proposal(request: Request, mission_id: str, pid: str) -> Any:
        db = _db(request)
        raw = await _body(request)
        reason = str(raw.get("reason") or "")

        def op(session: Session) -> dict[str, Any]:
            proposal = scope_service.get_proposal(session, mission_id=mission_id, proposal_id=pid)
            if proposal["status"] == "PENDING":
                _require_step_up(request, raw)
            return scope_service.decide_proposal(
                session,
                leader_id=_leader(request),
                mission_id=mission_id,
                proposal_id=pid,
                approve=False,
                reason=reason,
            )

        return await _run_mutation(request, db, status_code=200, operation=op)

    # ---------------------------------------------------------------- approvals

    @router.get("/missions/{mission_id}/approvals")
    async def list_approvals(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            return {"approvals": scope_service.list_approvals(session, mission_id=mission_id)}

    @router.post("/approvals/{approval_id}/decision")
    async def approve_decision(request: Request, approval_id: str) -> Any:
        db = _db(request)
        raw = await _body(request)
        decision = str(raw.get("decision") or "")
        reason = str(raw.get("reason") or "")
        fingerprint = raw.get("action_fingerprint")

        def op(session: Session) -> dict[str, Any]:
            approval = scope_service.get_approval(session, approval_id=approval_id)
            requires_step_up = scope_service.requires_step_up(session, approval_id=approval_id)
            if requires_step_up and approval["status"] == "PENDING":
                _require_step_up(request, raw)
            return scope_service.approval_decision(
                session,
                leader_id=_leader(request),
                approval_id=approval_id,
                decision=decision,
                reason=reason,
                action_fingerprint=str(fingerprint) if fingerprint is not None else None,
            )

        return await _run_mutation(request, db, status_code=200, operation=op)

    # -------------------------------------------------------------- kill switch

    @router.post("/kill-switch")
    async def kill_switch(request: Request) -> Any:
        db = _db(request)
        raw = await _body(request)
        scope = str(raw.get("scope") or "all")
        reason = str(raw.get("reason") or "")

        def op(session: Session) -> dict[str, Any]:
            _require_step_up(request, raw)
            if scope == "mission":
                mission_id = raw.get("mission_id")
                if not isinstance(mission_id, str) or not mission_id:
                    raise InvalidRequestError(
                        "kill-switch scope=mission requires mission_id",
                        {"reason": "mission_id_required"},
                    )
                # Determine previous status + event ids for the contract response.
                from sekira.platform.persistence.mission_models import MissionRow

                mission = session.get(MissionRow, mission_id)
                if mission is None:
                    raise NotFoundError(f"mission not found: {mission_id}")
                before = mission.status
                before_seq = mission.last_event_seq
                result = service.abort(
                    session,
                    mission_id=mission_id,
                    leader_id=_leader(request),
                    reason=reason,
                )
                event_ids = list(
                    session.execute(
                        select(EventRow.event_id)
                        .where(
                            EventRow.mission_id == mission_id,
                            EventRow.seq > before_seq,
                        )
                        .order_by(EventRow.seq)
                    ).scalars()
                )
                return {
                    "scope": "mission",
                    "affected": [
                        {
                            "mission_id": mission_id,
                            "from": before,
                            "to": result.get("status", "ABORTING"),
                            "reason": reason or None,
                        }
                    ],
                    "event_ids": event_ids,
                }
            result = service.kill_switch_all(session, leader_id=_leader(request), reason=reason)
            return result

        return await _run_mutation(request, db, status_code=200, operation=op)

    return router
