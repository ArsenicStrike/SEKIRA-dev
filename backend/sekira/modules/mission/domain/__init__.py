"""Domain murni mission: state machine + scope validator (issue #27).

No framework/DB imports. Deterministic, testable without Docker/LLM.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sekira.platform.contracts.errors import ScopeViolation, StateConflictError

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
    "WAITING_APPROVAL": frozenset({"RUNNING", "ABORTING"}),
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
            raise StateConflictError(
                f"illegal proposal transition: {current} → {target}"
            )
        return target


class ApprovalState:
    """Pure approval state machine (issue #32)."""

    @staticmethod
    def transition(current: str, target: str) -> str:
        if current not in _APPROVAL_TRANSITIONS:
            raise StateConflictError(f"unknown approval state: {current}")
        if target not in _APPROVAL_TRANSITIONS.get(current, frozenset()):
            raise StateConflictError(
                f"illegal approval transition: {current} → {target}"
            )
        return target
