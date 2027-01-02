"""Verifier Cascade V0–V3 as pure, deterministic functions (issue #39).

No framework/DB/LLM imports. Each layer is testable in isolation.
Fail-closed: any layer error → REJECT.
"""

from __future__ import annotations

import re
import weakref
from dataclasses import dataclass, field
from typing import Any, Protocol

# ---------------------------------------------------------------------------
# Action candidate (input to the cascade)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ActionCandidate:
    """A planned action ready for verification. Built by the planner module."""

    action_id: str
    action_type: str
    target_type: str
    target_value: str
    state_version: int
    scope_version: int
    fingerprint: str
    risk: str = "low"
    tool: str = ""
    tool_args: dict[str, Any] = field(default_factory=dict)
    args: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Verdict
# ---------------------------------------------------------------------------

_PRE_VERDICTS = frozenset({"PASS", "REJECT", "REQUIRE_APPROVAL"})


@dataclass(frozen=True)
class Verdict:
    """Outcome of a single layer or the full cascade."""

    verdict: str
    code: str
    message: str
    layer: str
    state_version: int
    retryable: bool = False
    feedback_for_planner: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    verification_id: str = ""
    phase: str = "pre"
    action_id: str = ""
    attempt_id: str | None = None
    evidence_refs: list[str] = field(default_factory=list)
    latency_ms: int = 0

    def with_identity(
        self,
        *,
        verification_id: str,
        action_id: str,
        phase: str = "pre",
        attempt_id: str | None = None,
        evidence_refs: list[str] | None = None,
        latency_ms: int = 0,
    ) -> Verdict:
        """Return a copy carrying persistence/contract identity fields."""
        return Verdict(
            verdict=self.verdict,
            code=self.code,
            message=self.message,
            layer=self.layer,
            state_version=self.state_version,
            retryable=self.retryable,
            feedback_for_planner=self.feedback_for_planner,
            details=dict(self.details),
            verification_id=verification_id,
            phase=phase,
            action_id=action_id,
            attempt_id=attempt_id,
            evidence_refs=list(evidence_refs or []),
            latency_ms=latency_ms,
        )

    def to_contract(self) -> dict[str, Any]:
        """Shape matching `Verdict` contract in sekira.schema.json."""
        result: dict[str, Any] = {
            "verification_id": self.verification_id or "vd_pending",
            "phase": self.phase,
            "action_id": self.action_id or "act_pending",
            "attempt_id": self.attempt_id,
            "layer": self.layer,
            "verdict": self.verdict,
            "code": self.code or "OK",
            "message": self.message,
            "state_version": self.state_version,
            "retryable": self.retryable,
            "feedback_for_planner": self.feedback_for_planner,
            "evidence_refs": list(self.evidence_refs),
            "latency_ms": self.latency_ms,
        }
        return result


# ---------------------------------------------------------------------------
# Layer port
# ---------------------------------------------------------------------------


class VerifierLayer(Protocol):
    """One layer of the cascade. `check` must be pure and deterministic."""

    layer_name: str

    def check(
        self,
        action: ActionCandidate,
        state_version: int,
        scope_version: int,
    ) -> Verdict: ...


# ---------------------------------------------------------------------------
# V0 — structural: schema, tool registration, fingerprint format
# ---------------------------------------------------------------------------

_FINGERPRINT_RE = re.compile(r"^(sha256:)?[a-f0-9]{8,64}$")


class V0Structural:
    """V0: JSON schema, tool is registered, fingerprint is well-formed."""

    layer_name = "V0"

    def __init__(self, registered_tools: frozenset[str]) -> None:
        self._tools = registered_tools

    def check(self, action: ActionCandidate, state_version: int, scope_version: int) -> Verdict:
        if action.tool and action.tool not in self._tools:
            return Verdict(
                verdict="REJECT",
                code="TOOL_UNKNOWN",
                message=f"tool {action.tool!r} is not registered",
                layer=self.layer_name,
                state_version=state_version,
            )
        if not action.fingerprint or not _FINGERPRINT_RE.match(action.fingerprint):
            return Verdict(
                verdict="REJECT",
                code="SCHEMA_INVALID",
                message=f"invalid action fingerprint: {action.fingerprint!r}",
                layer=self.layer_name,
                state_version=state_version,
            )
        if not action.action_id or not action.target_value:
            return Verdict(
                verdict="REJECT",
                code="SCHEMA_INVALID",
                message="action_id and target_value must be non-empty",
                layer=self.layer_name,
                state_version=state_version,
            )
        return Verdict(
            verdict="PASS",
            code="STRUCTURE_OK",
            message="structural checks passed",
            layer=self.layer_name,
            state_version=state_version,
        )


# ---------------------------------------------------------------------------
# V1 — policy & scope: deny-by-default, RoE, risk class
# ---------------------------------------------------------------------------

_CRITICAL_RISK_CLASSES = frozenset({"critical"})


class V1PolicyScope:
    """V1: target is in scope, deny beats allow, critical risk → approval."""

    layer_name = "V1"

    def __init__(self, scope_rules: list[dict[str, Any]]) -> None:
        self._rules = scope_rules

    def check(self, action: ActionCandidate, state_version: int, scope_version: int) -> Verdict:
        allow = False
        deny = False
        for rule in self._rules:
            if rule.get("target_type") != action.target_type:
                continue
            if rule.get("value") != action.target_value:
                continue
            kind = rule.get("kind", "")
            if kind == "deny":
                deny = True
            elif kind == "allow":
                allow = True
        if deny or not allow:
            return Verdict(
                verdict="REJECT",
                code="SCOPE_TARGET_NOT_ALLOWED",
                message=(
                    f"target {action.target_value!r} ({action.target_type}) "
                    "is out of scope (deny-by-default)"
                ),
                layer=self.layer_name,
                state_version=state_version,
            )
        if action.risk in _CRITICAL_RISK_CLASSES:
            return Verdict(
                verdict="REQUIRE_APPROVAL",
                code="APPROVAL_REQUIRED",
                message=f"action risk {action.risk!r} requires Leader approval",
                layer=self.layer_name,
                state_version=state_version,
            )
        return Verdict(
            verdict="PASS",
            code="SCOPE_OK",
            message="in scope, no approval needed",
            layer=self.layer_name,
            state_version=state_version,
        )


# ---------------------------------------------------------------------------
# V2 — precondition: state freshness, budget, session validity
# ---------------------------------------------------------------------------


class V2Precondition:
    """V2: state_version not stale, budget not exceeded (P0: state freshness only).

    ponytail: full budget/session check lands with #44/#59; P0 keeps this
    layer focused on state staleness.
    """

    layer_name = "V2"

    def check(self, action: ActionCandidate, state_version: int, scope_version: int) -> Verdict:
        if action.state_version > state_version:
            return Verdict(
                verdict="REJECT",
                code="STATE_STALE",
                message=(
                    f"action claims state_version={action.state_version} "
                    f"but mission is at {state_version}; re-plan"
                ),
                layer=self.layer_name,
                state_version=state_version,
                retryable=True,
                feedback_for_planner="Re-plan with the current state snapshot",
            )
        return Verdict(
            verdict="PASS",
            code="PRECONDITION_OK",
            message="preconditions met",
            layer=self.layer_name,
            state_version=state_version,
        )


# ---------------------------------------------------------------------------
# V3 — preflight: sandbox readiness
# ---------------------------------------------------------------------------


class V3Preflight:
    """V3: sandbox available and non-destructive check passed.

    ponytail: full sandbox preflight (binary reachability, network policy)
    lands with #42 (execution broker). P0 stubs fail-closed when
    sandbox is not available.
    """

    layer_name = "V3"

    def __init__(self, sandbox_available: bool = False) -> None:
        self._available = sandbox_available

    def check(self, action: ActionCandidate, state_version: int, scope_version: int) -> Verdict:
        if not self._available:
            return Verdict(
                verdict="REJECT",
                code="PREFLIGHT_FAILED",
                message="sandbox not ready (fail-closed)",
                layer=self.layer_name,
                state_version=state_version,
            )
        return Verdict(
            verdict="PASS",
            code="PREFLIGHT_OK",
            message="preflight ok",
            layer=self.layer_name,
            state_version=state_version,
        )


# ---------------------------------------------------------------------------
# Cascade runner (with state_version + scope_version cache key)
# ---------------------------------------------------------------------------


_ACTIVE_RUNNERS: weakref.WeakSet[CascadeRunner] = weakref.WeakSet()


def invalidate_scope_caches(scope_version: int | None = None) -> int:
    """Boundary hook: invalidate active cascade caches after a scope change.

    Called by the mission scope-decision service; tests can also call it
    directly. Returning the number of entries removed keeps the hook
    observable without exposing runner internals.
    """
    removed = 0
    for runner in list(_ACTIVE_RUNNERS):
        removed += runner.invalidate(scope_version)
    return removed


class CascadeRunner:
    """Runs V0 → V1 → V2 → V3 in order; stops at first non-PASS.

    Cache key: (action_fingerprint, state_version, scope_version).
    Cache is invalidated when scope_version changes (issue #39 acceptance:
    cache invalidation on scope change).
    """

    def __init__(
        self,
        v0: V0Structural,
        v1: V1PolicyScope,
        v2: V2Precondition,
        v3: V3Preflight,
    ) -> None:
        self._layers: list[VerifierLayer] = [v0, v1, v2, v3]
        self._cache: dict[tuple[str, int, int], Verdict] = {}
        _ACTIVE_RUNNERS.add(self)

    def run(
        self,
        action: ActionCandidate,
        *,
        state_version: int,
        scope_version: int,
    ) -> Verdict:
        cache_key = (action.fingerprint, state_version, scope_version)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        for layer in self._layers:
            result = layer.check(action, state_version, scope_version)
            if result.verdict != "PASS":
                # Covers REJECT / REQUIRE_APPROVAL: stop before remaining layers.
                self._cache[cache_key] = result
                return result
        passed = Verdict(
            verdict="PASS",
            code="ALL_LAYERS_PASSED",
            message="all layers passed",
            layer="V3",
            state_version=state_version,
        )
        self._cache[cache_key] = passed
        return passed

    def invalidate(self, scope_version: int | None = None) -> int:
        """Drop cache entries for a scope_version (None = all entries)."""
        keys = [k for k in self._cache if scope_version is None or k[2] == scope_version]
        for key in keys:
            del self._cache[key]
        return len(keys)


# ---------------------------------------------------------------------------
# Reauth token port (placeholder for #33 wiring)
# ---------------------------------------------------------------------------


class InMemoryReauthPort:
    """Placeholder port for single-use re-auth token verification.

    ponytail: in-memory; upgrade to Postgres `reauth_tokens` table
    (migration 0002) when approval flow (#33) lands.
    """

    def __init__(self) -> None:
        self._consumed: set[str] = set()

    def is_valid(self, token: str) -> bool:
        if token in self._consumed:
            return False
        self._consumed.add(token)
        return True
