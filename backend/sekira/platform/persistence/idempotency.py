"""Idempotency-Key / request_id replay store backed by PostgreSQL."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sekira.platform.persistence.models import IdempotencyKeyRow


@dataclass(frozen=True)
class IdempotencyRecord:
    key: str
    request_hash: str
    mission_id: str | None
    status_code: int
    response_body: dict[str, Any]
    created_at: datetime


class IdempotencyConflict(Exception):
    """Same idempotency key reused with a different request payload."""

    def __init__(self, key: str) -> None:
        super().__init__(f"Idempotency key sudah dipakai untuk request berbeda: {key}")
        self.key = key


def _record(row: IdempotencyKeyRow) -> IdempotencyRecord:
    return IdempotencyRecord(
        key=row.idempotency_key,
        request_hash=row.request_hash,
        mission_id=row.mission_id,
        status_code=row.status_code,
        response_body=row.response_body,
        created_at=row.created_at,
    )


def lookup_idempotency(session: Session, key: str, request_hash: str) -> IdempotencyRecord | None:
    row = session.execute(
        select(IdempotencyKeyRow).where(IdempotencyKeyRow.idempotency_key == key)
    ).scalar_one_or_none()
    if row is None:
        return None
    if row.request_hash != request_hash:
        raise IdempotencyConflict(key)
    return _record(row)


def store_idempotency(
    session: Session,
    *,
    key: str,
    request_hash: str,
    mission_id: str | None,
    status_code: int,
    response_body: dict[str, Any],
    now: datetime | None = None,
) -> IdempotencyRecord:
    created = now or datetime.now(UTC)
    row = IdempotencyKeyRow(
        idempotency_key=key,
        request_hash=request_hash,
        mission_id=mission_id,
        status_code=status_code,
        response_body=response_body,
        created_at=created,
    )
    session.add(row)
    session.flush()
    return _record(row)
