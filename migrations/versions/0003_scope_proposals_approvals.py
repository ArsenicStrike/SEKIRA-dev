"""Scope proposals + approvals (issue #32).

Revision ID: 0003_scope_proposals_approvals
Revises: 0002_leader_sessions_and_reauth
Create Date: 2027-01-01 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_scope_proposals_approvals"
down_revision: str | None = "0002_leader_sessions_and_reauth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scope_proposals",
        sa.Column("proposal_id", sa.String(length=128), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=False),
        sa.Column("base_scope_version", sa.Integer(), nullable=False),
        sa.Column("diff", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("requested_by", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("approval_id", sa.String(length=128), nullable=True),
        sa.Column("decided_by", sa.String(length=128), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["mission_id"],
            ["missions.mission_id"],
            name="fk_scope_proposals_mission_id_missions",
        ),
        sa.PrimaryKeyConstraint("proposal_id", name="pk_scope_proposals"),
        sa.CheckConstraint(
            "status IN ('PENDING','APPROVED','REJECTED','EXPIRED','INVALIDATED')",
            name="ck_scope_proposals_status",
        ),
        sa.CheckConstraint("base_scope_version >= 0", name="ck_scope_proposals_base_version"),
        sa.Index("ix_scope_proposals_mission_id", "mission_id"),
        sa.Index("ix_scope_proposals_mission_status", "mission_id", "status"),
        sa.UniqueConstraint("mission_id", "proposal_id", name="uq_scope_proposals_mission_pid"),
    )
    op.create_table(
        "approvals",
        sa.Column("approval_id", sa.String(length=128), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=False),
        sa.Column(
            "subject_type",
            sa.String(length=32),
            nullable=False,
            server_default="scope_proposal",
        ),
        sa.Column("proposal_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("decision", sa.String(length=16), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.String(length=128), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["mission_id"],
            ["missions.mission_id"],
            name="fk_approvals_mission_id_missions",
        ),
        sa.PrimaryKeyConstraint("approval_id", name="pk_approvals"),
        sa.CheckConstraint(
            "subject_type IN ('action','scope_proposal')", name="ck_approvals_subject"
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','DECIDED','EXPIRED','INVALIDATED')",
            name="ck_approvals_status",
        ),
        sa.Index("ix_approvals_mission_id", "mission_id"),
        sa.Index("ix_approvals_proposal_id", "proposal_id"),
        sa.UniqueConstraint("approval_id", name="uq_approvals_approval_id"),
    )


def downgrade() -> None:
    op.drop_table("approvals")
    op.drop_table("scope_proposals")
