import json
import re
from pathlib import Path
from typing import Any

import pytest
from jsonschema import ValidationError

from sekira.platform.contracts import CONTRACTS_DIR, load_schema, validate_definition


def load_example(name: str) -> Any:
    with (CONTRACTS_DIR / "examples" / name).open(encoding="utf-8") as handle:
        return json.load(handle)


def test_schema_is_valid_and_loadable() -> None:
    schema = load_schema()
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert "EventEnvelope" in schema["$defs"]


@pytest.mark.parametrize(
    ("definition", "filename"),
    [
        ("ErrorEnvelope", "error.json"),
        ("EventEnvelope", "event.json"),
        ("WsServerMessage", "ws-event.json"),
        ("WsClientCommand", "ws-subscribe.json"),
        ("GraphUpdatedMessage", "graph-updated.json"),
        ("GraphFrontierResponse", "graph-frontier.json"),
        ("Verdict", "verdict-pre.json"),
        ("Verdict", "verdict-post.json"),
        ("Reward", "reward.json"),
        ("Mission", "mission.json"),
        ("MissionCreateRequest", "mission-create.json"),
        ("MissionValidateRequest", "mission-validate-request.json"),
        ("MissionStateResponse", "mission-state.json"),
        ("MissionValidateResponse", "mission-validate-response.json"),
        ("MissionLifecycleResponse", "mission-lifecycle-response.json"),
        ("KillSwitchRequest", "kill-switch-request.json"),
        ("KillSwitchResponse", "kill-switch-response.json"),
        ("MissionCreatedPayload", "event-mission-created.json"),
        ("MissionStatusChangedPayload", "event-mission-status-changed.json"),
        ("KillSwitchActivatedPayload", "event-kill-switch.json"),
        ("AuthSessionRequest", "auth-session-request.json"),
        ("AuthSessionResponse", "auth-session-response.json"),
        ("ReauthRequest", "reauth-request.json"),
        ("ReauthResponse", "reauth-response.json"),
        ("Approval", "approval.json"),
        ("ApprovalDecisionRequest", "approval-decision-request.json"),
        ("ApprovalEventPayload", "event-approval-decided.json"),
        ("GuidanceCreateRequest", "guidance-create-request.json"),
        ("Guidance", "guidance.json"),
        ("BudgetLedger", "budget-ledger.json"),
        ("GuidanceRecordedPayload", "event-guidance-recorded.json"),
        ("BudgetUpdatedPayload", "event-budget-updated.json"),
        ("ScopeResponse", "scope-response.json"),
        ("ScopeProposalListResponse", "scope-proposal-list.json"),
        ("ScopeDecisionResponse", "scope-decision-response.json"),
        ("ApprovalListResponse", "approval-list.json"),
        ("ApprovalDecisionResponse", "approval-decision-response.json"),
        ("GuidanceListResponse", "guidance-list.json"),
        ("ReauthCheckResponse", "reauth-check.json"),
    ],
)
def test_examples_validate(definition: str, filename: str) -> None:
    validate_definition(definition, load_example(filename))


def test_mission_create_rejects_unknown_fields_and_bad_scope() -> None:
    example = load_example("mission-create.json")
    example["unexpected"] = True
    with pytest.raises(ValidationError):
        validate_definition("MissionCreateRequest", example)

    example = load_example("mission-create.json")
    example["scope"][0]["target_type"] = "mainframe"
    with pytest.raises(ValidationError):
        validate_definition("MissionCreateRequest", example)


def test_kill_switch_mission_requires_mission_id() -> None:
    with pytest.raises(ValidationError):
        validate_definition("KillSwitchRequest", {"scope": "mission", "reason": "stop"})
    validate_definition("KillSwitchRequest", {"scope": "all", "reason": "stop"})


def test_mission_status_and_event_catalog_cover_lifecycle() -> None:
    schema = load_schema()
    definitions = schema["$defs"]
    assert definitions["Mission"]["properties"]["status"]["$ref"] == "#/$defs/MissionStatus"
    assert "mission.created" in definitions["EventType"]["enum"]
    assert "mission.status_changed" in definitions["EventType"]["enum"]
    assert "kill_switch.activated" in definitions["EventType"]["enum"]
    assert definitions["MissionStatusChangedPayload"]["properties"]["to"]["$ref"] == (
        "#/$defs/MissionStatus"
    )


def test_post_verdict_requires_attempt_id() -> None:
    example = load_example("verdict-post.json")
    example["attempt_id"] = None
    with pytest.raises(ValidationError):
        validate_definition("Verdict", example)


def test_unknown_command_field_rejected() -> None:
    example = load_example("ws-subscribe.json")
    example["unexpected"] = True
    with pytest.raises(ValidationError):
        validate_definition("WsClientCommand", example)


def test_id_prefixes_synchronized_with_docs(repo_root: Path) -> None:
    schema = load_schema()
    data_doc = (repo_root / "docs" / "design" / "data.md").read_text(encoding="utf-8")
    prefix_section = data_doc.split("Prefix ID:", maxsplit=1)[1].split("\n\n", maxsplit=1)[0]
    doc_prefixes = set(re.findall(r"`([a-z]+)_`", prefix_section))
    assert set(schema["$defs"]["IdPrefix"]["enum"]) == doc_prefixes


def test_canonical_enums_match_docs() -> None:
    schema = load_schema()
    definitions = schema["$defs"]
    expected = {
        "MissionStatus": [
            "DRAFT",
            "SCOPED",
            "RUNNING",
            "WAITING_APPROVAL",
            "PAUSED",
            "STUCK",
            "ABORTING",
            "COMPLETED",
            "FAILED",
            "ABORTED",
        ],
        "ObjectiveStatus": ["ACTIVE", "BLOCKED", "DONE", "ABANDONED"],
        "PlanStatus": ["active", "superseded", "discarded"],
        "IntentStatus": ["proposed", "active", "achieved", "failed", "abandoned"],
        "ActionStatus": [
            "proposed",
            "accepted",
            "rejected",
            "dispatched",
            "completed",
            "cancelled",
        ],
        "SubtaskStatus": ["pending", "running", "done", "failed", "timeout", "cancelled"],
        "TurnStatus": ["running", "completed", "failed", "cancelled"],
        "AttemptStatus": ["RUNNING", "COMPLETED", "FAILED", "TIMEOUT", "CANCELLED", "UNKNOWN"],
        "SessionStatus": ["ALIVE", "SUSPENDED", "LOST", "REVOKED", "CLOSED"],
        "SandboxStatus": [
            "REQUESTED",
            "PROVISIONING",
            "READY",
            "RUNNING",
            "FAILED",
            "DESTROYED",
        ],
        "VerdictPre": ["PASS", "REJECT", "REQUIRE_APPROVAL"],
        "VerdictPost": ["PASS", "UNKNOWN", "REJECT"],
        "ApprovalStatus": ["PENDING", "DECIDED", "EXPIRED", "INVALIDATED"],
        "ApprovalDecision": ["approve", "deny"],
        "ScopeProposalStatus": ["PENDING", "APPROVED", "REJECTED", "EXPIRED", "INVALIDATED"],
        "ObservationStatus": ["INLINE", "SPILLED", "UNPARSED"],
        "FactStatus": ["observed", "verified", "disproven", "stale"],
        "GraphStatus": ["hypothesized", "observed", "verified", "disproven", "stale"],
        "TechniqueInstanceStatus": ["observed", "verified", "disproven", "stale"],
        "HypothesisStatus": ["proposed", "tested", "confirmed", "refuted"],
        "FindingStatus": ["CANDIDATE", "VERIFIED"],
        "ScopeStatus": ["in_scope", "denied", "unknown"],
        "AssetKind": ["host", "service", "endpoint", "identity", "credential", "process", "url"],
        "AssetRelationType": [
            "HOSTS",
            "EXPOSES",
            "REACHABLE_TO",
            "AUTHENTICATES_TO",
            "TRUSTS",
            "CONTROLS",
            "DEPENDS_ON",
            "DERIVED_FROM",
        ],
        "RelationSourceType": ["evidence", "import", "hypothesis"],
        "EvidenceSupport": ["supports", "refutes", "neutral"],
        "ApprovalSubjectType": ["action", "scope_proposal"],
    }
    for name, values in expected.items():
        assert definitions[name]["enum"] == values


def test_event_catalog_synchronized_with_docs(repo_root: Path) -> None:
    schema = load_schema()
    schema_events = set(schema["$defs"]["EventType"]["enum"])

    data_doc = (repo_root / "docs" / "design" / "data.md").read_text(encoding="utf-8")
    section = data_doc.split("| Event penting (katalog kanonik)", maxsplit=1)[1]
    section = section.split("## 5.", maxsplit=1)[0]
    doc_events: set[str] = set()
    for line in section.splitlines():
        if line.startswith("|") and "`" in line and not line.startswith("| Event penting"):
            doc_events.update(re.findall(r"`([a-z_]+\.[a-z_.]+)`", line))
    assert schema_events == doc_events
