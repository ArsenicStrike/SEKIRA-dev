"""Pure knowledge domain: ATT&CK data packs and tool catalog validation (issue #37).

No framework/DB/LLM imports. ATT&CK content is supplied by versioned data packs
(STIX or native JSON); nothing about technique catalogs is hardcoded here.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sekira.platform.contracts.errors import InvalidRequestError

ATTACK_VERSION_RE = re.compile(r"^v[0-9]+(?:\.[0-9]+)?$")
ATTACK_ID_RE = re.compile(r"^T[0-9]{4}(?:\.[0-9]{3})?$")
TACTIC_ID_RE = re.compile(r"^TA[0-9]{4}$")
TACTIC_SHORTNAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
TOOL_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
CHECKSUM_RE = re.compile(r"^sha256:[a-f0-9]{64}$")

PACK_SOURCE_FORMATS = frozenset({"json", "stix"})
TOOL_KINDS = frozenset({"interactive_shell", "oneshot", "browser", "artifact_query"})
TOOL_RISK_CLASSES = frozenset({"low", "medium", "high", "critical"})

_INVALID_PACK_REASON = "attack_pack_invalid"


def _invalid(message: str, **details: Any) -> InvalidRequestError:
    return InvalidRequestError(
        f"invalid ATT&CK data pack: {message}",
        {"reason": _INVALID_PACK_REASON, **details},
    )


def _require_mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid(f"{label} must be an object")
    return value


def _require_list(value: Any, label: str) -> list[Any]:
    if not isinstance(value, list):
        raise _invalid(f"{label} must be an array")
    return value


def _require_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _invalid(f"{label} must be a non-empty string")
    return value.strip()


def _optional_str(value: Any, label: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise _invalid(f"{label} must be a string")
    return value


def _require_int(value: Any, label: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise _invalid(f"{label} must be an integer >= {minimum}")
    return value


def _string_list(value: Any, label: str, *, required: bool = False) -> tuple[str, ...]:
    if value is None:
        if required:
            raise _invalid(f"{label} is required")
        return ()
    items = _require_list(value, label)
    normalized: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, str) or not item.strip():
            raise _invalid(f"{label}[{index}] must be a non-empty string")
        normalized.append(item.strip())
    if required and not normalized:
        raise _invalid(f"{label} must contain at least one entry")
    return tuple(normalized)


def _load_payload(source: Mapping[str, Any] | str | bytes | Path) -> dict[str, Any]:
    raw: Any
    if isinstance(source, Mapping):
        raw = source
    elif isinstance(source, (str, bytes, Path)):
        if isinstance(source, Path):
            try:
                text = source.read_text(encoding="utf-8")
            except OSError as exc:
                raise _invalid("cannot read data pack file", error=str(exc)) from exc
        else:
            try:
                text = source.decode("utf-8") if isinstance(source, bytes) else source
            except UnicodeDecodeError as exc:
                raise _invalid("data pack is not valid UTF-8") from exc
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise _invalid("data pack is not valid JSON", error=str(exc)) from exc
    else:
        raise _invalid("data pack must be a mapping, JSON string, bytes, or path")
    mapping = _require_mapping(raw, "data pack")
    try:
        canonical = json.dumps(mapping, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise _invalid("data pack must be JSON-serializable", error=str(exc)) from exc
    loaded = json.loads(canonical)
    assert isinstance(loaded, dict)
    return loaded


def compute_pack_checksum(source: Mapping[str, Any] | str | bytes | Path) -> str:
    """SHA-256 over canonical JSON of the parsed data pack (stable across whitespace)."""

    payload = _load_payload(source)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def _normalize_expected_checksum(value: str) -> str:
    candidate = value.strip().lower()
    if not candidate.startswith("sha256:"):
        candidate = f"sha256:{candidate}"
    if not CHECKSUM_RE.fullmatch(candidate):
        raise _invalid("expected_checksum must be a sha256 hex digest")
    return candidate


@dataclass(frozen=True)
class AttackTactic:
    tactic_id: str
    shortname: str
    name: str

    def to_dict(self) -> dict[str, str]:
        return {
            "tactic_id": self.tactic_id,
            "shortname": self.shortname,
            "name": self.name,
        }


@dataclass(frozen=True)
class AttackTechnique:
    attack_id: str
    name: str
    description: str
    tactics: tuple[str, ...]
    platforms: tuple[str, ...]
    preconditions: tuple[dict[str, Any], ...]
    tool_mapping: tuple[str, ...]
    risk_hints: tuple[str, ...]
    deprecated: bool = False

    def to_dict(self, *, attack_version: str) -> dict[str, Any]:
        return {
            "attack_version": attack_version,
            "attack_id": self.attack_id,
            "name": self.name,
            "description": self.description,
            "tactics": list(self.tactics),
            "platforms": list(self.platforms),
            "preconditions": [dict(item) for item in self.preconditions],
            "tool_mapping": list(self.tool_mapping),
            "risk_hints": list(self.risk_hints),
            "deprecated": self.deprecated,
        }


@dataclass(frozen=True)
class AttackPack:
    attack_version: str
    name: str
    schema_version: int
    source_format: str
    checksum: str
    tactics: tuple[AttackTactic, ...]
    techniques: tuple[AttackTechnique, ...]

    def metadata(self) -> dict[str, Any]:
        return {
            "attack_version": self.attack_version,
            "name": self.name,
            "schema_version": self.schema_version,
            "source_format": self.source_format,
            "checksum": self.checksum,
            "tactic_count": len(self.tactics),
            "technique_count": len(self.techniques),
        }

    def to_document(self) -> dict[str, Any]:
        return {
            **self.metadata(),
            "tactics": [tactic.to_dict() for tactic in self.tactics],
            "techniques": [
                tech.to_dict(attack_version=self.attack_version) for tech in self.techniques
            ],
        }

    def get_technique(self, attack_id: str) -> AttackTechnique | None:
        for technique in self.techniques:
            if technique.attack_id == attack_id:
                return technique
        return None


def _parse_tactics(raw: Any) -> tuple[AttackTactic, ...]:
    entries = _require_list(raw, "tactics")
    if not entries:
        raise _invalid("tactics must contain at least one entry")
    tactics: list[AttackTactic] = []
    seen_ids: set[str] = set()
    seen_shortnames: set[str] = set()
    for index, item in enumerate(entries):
        entry = _require_mapping(item, f"tactics[{index}]")
        tactic_id = _require_str(entry.get("tactic_id"), f"tactics[{index}].tactic_id")
        shortname = _require_str(entry.get("shortname"), f"tactics[{index}].shortname")
        name = _require_str(entry.get("name"), f"tactics[{index}].name")
        if not TACTIC_ID_RE.fullmatch(tactic_id):
            raise _invalid(f"invalid tactic_id: {tactic_id!r}")
        if not TACTIC_SHORTNAME_RE.fullmatch(shortname):
            raise _invalid(f"invalid tactic shortname: {shortname!r}")
        if tactic_id in seen_ids or shortname in seen_shortnames:
            raise _invalid(f"duplicate tactic: {tactic_id!r}/{shortname!r}")
        seen_ids.add(tactic_id)
        seen_shortnames.add(shortname)
        tactics.append(AttackTactic(tactic_id=tactic_id, shortname=shortname, name=name))
    return tuple(tactics)


def _parse_preconditions(raw: Any, label: str) -> tuple[dict[str, Any], ...]:
    if raw is None:
        return ()
    entries = _require_list(raw, label)
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(entries):
        if isinstance(item, str) and item.strip():
            normalized.append({"predicate": item.strip(), "args": []})
            continue
        entry = _require_mapping(item, f"{label}[{index}]")
        predicate = _require_str(entry.get("predicate"), f"{label}[{index}].predicate")
        args = entry.get("args", [])
        if not isinstance(args, list):
            raise _invalid(f"{label}[{index}].args must be an array")
        normalized.append({"predicate": predicate, "args": list(args)})
    return tuple(normalized)


def _parse_technique(
    item: Any,
    *,
    index: int,
    tactic_shortnames: set[str],
    tactic_ids_by_shortname: dict[str, str],
    attack_version: str,
) -> AttackTechnique:
    entry = _require_mapping(item, f"techniques[{index}]")
    attack_id = _require_str(entry.get("attack_id"), f"techniques[{index}].attack_id")
    if not ATTACK_ID_RE.fullmatch(attack_id):
        raise _invalid(f"invalid ATT&CK technique id: {attack_id!r}")
    name = _require_str(entry.get("name"), f"techniques[{index}].name")
    description = _optional_str(entry.get("description"), f"techniques[{index}].description")
    raw_tactics = _string_list(entry.get("tactics"), f"techniques[{index}].tactics", required=True)
    tactics: list[str] = []
    for tactic in raw_tactics:
        if tactic in tactic_shortnames:
            normalized = tactic
        elif tactic in tactic_ids_by_shortname.values():
            normalized = next(
                short for short, tactic_id in tactic_ids_by_shortname.items() if tactic_id == tactic
            )
        else:
            raise _invalid(
                f"technique {attack_id} references unknown tactic: {tactic!r}",
                attack_version=attack_version,
            )
        if normalized not in tactics:
            tactics.append(normalized)
    platforms = _string_list(
        entry.get("platforms"), f"techniques[{index}].platforms", required=True
    )
    preconditions = _parse_preconditions(
        entry.get("preconditions"), f"techniques[{index}].preconditions"
    )
    tool_mapping = _string_list(entry.get("tool_mapping"), f"techniques[{index}].tool_mapping")
    risk_hints = _string_list(entry.get("risk_hints"), f"techniques[{index}].risk_hints")
    deprecated_raw = entry.get("deprecated", False)
    if not isinstance(deprecated_raw, bool):
        raise _invalid(f"techniques[{index}].deprecated must be a boolean")
    return AttackTechnique(
        attack_id=attack_id,
        name=name,
        description=description,
        tactics=tuple(tactics),
        platforms=platforms,
        preconditions=preconditions,
        tool_mapping=tool_mapping,
        risk_hints=risk_hints,
        deprecated=deprecated_raw,
    )


def _parse_native_pack(
    payload: Mapping[str, Any],
    *,
    attack_version: str | None,
) -> tuple[str, str, int, tuple[AttackTactic, ...], tuple[AttackTechnique, ...]]:
    version = attack_version or payload.get("attack_version")
    if not isinstance(version, str) or not ATTACK_VERSION_RE.fullmatch(version.strip()):
        raise _invalid("attack_version is required and must match v<number>")
    version = version.strip()
    schema_version = _require_int(payload.get("schema_version"), "schema_version", minimum=1)
    if schema_version != 1:
        raise _invalid(f"unsupported schema_version: {schema_version}", attack_version=version)
    name = _require_str(payload.get("name"), "name")
    tactics = _parse_tactics(payload.get("tactics"))
    shortnames = {tactic.shortname for tactic in tactics}
    tactic_ids_by_shortname = {tactic.shortname: tactic.tactic_id for tactic in tactics}
    raw_techniques = _require_list(payload.get("techniques"), "techniques")
    if not raw_techniques:
        raise _invalid("techniques must contain at least one entry", attack_version=version)
    techniques: list[AttackTechnique] = []
    seen_attack_ids: set[str] = set()
    for index, item in enumerate(raw_techniques):
        technique = _parse_technique(
            item,
            index=index,
            tactic_shortnames=shortnames,
            tactic_ids_by_shortname=tactic_ids_by_shortname,
            attack_version=version,
        )
        if technique.attack_id in seen_attack_ids:
            raise _invalid(f"duplicate technique: {technique.attack_id!r}", attack_version=version)
        seen_attack_ids.add(technique.attack_id)
        techniques.append(technique)
    return version, name, schema_version, tactics, tuple(techniques)


def _stix_external_id(entry: Mapping[str, Any], expected_prefix: str) -> str | None:
    refs = entry.get("external_references")
    if not isinstance(refs, list):
        return None
    for ref in refs:
        if not isinstance(ref, Mapping):
            continue
        if ref.get("source_name") != "mitre-attack":
            continue
        external_id = ref.get("external_id")
        if isinstance(external_id, str) and external_id.startswith(expected_prefix):
            return external_id.strip()
    return None


def _parse_stix_pack(
    payload: Mapping[str, Any],
    *,
    attack_version: str | None,
) -> tuple[str, str, int, tuple[AttackTactic, ...], tuple[AttackTechnique, ...]]:
    if payload.get("type") != "bundle":
        raise _invalid("STIX pack must have type='bundle'")
    spec_version = payload.get("spec_version")
    if not isinstance(spec_version, str) or not spec_version.startswith("2."):
        raise _invalid("STIX pack requires spec_version 2.x")
    version = (
        attack_version or payload.get("attack_version") or payload.get("x_sekira_attack_version")
    )
    if not isinstance(version, str) or not ATTACK_VERSION_RE.fullmatch(version.strip()):
        raise _invalid("STIX pack requires attack_version or x_sekira_attack_version")
    version = version.strip()
    schema_version = payload.get("x_sekira_schema_version", 1)
    schema_version = _require_int(schema_version, "x_sekira_schema_version", minimum=1)
    if schema_version != 1:
        raise _invalid(f"unsupported schema_version: {schema_version}", attack_version=version)
    name = payload.get("name") or payload.get("x_sekira_name") or f"ATT&CK {version}"
    if not isinstance(name, str) or not name.strip():
        raise _invalid("name must be a non-empty string", attack_version=version)

    objects = _require_list(payload.get("objects"), "objects")
    tactics: list[AttackTactic] = []
    seen_tactic_ids: set[str] = set()
    seen_shortnames: set[str] = set()
    for obj in objects:
        if not isinstance(obj, Mapping) or obj.get("type") != "x-mitre-tactic":
            continue
        tactic_id = _stix_external_id(obj, "TA")
        shortname = obj.get("x_mitre_shortname")
        tactic_name = obj.get("name")
        if not tactic_id or not TACTIC_ID_RE.fullmatch(tactic_id):
            raise _invalid("STIX tactic missing mitre-attack external_id TAxxxx")
        if not isinstance(shortname, str) or not TACTIC_SHORTNAME_RE.fullmatch(shortname):
            raise _invalid(f"STIX tactic has invalid shortname: {shortname!r}")
        if not isinstance(tactic_name, str) or not tactic_name.strip():
            raise _invalid(f"STIX tactic {tactic_id} missing name")
        if tactic_id in seen_tactic_ids or shortname in seen_shortnames:
            raise _invalid(f"duplicate STIX tactic: {tactic_id!r}/{shortname!r}")
        seen_tactic_ids.add(tactic_id)
        seen_shortnames.add(shortname)
        tactics.append(
            AttackTactic(tactic_id=tactic_id, shortname=shortname, name=tactic_name.strip())
        )
    if not tactics:
        raise _invalid("STIX pack must contain at least one x-mitre-tactic")

    techniques: list[AttackTechnique] = []
    seen_attack_ids: set[str] = set()
    for obj in objects:
        if not isinstance(obj, Mapping) or obj.get("type") != "attack-pattern":
            continue
        if obj.get("revoked") is True:
            continue
        attack_id = _stix_external_id(obj, "T")
        if not attack_id or not ATTACK_ID_RE.fullmatch(attack_id):
            raise _invalid("STIX attack-pattern missing mitre-attack external_id Txxxx")
        name_value = obj.get("name")
        if not isinstance(name_value, str) or not name_value.strip():
            raise _invalid(f"STIX technique {attack_id} missing name")
        phases = obj.get("kill_chain_phases")
        if not isinstance(phases, list) or not phases:
            raise _invalid(f"STIX technique {attack_id} missing kill_chain_phases")
        tactics_for_tech: list[str] = []
        for phase in phases:
            if not isinstance(phase, Mapping):
                raise _invalid(f"STIX technique {attack_id} has invalid kill_chain_phase")
            phase_name = phase.get("phase_name")
            if not isinstance(phase_name, str) or phase_name not in seen_shortnames:
                raise _invalid(
                    f"STIX technique {attack_id} references unknown tactic: {phase_name!r}"
                )
            if phase_name not in tactics_for_tech:
                tactics_for_tech.append(phase_name)
        platforms = _string_list(
            obj.get("x_mitre_platforms"),
            f"STIX technique {attack_id} platforms",
            required=True,
        )
        preconditions = _parse_preconditions(
            obj.get("x_sekira_preconditions"), f"STIX technique {attack_id} preconditions"
        )
        tool_mapping = _string_list(
            obj.get("x_sekira_tool_mapping"), f"STIX technique {attack_id} tool_mapping"
        )
        risk_hints = _string_list(
            obj.get("x_sekira_risk_hints"), f"STIX technique {attack_id} risk_hints"
        )
        deprecated = bool(obj.get("x_mitre_deprecated", False))
        if attack_id in seen_attack_ids:
            raise _invalid(f"duplicate STIX technique: {attack_id!r}", attack_version=version)
        seen_attack_ids.add(attack_id)
        techniques.append(
            AttackTechnique(
                attack_id=attack_id,
                name=name_value.strip(),
                description=_optional_str(
                    obj.get("description"), f"STIX technique {attack_id} description"
                ),
                tactics=tuple(tactics_for_tech),
                platforms=platforms,
                preconditions=preconditions,
                tool_mapping=tool_mapping,
                risk_hints=risk_hints,
                deprecated=deprecated,
            )
        )
    if not techniques:
        raise _invalid("STIX pack must contain at least one attack-pattern", attack_version=version)
    return version, name.strip(), schema_version, tuple(tactics), tuple(techniques)


def parse_attack_pack(
    source: Mapping[str, Any] | str | bytes | Path,
    *,
    attack_version: str | None = None,
    source_format: str | None = None,
    expected_checksum: str | None = None,
) -> AttackPack:
    """Validate and normalize a versioned STIX/JSON ATT&CK data pack."""

    payload = _load_payload(source)
    inferred_format = (
        "stix"
        if payload.get("type") == "bundle" and isinstance(payload.get("objects"), list)
        else "json"
    )
    fmt = (source_format or inferred_format).strip().lower()
    if fmt not in PACK_SOURCE_FORMATS:
        raise _invalid(f"unsupported source_format: {fmt!r}")
    if fmt == "stix":
        version, name, schema_version, tactics, techniques = _parse_stix_pack(
            payload, attack_version=attack_version
        )
    else:
        version, name, schema_version, tactics, techniques = _parse_native_pack(
            payload, attack_version=attack_version
        )
    checksum = compute_pack_checksum(payload)
    if expected_checksum is not None:
        expected = _normalize_expected_checksum(expected_checksum)
        if checksum != expected:
            raise InvalidRequestError(
                "ATT&CK data pack checksum mismatch",
                {
                    "reason": "attack_pack_checksum_mismatch",
                    "expected_checksum": expected,
                    "actual_checksum": checksum,
                },
            )
    return AttackPack(
        attack_version=version,
        name=name,
        schema_version=schema_version,
        source_format=fmt,
        checksum=checksum,
        tactics=tactics,
        techniques=techniques,
    )


# ---------------------------------------------------------------------------
# Tool catalog + allowlist
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolDefinition:
    tool_id: str
    name: str
    kind: str
    risk_class: str
    description: str
    capabilities: tuple[str, ...]
    attack_techniques: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_id": self.tool_id,
            "name": self.name,
            "kind": self.kind,
            "risk_class": self.risk_class,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "attack_techniques": list(self.attack_techniques),
        }


@dataclass(frozen=True)
class ToolCatalog:
    schema_version: int
    tools: tuple[ToolDefinition, ...]

    @property
    def ids(self) -> frozenset[str]:
        return frozenset(tool.tool_id for tool in self.tools)

    def get(self, tool_id: str) -> ToolDefinition | None:
        for tool in self.tools:
            if tool.tool_id == tool_id:
                return tool
        return None

    def to_dicts(self) -> list[dict[str, Any]]:
        return [tool.to_dict() for tool in self.tools]

    @classmethod
    def from_mapping(cls, raw: Any) -> ToolCatalog:
        payload = _require_mapping(raw, "tool catalog")
        schema_version = _require_int(
            payload.get("schema_version"), "tool catalog schema_version", minimum=1
        )
        if schema_version != 1:
            raise InvalidRequestError(
                f"unsupported tool catalog schema_version: {schema_version}",
                {"reason": "tool_catalog_invalid"},
            )
        raw_tools = _require_list(payload.get("tools"), "tool catalog tools")
        if not raw_tools:
            raise InvalidRequestError(
                "tool catalog must contain at least one tool",
                {"reason": "tool_catalog_invalid"},
            )
        tools: list[ToolDefinition] = []
        seen: set[str] = set()
        for index, item in enumerate(raw_tools):
            entry = _require_mapping(item, f"tools[{index}]")
            tool_id = _require_str(entry.get("tool_id"), f"tools[{index}].tool_id")
            if not TOOL_ID_RE.fullmatch(tool_id):
                raise InvalidRequestError(
                    f"invalid tool_id: {tool_id!r}",
                    {"reason": "tool_catalog_invalid"},
                )
            if tool_id in seen:
                raise InvalidRequestError(
                    f"duplicate tool_id: {tool_id!r}",
                    {"reason": "tool_catalog_invalid"},
                )
            seen.add(tool_id)
            name = _require_str(entry.get("name"), f"tools[{index}].name")
            kind = _require_str(entry.get("kind"), f"tools[{index}].kind")
            if kind not in TOOL_KINDS:
                raise InvalidRequestError(
                    f"tool {tool_id} has unknown kind: {kind!r}",
                    {"reason": "tool_catalog_invalid"},
                )
            risk_class = _require_str(entry.get("risk_class"), f"tools[{index}].risk_class")
            if risk_class not in TOOL_RISK_CLASSES:
                raise InvalidRequestError(
                    f"tool {tool_id} has unknown risk_class: {risk_class!r}",
                    {"reason": "tool_catalog_invalid"},
                )
            description = _optional_str(entry.get("description"), f"tools[{index}].description")
            capabilities = _string_list(entry.get("capabilities"), f"tools[{index}].capabilities")
            attack_techniques = _string_list(
                entry.get("attack_techniques"), f"tools[{index}].attack_techniques"
            )
            for attack_id in attack_techniques:
                if not ATTACK_ID_RE.fullmatch(attack_id):
                    raise InvalidRequestError(
                        f"tool {tool_id} has invalid ATT&CK technique id: {attack_id!r}",
                        {"reason": "tool_catalog_invalid"},
                    )
            tools.append(
                ToolDefinition(
                    tool_id=tool_id,
                    name=name,
                    kind=kind,
                    risk_class=risk_class,
                    description=description,
                    capabilities=capabilities,
                    attack_techniques=attack_techniques,
                )
            )
        return cls(schema_version=schema_version, tools=tuple(tools))


def validate_tool_allowlist(allowlist: Sequence[str], catalog: ToolCatalog) -> tuple[str, ...]:
    """Validate the configured tool allowlist against the catalog (fail-closed)."""

    seen: set[str] = set()
    duplicates: list[str] = []
    unknown: list[str] = []
    normalized: list[str] = []
    for item in allowlist:
        if not isinstance(item, str) or not item.strip():
            raise InvalidRequestError(
                "tool allowlist entries must be non-empty strings",
                {"reason": "tool_allowlist_invalid"},
            )
        tool_id = item.strip()
        if tool_id in seen:
            duplicates.append(tool_id)
            continue
        seen.add(tool_id)
        if catalog.get(tool_id) is None:
            unknown.append(tool_id)
            continue
        normalized.append(tool_id)
    if duplicates or unknown:
        details: dict[str, Any] = {"reason": "tool_allowlist_invalid"}
        if duplicates:
            details["duplicates"] = sorted(duplicates)
        if unknown:
            details["unknown_tools"] = sorted(unknown)
        raise InvalidRequestError(
            "tool allowlist contains unknown or duplicate tools",
            details,
        )
    return tuple(normalized)


def validate_catalog_techniques(catalog: ToolCatalog, pack: AttackPack) -> None:
    """Reject a tool catalog that maps to techniques absent from the active pack."""

    known = {technique.attack_id for technique in pack.techniques}
    missing: dict[str, list[str]] = {}
    for tool in catalog.tools:
        unknown = sorted(tech for tech in tool.attack_techniques if tech not in known)
        if unknown:
            missing[tool.tool_id] = unknown
    if missing:
        raise InvalidRequestError(
            "tool catalog references unknown ATT&CK techniques",
            {
                "reason": "tool_catalog_unknown_technique",
                "attack_version": pack.attack_version,
                "missing": missing,
            },
        )
