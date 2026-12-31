"""Leader sessions + single-use re-auth tokens (issue #26).

Revision ID: 0002_leader_sessions_and_reauth
Revises: 0001_initial_foundation
Create Date: 2027-01-01 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_leader_sessions_and_reauth"
down_revision: str | None = "0001_initial_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "leader_sessions",
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("leader_id", sa.String(length=128), nullable=False),
        sa.Column("token", sa.String(length=255), nullable=False),
        sa.Column("csrf_token", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("session_id", name="pk_leader_sessions"),
        sa.UniqueConstraint("token", name="uq_leader_sessions_token"),
        sa.Index("ix_leader_sessions_expires_at", "expires_at"),
    )
    op.create_table(
        "reauth_tokens",
        sa.Column("token", sa.String(length=255), nullable=False),
        sa.Column("leader_id", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("token", name="pk_reauth_tokens"),
        sa.Index("ix_reauth_tokens_leader_id", "leader_id"),
    )


def downgrade() -> None:
    op.drop_table("reauth_tokens")
    op.drop_table("leader_sessions")
