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
    ],
)
def test_examples_validate(definition: str, filename: str) -> None:
    validate_definition(definition, load_example(filename))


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
