"""Verification ORM rows: persisted pre/post verdicts (issue #39)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from sekira.platform.persistence.db import Base


class VerdictRow(Base):
    __tablename__ = "verdicts"
    __table_args__ = (
        CheckConstraint("phase IN ('pre','post')", name="ck_verdicts_phase"),
        CheckConstraint("layer IN ('V0','V1','V2','V3','V4')", name="ck_verdicts_layer"),
        CheckConstraint(
            "verdict IN ('PASS','REJECT','REQUIRE_APPROVAL','UNKNOWN')",
            name="ck_verdicts_verdict",
        ),
        CheckConstraint("state_version >= 0", name="ck_verdicts_state_version"),
        CheckConstraint("latency_ms >= 0", name="ck_verdicts_latency_non_negative"),
        CheckConstraint(
            "(phase = 'pre') OR (phase = 'post' AND attempt_id IS NOT NULL)",
            name="ck_verdicts_post_attempt",
        ),
        Index("ix_verdicts_mission_id", "mission_id"),
        Index("ix_verdicts_mission_action", "mission_id", "action_id"),
        Index("ix_verdicts_attempt_id", "attempt_id"),
    )

    verification_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    mission_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("missions.mission_id", name="fk_verdicts_mission_id_missions"),
        nullable=False,
    )
    phase: Mapped[str] = mapped_column(String(8), nullable=False)
    action_id: Mapped[str] = mapped_column(String(128), nullable=False)
    attempt_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    layer: Mapped[str] = mapped_column(String(8), nullable=False)
    verdict: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(128), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False)
    retryable: Mapped[bool] = mapped_column(Boolean, nullable=False)
    feedback_for_planner: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_refs: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
