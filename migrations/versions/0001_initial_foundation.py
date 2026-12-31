"""Fondasi awal: missions, objectives, scope_rules, events, outbox, idempotency.

Revision ID: 0001_initial_foundation
Revises:
Create Date: 2026-12-31 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_foundation"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "missions",
        sa.Column("mission_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("labels", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("state_version", sa.Integer(), nullable=False),
        sa.Column("scope_version", sa.Integer(), nullable=False),
        sa.Column("roe", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("budget", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("profile", sa.String(length=32), nullable=False),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("attack_version", sa.String(length=32), nullable=False),
        sa.Column("last_event_seq", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("mission_id", name="pk_missions"),
        sa.CheckConstraint(
            "status IN ('DRAFT','SCOPED','RUNNING','WAITING_APPROVAL','PAUSED',"
            "'STUCK','ABORTING','COMPLETED','FAILED','ABORTED')",
            name="ck_missions_status",
        ),
        sa.CheckConstraint("state_version >= 0", name="ck_missions_state_version"),
        sa.CheckConstraint("scope_version >= 0", name="ck_missions_scope_version"),
        sa.CheckConstraint("last_event_seq >= 0", name="ck_missions_last_event_seq"),
        sa.CheckConstraint(
            "profile IN ('stealth','coverage','speed')", name="ck_missions_profile"
        ),
    )
    op.create_index("ix_missions_status", "missions", ["status"])
    op.create_index("ix_missions_updated_at", "missions", ["updated_at"])

    op.create_table(
        "objectives",
        sa.Column("objective_id", sa.String(length=128), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=False),
        sa.Column("parent_id", sa.String(length=128), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("exit_condition", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("evidence_refs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("objective_id", name="pk_objectives"),
        sa.ForeignKeyConstraint(
            ["mission_id"], ["missions.mission_id"], name="fk_objectives_mission_id_missions"
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["objectives.objective_id"], name="fk_objectives_parent_id_objectives"
        ),
        sa.UniqueConstraint(
            "mission_id", "objective_id", name="uq_objectives_mission_objective"
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE','BLOCKED','DONE','ABANDONED')", name="ck_objectives_status"
        ),
        sa.CheckConstraint("length(btrim(title)) > 0", name="ck_objectives_title_non_empty"),
    )
    op.create_index("ix_objectives_mission_id", "objectives", ["mission_id"])
    op.create_index("ix_objectives_parent_id", "objectives", ["parent_id"])

    op.create_table(
        "scope_rules",
        sa.Column("scope_id", sa.String(length=128), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("target_type", sa.String(length=16), nullable=False),
        sa.Column("value", sa.String(length=512), nullable=False),
        sa.Column("ports", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("time_window", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("rate_limit", sa.String(length=64), nullable=True),
        sa.Column("scope_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("scope_id", name="pk_scope_rules"),
        sa.ForeignKeyConstraint(
            ["mission_id"], ["missions.mission_id"], name="fk_scope_rules_mission_id_missions"
        ),
        sa.CheckConstraint("kind IN ('allow','deny')", name="ck_scope_rules_kind"),
        sa.CheckConstraint(
            "target_type IN ('domain','ip','cidr','url','identity')",
            name="ck_scope_rules_target_type",
        ),
        sa.CheckConstraint("length(btrim(value)) > 0", name="ck_scope_rules_value_non_empty"),
    )
    op.create_index("ix_scope_rules_mission_id", "scope_rules", ["mission_id"])
    op.create_index(
        "ix_scope_rules_mission_scope_version", "scope_rules", ["mission_id", "scope_version"]
    )

    op.create_table(
        "events",
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=128), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("causation_id", sa.String(length=128), nullable=True),
        sa.Column("correlation_id", sa.String(length=128), nullable=False),
        sa.Column("state_version", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("prev_event_hash", sa.String(length=71), nullable=True),
        sa.Column("event_hash", sa.String(length=71), nullable=False),
        sa.PrimaryKeyConstraint("event_id", name="pk_events"),
        sa.UniqueConstraint("mission_id", "seq", name="uq_events_mission_id_seq"),
        sa.CheckConstraint("seq >= 1", name="ck_events_seq_positive"),
        sa.CheckConstraint("state_version >= 0", name="ck_events_state_version_non_negative"),
        sa.CheckConstraint(
            "event_hash LIKE 'sha256:%' AND length(event_hash) = 71",
            name="ck_events_event_hash_format",
        ),
        sa.CheckConstraint(
            "prev_event_hash IS NULL OR "
            "(prev_event_hash LIKE 'sha256:%' AND length(prev_event_hash) = 71)",
            name="ck_events_prev_event_hash_format",
        ),
    )
    op.create_index("ix_events_mission_id_seq", "events", ["mission_id", "seq"])
    op.create_index(
        "ix_events_mission_id_state_version", "events", ["mission_id", "state_version"]
    )
    op.create_index("ix_events_occurred_at", "events", ["occurred_at"])

    op.create_table(
        "outbox",
        sa.Column("outbox_id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("outbox_id", name="pk_outbox"),
        sa.ForeignKeyConstraint(
            ["event_id"], ["events.event_id"], name="fk_outbox_event_id_events"
        ),
        sa.UniqueConstraint("event_id", name="uq_outbox_event_id"),
        sa.CheckConstraint("attempts >= 0", name="ck_outbox_attempts_non_negative"),
    )
    op.create_index(
        "ix_outbox_unpublished",
        "outbox",
        ["mission_id", "seq"],
        postgresql_where=sa.text("published_at IS NULL"),
    )

    op.create_table(
        "idempotency_keys",
        sa.Column("idempotency_key", sa.String(length=256), nullable=False),
        sa.Column("request_hash", sa.String(length=71), nullable=False),
        sa.Column("mission_id", sa.String(length=128), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("response_body", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("idempotency_key", name="pk_idempotency_keys"),
        sa.CheckConstraint(
            "status_code >= 100 AND status_code <= 599",
            name="ck_idempotency_status_code",
        ),
    )
    op.create_index(
        "ix_idempotency_keys_mission_id", "idempotency_keys", ["mission_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_idempotency_keys_mission_id", table_name="idempotency_keys")
    op.drop_table("idempotency_keys")
    op.drop_index("ix_outbox_unpublished", table_name="outbox")
    op.drop_table("outbox")
    op.drop_index("ix_events_occurred_at", table_name="events")
    op.drop_index("ix_events_mission_id_state_version", table_name="events")
    op.drop_index("ix_events_mission_id_seq", table_name="events")
    op.drop_table("events")
    op.drop_index("ix_scope_rules_mission_scope_version", table_name="scope_rules")
    op.drop_index("ix_scope_rules_mission_id", table_name="scope_rules")
    op.drop_table("scope_rules")
    op.drop_index("ix_objectives_parent_id", table_name="objectives")
    op.drop_index("ix_objectives_mission_id", table_name="objectives")
    op.drop_table("objectives")
    op.drop_index("ix_missions_updated_at", table_name="missions")
    op.drop_index("ix_missions_status", table_name="missions")
    op.drop_table("missions")
