"""Knowledge use cases: versioned ATT&CK pack import and read-only queries (#37)."""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sekira.modules.knowledge.domain import (
    AttackPack,
    ToolCatalog,
    parse_attack_pack,
)
from sekira.platform.contracts.errors import (
    InvalidRequestError,
    NotFoundError,
    StateConflictError,
)
from sekira.platform.persistence.knowledge_models import AttackPackVersionRow


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _metadata(row: AttackPackVersionRow, *, created: bool | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "attack_version": row.attack_version,
        "name": row.name,
        "schema_version": row.schema_version,
        "source_format": row.source_format,
        "checksum": row.checksum,
        "imported_by": row.imported_by,
        "imported_at": _iso(row.imported_at),
        "tactic_count": row.tactic_count,
        "technique_count": row.technique_count,
    }
    if created is not None:
        result["created"] = created
    return result


def _requires_version(attack_version: str | None) -> str | None:
    if attack_version is None:
        return None
    value = attack_version.strip()
    if not value:
        raise InvalidRequestError("attack_version must be non-empty", {"reason": "invalid_version"})
    return value


class KnowledgeService:
    """Read/write use cases over the append-only ATT&CK library.

    Caller owns the transaction so import/query participates in the existing
    PostgreSQL SSOT (data.md §2). Rows are immutable after import; a changed
    pack must use a new ``attack_version``.
    """

    def import_pack(
        self,
        session: Session,
        *,
        source: dict[str, Any] | str | bytes | Path,
        expected_checksum: str | None = None,
        attack_version: str | None = None,
        source_format: str | None = None,
        imported_by: str = "system",
        imported_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Validate and import one versioned STIX/JSON pack, idempotently.

        Re-importing the same version + same canonical content returns the
        existing metadata with ``created=false``. Reusing a version with a
        different checksum is rejected; import a new version instead.
        """

        pack: AttackPack = parse_attack_pack(
            source,
            attack_version=attack_version,
            source_format=source_format,
            expected_checksum=expected_checksum,
        )
        existing = session.get(AttackPackVersionRow, pack.attack_version)
        if existing is not None:
            if existing.checksum == pack.checksum:
                return _metadata(existing, created=False)
            raise StateConflictError(
                f"ATT&CK pack {pack.attack_version} is already imported with a different checksum",
                {
                    "reason": "attack_pack_version_conflict",
                    "attack_version": pack.attack_version,
                    "existing_checksum": existing.checksum,
                    "incoming_checksum": pack.checksum,
                },
            )

        actor = imported_by.strip() or "system"
        row = AttackPackVersionRow(
            attack_version=pack.attack_version,
            name=pack.name,
            schema_version=pack.schema_version,
            source_format=pack.source_format,
            checksum=pack.checksum,
            imported_by=actor,
            imported_at=imported_at or _now(),
            tactic_count=len(pack.tactics),
            technique_count=len(pack.techniques),
            tactics=[tactic.to_dict() for tactic in pack.tactics],
            techniques=[
                technique.to_dict(attack_version=pack.attack_version)
                for technique in pack.techniques
            ],
        )
        session.add(row)
        session.flush()
        return _metadata(row, created=True)

    def validate_catalog_against_pack(
        self,
        session: Session,
        *,
        tool_catalog: ToolCatalog,
        attack_version: str | None = None,
    ) -> dict[str, Any]:
        row = self._get_row(session, attack_version)
        known = {str(item.get("attack_id")) for item in row.techniques}
        missing: dict[str, list[str]] = {}
        for tool in tool_catalog.tools:
            unknown = sorted(tech for tech in tool.attack_techniques if tech not in known)
            if unknown:
                missing[tool.tool_id] = unknown
        if missing:
            raise InvalidRequestError(
                "tool catalog references unknown ATT&CK techniques",
                {
                    "reason": "tool_catalog_unknown_technique",
                    "attack_version": row.attack_version,
                    "missing": missing,
                },
            )
        return _metadata(row)

    # ------------------------------------------------------------- version queries

    def get_active_row(self, session: Session) -> AttackPackVersionRow | None:
        return (
            session.execute(
                select(AttackPackVersionRow)
                .order_by(
                    AttackPackVersionRow.imported_at.desc(),
                    AttackPackVersionRow.attack_version.desc(),
                )
                .limit(1)
            )
            .scalars()
            .first()
        )

    def get_active_version(self, session: Session) -> str | None:
        row = self.get_active_row(session)
        return row.attack_version if row is not None else None

    active_version = get_active_version

    def get_active_metadata(self, session: Session) -> dict[str, Any] | None:
        row = self.get_active_row(session)
        return _metadata(row) if row is not None else None

    def list_versions(self, session: Session) -> list[dict[str, Any]]:
        rows = (
            session.execute(
                select(AttackPackVersionRow).order_by(
                    AttackPackVersionRow.imported_at.desc(),
                    AttackPackVersionRow.attack_version.desc(),
                )
            )
            .scalars()
            .all()
        )
        return [_metadata(row) for row in rows]

    def _get_row(self, session: Session, attack_version: str | None = None) -> AttackPackVersionRow:
        requested = _requires_version(attack_version)
        if requested is None:
            row = self.get_active_row(session)
            if row is None:
                raise NotFoundError(
                    "no ATT&CK data pack is active",
                    {"reason": "attack_pack_not_found"},
                )
            return row
        row = session.get(AttackPackVersionRow, requested)
        if row is None:
            raise NotFoundError(
                f"ATT&CK data pack not found: {requested}",
                {"reason": "attack_pack_not_found", "attack_version": requested},
            )
        return row

    def get_version_metadata(
        self, session: Session, *, attack_version: str | None = None
    ) -> dict[str, Any]:
        return _metadata(self._get_row(session, attack_version))

    def get_pack(self, session: Session, *, attack_version: str | None = None) -> dict[str, Any]:
        row = self._get_row(session, attack_version)
        return {
            **_metadata(row),
            "tactics": copy.deepcopy(row.tactics),
            "techniques": copy.deepcopy(row.techniques),
        }

    # ------------------------------------------------------------ library queries

    def list_tactics(
        self, session: Session, *, attack_version: str | None = None
    ) -> list[dict[str, Any]]:
        row = self._get_row(session, attack_version)
        counts: dict[str, int] = {}
        for technique in row.techniques:
            for tactic in technique.get("tactics", []):
                counts[str(tactic)] = counts.get(str(tactic), 0) + 1
        return [
            {
                **copy.deepcopy(tactic),
                "attack_version": row.attack_version,
                "technique_count": counts.get(str(tactic.get("shortname")), 0),
            }
            for tactic in row.tactics
        ]

    def _find_technique(self, row: AttackPackVersionRow, attack_id: str) -> dict[str, Any]:
        normalized = attack_id.strip()
        for technique in row.techniques:
            if technique.get("attack_id") == normalized:
                return technique
        raise NotFoundError(
            f"unknown ATT&CK technique {normalized!r} in {row.attack_version}",
            {
                "reason": "technique_unknown",
                "attack_id": normalized,
                "attack_version": row.attack_version,
            },
        )

    def get_technique(
        self,
        session: Session,
        *,
        attack_id: str,
        tactic: str | None = None,
        attack_version: str | None = None,
    ) -> dict[str, Any]:
        row = self._get_row(session, attack_version)
        technique = copy.deepcopy(self._find_technique(row, attack_id))
        if tactic is not None:
            requested_tactic = tactic.strip()
            if requested_tactic not in technique.get("tactics", []):
                raise NotFoundError(
                    f"technique {technique['attack_id']} is not mapped to "
                    f"tactic {requested_tactic!r}",
                    {
                        "reason": "tactic_unknown",
                        "attack_id": technique["attack_id"],
                        "tactic": requested_tactic,
                        "attack_version": row.attack_version,
                    },
                )
        return technique

    def technique_exists(
        self,
        session: Session,
        *,
        attack_id: str,
        tactic: str | None = None,
        attack_version: str | None = None,
    ) -> bool:
        try:
            self.get_technique(
                session, attack_id=attack_id, tactic=tactic, attack_version=attack_version
            )
        except NotFoundError:
            return False
        return True

    def list_techniques(
        self,
        session: Session,
        *,
        tactic: str | None = None,
        platform: str | None = None,
        tool_id: str | None = None,
        attack_version: str | None = None,
    ) -> list[dict[str, Any]]:
        row = self._get_row(session, attack_version)
        results: list[dict[str, Any]] = []
        for technique in row.techniques:
            if tactic is not None and tactic.strip() not in technique.get("tactics", []):
                continue
            if platform is not None and platform.strip() not in technique.get("platforms", []):
                continue
            if tool_id is not None and tool_id.strip() not in technique.get("tool_mapping", []):
                continue
            results.append(copy.deepcopy(technique))
        return sorted(results, key=lambda item: str(item.get("attack_id", "")))

    def preconditions(
        self,
        session: Session,
        *,
        attack_id: str,
        attack_version: str | None = None,
    ) -> list[dict[str, Any]]:
        row = self._get_row(session, attack_version)
        technique = self._find_technique(row, attack_id)
        return copy.deepcopy(list(technique.get("preconditions", [])))

    def tool_mapping(
        self,
        session: Session,
        *,
        attack_id: str,
        attack_version: str | None = None,
    ) -> list[str]:
        row = self._get_row(session, attack_version)
        technique = self._find_technique(row, attack_id)
        return [str(item) for item in technique.get("tool_mapping", [])]

    def risk_hints(
        self,
        session: Session,
        *,
        attack_id: str,
        attack_version: str | None = None,
    ) -> list[str]:
        row = self._get_row(session, attack_version)
        technique = self._find_technique(row, attack_id)
        return [str(item) for item in technique.get("risk_hints", [])]

    def config_snapshot(
        self,
        session: Session,
        *,
        tool_catalog: ToolCatalog,
        tool_allowlist: list[str] | tuple[str, ...],
    ) -> dict[str, Any]:
        """Read-only knowledge view for GET /config (#66) without secrets."""

        active = self.get_active_metadata(session)
        return {
            "active_attack_version": active["attack_version"] if active is not None else None,
            "active_attack_pack": active,
            "attack_versions": self.list_versions(session),
            "tool_catalog": tool_catalog.to_dicts(),
            "tool_allowlist": list(tool_allowlist),
        }
