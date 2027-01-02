"""Append-only event log with hash chain and transactional outbox."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from sekira.platform.persistence.models import EventRow, OutboxRow
from sekira.platform.persistence.ulid import new_id
from sekira.platform.security.redaction import redact_sensitive_data


@dataclass(frozen=True)
class EventRecord:
    event_id: str
    mission_id: str
    seq: int
    type: str
    version: int
    occurred_at: datetime
    actor: dict[str, Any]
    causation_id: str | None
    correlation_id: str
    state_version: int
    payload: dict[str, Any]
    prev_event_hash: str | None
    event_hash: str

    @classmethod
    def from_row(cls, row: EventRow) -> EventRecord:
        return cls(
            event_id=row.event_id,
            mission_id=row.mission_id,
            seq=row.seq,
            type=row.type,
            version=row.version,
            occurred_at=row.occurred_at,
            actor=row.actor,
            causation_id=row.causation_id,
            correlation_id=row.correlation_id,
            state_version=row.state_version,
            payload=row.payload,
            prev_event_hash=row.prev_event_hash,
            event_hash=row.event_hash,
        )

    def to_contract(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "mission_id": self.mission_id,
            "seq": self.seq,
            "type": self.type,
            "version": self.version,
            "occurred_at": _format_timestamp(self.occurred_at),
            "actor": redact_sensitive_data(self.actor),
            "causation_id": self.causation_id,
            "correlation_id": self.correlation_id,
            "state_version": self.state_version,
            "payload": redact_sensitive_data(self.payload),
            "prev_event_hash": self.prev_event_hash,
            "event_hash": self.event_hash,
        }


def _format_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def compute_event_hash(
    *,
    event_id: str,
    mission_id: str,
    seq: int,
    type: str,
    version: int,
    occurred_at: datetime,
    actor: dict[str, Any],
    causation_id: str | None,
    correlation_id: str,
    state_version: int,
    payload: dict[str, Any],
    prev_event_hash: str | None,
) -> str:
    body = {
        "event_id": event_id,
        "mission_id": mission_id,
        "seq": seq,
        "type": type,
        "version": version,
        "occurred_at": _format_timestamp(occurred_at),
        "actor": actor,
        "causation_id": causation_id,
        "correlation_id": correlation_id,
        "state_version": state_version,
        "payload": payload,
        "prev_event_hash": prev_event_hash,
    }
    digest = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def append_event(
    session: Session,
    *,
    mission_id: str,
    type: str,
    payload: dict[str, Any],
    state_version: int,
    actor: dict[str, Any],
    correlation_id: str,
    causation_id: str | None = None,
    version: int = 1,
    event_id: str | None = None,
    occurred_at: datetime | None = None,
) -> EventRecord:
    """Append one immutable event and enqueue its outbox row atomically.

    Callers must already be inside a transaction. A transaction-scoped advisory
    lock serializes sequence allocation per mission even if called directly.
    """

    occurred = occurred_at or datetime.now(UTC)
    if occurred.tzinfo is None:
        occurred = occurred.replace(tzinfo=UTC)
    # Secrets never enter the append-only event log / audit chain (issue #36).
    payload = redact_sensitive_data(payload)
    actor = redact_sensitive_data(actor)
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:mission_id))"),
        {"mission_id": f"event-log:{mission_id}"},
    )
    last = session.execute(
        select(EventRow)
        .where(EventRow.mission_id == mission_id)
        .order_by(EventRow.seq.desc())
        .limit(1)
    ).scalar_one_or_none()
    seq = 1 if last is None else last.seq + 1
    prev_hash = None if last is None else last.event_hash
    event_id = event_id or new_id("evt")
    event_hash = compute_event_hash(
        event_id=event_id,
        mission_id=mission_id,
        seq=seq,
        type=type,
        version=version,
        occurred_at=occurred,
        actor=actor,
        causation_id=causation_id,
        correlation_id=correlation_id,
        state_version=state_version,
        payload=payload,
        prev_event_hash=prev_hash,
    )
    row = EventRow(
        event_id=event_id,
        mission_id=mission_id,
        seq=seq,
        type=type,
        version=version,
        occurred_at=occurred,
        actor=actor,
        causation_id=causation_id,
        correlation_id=correlation_id,
        state_version=state_version,
        payload=payload,
        prev_event_hash=prev_hash,
        event_hash=event_hash,
    )
    session.add(row)
    session.flush()
    session.add(OutboxRow(event_id=event_id, mission_id=mission_id, seq=seq, created_at=occurred))
    session.flush()
    return EventRecord.from_row(row)


def list_events(
    session: Session,
    mission_id: str,
    *,
    after_seq: int = 0,
    types: list[str] | None = None,
    limit: int | None = None,
) -> list[EventRecord]:
    stmt = select(EventRow).where(EventRow.mission_id == mission_id, EventRow.seq > after_seq)
    if types:
        stmt = stmt.where(EventRow.type.in_(types))
    stmt = stmt.order_by(EventRow.seq.asc())
    if limit is not None:
        stmt = stmt.limit(limit)
    return [EventRecord.from_row(row) for row in session.execute(stmt).scalars()]


def last_seq(session: Session, mission_id: str) -> int:
    value = session.execute(
        select(EventRow.seq)
        .where(EventRow.mission_id == mission_id)
        .order_by(EventRow.seq.desc())
        .limit(1)
    ).scalar_one_or_none()
    return int(value or 0)


def verify_event_chain(session: Session, mission_id: str) -> list[str]:
    """Return integrity errors for a mission's event hash chain (empty = valid)."""

    errors: list[str] = []
    expected_seq = 1
    prev_hash: str | None = None
    rows = session.execute(
        select(EventRow).where(EventRow.mission_id == mission_id).order_by(EventRow.seq.asc())
    ).scalars()
    for row in rows:
        if row.seq != expected_seq:
            errors.append(f"seq gap: expected {expected_seq}, got {row.seq}")
        if row.prev_event_hash != prev_hash:
            errors.append(f"prev_hash mismatch at seq {row.seq}")
        expected_hash = compute_event_hash(
            event_id=row.event_id,
            mission_id=row.mission_id,
            seq=row.seq,
            type=row.type,
            version=row.version,
            occurred_at=row.occurred_at,
            actor=row.actor,
            causation_id=row.causation_id,
            correlation_id=row.correlation_id,
            state_version=row.state_version,
            payload=row.payload,
            prev_event_hash=row.prev_event_hash,
        )
        if row.event_hash != expected_hash:
            errors.append(f"event_hash mismatch at seq {row.seq}")
        prev_hash = row.event_hash
        expected_seq += 1
    return errors
