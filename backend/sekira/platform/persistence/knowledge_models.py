"""Knowledge ORM rows: immutable versioned ATT&CK data packs (issue #37)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from sekira.platform.persistence.db import Base


class AttackPackVersionRow(Base):
    __tablename__ = "attack_pack_versions"
    __table_args__ = (
        CheckConstraint(
            "source_format IN ('stix','json')",
            name="ck_attack_pack_versions_format",
        ),
        CheckConstraint(
            "checksum LIKE 'sha256:%' AND length(checksum) = 71",
            name="ck_attack_pack_versions_checksum",
        ),
        CheckConstraint(
            "schema_version >= 1",
            name="ck_attack_pack_versions_schema_version",
        ),
        CheckConstraint(
            "tactic_count >= 0 AND technique_count >= 0",
            name="ck_attack_pack_versions_counts_non_negative",
        ),
        CheckConstraint(
            "length(btrim(attack_version)) > 0 AND length(btrim(name)) > 0",
            name="ck_attack_pack_versions_names_non_empty",
        ),
        CheckConstraint(
            "length(btrim(imported_by)) > 0",
            name="ck_attack_pack_versions_imported_by_non_empty",
        ),
        Index("ix_attack_pack_versions_imported_at", "imported_at"),
    )

    attack_version: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    source_format: Mapped[str] = mapped_column(String(16), nullable=False)
    checksum: Mapped[str] = mapped_column(String(71), nullable=False)
    imported_by: Mapped[str] = mapped_column(String(128), nullable=False)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    tactic_count: Mapped[int] = mapped_column(Integer, nullable=False)
    technique_count: Mapped[int] = mapped_column(Integer, nullable=False)
    tactics: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    techniques: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
