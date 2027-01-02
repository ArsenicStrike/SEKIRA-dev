"""Verification use cases: run cascade, persist verdicts, emit events (#39)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sekira.modules.verification.domain import (
    ActionCandidate,
    CascadeRunner,
    V0Structural,
    V1PolicyScope,
    V2Precondition,
    V3Preflight,
    Verdict,
)
from sekira.platform.contracts.errors import NotFoundError
from sekira.platform.persistence import events, last_seq
from sekira.platform.persistence.mission_models import MissionRow
from sekira.platform.persistence.ulid import new_id
from sekira.platform.persistence.verification_models import VerdictRow


def _now() -> datetime:
    return datetime.now(UTC)


class VerificationService:
    """Pre-check orchestration; pure cascade rules stay in domain.

    Caller owns the transaction so the verdict row, event, and mission
    `last_event_seq` commit atomically (data.md §4.1).
    """

    def __init__(
        self,
        *,
        registered_tools: frozenset[str] | set[str],
        sandbox_available: bool = False,
    ) -> None:
        self._tools = frozenset(registered_tools)
        self._sandbox_available = sandbox_available

    def _runner(self, scope_rules: list[dict[str, Any]]) -> CascadeRunner:
        return CascadeRunner(
            v0=V0Structural(registered_tools=self._tools),
            v1=V1PolicyScope(scope_rules=scope_rules),
            v2=V2Precondition(),
            v3=V3Preflight(sandbox_available=self._sandbox_available),
        )

    def _persist(
        self,
        session: Session,
        *,
        mission: MissionRow,
        action: ActionCandidate,
        verdict: Verdict,
        phase: str,
        attempt_id: str | None,
        actor: dict[str, Any],
        evidence_refs: list[str] | None,
        latency_ms: int,
    ) -> Verdict:
        verification_id = new_id("vd")
        identified = verdict.with_identity(
            verification_id=verification_id,
            action_id=action.action_id,
            phase=phase,
            attempt_id=attempt_id,
            evidence_refs=list(evidence_refs or []),
            latency_ms=max(0, int(latency_ms)),
        )
        now = _now()
        session.add(
            VerdictRow(
                verification_id=verification_id,
                mission_id=mission.mission_id,
                phase=identified.phase,
                action_id=identified.action_id,
                attempt_id=identified.attempt_id,
                layer=identified.layer,
                verdict=identified.verdict,
                code=identified.code,
                message=identified.message,
                state_version=identified.state_version,
                retryable=identified.retryable,
                feedback_for_planner=identified.feedback_for_planner,
                evidence_refs=list(identified.evidence_refs),
                latency_ms=identified.latency_ms,
                created_at=now,
            )
        )
        payload = {
            "verification_id": verification_id,
            "action_id": action.action_id,
            "action": {
                "action_id": action.action_id,
                "action_type": action.action_type,
                "target_type": action.target_type,
                "target_value": action.target_value,
                "fingerprint": action.fingerprint,
            },
            "phase": identified.phase,
            "verdict": identified.verdict,
            "layer": identified.layer,
            "code": identified.code,
            "message": identified.message,
            "attempt_id": identified.attempt_id,
            "state_version": identified.state_version,
        }
        events.append_event(
            session,
            mission_id=mission.mission_id,
            type="verification.completed",
            payload=payload,
            state_version=identified.state_version,
            actor=actor,
            correlation_id=new_id("corr"),
        )
        mission.last_event_seq = last_seq(session, mission.mission_id)
        mission.updated_at = now
        session.flush()
        return identified

    def pre_check(
        self,
        session: Session,
        *,
        mission_id: str,
        action: ActionCandidate,
        scope_rules: list[dict[str, Any]],
        state_version: int | None = None,
        scope_version: int | None = None,
        actor: dict[str, Any] | None = None,
        evidence_refs: list[str] | None = None,
        latency_ms: int = 0,
    ) -> dict[str, Any]:
        """Run V0–V3, persist the pre verdict, and emit verification.completed."""
        mission = session.get(MissionRow, mission_id)
        if mission is None:
            raise NotFoundError(f"mission not found: {mission_id}")
        if mission.status in ("ABORTING", "ABORTED", "FAILED"):
            from sekira.platform.contracts.errors import ScopeViolation

            raise ScopeViolation(
                f"mission {mission_id} is {mission.status}; verification refused",
                {"reason": "mission_not_active"},
            )
        effective_state_version = mission.state_version if state_version is None else state_version
        effective_scope_version = mission.scope_version if scope_version is None else scope_version
        verdict = self._runner(scope_rules).run(
            action,
            state_version=effective_state_version,
            scope_version=effective_scope_version,
        )
        identified = self._persist(
            session,
            mission=mission,
            action=action,
            verdict=verdict,
            phase="pre",
            attempt_id=None,
            actor=actor or {"kind": "verifier", "id": "verifier_cascade"},
            evidence_refs=evidence_refs,
            latency_ms=latency_ms,
        )
        return identified.to_contract()

    @staticmethod
    def list_verdicts(
        session: Session, *, mission_id: str, limit: int = 100
    ) -> list[dict[str, Any]]:
        mission = session.get(MissionRow, mission_id)
        if mission is None:
            raise NotFoundError(f"mission not found: {mission_id}")
        rows = (
            session.execute(
                select(VerdictRow)
                .where(VerdictRow.mission_id == mission_id)
                .order_by(VerdictRow.created_at.asc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [
            {
                "verification_id": row.verification_id,
                "phase": row.phase,
                "action_id": row.action_id,
                "attempt_id": row.attempt_id,
                "layer": row.layer,
                "verdict": row.verdict,
                "code": row.code,
                "message": row.message,
                "state_version": row.state_version,
                "retryable": row.retryable,
                "feedback_for_planner": row.feedback_for_planner,
                "evidence_refs": list(row.evidence_refs),
                "latency_ms": row.latency_ms,
            }
            for row in rows
        ]
