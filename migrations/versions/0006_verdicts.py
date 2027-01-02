"""Persisted verdicts for verifier cascade (issue #39).

Revision ID: 0006_verdicts
Revises: 0005_guidance_budget_ledger
Create Date: 2027-01-02 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_verdicts"
down_revision: str | None = "0005_guidance_budget_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "verdicts",
        sa.Column("verification_id", sa.String(length=128), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=False),
        sa.Column("phase", sa.String(length=8), nullable=False),
        sa.Column("action_id", sa.String(length=128), nullable=False),
        sa.Column("attempt_id", sa.String(length=128), nullable=True),
        sa.Column("layer", sa.String(length=8), nullable=False),
        sa.Column("verdict", sa.String(length=32), nullable=False),
        sa.Column("code", sa.String(length=128), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("state_version", sa.Integer(), nullable=False),
        sa.Column("retryable", sa.Boolean(), nullable=False),
        sa.Column("feedback_for_planner", sa.Text(), nullable=True),
        sa.Column(
            "evidence_refs",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["mission_id"],
            ["missions.mission_id"],
            name="fk_verdicts_mission_id_missions",
        ),
        sa.PrimaryKeyConstraint("verification_id"),
        sa.CheckConstraint("phase IN ('pre','post')", name="ck_verdicts_phase"),
        sa.CheckConstraint(
            "layer IN ('V0','V1','V2','V3','V4')", name="ck_verdicts_layer"
        ),
        sa.CheckConstraint(
            "verdict IN ('PASS','REJECT','REQUIRE_APPROVAL','UNKNOWN')",
            name="ck_verdicts_verdict",
        ),
        sa.CheckConstraint("state_version >= 0", name="ck_verdicts_state_version"),
        sa.CheckConstraint(
            "latency_ms >= 0", name="ck_verdicts_latency_non_negative"
        ),
        sa.CheckConstraint(
            "(phase = 'pre') OR (phase = 'post' AND attempt_id IS NOT NULL)",
            name="ck_verdicts_post_attempt",
        ),
    )
    op.create_index("ix_verdicts_mission_id", "verdicts", ["mission_id"])
    op.create_index(
        "ix_verdicts_mission_action", "verdicts", ["mission_id", "action_id"]
    )
    op.create_index("ix_verdicts_attempt_id", "verdicts", ["attempt_id"])


def downgrade() -> None:
    op.drop_index("ix_verdicts_attempt_id", table_name="verdicts")
    op.drop_index("ix_verdicts_mission_action", table_name="verdicts")
    op.drop_index("ix_verdicts_mission_id", table_name="verdicts")
    op.drop_table("verdicts")
