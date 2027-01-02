"""Immutable versioned ATT&CK data packs (issue #37).

Revision ID: 0008_knowledge
Revises: 0007_audit_logs
Create Date: 2027-01-02 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_knowledge"
down_revision: str | None = "0007_audit_logs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "attack_pack_versions",
        sa.Column("attack_version", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("source_format", sa.String(length=16), nullable=False),
        sa.Column("checksum", sa.String(length=71), nullable=False),
        sa.Column("imported_by", sa.String(length=128), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tactic_count", sa.Integer(), nullable=False),
        sa.Column("technique_count", sa.Integer(), nullable=False),
        sa.Column("tactics", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("techniques", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("attack_version", name="pk_attack_pack_versions"),
        sa.CheckConstraint(
            "source_format IN ('stix','json')",
            name="ck_attack_pack_versions_format",
        ),
        sa.CheckConstraint(
            "checksum LIKE 'sha256:%' AND length(checksum) = 71",
            name="ck_attack_pack_versions_checksum",
        ),
        sa.CheckConstraint(
            "schema_version >= 1",
            name="ck_attack_pack_versions_schema_version",
        ),
        sa.CheckConstraint(
            "tactic_count >= 0 AND technique_count >= 0",
            name="ck_attack_pack_versions_counts_non_negative",
        ),
        sa.CheckConstraint(
            "length(btrim(attack_version)) > 0 AND length(btrim(name)) > 0",
            name="ck_attack_pack_versions_names_non_empty",
        ),
        sa.CheckConstraint(
            "length(btrim(imported_by)) > 0",
            name="ck_attack_pack_versions_imported_by_non_empty",
        ),
    )
    op.create_index(
        "ix_attack_pack_versions_imported_at",
        "attack_pack_versions",
        ["imported_at"],
    )
    op.execute(
        """
        CREATE FUNCTION sekira_attack_pack_versions_immutable()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'attack_pack_versions is append-only; import a new attack_version';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_attack_pack_versions_immutable
        BEFORE UPDATE OR DELETE ON attack_pack_versions
        FOR EACH ROW EXECUTE FUNCTION sekira_attack_pack_versions_immutable()
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_attack_pack_versions_immutable ON attack_pack_versions"
    )
    op.execute("DROP FUNCTION IF EXISTS sekira_attack_pack_versions_immutable()")
    op.drop_index("ix_attack_pack_versions_imported_at", table_name="attack_pack_versions")
    op.drop_table("attack_pack_versions")
