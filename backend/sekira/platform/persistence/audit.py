"""Append-only mutation audit persistence (issue #36)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from sekira.platform.persistence.models import AuditLogRow


def record_mutation_audit(
    session: Session,
    *,
    request_id: str,
    actor_kind: str,
    actor_id: str,
    method: str,
    path: str,
    ip: str | None,
    status_code: int,
    result: str,
    mission_id: str | None = None,
    occurred_at: datetime | None = None,
) -> AuditLogRow:
    """Append one audit row for a mutating request inside the caller transaction."""

    row = AuditLogRow(
        request_id=request_id,
        occurred_at=occurred_at or datetime.now(UTC),
        actor_kind=actor_kind,
        actor_id=actor_id or "unknown",
        method=method.upper(),
        path=path,
        ip=ip,
        status_code=status_code,
        result=result,
        mission_id=mission_id,
    )
    session.add(row)
    session.flush()
    return row
