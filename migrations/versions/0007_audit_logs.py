"""Append-only mutation audit logs (issue #36).

Revision ID: 0007_audit_logs
Revises: 0006_verdicts
Create Date: 2027-01-02 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_audit_logs"
down_revision: str | None = "0006_verdicts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_kind", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=128), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("path", sa.String(length=512), nullable=False),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("result", sa.String(length=16), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=True),
        sa.PrimaryKeyConstraint("request_id", name="pk_audit_logs"),
        sa.CheckConstraint(
            "result IN ('success','client_error','server_error')",
            name="ck_audit_logs_result",
        ),
        sa.CheckConstraint(
            "status_code >= 100 AND status_code <= 599",
            name="ck_audit_status_code",
        ),
        sa.CheckConstraint(
            "length(btrim(actor_id)) > 0",
            name="ck_audit_actor_id_non_empty",
        ),
        sa.CheckConstraint(
            "length(btrim(path)) > 0",
            name="ck_audit_path_non_empty",
        ),
    )
    op.create_index("ix_audit_logs_occurred_at", "audit_logs", ["occurred_at"])
    op.create_index("ix_audit_logs_mission_id", "audit_logs", ["mission_id"])
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"])


def downgrade() -> None:
    op.drop_index("ix_audit_logs_actor_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_mission_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_occurred_at", table_name="audit_logs")
    op.drop_table("audit_logs")
