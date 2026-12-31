"""Mission use cases: lifecycle, scope validation, kill switch (issue #27).

Application layer imports only domain, contracts, and persistence ports —
never FastAPI. API adapters live under `adapters/api.py`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sekira.modules.mission.domain import MissionState, ScopeValidator
from sekira.platform.contracts.errors import (
    NotFoundError,
    ScopeViolation,
    StateConflictError,
)
from sekira.platform.observability.request_id import current_request_id
from sekira.platform.persistence import events, last_seq
from sekira.platform.persistence.mission_models import MissionRow, ObjectiveRow, ScopeRuleRow
from sekira.platform.persistence.ulid import new_id


def _now() -> datetime:
    return datetime.now(UTC)


def _get_mission(session: Session, mission_id: str) -> MissionRow:
    row = session.get(MissionRow, mission_id)
    if row is None:
        raise NotFoundError(f"mission not found: {mission_id}")
    return row


def _actor(leader_id: str, request_id: str) -> dict[str, Any]:
    return {"type": "leader", "id": leader_id, "request_id": request_id}


def _append_status_event(
    session: Session,
    *,
    mission_id: str,
    from_status: str,
    to_status: str,
    new_state_version: int,
    leader_id: str,
    correlation_id: str | None = None,
    extra_payload: dict[str, Any] | None = None,
) -> None:
    """Write mission.status_changed and bump mission.state_version atomically."""
    row = _get_mission(session, mission_id)
    row.status = to_status
    row.state_version = new_state_version
    row.updated_at = _now()
    payload: dict[str, Any] = {
        "from": from_status,
        "to": to_status,
        "state_version": new_state_version,
    }
    if extra_payload:
        payload.update(extra_payload)
    events.append_event(
        session,
        mission_id=mission_id,
        type="mission.status_changed",
        payload=payload,
        state_version=new_state_version,
        actor=_actor(leader_id, current_request_id()),
        correlation_id=correlation_id or new_id("corr"),
    )


def _append_kill_switch_event(
    session: Session,
    *,
    mission_id: str,
    new_state_version: int,
    leader_id: str,
    reason: str,
) -> None:
    events.append_event(
        session,
        mission_id=mission_id,
        type="kill_switch.activated",
        payload={"scope": "mission", "reason": reason, "state_version": new_state_version},
        state_version=new_state_version,
        actor=_actor(leader_id, current_request_id()),
        correlation_id=new_id("corr"),
    )


class MissionService:
    """Use-case orchestrator. Caller must run inside a `Database.transaction()`.

    All methods take an open SQLAlchemy `Session` — commit/rollback is the
    caller's job (keeps this layer framework-agnostic).
    """

    def create(self, session: Session, *, leader_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """Create mission in DRAFT. Validates objective evaluability and scope
        rules upfront (fail-fast); empty/invalid scope → scope_version stays 0
        and validate() will reject later."""
        objective = body.get("objective") or {}
        scope_rules = body.get("scope") or []

        if not ScopeValidator.objective_is_evaluable(objective):
            raise ScopeViolation("objective missing or exit condition not evaluable")

        # Scope must be present and valid at create time (fail-fast, issue #27):
        # a mission without valid scope can never reach SCOPED/RUNNING.
        if not scope_rules:
            raise ScopeViolation("scope must contain at least one rule")
        ScopeValidator.validate_rules(scope_rules)

        mission_id = new_id("mis")
        now = _now()
        mission = MissionRow(
            mission_id=mission_id,
            name=body.get("name", "Untitled"),
            description=body.get("description"),
            labels=body.get("labels", {}),
            status="DRAFT",
            state_version=0,
            scope_version=0,
            roe=body.get("roe", {}),
            budget=body.get("budget", {}),
            profile=body.get("profile", "coverage"),
            seed=body.get("seed", 0),
            attack_version=body.get("attack_version", "v20"),
            last_event_seq=0,
            created_at=now,
            updated_at=now,
        )
        session.add(mission)

        if objective:
            session.add(
                ObjectiveRow(
                    objective_id=objective.get("objective_id", new_id("obj")),
                    mission_id=mission_id,
                    parent_id=objective.get("parent_id"),
                    title=objective.get("title", ""),
                    description=objective.get("description"),
                    exit_condition=objective.get("exit_condition", {}),
                    status=objective.get("status", "ACTIVE"),
                    evidence_refs=objective.get("evidence_refs", []),
                    created_at=now,
                    updated_at=now,
                )
            )

        for rule in scope_rules:
            session.add(
                ScopeRuleRow(
                    scope_id=rule.get("scope_id", new_id("scop")),
                    mission_id=mission_id,
                    kind=rule["kind"],
                    target_type=rule["target_type"],
                    value=rule["value"],
                    ports=rule.get("ports"),
                    time_window=rule.get("time_window"),
                    rate_limit=rule.get("rate_limit"),
                    scope_version=0,
                    created_at=now,
                )
            )

        session.flush()
        events.append_event(
            session,
            mission_id=mission_id,
            type="mission.created",
            payload={
                "mission_id": mission_id,
                "name": mission.name,
                "status": "DRAFT",
            },
            state_version=0,
            actor=_actor(leader_id, current_request_id()),
            correlation_id=new_id("corr"),
        )
        mission.last_event_seq = last_seq(session, mission_id)

        return {
            "mission_id": mission_id,
            "status": "DRAFT",
            "state_version": 0,
            "scope_version": 0,
        }

    def validate(
        self,
        session: Session,
        *,
        mission_id: str,
        leader_id: str,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Validate objective/scope; DRAFT → SCOPED unless dry_run.

        Raises ScopeViolation if scope/objective is not valid.
        Raises StateConflictError if mission is not in DRAFT.
        """
        row = _get_mission(session, mission_id)
        if row.status != "DRAFT":
            raise StateConflictError(f"validate requires DRAFT, got {row.status}")

        objective_row = session.execute(
            select(ObjectiveRow.title, ObjectiveRow.exit_condition).where(
                ObjectiveRow.mission_id == mission_id
            )
        ).first()
        objective_payload = {
            "title": objective_row.title if objective_row else "",
            "exit_condition": objective_row.exit_condition if objective_row else None,
        }
        scope_rules = (
            session.execute(select(ScopeRuleRow).where(ScopeRuleRow.mission_id == mission_id))
            .scalars()
            .all()
        )

        errors: list[str] = []
        if not ScopeValidator.objective_is_evaluable(objective_payload):
            errors.append("objective not evaluable: missing title or exit_condition")
        if not scope_rules:
            errors.append("scope must contain at least one rule")
        else:
            try:
                ScopeValidator.validate_rules(
                    [
                        {
                            "kind": r.kind,
                            "target_type": r.target_type,
                            "value": r.value,
                            "ports": r.ports,
                            "time_window": r.time_window,
                            "rate_limit": r.rate_limit,
                        }
                        for r in scope_rules
                    ]
                )
            except ScopeViolation as exc:
                errors.append(str(exc))

        if errors:
            return {
                "valid": False,
                "dry_run": dry_run,
                "status": "DRAFT",
                "errors": errors,
            }

        if dry_run:
            return {"valid": True, "dry_run": True, "status": "DRAFT", "errors": []}

        # Commit DRAFT → SCOPED
        new_version = row.state_version + 1
        _append_status_event(
            session,
            mission_id=mission_id,
            from_status="DRAFT",
            to_status="SCOPED",
            new_state_version=new_version,
            leader_id=leader_id,
        )
        row.last_event_seq = last_seq(session, mission_id)
        return {
            "valid": True,
            "dry_run": False,
            "status": "SCOPED",
            "errors": [],
            "mission_id": mission_id,
            "state_version": new_version,
        }

    def start(
        self,
        session: Session,
        *,
        mission_id: str,
        leader_id: str,
    ) -> dict[str, Any]:
        row = _get_mission(session, mission_id)
        MissionState.transition(row.status, "RUNNING")  # raises StateConflictError
        new_version = row.state_version + 1
        _append_status_event(
            session,
            mission_id=mission_id,
            from_status=row.status,
            to_status="RUNNING",
            new_state_version=new_version,
            leader_id=leader_id,
        )
        row.last_event_seq = last_seq(session, mission_id)
        return {"mission_id": mission_id, "status": "RUNNING", "state_version": new_version}

    def pause(
        self,
        session: Session,
        *,
        mission_id: str,
        leader_id: str,
    ) -> dict[str, Any]:
        row = _get_mission(session, mission_id)
        MissionState.transition(row.status, "PAUSED")
        new_version = row.state_version + 1
        _append_status_event(
            session,
            mission_id=mission_id,
            from_status=row.status,
            to_status="PAUSED",
            new_state_version=new_version,
            leader_id=leader_id,
        )
        row.last_event_seq = last_seq(session, mission_id)
        return {"mission_id": mission_id, "status": "PAUSED", "state_version": new_version}

    def resume(
        self,
        session: Session,
        *,
        mission_id: str,
        leader_id: str,
    ) -> dict[str, Any]:
        row = _get_mission(session, mission_id)
        MissionState.transition(row.status, "RUNNING")
        new_version = row.state_version + 1
        _append_status_event(
            session,
            mission_id=mission_id,
            from_status=row.status,
            to_status="RUNNING",
            new_state_version=new_version,
            leader_id=leader_id,
        )
        row.last_event_seq = last_seq(session, mission_id)
        return {"mission_id": mission_id, "status": "RUNNING", "state_version": new_version}

    def abort(
        self,
        session: Session,
        *,
        mission_id: str,
        leader_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        row = _get_mission(session, mission_id)
        if MissionState.is_terminal(row.status):
            return {
                "mission_id": mission_id,
                "status": row.status,
                "state_version": row.state_version,
            }
        MissionState.transition(row.status, "ABORTING")
        new_version = row.state_version + 1
        _append_status_event(
            session,
            mission_id=mission_id,
            from_status=row.status,
            to_status="ABORTING",
            new_state_version=new_version,
            leader_id=leader_id,
        )
        _append_kill_switch_event(
            session,
            mission_id=mission_id,
            new_state_version=new_version,
            leader_id=leader_id,
            reason=reason,
        )
        row.last_event_seq = last_seq(session, mission_id)
        return {
            "mission_id": mission_id,
            "status": "ABORTING",
            "state_version": new_version,
        }

    def kill_switch_all(
        self,
        session: Session,
        *,
        leader_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        """Abort every non-terminal, non-ABORTING mission. Idempotent:
        already-ABORTING or terminal missions are skipped without error."""
        candidates = [
            "DRAFT",
            "SCOPED",
            "RUNNING",
            "WAITING_APPROVAL",
            "PAUSED",
            "STUCK",
        ]
        missions = (
            session.execute(select(MissionRow).where(MissionRow.status.in_(candidates)))
            .scalars()
            .all()
        )
        aborted: list[str] = []
        for mission in missions:
            new_version = mission.state_version + 1
            _append_status_event(
                session,
                mission_id=mission.mission_id,
                from_status=mission.status,
                to_status="ABORTING",
                new_state_version=new_version,
                leader_id=leader_id,
            )
            _append_kill_switch_event(
                session,
                mission_id=mission.mission_id,
                new_state_version=new_version,
                leader_id=leader_id,
                reason=reason,
            )
            mission.last_event_seq = last_seq(session, mission.mission_id)
            aborted.append(mission.mission_id)
        if not aborted:
            # Idempotent: no eligible missions; still emit kill_switch.requested
            # so the global signal is auditable even when there is nothing to abort.
            events.append_event(
                session,
                mission_id=new_id("mis"),
                type="kill_switch.requested",
                payload={"scope": "all", "reason": reason, "aborted_mission_ids": []},
                state_version=0,
                actor=_actor(leader_id, current_request_id()),
                correlation_id=new_id("corr"),
            )
        return {"aborted_mission_ids": aborted, "count": len(aborted)}

    def get_state(
        self,
        session: Session,
        *,
        mission_id: str,
    ) -> dict[str, Any]:
        row = _get_mission(session, mission_id)
        return {
            "mission_id": row.mission_id,
            "status": row.status,
            "state_version": row.state_version,
            "scope_version": row.scope_version,
            "last_event_seq": row.last_event_seq,
            "updated_at": row.updated_at.isoformat(),
        }

    def list_missions(self, session: Session, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = (
            session.execute(select(MissionRow).order_by(MissionRow.updated_at.desc()).limit(limit))
            .scalars()
            .all()
        )
        return [
            {
                "mission_id": r.mission_id,
                "name": r.name,
                "status": r.status,
                "updated_at": r.updated_at.isoformat(),
            }
            for r in rows
        ]
