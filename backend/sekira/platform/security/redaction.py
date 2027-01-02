"""Server-side secret redaction, sensitivity masking, and secret references (issue #36).

Pure helpers usable from domain/application/adapters without framework imports.
Rules follow docs/design/security.md §1/§6 and docs/design/data.md §7:

* raw secrets (passwords, bearer tokens, cookies, API keys) are replaced with
  ``[REDACTED]`` before persistence, logging, event emission, and API responses;
* ``secretref://...`` references are safe to store/transmit and are preserved;
* ``sensitivity`` controls masking: ``secret-redacted`` is always masked,
  ``restricted`` is visible to Leader but masked for other roles.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

REDACTED = "[REDACTED]"
SENSITIVITY_VALUES = frozenset({"internal", "restricted", "secret-redacted"})

SECRET_REF_PATTERN = re.compile(r"^secretref://[a-z0-9][a-z0-9._-]{0,63}(?:/[A-Za-z0-9._-]+)*$")

_SAFE_KEYS = frozenset(
    {
        "secret_ref",
        "secret_refs",
        "secret_reference",
        "secret_references",
        "credential_ref",
        "credential_refs",
    }
)
_SENSITIVE_EXACT = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "secret",
        "token",
        "authorization",
        "proxy_authorization",
        "cookie",
        "set_cookie",
        "api_key",
        "apikey",
        "access_key",
        "private_key",
        "credential",
        "credentials",
        "client_secret",
        "re_auth_token",
        "csrf_token",
        "bearer_token",
        "refresh_token",
        "access_token",
        "id_token",
        "session",
        "x_api_key",
    }
)
_SENSITIVE_WORDS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "authorization",
        "cookie",
        "apikey",
        "credential",
        "credentials",
    }
)

_STRUCTURAL_KEYS = frozenset(
    {
        "id",
        "type",
        "schema_version",
        "mission_id",
        "state_version",
        "status",
        "sensitivity",
        "created_at",
        "updated_at",
    }
)

# Ordered from most specific to generic; all replacements are idempotent.
_KEY_NAME = (
    r"(?:[A-Za-z0-9.-]+[_-])*"
    r"(?:password|passwd|pwd|secret|token|api[_-]?key|apikey|access[_-]?key|"
    r"private[_-]?key|credential|credentials|session|cookie)"
)
_TEXT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?i)\b(proxy-authorization|authorization)\s*:\s*[^\r\n]+"),
        r"\1: [REDACTED]",
    ),
    (
        re.compile(r"(?i)\b(set-cookie|cookie)\s*:\s*[^\r\n]+"),
        r"\1: [REDACTED]",
    ),
    (
        re.compile(r"(?i)\b(bearer|basic)\s+(?!\[REDACTED\])[A-Za-z0-9._~+/=-]+"),
        r"\1 [REDACTED]",
    ),
    (
        re.compile(
            rf"(?i)(\b{_KEY_NAME}\b[\"']?\s*[:=]\s*)"
            r"(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s,;&'\"]+)"
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"), REDACTED),
    (re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{8,}\b"), REDACTED),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), REDACTED),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), REDACTED),
    (re.compile(r"\bglpat-[A-Za-z0-9_-]{16,}\b"), REDACTED),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), REDACTED),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
        REDACTED,
    ),
)


def is_secret_ref(value: str) -> bool:
    return bool(SECRET_REF_PATTERN.fullmatch(value))


def make_secret_ref(provider: str, name: str) -> str:
    """Build a validated secret reference; raw secret values never enter containers."""

    provider_norm = provider.strip().lower()
    name_norm = name.strip()
    if not provider_norm or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", provider_norm):
        raise ValueError(f"invalid secret reference provider: {provider!r}")
    if not name_norm or not re.fullmatch(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*", name_norm):
        raise ValueError(f"invalid secret reference name: {name!r}")
    value = f"secretref://{provider_norm}/{name_norm}"
    return validate_secret_ref(value)


def validate_secret_ref(value: str) -> str:
    if not is_secret_ref(value):
        raise ValueError("invalid secret reference (expected secretref://provider/name)")
    return value


def is_sensitive_key(key: str) -> bool:
    norm = re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_")
    if not norm:
        return False
    if norm in _SAFE_KEYS or norm.endswith("_ref") or norm.endswith("_refs"):
        return False
    if norm in _SENSITIVE_EXACT:
        return True
    if norm.endswith("_tokens") or norm == "tokens":
        return False
    if norm.endswith("_token"):
        return True
    parts = set(norm.split("_"))
    if parts & _SENSITIVE_WORDS:
        return True
    return (
        "api_key" in norm
        or "private_key" in norm
        or "access_key" in norm
        or norm.endswith("_session")
        or norm.endswith("_cookie")
    )


def redact_text(value: str) -> str:
    """Redact common credential patterns embedded in free-form text."""

    if not value or is_secret_ref(value):
        return value
    result = value
    for pattern, replacement in _TEXT_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def redact_sensitive_data(value: Any) -> Any:
    """Recursively redact sensitive keys and embedded secret patterns."""

    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for raw_key, item in value.items():
            key = str(raw_key)
            if is_sensitive_key(key):
                if item is None or item == "":
                    result[key] = item
                elif isinstance(item, Mapping) and "secret_ref" in item:
                    result[key] = {"secret_ref": item["secret_ref"]}
                else:
                    result[key] = REDACTED
            else:
                result[key] = redact_sensitive_data(item)
        return result
    if isinstance(value, list):
        return [redact_sensitive_data(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_sensitive_data(item) for item in value)
    if isinstance(value, str):
        return redact_text(value)
    return value


def _mask_all_strings(value: Any, *, preserve_keys: frozenset[str] = _STRUCTURAL_KEYS) -> Any:
    if isinstance(value, Mapping):
        masked: dict[str, Any] = {}
        for raw_key, item in value.items():
            key = str(raw_key)
            if key in preserve_keys:
                masked[key] = item
            else:
                masked[key] = _mask_all_strings(item, preserve_keys=preserve_keys)
        return masked
    if isinstance(value, list):
        return [_mask_all_strings(item, preserve_keys=preserve_keys) for item in value]
    if isinstance(value, tuple):
        return tuple(_mask_all_strings(item, preserve_keys=preserve_keys) for item in value)
    if isinstance(value, str):
        return value if is_secret_ref(value) else REDACTED
    return value


def mask_for_sensitivity(payload: Any, *, sensitivity: str, role: str = "leader") -> Any:
    """Mask an already-redacted payload according to object sensitivity and role."""

    if sensitivity not in SENSITIVITY_VALUES:
        return redact_sensitive_data(payload)
    redacted = redact_sensitive_data(payload)
    if sensitivity == "internal":
        return redacted
    if role.lower() == "leader":
        if sensitivity == "restricted":
            return redacted
        return _mask_all_strings(redacted)
    return _mask_all_strings(redacted)


def apply_sensitivity_masking(payload: Any, *, role: str = "leader") -> Any:
    """Recursively apply sensitivity masks for nested objects carrying ``sensitivity``."""

    if isinstance(payload, Mapping):
        sensitivity = payload.get("sensitivity")
        processed = {
            str(key): apply_sensitivity_masking(item, role=role) for key, item in payload.items()
        }
        if isinstance(sensitivity, str) and sensitivity in SENSITIVITY_VALUES:
            return mask_for_sensitivity(processed, sensitivity=sensitivity, role=role)
        return processed
    if isinstance(payload, list):
        return [apply_sensitivity_masking(item, role=role) for item in payload]
    if isinstance(payload, tuple):
        return tuple(apply_sensitivity_masking(item, role=role) for item in payload)
    return redact_sensitive_data(payload)


def query_has_credentials(params: Mapping[str, object]) -> bool:
    """True when a request query string carries credential-like parameter names."""

    for key in params:
        norm = re.sub(r"[^a-z0-9]+", "_", str(key).lower()).strip("_")
        if norm in {"sig", "signature"}:
            return True
        if is_sensitive_key(norm):
            return True
    return False
