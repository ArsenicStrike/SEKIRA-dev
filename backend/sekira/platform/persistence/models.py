"""Shared platform tables: append-only event log, outbox, and idempotency."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from sekira.platform.persistence.db import Base


class EventRow(Base):
    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("mission_id", "seq", name="uq_events_mission_id_seq"),
        CheckConstraint("seq >= 1", name="ck_events_seq_positive"),
        CheckConstraint("state_version >= 0", name="ck_events_state_version_non_negative"),
        CheckConstraint(
            "event_hash LIKE 'sha256:%' AND length(event_hash) = 71",
            name="ck_events_event_hash_format",
        ),
        CheckConstraint(
            "prev_event_hash IS NULL OR "
            "(prev_event_hash LIKE 'sha256:%' AND length(prev_event_hash) = 71)",
            name="ck_events_prev_event_hash_format",
        ),
        Index("ix_events_mission_id_seq", "mission_id", "seq"),
        Index("ix_events_mission_id_state_version", "mission_id", "state_version"),
        Index("ix_events_occurred_at", "occurred_at"),
    )

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    mission_id: Mapped[str] = mapped_column(String(128), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actor: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    causation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    prev_event_hash: Mapped[str | None] = mapped_column(String(71), nullable=True)
    event_hash: Mapped[str] = mapped_column(String(71), nullable=False)

    def to_ws_message(self) -> dict[str, Any]:
        """Shape matching WsEventMessage/EventEnvelope contract (api.md §3)."""

        from sekira.platform.persistence.events import _format_timestamp

        def _ts(dt: datetime | None) -> str | None:
            return _format_timestamp(dt) if dt else None

        from sekira.platform.security.redaction import redact_sensitive_data

        return {
            "kind": "event",
            "event_id": self.event_id,
            "mission_id": self.mission_id,
            "seq": self.seq,
            "type": self.type,
            "version": self.version,
            "occurred_at": _ts(self.occurred_at),
            "actor": redact_sensitive_data(self.actor),
            "causation_id": self.causation_id,
            "correlation_id": self.correlation_id,
            "state_version": self.state_version,
            "payload": redact_sensitive_data(self.payload),
            "prev_event_hash": self.prev_event_hash,
            "event_hash": self.event_hash,
        }


class OutboxRow(Base):
    __tablename__ = "outbox"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_outbox_event_id"),
        CheckConstraint("attempts >= 0", name="ck_outbox_attempts_non_negative"),
        Index(
            "ix_outbox_unpublished",
            "mission_id",
            "seq",
            postgresql_where=text("published_at IS NULL"),
        ),
    )

    outbox_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("events.event_id", name="fk_outbox_event_id_events"),
        nullable=False,
    )
    mission_id: Mapped[str] = mapped_column(String(128), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class IdempotencyKeyRow(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        CheckConstraint(
            "status_code >= 100 AND status_code <= 599", name="ck_idempotency_status_code"
        ),
        Index("ix_idempotency_keys_mission_id", "mission_id"),
    )

    idempotency_key: Mapped[str] = mapped_column(String(256), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(71), nullable=False)
    mission_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditLogRow(Base):
    """Append-only mutation audit row (actor, request_id, IP, result; issue #36)."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            "result IN ('success','client_error','server_error')",
            name="ck_audit_logs_result",
        ),
        CheckConstraint("status_code >= 100 AND status_code <= 599", name="ck_audit_status_code"),
        CheckConstraint("length(btrim(actor_id)) > 0", name="ck_audit_actor_id_non_empty"),
        CheckConstraint("length(btrim(path)) > 0", name="ck_audit_path_non_empty"),
        Index("ix_audit_logs_occurred_at", "occurred_at"),
        Index("ix_audit_logs_mission_id", "mission_id"),
        Index("ix_audit_logs_actor_id", "actor_id"),
    )

    request_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actor_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    path: Mapped[str] = mapped_column(String(512), nullable=False)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    mission_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
