"""REST API adapter: mission lifecycle + kill switch (issue #27).

Framework-facing layer. Imports application + domain, never the reverse.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from sekira.app.auth import InMemoryReauthStore
from sekira.modules.mission.application import (
    BudgetService,
    GuidanceService,
    MissionService,
    ScopeService,
)
from sekira.platform.contracts.errors import PersistedStateConflict, StepUpRequiredError
from sekira.platform.persistence.db import Database
from sekira.platform.security import ReauthTokenStore


class AnyBody(BaseModel):
    """Catch-all body for endpoints whose payload shape varies (dry_run flag, etc.)."""

    model_config = {"extra": "allow"}

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump()


def _run_decision(db: Database, operation: Callable[[Session], dict[str, Any]]) -> dict[str, Any]:
    """Run a decision transaction, committing persisted expiry/invalidation."""
    with db.session() as session:
        tx = session.begin()
        try:
            result = operation(session)
            tx.commit()
            return result
        except PersistedStateConflict:
            tx.commit()
            raise
        except Exception:
            tx.rollback()
            raise


def create_mission_router(reauth_store: ReauthTokenStore | None = None) -> APIRouter:
    service = MissionService()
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
    async def create_mission(request: Request) -> dict[str, Any]:
        db = _db(request)
        with db.transaction() as session:
            body = await request.json()
            result = service.create(session, leader_id=_leader(request), body=body)
        return result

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
    async def validate_mission(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        dry_run = False
        try:
            raw = await request.body()
            if raw:
                import json as _json

                dry_run = bool(_json.loads(raw).get("dry_run", False))
        except Exception:
            pass
        with db.transaction() as session:
            return service.validate(
                session,
                mission_id=mission_id,
                leader_id=_leader(request),
                dry_run=dry_run,
            )

    # ------------------------------------------------------------------- start

    @router.post("/missions/{mission_id}/start")
    async def start_mission(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.transaction() as session:
            return service.start(session, mission_id=mission_id, leader_id=_leader(request))

    # ------------------------------------------------------------------- pause

    @router.post("/missions/{mission_id}/pause")
    async def pause_mission(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.transaction() as session:
            return service.pause(session, mission_id=mission_id, leader_id=_leader(request))

    # ------------------------------------------------------------------ resume

    @router.post("/missions/{mission_id}/resume")
    async def resume_mission(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.transaction() as session:
            return service.resume(session, mission_id=mission_id, leader_id=_leader(request))

    # ------------------------------------------------------------------ guidance

    @router.post("/missions/{mission_id}/guidance", status_code=201)
    async def record_guidance(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        raw = await _body(request)
        with db.transaction() as session:
            return guidance_service.record(
                session,
                leader_id=_leader(request),
                mission_id=mission_id,
                body=raw,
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
    async def abort_mission(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        raw = await request.json()
        reason = raw.get("reason", "") if raw else ""
        with db.transaction() as session:
            return service.abort(
                session, mission_id=mission_id, leader_id=_leader(request), reason=reason
            )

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
    async def create_scope_proposal(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        body = await request.json()
        with db.transaction() as session:
            return scope_service.create_proposal(
                session,
                leader_id=_leader(request),
                mission_id=mission_id,
                body=body,
            )

    @router.post("/missions/{mission_id}/scope/proposals/{pid}/approve")
    async def approve_scope_proposal(request: Request, mission_id: str, pid: str) -> dict[str, Any]:
        db = _db(request)
        raw = await _body(request)
        with db.session() as read_session:
            proposal = scope_service.get_proposal(
                read_session, mission_id=mission_id, proposal_id=pid
            )
        if proposal["status"] == "PENDING":
            _require_step_up(request, raw)
        reason = str(raw.get("reason") or "")
        return _run_decision(
            db,
            lambda session: scope_service.decide_proposal(
                session,
                leader_id=_leader(request),
                mission_id=mission_id,
                proposal_id=pid,
                approve=True,
                reason=reason,
            ),
        )

    @router.post("/missions/{mission_id}/scope/proposals/{pid}/reject")
    async def reject_scope_proposal(request: Request, mission_id: str, pid: str) -> dict[str, Any]:
        db = _db(request)
        raw = await _body(request)
        with db.session() as read_session:
            proposal = scope_service.get_proposal(
                read_session, mission_id=mission_id, proposal_id=pid
            )
        if proposal["status"] == "PENDING":
            _require_step_up(request, raw)
        reason = str(raw.get("reason") or "")
        return _run_decision(
            db,
            lambda session: scope_service.decide_proposal(
                session,
                leader_id=_leader(request),
                mission_id=mission_id,
                proposal_id=pid,
                approve=False,
                reason=reason,
            ),
        )

    # ---------------------------------------------------------------- approvals

    @router.get("/missions/{mission_id}/approvals")
    async def list_approvals(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            return {"approvals": scope_service.list_approvals(session, mission_id=mission_id)}

    @router.post("/approvals/{approval_id}/decision")
    async def approve_decision(request: Request, approval_id: str) -> dict[str, Any]:
        db = _db(request)
        raw = await _body(request)
        with db.session() as read_session:
            approval = scope_service.get_approval(read_session, approval_id=approval_id)
            requires_step_up = scope_service.requires_step_up(read_session, approval_id=approval_id)
        if requires_step_up and approval["status"] == "PENDING":
            _require_step_up(request, raw)
        decision = str(raw.get("decision") or "")
        reason = str(raw.get("reason") or "")
        fingerprint = raw.get("action_fingerprint")
        return _run_decision(
            db,
            lambda session: scope_service.approval_decision(
                session,
                leader_id=_leader(request),
                approval_id=approval_id,
                decision=decision,
                reason=reason,
                action_fingerprint=str(fingerprint) if fingerprint is not None else None,
            ),
        )

    # -------------------------------------------------------------- kill switch

    @router.post("/kill-switch")
    async def kill_switch(request: Request) -> dict[str, Any]:
        db = _db(request)
        raw = await request.json()
        scope = raw.get("scope", "all")
        reason = raw.get("reason", "")
        if scope == "mission":
            raise ValueError(
                "kill-switch with scope=mission requires mission_id; use /missions/{id}/abort"
            )
        with db.transaction() as session:
            return service.kill_switch_all(session, leader_id=_leader(request), reason=reason)

    return router
