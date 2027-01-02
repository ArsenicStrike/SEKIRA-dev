"""Mission use cases: lifecycle, scope validation, kill switch (issue #27).

Application layer imports only domain, contracts, and persistence ports —
never FastAPI. API adapters live under `adapters/api.py`.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sekira.modules.mission.domain import (
    ApprovalState,
    BudgetValidator,
    GuidanceValidator,
    MissionState,
    ProposalState,
    ScopeValidator,
)
from sekira.platform.contracts.errors import (
    InvalidRequestError,
    NotFoundError,
    PersistedStateConflict,
    ScopeViolation,
    StateConflictError,
)
from sekira.platform.observability.request_id import current_request_id
from sekira.platform.persistence import events, last_seq
from sekira.platform.persistence.mission_models import (
    ApprovalRow,
    BudgetLedgerRow,
    GuidanceRow,
    MissionRow,
    ObjectiveRow,
    ScopeProposalRow,
    ScopeRuleRow,
)
from sekira.platform.persistence.ulid import new_id
from sekira.platform.security.redaction import redact_sensitive_data, redact_text


def _now() -> datetime:
    return datetime.now(UTC)


def _get_mission(session: Session, mission_id: str) -> MissionRow:
    row = session.get(MissionRow, mission_id)
    if row is None:
        raise NotFoundError(f"mission not found: {mission_id}")
    return row


def _actor(leader_id: str, _request_id: str) -> dict[str, Any]:
    return {"kind": "leader", "id": leader_id, "request_id": _request_id}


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
    _invalidate_pending_approvals(
        session,
        mission_id=mission_id,
        state_version=new_state_version,
        leader_id=leader_id,
        reason=f"mission status changed to {to_status}",
    )


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _approval_event_payload(
    approval: ApprovalRow,
    *,
    actor: dict[str, Any],
    state_version: int,
    consumed_at: datetime | None = None,
) -> dict[str, Any]:
    consumed = consumed_at or approval.consumed_at
    return {
        "approval_id": approval.approval_id,
        "mission_id": approval.mission_id,
        "subject_type": approval.subject_type,
        "subject_id": approval.subject_id,
        "decision": approval.decision,
        "actor": actor,
        "reason": approval.reason,
        "consumed_at": _iso(consumed),
        "state_version": state_version,
    }


def _emit_approval_event(
    session: Session,
    approval: ApprovalRow,
    event_type: str,
    *,
    leader_id: str,
    state_version: int,
    consumed_at: datetime | None = None,
) -> None:
    actor = _actor(leader_id, current_request_id())
    events.append_event(
        session,
        mission_id=approval.mission_id,
        type=event_type,
        payload=_approval_event_payload(
            approval,
            actor=actor,
            state_version=state_version,
            consumed_at=consumed_at,
        ),
        state_version=state_version,
        actor=actor,
        correlation_id=new_id("corr"),
    )


def _invalidate_pending_approvals(
    session: Session,
    *,
    mission_id: str,
    state_version: int,
    leader_id: str,
    reason: str,
    exclude_approval_id: str | None = None,
) -> list[str]:
    """Invalidate pending approvals/proposals whose binding is no longer valid."""
    invalidated: list[str] = []
    now = _now()
    approvals = (
        session.execute(
            select(ApprovalRow).where(
                (ApprovalRow.mission_id == mission_id) & (ApprovalRow.status == "PENDING")
            )
        )
        .scalars()
        .all()
    )
    invalidated_proposals: set[str] = set()
    for approval in approvals:
        if approval.approval_id == exclude_approval_id:
            continue
        ApprovalState.transition(approval.status, "INVALIDATED")
        approval.status = "INVALIDATED"
        if approval.reason is None:
            approval.reason = reason
        _emit_approval_event(
            session,
            approval,
            "approval.invalidated",
            leader_id=leader_id,
            state_version=state_version,
        )
        invalidated.append(approval.approval_id)
        if approval.proposal_id is not None:
            invalidated_proposals.add(approval.proposal_id)

    proposals = (
        session.execute(
            select(ScopeProposalRow).where(
                (ScopeProposalRow.mission_id == mission_id) & (ScopeProposalRow.status == "PENDING")
            )
        )
        .scalars()
        .all()
    )
    for proposal in proposals:
        if proposal.approval_id == exclude_approval_id:
            continue
        proposal.status = "INVALIDATED"
        proposal.updated_at = now
    return invalidated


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

    def create(
        self,
        session: Session,
        *,
        leader_id: str,
        body: dict[str, Any],
        known_attack_versions: frozenset[str] | None = None,
    ) -> dict[str, Any]:
        """Create mission in DRAFT. Validates objective evaluability, scope
        rules, and the referenced ATT&CK pack version upfront (fail-fast)."""
        objective = body.get("objective") or {}
        scope_rules = body.get("scope") or []

        if not ScopeValidator.objective_is_evaluable(objective):
            raise ScopeViolation("objective missing or exit condition not evaluable")

        raw_attack_version = body.get("attack_version", "v20")
        if not isinstance(raw_attack_version, str) or not raw_attack_version.strip():
            raise InvalidRequestError(
                "attack_version must be a non-empty version string",
                {"reason": "invalid_attack_version"},
            )
        attack_version = raw_attack_version.strip()
        if not re.fullmatch(r"v[0-9]+(?:\.[0-9]+)*", attack_version):
            raise InvalidRequestError(
                f"invalid attack_version: {attack_version!r}",
                {"reason": "invalid_attack_version", "attack_version": attack_version},
            )
        if known_attack_versions is not None and attack_version not in known_attack_versions:
            raise InvalidRequestError(
                f"unknown ATT&CK data pack version: {attack_version}",
                {
                    "reason": "attack_version_unknown",
                    "attack_version": attack_version,
                    "available_versions": sorted(known_attack_versions),
                },
            )

        # Scope must be present and valid at create time (fail-fast, issue #27):
        # a mission without valid scope can never reach SCOPED/RUNNING.
        if not scope_rules:
            raise ScopeViolation("scope must contain at least one rule")
        ScopeValidator.validate_rules(scope_rules)

        budget_limits = BudgetValidator.normalize_limits(body.get("budget"))
        mission_id = new_id("mis")
        now = _now()
        description = body.get("description")
        mission = MissionRow(
            mission_id=mission_id,
            name=redact_text(str(body.get("name", "Untitled"))),
            description=redact_text(description) if isinstance(description, str) else description,
            labels=redact_sensitive_data(body.get("labels", {})),
            status="DRAFT",
            state_version=0,
            scope_version=0,
            roe=redact_sensitive_data(body.get("roe", {})),
            budget=budget_limits,
            profile=body.get("profile", "coverage"),
            seed=body.get("seed", 0),
            attack_version=attack_version,
            last_event_seq=0,
            created_at=now,
            updated_at=now,
        )
        session.add(mission)
        session.flush()
        budget_row = BudgetLedgerRow(
            budget_id=new_id("bud"),
            mission_id=mission_id,
            limits=budget_limits,
            used_turns=0,
            used_time_seconds=0,
            used_tokens=0,
            used_actions=0,
            used_sandboxes=0,
            updated_at=now,
        )
        session.add(budget_row)

        objective_row: ObjectiveRow | None = None
        if objective:
            objective_description = objective.get("description")
            objective_row = ObjectiveRow(
                objective_id=objective.get("objective_id", new_id("obj")),
                mission_id=mission_id,
                parent_id=objective.get("parent_id"),
                title=redact_text(str(objective.get("title", ""))),
                description=(
                    redact_text(objective_description)
                    if isinstance(objective_description, str)
                    else objective_description
                ),
                exit_condition=redact_sensitive_data(objective.get("exit_condition", {})),
                status=objective.get("status", "ACTIVE"),
                evidence_refs=objective.get("evidence_refs", []),
                created_at=now,
                updated_at=now,
            )
            session.add(objective_row)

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
        assert objective_row is not None
        events.append_event(
            session,
            mission_id=mission_id,
            type="mission.created",
            payload={
                "mission_id": mission_id,
                "name": mission.name,
                "status": "DRAFT",
                "profile": mission.profile,
                "attack_version": mission.attack_version,
                "objective": {
                    "objective_id": objective_row.objective_id,
                    "parent_id": objective_row.parent_id,
                    "title": objective_row.title,
                    "description": objective_row.description,
                    "exit_condition": objective_row.exit_condition,
                    "status": objective_row.status,
                    "evidence_refs": list(objective_row.evidence_refs),
                    "created_at": objective_row.created_at.isoformat(),
                    "updated_at": objective_row.updated_at.isoformat(),
                },
                "scope_version": 0,
            },
            state_version=0,
            actor=_actor(leader_id, current_request_id()),
            correlation_id=new_id("corr"),
        )
        events.append_event(
            session,
            mission_id=mission_id,
            type="budget.updated",
            payload={
                "budget_id": budget_row.budget_id,
                "mission_id": mission_id,
                "limits": budget_limits,
                "used": BudgetValidator.zero_usage(),
                "delta": BudgetValidator.zero_usage(),
                "reason": "mission_created",
                "state_version": 0,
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
            extra_payload={"pause_requested": True, "effective": "turn_boundary"},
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
        if row.status == "STUCK":
            raise StateConflictError(
                "STUCK can only transition to RUNNING via valid Leader guidance"
            )
        MissionState.transition(row.status, "RUNNING")
        new_version = row.state_version + 1
        _append_status_event(
            session,
            mission_id=mission_id,
            from_status=row.status,
            to_status="RUNNING",
            new_state_version=new_version,
            leader_id=leader_id,
            extra_payload={"resume_requested": True},
        )
        row.last_event_seq = last_seq(session, mission_id)
        return {"mission_id": mission_id, "status": "RUNNING", "state_version": new_version}

    def mark_stuck(
        self,
        session: Session,
        *,
        mission_id: str,
        leader_id: str,
        reason: str = "stagnation",
    ) -> dict[str, Any]:
        """Internal loop hook: RUNNING → STUCK with recorded reason."""
        row = _get_mission(session, mission_id)
        MissionState.transition(row.status, "STUCK")
        new_version = row.state_version + 1
        _append_status_event(
            session,
            mission_id=mission_id,
            from_status=row.status,
            to_status="STUCK",
            new_state_version=new_version,
            leader_id=leader_id,
            extra_payload={"reason": reason},
        )
        row.last_event_seq = last_seq(session, mission_id)
        return {"mission_id": mission_id, "status": "STUCK", "state_version": new_version}

    def abort(
        self,
        session: Session,
        *,
        mission_id: str,
        leader_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        row = _get_mission(session, mission_id)
        reason = redact_text(reason)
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
        reason = redact_text(reason)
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


class GuidanceService:
    """Record structured Leader guidance (context only; never bypasses verifier/scope)."""

    @staticmethod
    def _view(row: GuidanceRow) -> dict[str, Any]:
        return {
            "guidance_id": row.guidance_id,
            "mission_id": row.mission_id,
            "actor": row.actor,
            "content": row.content,
            "applies_to": row.applies_to,
            "state_version": row.state_version,
            "created_at": row.created_at.isoformat(),
        }

    def record(
        self,
        session: Session,
        *,
        leader_id: str,
        mission_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        mission = _get_mission(session, mission_id)
        if mission.status in ("DRAFT", "ABORTING", "COMPLETED", "FAILED", "ABORTED"):
            raise StateConflictError(f"guidance not allowed while mission is {mission.status}")
        content, applies_to = GuidanceValidator.validate(body)
        content = redact_sensitive_data(content)
        now = _now()
        actor = _actor(leader_id, current_request_id())
        guidance_id = new_id("guid")
        from_status = mission.status
        to_status = "RUNNING" if from_status == "STUCK" else from_status
        new_version = mission.state_version + 1
        row = GuidanceRow(
            guidance_id=guidance_id,
            mission_id=mission_id,
            actor=actor,
            content=content,
            applies_to=applies_to,
            state_version=new_version,
            created_at=now,
        )
        session.add(row)
        events.append_event(
            session,
            mission_id=mission_id,
            type="guidance.recorded",
            payload={
                "guidance_id": guidance_id,
                "mission_id": mission_id,
                "actor": actor,
                "content": content,
                "applies_to": applies_to,
                "status_before": from_status,
                "status_after": to_status,
                "state_version": new_version,
            },
            state_version=new_version,
            actor=actor,
            correlation_id=new_id("corr"),
        )
        if from_status == "STUCK":
            _append_status_event(
                session,
                mission_id=mission_id,
                from_status=from_status,
                to_status="RUNNING",
                new_state_version=new_version,
                leader_id=leader_id,
                extra_payload={"cause": "guidance", "guidance_id": guidance_id},
            )
        else:
            mission.state_version = new_version
            mission.updated_at = now
            _invalidate_pending_approvals(
                session,
                mission_id=mission_id,
                state_version=new_version,
                leader_id=leader_id,
                reason="guidance recorded: mission state changed",
            )
        mission.last_event_seq = last_seq(session, mission_id)
        session.flush()
        return self._view(row)

    def list_guidance(self, session: Session, *, mission_id: str) -> list[dict[str, Any]]:
        _get_mission(session, mission_id)
        rows = (
            session.execute(
                select(GuidanceRow)
                .where(GuidanceRow.mission_id == mission_id)
                .order_by(GuidanceRow.created_at, GuidanceRow.guidance_id)
            )
            .scalars()
            .all()
        )
        return [self._view(row) for row in rows]


class BudgetService:
    """Transactional budget ledger read/usage + stop-signal evaluation."""

    @staticmethod
    def _used(row: BudgetLedgerRow) -> dict[str, int]:
        return {
            "turns": row.used_turns,
            "time_seconds": row.used_time_seconds,
            "tokens": row.used_tokens,
            "actions": row.used_actions,
            "sandboxes": row.used_sandboxes,
        }

    @classmethod
    def _view(cls, row: BudgetLedgerRow) -> dict[str, Any]:
        used = cls._used(row)
        limits = dict(row.limits)
        reasons = BudgetValidator.stop_reasons(limits, used)
        return {
            "budget_id": row.budget_id,
            "mission_id": row.mission_id,
            "limits": limits,
            "used": used,
            "remaining": BudgetValidator.remaining(limits, used),
            "exhausted": bool(reasons),
            "exhausted_limits": reasons,
            "updated_at": row.updated_at.isoformat(),
        }

    def _get(self, session: Session, mission_id: str) -> BudgetLedgerRow:
        _get_mission(session, mission_id)
        row = (
            session.execute(select(BudgetLedgerRow).where(BudgetLedgerRow.mission_id == mission_id))
            .scalars()
            .first()
        )
        if row is None:
            raise NotFoundError(f"budget ledger not found: {mission_id}")
        return row

    def get_budget(self, session: Session, *, mission_id: str) -> dict[str, Any]:
        return self._view(self._get(session, mission_id))

    def record_usage(
        self,
        session: Session,
        *,
        leader_id: str,
        mission_id: str,
        usage: dict[str, Any],
        reason: str = "",
    ) -> dict[str, Any]:
        mission = _get_mission(session, mission_id)
        reason = redact_text(reason)
        delta = BudgetValidator.validate_delta(usage)
        row = (
            session.execute(
                select(BudgetLedgerRow)
                .where(BudgetLedgerRow.mission_id == mission_id)
                .with_for_update()
            )
            .scalars()
            .first()
        )
        if row is None:
            raise NotFoundError(f"budget ledger not found: {mission_id}")
        current = self._used(row)
        new_used = BudgetValidator.check_capacity(row.limits, current, delta)
        now = _now()
        row.used_turns = new_used["turns"]
        row.used_time_seconds = new_used["time_seconds"]
        row.used_tokens = new_used["tokens"]
        row.used_actions = new_used["actions"]
        row.used_sandboxes = new_used["sandboxes"]
        row.updated_at = now
        new_version = mission.state_version + 1
        mission.state_version = new_version
        mission.updated_at = now
        actor = _actor(leader_id, current_request_id())
        events.append_event(
            session,
            mission_id=mission_id,
            type="budget.updated",
            payload={
                "budget_id": row.budget_id,
                "mission_id": mission_id,
                "limits": dict(row.limits),
                "used": new_used,
                "delta": delta,
                "reason": reason,
                "state_version": new_version,
            },
            state_version=new_version,
            actor=actor,
            correlation_id=new_id("corr"),
        )
        _invalidate_pending_approvals(
            session,
            mission_id=mission_id,
            state_version=new_version,
            leader_id=leader_id,
            reason="budget usage changed: mission state changed",
        )
        mission.last_event_seq = last_seq(session, mission_id)
        session.flush()
        return self._view(row)

    def stop_decision(self, session: Session, *, mission_id: str) -> dict[str, Any]:
        return self._view(self._get(session, mission_id))


def _get_proposal(session: Session, mission_id: str, proposal_id: str) -> ScopeProposalRow:
    row = session.get(ScopeProposalRow, proposal_id)
    if row is None or row.mission_id != mission_id:
        raise NotFoundError(f"scope proposal not found: {proposal_id}")
    return row


class ScopeService:
    """Scope proposal + approval use cases (issue #32).

    Single decision service: REST proposal paths and the generic
    `/approvals/{id}/decision` path (#33) both call `decide_proposal` /
    `approval_decision` — one transaction, no duplication.
    """

    def get_scope(self, session: Session, *, mission_id: str) -> dict[str, Any]:
        row = _get_mission(session, mission_id)
        rules = (
            session.execute(
                select(ScopeRuleRow).where(
                    (ScopeRuleRow.mission_id == mission_id)
                    & (ScopeRuleRow.scope_version == row.scope_version)
                )
            )
            .scalars()
            .all()
        )
        return {
            "mission_id": mission_id,
            "scope_version": row.scope_version,
            "rules": [
                {
                    "scope_id": r.scope_id,
                    "kind": r.kind,
                    "target_type": r.target_type,
                    "value": r.value,
                    "ports": r.ports,
                    "time_window": r.time_window,
                    "rate_limit": r.rate_limit,
                    "scope_version": r.scope_version,
                }
                for r in rules
            ],
        }

    def list_proposals(
        self, session: Session, *, mission_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        _get_mission(session, mission_id)
        rows = (
            session.execute(
                select(ScopeProposalRow)
                .where(ScopeProposalRow.mission_id == mission_id)
                .order_by(ScopeProposalRow.created_at.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [self._proposal_view(r) for r in rows]

    def list_approvals(
        self, session: Session, *, mission_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        _get_mission(session, mission_id)
        rows = (
            session.execute(
                select(ApprovalRow)
                .where(ApprovalRow.mission_id == mission_id)
                .order_by(ApprovalRow.created_at.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [self._approval_view(r) for r in rows]

    def create_proposal(
        self,
        session: Session,
        *,
        leader_id: str,
        mission_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        mission = _get_mission(session, mission_id)

        base_version = body.get("base_scope_version")
        if base_version != mission.scope_version:
            raise StateConflictError(
                f"base_scope_version {base_version} != current "
                f"scope_version {mission.scope_version}"
            )

        diff = body.get("diff")
        if not isinstance(diff, list) or not diff:
            raise ScopeViolation("proposal diff must be a non-empty list")
        for op in diff:
            if not isinstance(op, dict) or op.get("op") != "add":
                raise ScopeViolation(f"unsupported diff op: {op}")
            rule = op.get("rule")
            if not isinstance(rule, dict):
                raise ScopeViolation("diff op 'add' requires a 'rule' dict")

        # Validate the full resulting rule set before accepting (fail-closed).
        current_rules = self._active_rule_dicts(session, mission_id, mission.scope_version)
        candidate = current_rules + [op["rule"] for op in diff]
        try:
            ScopeValidator.validate_rules(candidate)
        except ScopeViolation:
            raise
        # A diff that shrinks below one allow rule is rejected by validator above.

        diff = redact_sensitive_data(diff)
        rationale_raw = body.get("rationale")
        rationale = redact_text(rationale_raw) if isinstance(rationale_raw, str) else rationale_raw
        now = _now()
        expires_at_raw = body.get("expires_at")
        expires_at = (
            datetime.fromisoformat(expires_at_raw) if isinstance(expires_at_raw, str) else None
        )
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        proposal_id = new_id("prop")
        approval_id = new_id("apr")
        actor = _actor(leader_id, current_request_id())

        new_version = mission.state_version + 1
        mission.state_version = new_version
        mission.updated_at = now
        _invalidate_pending_approvals(
            session,
            mission_id=mission_id,
            state_version=new_version,
            leader_id=leader_id,
            reason="mission state changed: new scope proposal",
        )

        session.add(
            ScopeProposalRow(
                proposal_id=proposal_id,
                mission_id=mission_id,
                base_scope_version=base_version,
                diff=diff,
                rationale=rationale,
                requested_by=actor,
                status="PENDING",
                approval_id=approval_id,
                created_at=now,
                updated_at=now,
                expires_at=expires_at,
            )
        )
        approval = ApprovalRow(
            approval_id=approval_id,
            mission_id=mission_id,
            subject_type="scope_proposal",
            subject_id=proposal_id,
            proposal_id=proposal_id,
            status="PENDING",
            decision=None,
            action_fingerprint=None,
            state_version=new_version,
            requested_by=actor,
            expires_at=expires_at,
            consumed_at=None,
            created_at=now,
        )
        session.add(approval)
        events.append_event(
            session,
            mission_id=mission_id,
            type="scope.proposal.created",
            payload={
                "proposal_id": proposal_id,
                "approval_id": approval_id,
                "base_scope_version": base_version,
                "state_version": new_version,
            },
            state_version=new_version,
            actor=actor,
            correlation_id=new_id("corr"),
        )
        _emit_approval_event(
            session,
            approval,
            "approval.requested",
            leader_id=leader_id,
            state_version=new_version,
        )
        mission.last_event_seq = last_seq(session, mission_id)
        session.flush()
        proposal_row = session.get(ScopeProposalRow, proposal_id)
        if proposal_row is None:  # pragma: no cover — PK was just written
            raise NotFoundError(f"proposal vanished after insert: {proposal_id}")
        return self._proposal_view(proposal_row)

    def decide_proposal(
        self,
        session: Session,
        *,
        leader_id: str,
        mission_id: str,
        proposal_id: str,
        approve: bool,
        reason: str = "",
    ) -> dict[str, Any]:
        mission = _get_mission(session, mission_id)
        proposal = _get_proposal(session, mission_id, proposal_id)
        reason = redact_text(reason)
        now = _now()

        if proposal.status != "PENDING":
            raise StateConflictError(
                f"proposal {proposal_id} is {proposal.status}; decision requires PENDING"
            )
        approval = session.get(ApprovalRow, proposal.approval_id)
        if approval is None:
            raise StateConflictError(f"approval record missing for proposal {proposal_id}")
        if approval.status != "PENDING":
            raise StateConflictError(
                f"approval {approval.approval_id} is {approval.status}; decision requires PENDING"
            )

        expires_at = proposal.expires_at or approval.expires_at
        expired = expires_at is not None and expires_at < now
        if expired:
            proposal.status = "EXPIRED"
            proposal.updated_at = now
            ApprovalState.transition(approval.status, "EXPIRED")
            approval.status = "EXPIRED"
            approval.reason = approval.reason or "expired"
            events.append_event(
                session,
                mission_id=mission_id,
                type="scope.proposal.expired",
                payload={
                    "proposal_id": proposal_id,
                    "approval_id": approval.approval_id,
                    "reason": "expired",
                    "state_version": mission.state_version,
                },
                state_version=mission.state_version,
                actor=_actor(leader_id, current_request_id()),
                correlation_id=new_id("corr"),
            )
            _emit_approval_event(
                session,
                approval,
                "approval.expired",
                leader_id=leader_id,
                state_version=mission.state_version,
            )
            mission.last_event_seq = last_seq(session, mission_id)
            session.flush()
            raise PersistedStateConflict("proposal expired: scope_version drift or past expires_at")

        drift = (
            proposal.base_scope_version != mission.scope_version
            or approval.state_version != mission.state_version
        )
        if drift:
            proposal.status = "EXPIRED"
            proposal.updated_at = now
            ApprovalState.transition(approval.status, "INVALIDATED")
            approval.status = "INVALIDATED"
            approval.reason = approval.reason or "state_version drift"
            events.append_event(
                session,
                mission_id=mission_id,
                type="scope.proposal.expired",
                payload={
                    "proposal_id": proposal_id,
                    "approval_id": approval.approval_id,
                    "reason": "invalidated",
                    "state_version": mission.state_version,
                },
                state_version=mission.state_version,
                actor=_actor(leader_id, current_request_id()),
                correlation_id=new_id("corr"),
            )
            _emit_approval_event(
                session,
                approval,
                "approval.invalidated",
                leader_id=leader_id,
                state_version=mission.state_version,
            )
            mission.last_event_seq = last_seq(session, mission_id)
            session.flush()
            raise PersistedStateConflict("proposal invalidated: state or scope version changed")

        new_state = "APPROVED" if approve else "REJECTED"
        decision = "approve" if approve else "deny"
        ProposalState.transition(proposal.status, new_state)
        ApprovalState.transition(approval.status, "DECIDED")
        approval.status = "DECIDED"
        approval.decision = decision
        approval.reason = reason or None
        approval.decided_by = leader_id
        approval.decided_at = now
        approval.consumed_at = now

        result: dict[str, Any]
        if approve:
            new_scope_version = mission.scope_version + 1
            self._apply_diff(session, mission, proposal, new_scope_version, now)
            mission.scope_version = new_scope_version
            result = {"scope_version": new_scope_version}
        else:
            result = {"scope_version": mission.scope_version}

        proposal.status = new_state
        proposal.decided_by = leader_id
        proposal.decided_at = now
        proposal.updated_at = now

        mission.state_version += 1
        mission.updated_at = now
        _invalidate_pending_approvals(
            session,
            mission_id=mission_id,
            state_version=mission.state_version,
            leader_id=leader_id,
            reason="state or scope changed",
            exclude_approval_id=approval.approval_id,
        )
        _emit_approval_event(
            session,
            approval,
            "approval.decided",
            leader_id=leader_id,
            state_version=mission.state_version,
        )
        _emit_approval_event(
            session,
            approval,
            "approval.consumed",
            leader_id=leader_id,
            state_version=mission.state_version,
            consumed_at=now,
        )
        events.append_event(
            session,
            mission_id=mission_id,
            type="scope.proposal.decided",
            payload={
                "proposal_id": proposal_id,
                "approval_id": approval.approval_id,
                "decision": decision,
                "decided_by": leader_id,
                **result,
                "state_version": mission.state_version,
            },
            state_version=mission.state_version,
            actor=_actor(leader_id, current_request_id()),
            correlation_id=new_id("corr"),
        )
        if approve:
            events.append_event(
                session,
                mission_id=mission_id,
                type="scope.changed",
                payload={
                    "scope_version": new_scope_version,
                    "proposal_id": proposal_id,
                    "state_version": mission.state_version,
                },
                state_version=mission.state_version,
                actor=_actor(leader_id, current_request_id()),
                correlation_id=new_id("corr"),
            )
        mission.last_event_seq = last_seq(session, mission_id)
        session.flush()
        if approve:
            # Boundary-safe invalidation hook (issue #39): scope change makes
            # previously cached verification verdicts stale.
            from sekira.modules.verification import invalidate_scope_caches

            invalidate_scope_caches()
        return {
            "proposal_id": proposal_id,
            "approval_id": approval.approval_id,
            "status": proposal.status,
            "decision": decision,
            "approval_status": approval.status,
            "decided_by": leader_id,
            "decided_at": now.isoformat(),
            "consumed_at": now.isoformat(),
            **result,
        }

    def get_proposal(
        self, session: Session, *, mission_id: str, proposal_id: str
    ) -> dict[str, Any]:
        return self._proposal_view(_get_proposal(session, mission_id, proposal_id))

    def get_approval(self, session: Session, *, approval_id: str) -> dict[str, Any]:
        approval = session.get(ApprovalRow, approval_id)
        if approval is None:
            raise NotFoundError(f"approval not found: {approval_id}")
        return self._approval_view(approval)

    def approval_decision(
        self,
        session: Session,
        *,
        leader_id: str,
        approval_id: str,
        decision: str,
        reason: str = "",
        action_fingerprint: str | None = None,
    ) -> dict[str, Any]:
        """Generic decision path shared by REST + WS (issue #33).

        Thin transport over the same atomic service as the proposal paths:
        no duplicated transaction.
        """
        approval = session.get(ApprovalRow, approval_id)
        if approval is None:
            raise NotFoundError(f"approval not found: {approval_id}")
        reason = redact_text(reason)
        if decision == "reject":
            decision = "deny"
        if decision not in ("approve", "deny"):
            raise ScopeViolation(f"decision must be 'approve' or 'deny', got {decision!r}")
        if approval.subject_type == "scope_proposal":
            if approval.proposal_id is None:
                raise StateConflictError("scope_proposal approval missing proposal_id")
            result = self.decide_proposal(
                session,
                leader_id=leader_id,
                mission_id=approval.mission_id,
                proposal_id=approval.proposal_id,
                approve=decision == "approve",
                reason=reason,
            )
            return result
        if approval.subject_type == "action":
            return self._decide_action_approval(
                session,
                leader_id=leader_id,
                approval=approval,
                decision=decision,
                reason=reason,
                action_fingerprint=action_fingerprint,
            )
        raise StateConflictError(f"unknown approval subject_type: {approval.subject_type}")

    def _decide_action_approval(
        self,
        session: Session,
        *,
        leader_id: str,
        approval: ApprovalRow,
        decision: str,
        reason: str,
        action_fingerprint: str | None,
    ) -> dict[str, Any]:
        mission = _get_mission(session, approval.mission_id)
        now = _now()
        if approval.status != "PENDING":
            raise StateConflictError(
                f"approval {approval.approval_id} is {approval.status}; decision requires PENDING"
            )
        if approval.expires_at is not None and approval.expires_at < now:
            ApprovalState.transition(approval.status, "EXPIRED")
            approval.status = "EXPIRED"
            approval.reason = approval.reason or "expired"
            _emit_approval_event(
                session,
                approval,
                "approval.expired",
                leader_id=leader_id,
                state_version=mission.state_version,
            )
            mission.last_event_seq = last_seq(session, mission.mission_id)
            session.flush()
            raise PersistedStateConflict("approval expired")
        fingerprint_drift = (
            action_fingerprint is not None
            and approval.action_fingerprint is not None
            and action_fingerprint != approval.action_fingerprint
        )
        if approval.state_version != mission.state_version or fingerprint_drift:
            ApprovalState.transition(approval.status, "INVALIDATED")
            approval.status = "INVALIDATED"
            approval.reason = approval.reason or "binding drift"
            _emit_approval_event(
                session,
                approval,
                "approval.invalidated",
                leader_id=leader_id,
                state_version=mission.state_version,
            )
            mission.last_event_seq = last_seq(session, mission.mission_id)
            session.flush()
            raise PersistedStateConflict("approval invalidated: state/action binding drifted")

        ApprovalState.transition(approval.status, "DECIDED")
        approval.status = "DECIDED"
        approval.decision = decision
        approval.reason = reason or None
        approval.decided_by = leader_id
        approval.decided_at = now
        _emit_approval_event(
            session,
            approval,
            "approval.decided",
            leader_id=leader_id,
            state_version=mission.state_version,
        )
        mission.last_event_seq = last_seq(session, mission.mission_id)
        session.flush()
        return {
            "approval_id": approval.approval_id,
            "subject_type": approval.subject_type,
            "subject_id": approval.subject_id,
            "status": "DECIDED",
            "approval_status": approval.status,
            "decision": decision,
            "decided_by": leader_id,
            "decided_at": now.isoformat(),
            "state_version": mission.state_version,
        }

    def consume_approval(
        self,
        session: Session,
        *,
        leader_id: str,
        approval_id: str,
        action_fingerprint: str | None = None,
    ) -> dict[str, Any]:
        """Mark a DECIDED approval consumed exactly once; replay raises 409."""
        approval = session.get(ApprovalRow, approval_id)
        if approval is None:
            raise NotFoundError(f"approval not found: {approval_id}")
        mission = _get_mission(session, approval.mission_id)
        if approval.status != "DECIDED":
            raise StateConflictError(
                f"approval {approval_id} is {approval.status}; consumption requires DECIDED"
            )
        if approval.consumed_at is not None:
            raise StateConflictError(f"approval {approval_id} already consumed")
        if approval.expires_at is not None and approval.expires_at < _now():
            raise StateConflictError(f"approval {approval_id} expired before consumption")
        if (
            action_fingerprint is not None
            and approval.action_fingerprint is not None
            and action_fingerprint != approval.action_fingerprint
        ):
            raise StateConflictError("approval action_fingerprint mismatch")
        now = _now()
        approval.consumed_at = now
        _emit_approval_event(
            session,
            approval,
            "approval.consumed",
            leader_id=leader_id,
            state_version=mission.state_version,
            consumed_at=now,
        )
        mission.last_event_seq = last_seq(session, mission.mission_id)
        session.flush()
        return self._approval_view(approval)

    def requires_step_up(self, session: Session, *, approval_id: str) -> bool:
        """True for scope proposals and critical action approvals."""
        approval = session.get(ApprovalRow, approval_id)
        if approval is None:
            raise NotFoundError(f"approval not found: {approval_id}")
        return approval.subject_type == "scope_proposal" or approval.risk_class == "critical"

    # ------------------------------------------------------------- helpers

    @staticmethod
    def _proposal_view(row: ScopeProposalRow) -> dict[str, Any]:
        return {
            "proposal_id": row.proposal_id,
            "mission_id": row.mission_id,
            "base_scope_version": row.base_scope_version,
            "diff": row.diff,
            "rationale": row.rationale,
            "requested_by": row.requested_by,
            "status": row.status,
            "approval_id": row.approval_id,
            "decided_by": row.decided_by,
            "decided_at": row.decided_at.isoformat() if row.decided_at else None,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            "created_at": row.created_at.isoformat(),
        }

    @staticmethod
    def _approval_view(row: ApprovalRow) -> dict[str, Any]:
        return {
            "approval_id": row.approval_id,
            "mission_id": row.mission_id,
            "subject_type": row.subject_type,
            "subject_id": row.subject_id,
            "proposal_id": row.proposal_id,
            "status": row.status,
            "decision": row.decision,
            "action_fingerprint": row.action_fingerprint,
            "risk_class": row.risk_class,
            "state_version": row.state_version,
            "requested_by": row.requested_by,
            "requested_at": row.created_at.isoformat(),
            "reason": row.reason,
            "decided_by": row.decided_by,
            "decided_at": row.decided_at.isoformat() if row.decided_at else None,
            "consumed_at": row.consumed_at.isoformat() if row.consumed_at else None,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        }

    @staticmethod
    def _active_rule_dicts(
        session: Session, mission_id: str, scope_version: int
    ) -> list[dict[str, Any]]:
        rows = (
            session.execute(
                select(ScopeRuleRow).where(
                    (ScopeRuleRow.mission_id == mission_id)
                    & (ScopeRuleRow.scope_version == scope_version)
                )
            )
            .scalars()
            .all()
        )
        return [
            {
                "scope_id": r.scope_id,
                "kind": r.kind,
                "target_type": r.target_type,
                "value": r.value,
                "ports": r.ports,
                "time_window": r.time_window,
                "rate_limit": r.rate_limit,
            }
            for r in rows
        ]

    def _apply_diff(
        self,
        session: Session,
        mission: MissionRow,
        proposal: ScopeProposalRow,
        new_scope_version: int,
        now: datetime,
    ) -> None:
        for op in proposal.diff:
            rule = op["rule"]
            session.add(
                ScopeRuleRow(
                    scope_id=rule.get("scope_id", new_id("scop")),
                    mission_id=mission.mission_id,
                    kind=rule["kind"],
                    target_type=rule["target_type"],
                    value=rule["value"],
                    ports=rule.get("ports"),
                    time_window=rule.get("time_window"),
                    rate_limit=rule.get("rate_limit"),
                    scope_version=new_scope_version,
                    created_at=now,
                )
            )
