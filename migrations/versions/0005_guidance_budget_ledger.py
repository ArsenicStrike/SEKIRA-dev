"""Guidance + budget ledger tables (issue #34).

Revision ID: 0005_guidance_budget_ledger
Revises: 0004_approval_step_up
Create Date: 2027-01-01 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_guidance_budget_ledger"
down_revision: str | None = "0004_approval_step_up"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "guidance",
        sa.Column("guidance_id", sa.String(length=128), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=False),
        sa.Column("actor", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "applies_to", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("state_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["mission_id"],
            ["missions.mission_id"],
            name="fk_guidance_mission_id_missions",
        ),
        sa.PrimaryKeyConstraint("guidance_id"),
        sa.CheckConstraint("state_version >= 0", name="ck_guidance_state_version"),
    )
    op.create_index("ix_guidance_mission_id", "guidance", ["mission_id"])
    op.create_index(
        "ix_guidance_mission_created", "guidance", ["mission_id", "created_at"]
    )

    op.create_table(
        "budget_ledgers",
        sa.Column("budget_id", sa.String(length=128), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=False),
        sa.Column("limits", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("used_turns", sa.Integer(), nullable=False),
        sa.Column("used_time_seconds", sa.BigInteger(), nullable=False),
        sa.Column("used_tokens", sa.BigInteger(), nullable=False),
        sa.Column("used_actions", sa.Integer(), nullable=False),
        sa.Column("used_sandboxes", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["mission_id"],
            ["missions.mission_id"],
            name="fk_budget_ledgers_mission_id_missions",
        ),
        sa.PrimaryKeyConstraint("budget_id"),
        sa.UniqueConstraint("mission_id", name="uq_budget_ledgers_mission_id"),
        sa.CheckConstraint("used_turns >= 0", name="ck_budget_used_turns_non_negative"),
        sa.CheckConstraint(
            "used_time_seconds >= 0", name="ck_budget_used_time_non_negative"
        ),
        sa.CheckConstraint(
            "used_tokens >= 0", name="ck_budget_used_tokens_non_negative"
        ),
        sa.CheckConstraint(
            "used_actions >= 0", name="ck_budget_used_actions_non_negative"
        ),
        sa.CheckConstraint(
            "used_sandboxes >= 0", name="ck_budget_used_sandboxes_non_negative"
        ),
    )

    # Backfill ledgers for missions that predate this migration.
    op.execute(
        """
        INSERT INTO budget_ledgers (
            budget_id, mission_id, limits,
            used_turns, used_time_seconds, used_tokens, used_actions, used_sandboxes,
            updated_at
        )
        SELECT
            'bud_' || md5(m.mission_id),
            m.mission_id,
            jsonb_build_object(
                'max_turns', COALESCE((m.budget->>'max_turns')::int, 100),
                'max_time_seconds', COALESCE((m.budget->>'max_time_seconds')::int, 86400),
                'max_tokens', COALESCE((m.budget->>'max_tokens')::int, 1000000),
                'max_actions', COALESCE((m.budget->>'max_actions')::int, 1000),
                'max_sandboxes', COALESCE((m.budget->>'max_sandboxes')::int, 10),
                'max_parallel', COALESCE((m.budget->>'max_parallel')::int, 4)
            ),
            0, 0, 0, 0, 0,
            m.updated_at
        FROM missions m
        WHERE NOT EXISTS (
            SELECT 1 FROM budget_ledgers b WHERE b.mission_id = m.mission_id
        )
        """
    )


def downgrade() -> None:
    op.drop_table("budget_ledgers")
    op.drop_index("ix_guidance_mission_created", table_name="guidance")
    op.drop_index("ix_guidance_mission_id", table_name="guidance")
    op.drop_table("guidance")
