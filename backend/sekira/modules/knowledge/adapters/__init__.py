"""Knowledge adapters: local validated tool catalog loader (issue #37)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from sekira.modules.knowledge.domain import ToolCatalog
from sekira.platform.contracts.errors import InvalidRequestError

_TOOL_CATALOG_PATH = Path(__file__).resolve().parents[1] / "data" / "tool_catalog.json"


def load_tool_catalog(path: Path | None = None) -> ToolCatalog:
    """Load and validate the tool catalog file; raises on any invalid entry."""

    catalog_path = path or _TOOL_CATALOG_PATH
    try:
        raw: Any = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InvalidRequestError(
            "tool catalog cannot be loaded",
            {"reason": "tool_catalog_invalid", "error": str(exc)},
        ) from exc
    return ToolCatalog.from_mapping(raw)


@lru_cache(maxsize=1)
def load_default_tool_catalog() -> ToolCatalog:
    return load_tool_catalog()
