"""REST API adapter: mission lifecycle + kill switch (issue #27).

Framework-facing layer. Imports application + domain, never the reverse.
"""

from __future__ import annotations

from typing import Any, cast

from fastapi import APIRouter, Request
from pydantic import BaseModel

from sekira.modules.mission.application import MissionService, ScopeService
from sekira.platform.persistence.db import Database


class AnyBody(BaseModel):
    """Catch-all body for endpoints whose payload shape varies (dry_run flag, etc.)."""

    model_config = {"extra": "allow"}

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump()


def create_mission_router() -> APIRouter:
    service = MissionService()
    scope_service = ScopeService()
    router = APIRouter(prefix="/api/v1", tags=["missions"])

    def _db(request: Request) -> Database:
        return cast(Database, request.app.state.database)

    def _leader(request: Request) -> str:
        record = getattr(request.state, "session_record", None)
        return record.leader_id if record is not None else "unknown"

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
    async def list_scope_proposals(
        request: Request, mission_id: str
    ) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            return {"proposals": scope_service.list_proposals(session, mission_id=mission_id)}

    @router.post("/missions/{mission_id}/scope/proposals", status_code=201)
    async def create_scope_proposal(
        request: Request, mission_id: str
    ) -> dict[str, Any]:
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
    async def approve_scope_proposal(
        request: Request, mission_id: str, pid: str
    ) -> dict[str, Any]:
        db = _db(request)
        with db.transaction() as session:
            return scope_service.decide_proposal(
                session,
                leader_id=_leader(request),
                mission_id=mission_id,
                proposal_id=pid,
                approve=True,
            )

    @router.post("/missions/{mission_id}/scope/proposals/{pid}/reject")
    async def reject_scope_proposal(
        request: Request, mission_id: str, pid: str
    ) -> dict[str, Any]:
        db = _db(request)
        raw = await request.json()
        reason = raw.get("reason", "") if raw else ""
        with db.transaction() as session:
            return scope_service.decide_proposal(
                session,
                leader_id=_leader(request),
                mission_id=mission_id,
                proposal_id=pid,
                approve=False,
                reason=reason,
            )

    # ---------------------------------------------------------------- approvals

    @router.get("/missions/{mission_id}/approvals")
    async def list_approvals(request: Request, mission_id: str) -> dict[str, Any]:
        db = _db(request)
        with db.session() as session:
            return {
                "approvals": scope_service.list_approvals(session, mission_id=mission_id)
            }

    @router.post("/approvals/{approval_id}/decision")
    async def approve_decision(request: Request, approval_id: str) -> dict[str, Any]:
        db = _db(request)
        raw = await request.json()
        decision = raw.get("decision", "") if raw else ""
        reason = raw.get("reason", "") if raw else ""
        with db.transaction() as session:
            return scope_service.approval_decision(
                session,
                leader_id=_leader(request),
                approval_id=approval_id,
                decision=decision,
                reason=reason,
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
