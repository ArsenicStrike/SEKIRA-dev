"""Domain murni mission: state machine + scope validator (issue #27).

No framework/DB imports. Deterministic, testable without Docker/LLM.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sekira.platform.contracts.errors import (
    BudgetExceededError,
    InvalidRequestError,
    ScopeViolation,
    StateConflictError,
)

# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------

TERMINAL_STATES = frozenset({"COMPLETED", "FAILED", "ABORTED"})

_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "DRAFT": frozenset({"SCOPED"}),
    "SCOPED": frozenset({"RUNNING", "ABORTING"}),
    "RUNNING": frozenset(
        {
            "PAUSED",
            "WAITING_APPROVAL",
            "STUCK",
            "ABORTING",
            "COMPLETED",
            "FAILED",
        }
    ),
    "WAITING_APPROVAL": frozenset({"RUNNING", "PAUSED", "ABORTING"}),
    "PAUSED": frozenset({"RUNNING", "ABORTING"}),
    "STUCK": frozenset({"RUNNING", "ABORTING"}),
    "ABORTING": frozenset({"ABORTED"}),
    "COMPLETED": frozenset(),
    "FAILED": frozenset(),
    "ABORTED": frozenset(),
}

_ALL_STATES = frozenset(_ALLOWED_TRANSITIONS)


class MissionState:
    """Pure mission state machine. Raises StateConflictError on illegal moves."""

    @staticmethod
    def transition(current: str, target: str) -> str:
        if current not in _ALLOWED_TRANSITIONS:
            raise StateConflictError(f"unknown state: {current}")
        if target not in _ALLOWED_TRANSITIONS.get(current, frozenset()):
            raise StateConflictError(f"illegal transition: {current} → {target}")
        return target

    @staticmethod
    def is_terminal(state: str) -> bool:
        return state in TERMINAL_STATES

    @staticmethod
    def all_states() -> frozenset[str]:
        return _ALL_STATES


# ---------------------------------------------------------------------------
# Scope validator (pure, fail-closed, deny-by-default)
# ---------------------------------------------------------------------------

_VALID_TARGET_TYPES = frozenset({"domain", "ip", "cidr", "url", "identity"})


@dataclass(frozen=True)
class ScopeRuleInput:
    kind: str
    target_type: str
    value: str
    ports: list[int] | None = None
    time_window: dict[str, Any] | None = None
    rate_limit: str | None = None


def _as_rule(raw: Any) -> ScopeRuleInput:
    """Accept dict (from API) or ScopeRuleInput."""
    if isinstance(raw, ScopeRuleInput):
        return raw
    if not isinstance(raw, dict):
        raise ScopeViolation(f"scope rule must be a dict, got {type(raw).__name__}")
    rule = ScopeRuleInput(
        kind=raw.get("kind", ""),
        target_type=raw.get("target_type", ""),
        value=raw.get("value", ""),
        ports=raw.get("ports"),
        time_window=raw.get("time_window"),
        rate_limit=raw.get("rate_limit"),
    )
    return rule


class ScopeValidator:
    """Pure scope validator: deny-by-default, deny beats allow, fail-closed."""

    @staticmethod
    def validate_rules(rules: list[Any]) -> None:
        """Raise ScopeViolation if rule set is invalid. Fail-closed: unknown
        target_type, port out of range, bad rate-limit pattern, or an
        allow/deny conflict on the same target+type are all rejected."""
        if not rules:
            raise ScopeViolation("scope must contain at least one allow rule")

        parsed = [_as_rule(r) for r in rules]
        for rule in parsed:
            if rule.kind not in ("allow", "deny"):
                raise ScopeViolation(f"unknown rule kind: {rule.kind!r}")
            if rule.target_type not in _VALID_TARGET_TYPES:
                raise ScopeViolation(f"unknown target_type: {rule.target_type!r}")
            if not rule.value:
                raise ScopeViolation("scope rule value must be non-empty")
            if rule.ports:
                for port in rule.ports:
                    if not (1 <= port <= 65535):
                        raise ScopeViolation(f"port out of range: {port}")
            if rule.rate_limit:
                import re

                if not re.fullmatch(r"[1-9][0-9]*/(s|m|h)", rule.rate_limit):
                    raise ScopeViolation(f"invalid rate_limit: {rule.rate_limit!r}")
            if rule.time_window is not None and not isinstance(rule.time_window, dict):
                raise ScopeViolation("time_window must be an object")

        # deny beats allow: same (target_type, value) in both kinds is a
        # contradictory rule set and must fail fail-closed.
        seen: dict[tuple[str, str], list[str]] = {}
        for rule in parsed:
            seen.setdefault((rule.target_type, rule.value), []).append(rule.kind)
        for (target_type, value), kinds in seen.items():
            if "allow" in kinds and "deny" in kinds:
                raise ScopeViolation(
                    f"conflicting allow/deny rules for {target_type}={value!r}; "
                    "deny wins, so this target is out of scope — remove the allow"
                )

    @staticmethod
    def is_in_scope(rules: list[Any], target_type: str, value: str) -> bool:
        """Deny-by-default: only returns True for an explicit allow with no
        matching deny on the same target+type."""
        parsed = [_as_rule(r) for r in rules]
        allow = False
        for rule in parsed:
            if rule.target_type != target_type or rule.value != value:
                continue
            if rule.kind == "allow":
                allow = True
            elif rule.kind == "deny":
                return False  # deny always wins
        return allow

    @staticmethod
    def objective_is_evaluable(objective: Any) -> bool:
        """Fail-fast: objective with empty title or missing/unknown
        exit_condition.kind → not evaluable → mission cannot reach SCOPED."""
        if not isinstance(objective, dict):
            return False
        title = (objective.get("title") or "").strip()
        if not title:
            return False
        exit_condition = objective.get("exit_condition")
        if not isinstance(exit_condition, dict):
            return False
        return exit_condition.get("kind") in ("fact", "evidence")


# ---------------------------------------------------------------------------
# Scope proposal / approval state machine (issue #32)
# ---------------------------------------------------------------------------

_PROPOSAL_TRANSITIONS: dict[str, frozenset[str]] = {
    "PENDING": frozenset({"APPROVED", "REJECTED", "EXPIRED", "INVALIDATED"}),
    "APPROVED": frozenset(),
    "REJECTED": frozenset(),
    "EXPIRED": frozenset(),
    "INVALIDATED": frozenset(),
}

_APPROVAL_TRANSITIONS: dict[str, frozenset[str]] = {
    "PENDING": frozenset({"DECIDED", "EXPIRED", "INVALIDATED"}),
    "DECIDED": frozenset(),
    "EXPIRED": frozenset(),
    "INVALIDATED": frozenset(),
}


class ProposalState:
    """Pure scope proposal state machine (issue #32)."""

    @staticmethod
    def transition(current: str, target: str) -> str:
        if current not in _PROPOSAL_TRANSITIONS:
            raise StateConflictError(f"unknown proposal state: {current}")
        if target not in _PROPOSAL_TRANSITIONS.get(current, frozenset()):
            raise StateConflictError(f"illegal proposal transition: {current} → {target}")
        return target


class ApprovalState:
    """Pure approval state machine (issue #32)."""

    @staticmethod
    def transition(current: str, target: str) -> str:
        if current not in _APPROVAL_TRANSITIONS:
            raise StateConflictError(f"unknown approval state: {current}")
        if target not in _APPROVAL_TRANSITIONS.get(current, frozenset()):
            raise StateConflictError(f"illegal approval transition: {current} → {target}")
        return target


# ---------------------------------------------------------------------------
# Guidance validation (issue #34)
# ---------------------------------------------------------------------------

_GUIDANCE_CONTENT_KEYS = frozenset(
    {"summary", "hints", "constraints", "technique_ids", "objective_id"}
)
_GUIDANCE_REQUEST_KEYS = frozenset({"content", "applies_to"})
_GUIDANCE_LIST_KEYS = ("hints", "constraints", "technique_ids")


def _string_list(value: Any, field: str, *, required: bool = False) -> list[str]:
    if value is None:
        if required:
            raise InvalidRequestError(f"guidance {field} is required")
        return []
    if not isinstance(value, list):
        raise InvalidRequestError(f"guidance {field} must be a list of strings")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise InvalidRequestError(f"guidance {field} items must be non-empty strings")
        out.append(item.strip())
    return out


class GuidanceValidator:
    """Pure structural validation for structured Leader guidance."""

    @staticmethod
    def validate(body: Any) -> tuple[dict[str, Any], list[str]]:
        if not isinstance(body, dict):
            raise InvalidRequestError("guidance body must be an object")
        unknown = set(body) - _GUIDANCE_REQUEST_KEYS
        if unknown:
            raise InvalidRequestError(f"unknown guidance fields: {sorted(unknown)}")
        content = body.get("content")
        if not isinstance(content, dict):
            raise InvalidRequestError("guidance content must be an object")
        unknown_content = set(content) - _GUIDANCE_CONTENT_KEYS
        if unknown_content:
            raise InvalidRequestError(f"unknown guidance content fields: {sorted(unknown_content)}")
        summary = content.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            raise InvalidRequestError("guidance content.summary must be a non-empty string")
        if len(summary) > 2000:
            raise InvalidRequestError("guidance content.summary exceeds 2000 characters")
        normalized: dict[str, Any] = {"summary": summary.strip()}
        for key in _GUIDANCE_LIST_KEYS:
            if key in content:
                normalized[key] = _string_list(content[key], f"content.{key}")
        objective_id = content.get("objective_id")
        if objective_id is not None:
            if not isinstance(objective_id, str) or not objective_id.strip():
                raise InvalidRequestError("guidance content.objective_id must be a string or null")
            normalized["objective_id"] = objective_id.strip()
        applies_to = _string_list(body.get("applies_to"), "applies_to")
        return normalized, applies_to


# ---------------------------------------------------------------------------
# Budget ledger validation (issue #34)
# ---------------------------------------------------------------------------

BUDGET_LIMIT_DEFAULTS: dict[str, int] = {
    "max_turns": 100,
    "max_time_seconds": 86_400,
    "max_tokens": 1_000_000,
    "max_actions": 1_000,
    "max_sandboxes": 10,
    "max_parallel": 4,
}
BUDGET_USAGE_KEYS = ("turns", "time_seconds", "tokens", "actions", "sandboxes")
_LIMIT_TO_USAGE = {
    "max_turns": "turns",
    "max_time_seconds": "time_seconds",
    "max_tokens": "tokens",
    "max_actions": "actions",
    "max_sandboxes": "sandboxes",
}


class BudgetValidator:
    """Pure budget ledger checks: limits, non-negative deltas, capacity."""

    @staticmethod
    def normalize_limits(raw: Any) -> dict[str, int]:
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise InvalidRequestError("budget must be an object")
        unknown = set(raw) - set(BUDGET_LIMIT_DEFAULTS)
        if unknown:
            raise InvalidRequestError(f"unknown budget limit fields: {sorted(unknown)}")
        limits = dict(BUDGET_LIMIT_DEFAULTS)
        for key, value in raw.items():
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise InvalidRequestError(f"budget {key} must be a positive integer")
            if key == "max_parallel" and value > 32:
                raise InvalidRequestError("budget max_parallel must be <= 32")
            limits[key] = value
        return limits

    @staticmethod
    def validate_delta(raw: Any) -> dict[str, int]:
        if not isinstance(raw, dict):
            raise InvalidRequestError("budget usage must be an object")
        unknown = set(raw) - set(BUDGET_USAGE_KEYS)
        if unknown:
            raise InvalidRequestError(f"unknown budget usage fields: {sorted(unknown)}")
        delta: dict[str, int] = {key: 0 for key in BUDGET_USAGE_KEYS}
        for key, value in raw.items():
            if isinstance(value, bool) or not isinstance(value, int):
                raise InvalidRequestError(f"budget usage {key} must be an integer")
            if value < 0:
                raise InvalidRequestError(f"budget usage {key} cannot be negative")
            delta[key] = value
        return delta

    @staticmethod
    def zero_usage() -> dict[str, int]:
        return {key: 0 for key in BUDGET_USAGE_KEYS}

    @staticmethod
    def add_usage(used: dict[str, int], delta: dict[str, int]) -> dict[str, int]:
        return {key: int(used.get(key, 0)) + delta.get(key, 0) for key in BUDGET_USAGE_KEYS}

    @staticmethod
    def remaining(limits: dict[str, int], used: dict[str, int]) -> dict[str, int]:
        return {
            usage_key: int(limits[limit_key]) - int(used.get(usage_key, 0))
            for limit_key, usage_key in _LIMIT_TO_USAGE.items()
        }

    @staticmethod
    def stop_reasons(limits: dict[str, int], used: dict[str, int]) -> list[str]:
        reasons: list[str] = []
        for limit_key, usage_key in _LIMIT_TO_USAGE.items():
            if int(used.get(usage_key, 0)) >= int(limits[limit_key]):
                reasons.append(f"{usage_key}_exhausted")
        return reasons

    @staticmethod
    def check_capacity(
        limits: dict[str, int], used: dict[str, int], delta: dict[str, int]
    ) -> dict[str, int]:
        new_used = BudgetValidator.add_usage(used, delta)
        exceeded = [
            usage_key
            for limit_key, usage_key in _LIMIT_TO_USAGE.items()
            if new_used[usage_key] > int(limits[limit_key])
        ]
        if exceeded:
            raise BudgetExceededError(
                f"budget exceeded: {', '.join(exceeded)}",
                {"exceeded": exceeded},
            )
        return new_used
