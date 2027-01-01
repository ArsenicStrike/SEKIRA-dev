"""Approval binding fields + single-use consumption (issue #33).

Revision ID: 0004_approval_step_up
Revises: 0003_scope_proposals_approvals
Create Date: 2027-01-01 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_approval_step_up"
down_revision: str | None = "0003_scope_proposals_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("approvals", sa.Column("subject_id", sa.String(length=128), nullable=True))
    op.add_column(
        "approvals",
        sa.Column("action_fingerprint", sa.String(length=256), nullable=True),
    )
    op.add_column("approvals", sa.Column("state_version", sa.Integer(), nullable=True))
    op.add_column(
        "approvals",
        sa.Column("requested_by", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("approvals", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("approvals", sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("approvals", sa.Column("risk_class", sa.String(length=16), nullable=True))

    op.execute(
        """
        UPDATE approvals
        SET subject_id = COALESCE(proposal_id, approval_id),
            state_version = COALESCE(
                (SELECT m.state_version FROM missions m WHERE m.mission_id = approvals.mission_id),
                0
            ),
            requested_by = '{"type": "leader", "id": "system"}'::jsonb
        WHERE subject_id IS NULL OR state_version IS NULL OR requested_by IS NULL
        """
    )
    op.alter_column("approvals", "subject_id", nullable=False)
    op.alter_column("approvals", "state_version", nullable=False)
    op.alter_column("approvals", "requested_by", nullable=False)
    op.create_check_constraint("ck_approvals_state_version", "approvals", "state_version >= 0")
    op.create_index(
        "ix_approvals_mission_subject", "approvals", ["mission_id", "subject_type", "subject_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_approvals_mission_subject", table_name="approvals")
    op.drop_constraint("ck_approvals_state_version", "approvals", type_="check")
    op.drop_column("approvals", "risk_class")
    op.drop_column("approvals", "consumed_at")
    op.drop_column("approvals", "expires_at")
    op.drop_column("approvals", "requested_by")
    op.drop_column("approvals", "state_version")
    op.drop_column("approvals", "action_fingerprint")
    op.drop_column("approvals", "subject_id")
