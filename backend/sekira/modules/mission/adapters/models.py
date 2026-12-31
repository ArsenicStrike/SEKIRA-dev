"""Backward-compatible re-export: mission ORM rows live in platform/persistence.

Import from `sekira.platform.persistence.mission_models` in new code;
this module re-exports for existing callers (tests, migration).
"""

from __future__ import annotations

from sekira.platform.persistence.mission_models import MissionRow, ObjectiveRow, ScopeRuleRow

__all__ = ["MissionRow", "ObjectiveRow", "ScopeRuleRow"]
