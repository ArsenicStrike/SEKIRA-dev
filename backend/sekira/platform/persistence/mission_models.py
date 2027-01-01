"""Mission ORM rows: SQLAlchemy table definitions (platform/persistence layer).

Moved here so application-layer code can import without crossing the
"application → adapters" module boundary. The adapters package re-exports
for backward compatibility."""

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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from sekira.platform.persistence.db import Base


class MissionRow(Base):
    __tablename__ = "missions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT','SCOPED','RUNNING','WAITING_APPROVAL','PAUSED',"
            "'STUCK','ABORTING','COMPLETED','FAILED','ABORTED')",
            name="ck_missions_status",
        ),
        CheckConstraint("state_version >= 0", name="ck_missions_state_version"),
        CheckConstraint("scope_version >= 0", name="ck_missions_scope_version"),
        CheckConstraint("last_event_seq >= 0", name="ck_missions_last_event_seq"),
        CheckConstraint("profile IN ('stealth','coverage','speed')", name="ck_missions_profile"),
        Index("ix_missions_status", "status"),
        Index("ix_missions_updated_at", "updated_at"),
    )

    mission_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    labels: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False)
    scope_version: Mapped[int] = mapped_column(Integer, nullable=False)
    roe: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    budget: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    profile: Mapped[str] = mapped_column(String(32), nullable=False)
    seed: Mapped[int] = mapped_column(BigInteger, nullable=False)
    attack_version: Mapped[str] = mapped_column(String(32), nullable=False)
    last_event_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ObjectiveRow(Base):
    __tablename__ = "objectives"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE','BLOCKED','DONE','ABANDONED')",
            name="ck_objectives_status",
        ),
        CheckConstraint("length(btrim(title)) > 0", name="ck_objectives_title_non_empty"),
        UniqueConstraint("mission_id", "objective_id", name="uq_objectives_mission_objective"),
        Index("ix_objectives_mission_id", "mission_id"),
        Index("ix_objectives_parent_id", "parent_id"),
    )

    objective_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    mission_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("missions.mission_id", name="fk_objectives_mission_id_missions"),
        nullable=False,
    )
    parent_id: Mapped[str | None] = mapped_column(
        String(128),
        ForeignKey("objectives.objective_id", name="fk_objectives_parent_id_objectives"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    exit_condition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence_refs: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ScopeRuleRow(Base):
    __tablename__ = "scope_rules"
    __table_args__ = (
        CheckConstraint("kind IN ('allow','deny')", name="ck_scope_rules_kind"),
        CheckConstraint(
            "target_type IN ('domain','ip','cidr','url','identity')",
            name="ck_scope_rules_target_type",
        ),
        CheckConstraint("length(btrim(value)) > 0", name="ck_scope_rules_value_non_empty"),
        Index("ix_scope_rules_mission_id", "mission_id"),
        Index("ix_scope_rules_mission_scope_version", "mission_id", "scope_version"),
    )

    scope_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    mission_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("missions.mission_id", name="fk_scope_rules_mission_id_missions"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[str] = mapped_column(String(512), nullable=False)
    ports: Mapped[list[int] | None] = mapped_column(JSONB, nullable=True)
    time_window: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    rate_limit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scope_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ScopeProposalRow(Base):
    """Usulan perubahan scope; agregat status usulan (data.md §2.1)."""

    __tablename__ = "scope_proposals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','APPROVED','REJECTED','EXPIRED','INVALIDATED')",
            name="ck_scope_proposals_status",
        ),
        CheckConstraint("base_scope_version >= 0", name="ck_scope_proposals_base_version"),
        Index("ix_scope_proposals_mission_id", "mission_id"),
        Index("ix_scope_proposals_mission_status", "mission_id", "status"),
        UniqueConstraint("mission_id", "proposal_id", name="uq_scope_proposals_mission_pid"),
    )

    proposal_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    mission_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("missions.mission_id", name="fk_scope_proposals_mission_id_missions"),
        nullable=False,
    )
    base_scope_version: Mapped[int] = mapped_column(Integer, nullable=False)
    diff: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_by: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    approval_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ApprovalRow(Base):
    """Catatan keputusan 1:1 untuk usulan; subject_type=scope_proposal (data.md §2.1)."""

    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint("subject_type IN ('action','scope_proposal')", name="ck_approvals_subject"),
        CheckConstraint(
            "status IN ('PENDING','DECIDED','EXPIRED','INVALIDATED')",
            name="ck_approvals_status",
        ),
        CheckConstraint("state_version >= 0", name="ck_approvals_state_version"),
        Index("ix_approvals_mission_id", "mission_id"),
        Index("ix_approvals_proposal_id", "proposal_id"),
        Index(
            "ix_approvals_mission_subject",
            "mission_id",
            "subject_type",
            "subject_id",
        ),
        UniqueConstraint("approval_id", name="uq_approvals_approval_id"),
    )

    approval_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    mission_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("missions.mission_id", name="fk_approvals_mission_id_missions"),
        nullable=False,
    )
    subject_type: Mapped[str] = mapped_column(String(32), nullable=False, default="scope_proposal")
    subject_id: Mapped[str] = mapped_column(String(128), nullable=False)
    proposal_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    decision: Mapped[str | None] = mapped_column(String(16), nullable=True)  # approve/deny
    action_fingerprint: Mapped[str | None] = mapped_column(String(256), nullable=True)
    risk_class: Mapped[str | None] = mapped_column(String(16), nullable=True)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    requested_by: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GuidanceRow(Base):
    """Structured Leader guidance; context only, never bypasses verifier/scope."""

    __tablename__ = "guidance"
    __table_args__ = (
        CheckConstraint("state_version >= 0", name="ck_guidance_state_version"),
        Index("ix_guidance_mission_id", "mission_id"),
        Index("ix_guidance_mission_created", "mission_id", "created_at"),
    )

    guidance_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    mission_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("missions.mission_id", name="fk_guidance_mission_id_missions"),
        nullable=False,
    )
    actor: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    applies_to: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BudgetLedgerRow(Base):
    """Transactional mission budget ledger (limits vs used, non-negative)."""

    __tablename__ = "budget_ledgers"
    __table_args__ = (
        CheckConstraint("used_turns >= 0", name="ck_budget_used_turns_non_negative"),
        CheckConstraint("used_time_seconds >= 0", name="ck_budget_used_time_non_negative"),
        CheckConstraint("used_tokens >= 0", name="ck_budget_used_tokens_non_negative"),
        CheckConstraint("used_actions >= 0", name="ck_budget_used_actions_non_negative"),
        CheckConstraint("used_sandboxes >= 0", name="ck_budget_used_sandboxes_non_negative"),
        UniqueConstraint("mission_id", name="uq_budget_ledgers_mission_id"),
    )

    budget_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    mission_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("missions.mission_id", name="fk_budget_ledgers_mission_id_missions"),
        nullable=False,
    )
    limits: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    used_turns: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    used_time_seconds: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    used_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    used_actions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    used_sandboxes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
