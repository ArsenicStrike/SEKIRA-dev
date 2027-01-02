"""Tests for issue #37: versioned ATT&CK data packs + tool catalog."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from sekira.app.config import Settings
from sekira.app.main import create_app
from sekira.modules.knowledge import (
    KnowledgeService,
    compute_pack_checksum,
    load_default_tool_catalog,
    load_tool_catalog,
    parse_attack_pack,
    validate_catalog_techniques,
    validate_tool_allowlist,
)
from sekira.modules.knowledge.domain import ToolCatalog
from sekira.platform.contracts import validate_definition
from sekira.platform.contracts.errors import (
    InvalidRequestError,
    NotFoundError,
    StateConflictError,
)
from sekira.platform.persistence.db import Database
from sekira.platform.persistence.knowledge_models import AttackPackVersionRow
from sekira.platform.persistence.models import EventRow

FIXTURE = Path(__file__).parent / "fixtures" / "attack_pack_v20.json"


def _pack() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _stix_pack() -> dict[str, Any]:
    return {
        "type": "bundle",
        "id": "bundle--sekira-test",
        "spec_version": "2.1",
        "attack_version": "v20",
        "name": "STIX fixture",
        "objects": [
            {
                "type": "x-mitre-tactic",
                "name": "Discovery",
                "x_mitre_shortname": "discovery",
                "external_references": [{"source_name": "mitre-attack", "external_id": "TA0007"}],
            },
            {
                "type": "attack-pattern",
                "name": "Network Service Discovery",
                "description": "Enumerate services.",
                "kill_chain_phases": [
                    {
                        "kill_chain_name": "mitre-attack",
                        "phase_name": "discovery",
                    }
                ],
                "x_mitre_platforms": ["Network"],
                "x_sekira_preconditions": ["target_network_reachable"],
                "x_sekira_tool_mapping": ["nmap"],
                "x_sekira_risk_hints": ["scan_noise"],
                "external_references": [{"source_name": "mitre-attack", "external_id": "T1046"}],
            },
        ],
    }


def test_parse_native_pack_builds_typed_library() -> None:
    pack = parse_attack_pack(FIXTURE, expected_checksum=compute_pack_checksum(FIXTURE))

    assert pack.attack_version == "v20"
    assert pack.schema_version == 1
    assert pack.source_format == "json"
    assert len(pack.tactics) == 6
    assert len(pack.techniques) == 7
    assert pack.checksum.startswith("sha256:")
    assert pack.metadata()["technique_count"] == 7

    technique = pack.get_technique("T1190")
    assert technique is not None
    assert technique.name == "Exploit Public-Facing Application"
    assert technique.tactics == ("initial-access",)
    assert technique.tool_mapping == ("nuclei",)
    assert technique.risk_hints == ("service_disruption",)
    assert technique.preconditions[0]["predicate"] == "service_exposed"
    assert technique.to_dict(attack_version="v20")["attack_version"] == "v20"


def test_pack_checksum_is_stable_and_mismatch_rejected() -> None:
    payload = _pack()
    checksum = compute_pack_checksum(payload)
    reordered = json.dumps(payload, indent=4)
    assert compute_pack_checksum(reordered) == checksum
    assert parse_attack_pack(payload, expected_checksum=checksum).checksum == checksum

    with pytest.raises(InvalidRequestError) as exc_info:
        parse_attack_pack(payload, expected_checksum="sha256:" + "0" * 64)
    assert exc_info.value.details["reason"] == "attack_pack_checksum_mismatch"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update({"schema_version": 2}),
        lambda p: p.update({"attack_version": "20"}),
        lambda p: p.update({"tactics": []}),
        lambda p: p["techniques"][0].update({"attack_id": "X123"}),
        lambda p: p["techniques"][0].update({"tactics": ["unknown-tactic"]}),
        lambda p: p["techniques"].append(copy.deepcopy(p["techniques"][0])),
        lambda p: p["techniques"][0].update({"platforms": []}),
    ],
)
def test_parse_rejects_invalid_pack_schema(mutate: Any) -> None:
    payload = _pack()
    mutate(payload)
    with pytest.raises(InvalidRequestError) as exc_info:
        parse_attack_pack(payload)
    assert exc_info.value.details["reason"] == "attack_pack_invalid"


def test_parse_stix_pack_and_reject_unknown_tactic() -> None:
    pack = parse_attack_pack(_stix_pack())
    assert pack.source_format == "stix"
    assert pack.tactics[0].shortname == "discovery"
    technique = pack.get_technique("T1046")
    assert technique is not None
    assert technique.tactics == ("discovery",)
    assert technique.tool_mapping == ("nmap",)

    bad = _stix_pack()
    bad["objects"][1]["kill_chain_phases"][0]["phase_name"] = "not-a-tactic"
    with pytest.raises(InvalidRequestError) as exc_info:
        parse_attack_pack(bad)
    assert exc_info.value.details["reason"] == "attack_pack_invalid"


def test_tool_catalog_validates_allowlist_and_entries(tmp_path: Path) -> None:
    catalog = load_default_tool_catalog()
    assert load_tool_catalog() == catalog
    assert {"nmap", "nuclei", "interactive_shell", "browser", "artifact_query"} <= catalog.ids
    assert validate_tool_allowlist(["nmap", "browser"], catalog) == ("nmap", "browser")
    assert validate_tool_allowlist([], catalog) == ()

    with pytest.raises(InvalidRequestError) as exc_info:
        validate_tool_allowlist(["nmap", "not_a_tool"], catalog)
    assert exc_info.value.details["reason"] == "tool_allowlist_invalid"
    assert exc_info.value.details["unknown_tools"] == ["not_a_tool"]

    with pytest.raises(InvalidRequestError) as exc_info:
        validate_tool_allowlist(["nmap", "nmap"], catalog)
    assert exc_info.value.details["duplicates"] == ["nmap"]

    bad_catalog = {
        "schema_version": 1,
        "tools": [
            {
                "tool_id": "bad_kind",
                "name": "Bad",
                "kind": "teleport",
                "risk_class": "low",
                "capabilities": [],
                "attack_techniques": [],
            }
        ],
    }
    with pytest.raises(InvalidRequestError) as exc_info:
        ToolCatalog.from_mapping(bad_catalog)
    assert exc_info.value.details["reason"] == "tool_catalog_invalid"

    invalid_file = tmp_path / "catalog.json"
    invalid_file.write_text("{not json", encoding="utf-8")
    with pytest.raises(InvalidRequestError):
        load_tool_catalog(invalid_file)


def test_catalog_requires_known_attack_techniques() -> None:
    pack = parse_attack_pack(FIXTURE)
    catalog = load_default_tool_catalog()
    validate_catalog_techniques(catalog, pack)

    payload = _pack()
    payload["techniques"] = [
        technique for technique in payload["techniques"] if technique["attack_id"] != "T1005"
    ]
    smaller = parse_attack_pack(payload, attack_version="v20")
    with pytest.raises(InvalidRequestError) as exc_info:
        validate_catalog_techniques(catalog, smaller)
    assert exc_info.value.details["reason"] == "tool_catalog_unknown_technique"
    assert exc_info.value.details["missing"]["artifact_query"] == ["T1005"]


def test_import_is_idempotent_and_rejects_version_conflict(database: Database) -> None:
    service = KnowledgeService()
    expected_checksum = compute_pack_checksum(FIXTURE)
    with database.transaction() as session:
        first = service.import_pack(
            session,
            source=FIXTURE,
            expected_checksum=expected_checksum,
            imported_by="test",
            imported_at=datetime(2027, 1, 2, tzinfo=UTC),
        )
        assert first["created"] is True
        assert first["attack_version"] == "v20"
        assert first["checksum"] == expected_checksum
        assert first["imported_by"] == "test"

    with database.transaction() as session:
        second = service.import_pack(
            session,
            source=FIXTURE,
            expected_checksum=expected_checksum,
            imported_by="someone-else",
        )
        assert second["created"] is False
        assert second["imported_at"] == first["imported_at"]
        assert service.get_active_version(session) == "v20"
        assert len(service.list_versions(session)) == 1

    changed = _pack()
    changed["name"] = "ATT&CK v20 changed"
    with pytest.raises(StateConflictError) as exc_info, database.transaction() as session:
        service.import_pack(session, source=changed)
    assert exc_info.value.details["reason"] == "attack_pack_version_conflict"


def test_imported_pack_is_read_only_in_database(database: Database) -> None:
    service = KnowledgeService()
    with database.transaction() as session:
        service.import_pack(
            session, source=FIXTURE, expected_checksum=compute_pack_checksum(FIXTURE)
        )

    with pytest.raises(DBAPIError), database.engine.begin() as connection:
        connection.execute(
            text("UPDATE attack_pack_versions SET name = 'tampered' WHERE attack_version = 'v20'")
        )
    with pytest.raises(DBAPIError), database.engine.begin() as connection:
        connection.execute(text("DELETE FROM attack_pack_versions WHERE attack_version = 'v20'"))

    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(AttackPackVersionRow)) == 1
        assert session.get(AttackPackVersionRow, "v20").name == "ATT&CK v20 test fixture"


def test_knowledge_queries_cover_techniques_tactics_and_hints(database: Database) -> None:
    service = KnowledgeService()
    with database.transaction() as session:
        service.import_pack(
            session, source=FIXTURE, expected_checksum=compute_pack_checksum(FIXTURE)
        )

    with database.session() as session:
        tactics = service.list_tactics(session)
        counts = {item["shortname"]: item["technique_count"] for item in tactics}
        assert counts["reconnaissance"] == 2
        assert counts["initial-access"] == 1

        discovery = service.list_techniques(session, tactic="discovery")
        assert [item["attack_id"] for item in discovery] == ["T1046"]

        by_tool = service.list_techniques(session, tool_id="nuclei")
        assert [item["attack_id"] for item in by_tool] == [
            "T1046",
            "T1190",
            "T1595.002",
        ]

        by_platform = service.list_techniques(session, platform="Windows")
        assert [item["attack_id"] for item in by_platform] == ["T1059", "T1190"]

        technique = service.get_technique(session, attack_id="T1190")
        assert technique["attack_version"] == "v20"
        assert technique["tactics"] == ["initial-access"]
        assert (
            service.preconditions(session, attack_id="T1190")[0]["predicate"] == "service_exposed"
        )
        assert service.tool_mapping(session, attack_id="T1190") == ["nuclei"]
        assert service.risk_hints(session, attack_id="T1190") == ["service_disruption"]
        assert service.technique_exists(session, attack_id="T1190") is True
        assert service.technique_exists(session, attack_id="T9999") is False

        with pytest.raises(NotFoundError) as exc_info:
            service.get_technique(session, attack_id="T9999")
        assert exc_info.value.details["reason"] == "technique_unknown"

        with pytest.raises(NotFoundError) as exc_info:
            service.get_technique(session, attack_id="T1190", tactic="discovery")
        assert exc_info.value.details["reason"] == "tactic_unknown"

        with pytest.raises(NotFoundError) as exc_info:
            service.list_tactics(session, attack_version="v99")
        assert exc_info.value.details["reason"] == "attack_pack_not_found"

        snapshot = service.config_snapshot(
            session,
            tool_catalog=load_default_tool_catalog(),
            tool_allowlist=("nmap", "nuclei"),
        )
        assert snapshot["active_attack_version"] == "v20"
        assert snapshot["attack_versions"][0]["checksum"] == compute_pack_checksum(FIXTURE)
        assert snapshot["tool_allowlist"] == ["nmap", "nuclei"]
        assert any(tool["tool_id"] == "nmap" for tool in snapshot["tool_catalog"])


def test_settings_require_paired_attack_pack_and_production_pack(settings: Settings) -> None:
    values = settings.model_dump()
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{**values, "attack_pack_path": FIXTURE})
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{**values, "attack_pack_checksum": "sha256:" + "a" * 64})
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{**values, "environment": "production"})


def test_app_startup_validates_tool_allowlist(settings: Settings) -> None:
    app = create_app(settings)
    assert "nmap" in app.state.tool_catalog.ids
    assert app.state.tool_allowlist == ()

    bad = settings.model_copy(update={"tool_allowlist": ["nmap", "ghost_tool"]})
    with pytest.raises(InvalidRequestError) as exc_info:
        create_app(bad)
    assert exc_info.value.details["reason"] == "tool_allowlist_invalid"


def test_app_startup_imports_pack_and_rejects_bad_checksum(
    settings: Settings, database: Database, tmp_path: Path
) -> None:
    checksum = compute_pack_checksum(FIXTURE)
    configured = settings.model_copy(
        update={
            "attack_pack_path": FIXTURE,
            "attack_pack_checksum": checksum,
            "tool_allowlist": ["nmap", "nuclei"],
        }
    )
    app = create_app(configured)
    assert app.state.tool_allowlist == ("nmap", "nuclei")
    with database.session() as session:
        assert session.get(AttackPackVersionRow, "v20").checksum == checksum
    # Re-running startup is idempotent.
    create_app(configured)
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(AttackPackVersionRow)) == 1

    bad_checksum = configured.model_copy(update={"attack_pack_checksum": "sha256:" + "0" * 64})
    with pytest.raises(InvalidRequestError) as exc_info:
        create_app(bad_checksum)
    assert exc_info.value.details["reason"] == "attack_pack_checksum_mismatch"

    invalid_pack = tmp_path / "invalid.json"
    invalid_pack.write_text(json.dumps({"attack_version": "v20"}), encoding="utf-8")
    bad_schema = configured.model_copy(
        update={
            "attack_pack_path": invalid_pack,
            "attack_pack_checksum": compute_pack_checksum(invalid_pack),
        }
    )
    with pytest.raises(InvalidRequestError) as exc_info:
        create_app(bad_schema)
    assert exc_info.value.details["reason"] == "attack_pack_invalid"

    payload = _pack()
    payload["attack_version"] = "v21"
    payload["techniques"] = [item for item in payload["techniques"] if item["attack_id"] != "T1005"]
    unknown_tech = tmp_path / "unknown_tech.json"
    unknown_tech.write_text(json.dumps(payload), encoding="utf-8")
    bad_catalog = configured.model_copy(
        update={
            "attack_pack_path": unknown_tech,
            "attack_pack_checksum": compute_pack_checksum(unknown_tech),
        }
    )
    with pytest.raises(InvalidRequestError) as exc_info:
        create_app(bad_catalog)
    assert exc_info.value.details["reason"] == "tool_catalog_unknown_technique"
    with database.session() as session:
        assert session.get(AttackPackVersionRow, "v21") is None


def test_mission_references_imported_attack_version(settings: Settings, database: Database) -> None:
    service = KnowledgeService()
    with database.transaction() as session:
        service.import_pack(
            session, source=FIXTURE, expected_checksum=compute_pack_checksum(FIXTURE)
        )

    client = TestClient(create_app(settings))
    login = client.post("/auth/session", json={"password": "correct-password"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    def body(version: str) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        return {
            "name": f"Knowledge mission {uuid4().hex[:8]}",
            "objective": {
                "objective_id": f"obj_{uuid4().hex[:12]}",
                "parent_id": None,
                "title": "Validate knowledge linkage",
                "description": None,
                "exit_condition": {
                    "kind": "fact",
                    "predicate": "has_access",
                    "args": ["internal-app"],
                },
                "status": "ACTIVE",
                "evidence_refs": [],
                "created_at": now,
                "updated_at": now,
            },
            "scope": [
                {
                    "scope_id": f"scop_{uuid4().hex[:12]}",
                    "kind": "allow",
                    "target_type": "domain",
                    "value": "lab.example.com",
                    "ports": [443],
                }
            ],
            "roe": {"authorization_statement": "authorized lab", "environment": "isolated_lab"},
            "budget": {"max_turns": 10},
            "profile": "coverage",
            "seed": 7,
            "attack_version": version,
        }

    created = client.post("/api/v1/missions", json=body("v20"), headers=headers)
    assert created.status_code == 201, created.text
    mission_id = created.json()["mission_id"]
    with database.session() as session:
        event = session.execute(
            select(EventRow).where(
                EventRow.mission_id == mission_id, EventRow.type == "mission.created"
            )
        ).scalar_one()
        assert event.payload["attack_version"] == "v20"
        validate_definition("MissionCreatedPayload", event.payload)

    unknown = client.post("/api/v1/missions", json=body("v99"), headers=headers)
    assert unknown.status_code == 400, unknown.text
    assert unknown.json()["error"]["details"]["reason"] == "attack_version_unknown"

    invalid = client.post("/api/v1/missions", json=body("20"), headers=headers)
    assert invalid.status_code == 400, invalid.text
    assert invalid.json()["error"]["details"]["reason"] == "invalid_attack_version"
