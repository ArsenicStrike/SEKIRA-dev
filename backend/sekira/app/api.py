"""REST API adapter: mission lifecycle + kill switch (issue #27).

Framework-facing layer. Imports application + domain, never the reverse.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from sekira.modules.mission.application import MissionService


class AnyBody(BaseModel):
    """Catch-all body for endpoints whose payload shape varies (dry_run flag, etc.)."""

    model_config = {"extra": "allow"}

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump()


def create_mission_router() -> APIRouter:
    service = MissionService()
    router = APIRouter(prefix="/api/v1", tags=["missions"])

    def _db(request: Request):
        return request.app.state.database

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
