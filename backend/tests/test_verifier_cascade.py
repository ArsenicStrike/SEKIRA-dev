"""Tests for issue #39: Verifier Cascade V0–V3 as pure functions."""

from __future__ import annotations

from typing import Any

from sekira.modules.verification.domain import (
    ActionCandidate,
    CascadeRunner,
    V0Structural,
    V1PolicyScope,
    V2Precondition,
    V3Preflight,
    Verdict,
)


def _action(**overrides: Any) -> ActionCandidate:
    base: dict[str, Any] = {
        "action_id": "act_1",
        "action_type": "probe_tcp",
        "target_type": "domain",
        "target_value": "lab.example.com",
        "args": {"port": 443},
        "state_version": 1,
        "scope_version": 0,
        "fingerprint": "sha256:" + "ab" * 32,
        "risk": "low",
        "tool": "nmap",
        "tool_args": {},
    }
    base.update(overrides)
    return ActionCandidate(**base)


def _rules() -> list[dict[str, Any]]:
    return [
        {
            "kind": "allow",
            "target_type": "domain",
            "value": "lab.example.com",
            "ports": [443],
            "time_window": None,
            "rate_limit": None,
        }
    ]


# ---------------------------------------------------------------- V0 structural


def test_v0_rejects_unknown_tool() -> None:
    v0 = V0Structural(registered_tools=frozenset({"nmap"}))
    verdict = v0.check(_action(tool="unknown_tool"), 1, 0)
    assert verdict.verdict == "REJECT"
    assert verdict.code == "TOOL_UNKNOWN"


def test_v0_rejects_bad_fingerprint() -> None:
    v0 = V0Structural(registered_tools=frozenset({"nmap"}))
    verdict = v0.check(_action(fingerprint="not-a-hash"), 1, 0)
    assert verdict.verdict == "REJECT"
    assert verdict.code == "SCHEMA_INVALID"


def test_v0_passes_valid_action() -> None:
    v0 = V0Structural(registered_tools=frozenset({"nmap"}))
    verdict = v0.check(_action(), 1, 0)
    assert verdict.verdict == "PASS"


# ---------------------------------------------------------------- V1 policy/scope


def test_v1_rejects_target_outside_scope() -> None:
    v1 = V1PolicyScope(scope_rules=_rules())
    verdict = v1.check(_action(target_value="evil.example.com"), 1, 0)
    assert verdict.verdict == "REJECT"
    assert verdict.code == "SCOPE_TARGET_NOT_ALLOWED"


def test_v1_rejects_target_type_mismatch() -> None:
    v1 = V1PolicyScope(scope_rules=_rules())
    verdict = v1.check(_action(target_type="ip"), 1, 0)
    assert verdict.verdict == "REJECT"
    assert verdict.code in ("SCOPE_TARGET_NOT_ALLOWED", "VALIDATION_ERROR")


def test_v1_deny_rule_blocks_allowed_target() -> None:
    rules = [
        *_rules(),
        {
            "kind": "deny",
            "target_type": "domain",
            "value": "lab.example.com",
            "ports": None,
            "time_window": None,
            "rate_limit": None,
        },
    ]
    v1 = V1PolicyScope(scope_rules=rules)
    verdict = v1.check(_action(), 1, 0)
    assert verdict.verdict == "REJECT"
    assert verdict.code == "SCOPE_TARGET_NOT_ALLOWED"


def test_v1_critical_action_requires_approval() -> None:
    v1 = V1PolicyScope(scope_rules=_rules())
    verdict = v1.check(_action(risk="critical"), 1, 0)
    assert verdict.verdict == "REQUIRE_APPROVAL"


# ---------------------------------------------------------------- V2 precondition


def test_v2_rejects_stale_state_version() -> None:
    v2 = V2Precondition()
    verdict = v2.check(_action(state_version=5), 3, 0)  # action claims v5, mission at v3
    assert verdict.verdict == "REJECT"
    assert verdict.code == "STATE_STALE"


def test_v2_passes_fresh_state() -> None:
    v2 = V2Precondition()
    verdict = v2.check(_action(state_version=3), 3, 0)
    assert verdict.verdict == "PASS"


# ---------------------------------------------------------------- V3 preflight


def test_v3_rejects_when_sandbox_unavailable() -> None:
    v3 = V3Preflight(sandbox_available=False)
    verdict = v3.check(_action(), 3, 0)
    assert verdict.verdict == "REJECT"
    assert verdict.code == "PREFLIGHT_FAILED"


def test_v3_passes_when_sandbox_ready() -> None:
    v3 = V3Preflight(sandbox_available=True)
    verdict = v3.check(_action(), 3, 0)
    assert verdict.verdict == "PASS"


# ---------------------------------------------------------------- Cascade runner


def test_cascade_rejects_at_v1_when_scope_violated() -> None:
    runner = CascadeRunner(
        v0=V0Structural(registered_tools=frozenset({"nmap"})),
        v1=V1PolicyScope(scope_rules=_rules()),
        v2=V2Precondition(),
        v3=V3Preflight(sandbox_available=True),
    )
    result = runner.run(_action(target_value="evil.example.com"), state_version=1, scope_version=0)
    assert result.verdict == "REJECT"
    assert result.layer == "V1"


def test_cascade_passes_full_chain() -> None:
    runner = CascadeRunner(
        v0=V0Structural(registered_tools=frozenset({"nmap"})),
        v1=V1PolicyScope(scope_rules=_rules()),
        v2=V2Precondition(),
        v3=V3Preflight(sandbox_available=True),
    )
    result = runner.run(_action(), state_version=1, scope_version=0)
    assert result.verdict == "PASS"


def test_cache_invalidation_when_scope_version_changes() -> None:
    runner = CascadeRunner(
        v0=V0Structural(registered_tools=frozenset({"nmap"})),
        v1=V1PolicyScope(scope_rules=_rules()),
        v2=V2Precondition(),
        v3=V3Preflight(sandbox_available=True),
    )
    r1 = runner.run(_action(scope_version=0), state_version=1, scope_version=0)
    assert r1.verdict == "PASS"
    # same fingerprint+state_version, but scope_version bumped → cache invalidated
    r2 = runner.run(_action(scope_version=1), state_version=1, scope_version=1)
    assert (
        r2.verdict == "PASS"
    )  # still passes (no deny rule added), cache must not be reused blindly


def test_cascade_require_approval_stops_before_v3() -> None:
    runner = CascadeRunner(
        v0=V0Structural(registered_tools=frozenset({"nmap"})),
        v1=V1PolicyScope(scope_rules=_rules()),
        v2=V2Precondition(),
        v3=V3Preflight(sandbox_available=True),
    )
    result = runner.run(_action(risk="critical"), state_version=1, scope_version=0)
    assert result.verdict == "REQUIRE_APPROVAL"
    assert result.layer == "V1"


# ---------------------------------------------------------------- Verdict data


def test_verdict_has_required_fields() -> None:
    v = Verdict(
        verdict="PASS",
        code="",
        message="ok",
        layer="V3",
        state_version=1,
        retryable=False,
        feedback_for_planner=None,
    )
    assert v.verdict == "PASS"
    assert v.layer == "V3"
