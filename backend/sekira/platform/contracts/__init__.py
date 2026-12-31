"""Loader and validation helpers for the shared JSON Schema contracts."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator

CONTRACTS_DIR = Path(__file__).resolve().parents[4] / "contracts"
SCHEMA_PATH = CONTRACTS_DIR / "schemas" / "sekira.schema.json"


@lru_cache(maxsize=1)
def load_schema() -> dict[str, Any]:
    with SCHEMA_PATH.open(encoding="utf-8") as handle:
        return cast(dict[str, Any], json.load(handle))


@lru_cache(maxsize=1)
def validator() -> Draft202012Validator:
    schema = load_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_definition(definition: str, instance: Any) -> None:
    """Validate an instance against a named definition in the root schema."""

    schema = load_schema()
    definitions = schema.get("$defs", {})
    if definition not in definitions:
        raise KeyError(f"Unknown contract definition: {definition}")
    ref_schema = {
        "$schema": schema["$schema"],
        "$defs": definitions,
        "$ref": f"#/$defs/{definition}",
    }
    Draft202012Validator(ref_schema).validate(instance)
