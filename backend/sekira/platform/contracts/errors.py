"""Error envelope and domain exception types (issue #26).

Single canonical error shape for REST + WS per docs/design/api.md §5:
    {"error": {"code", "message", "details", "request_id", "retryable"}}

Domain exceptions carry the envelope fields; the API layer maps them to
HTTP responses. Domain code must not import FastAPI (import boundary rule).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sekira.platform.security.redaction import redact_sensitive_data, redact_text


@dataclass(frozen=True)
class ErrorEnvelope:
    """Canonical error payload; `details` omitted when empty to stay contract-clean."""

    code: str
    message: str
    request_id: str
    retryable: bool = False
    details: dict[str, Any] = field(default_factory=dict)

    def to_body(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "request_id": self.request_id,
            "retryable": self.retryable,
        }
        if self.details:
            body["details"] = self.details
        return {"error": body}


def make_envelope(
    code: str,
    message: str,
    request_id: str,
    retryable: bool = False,
    details: dict[str, Any] | None = None,
) -> ErrorEnvelope:
    safe_details = redact_sensitive_data(details) if details else {}
    return ErrorEnvelope(
        code=code,
        message=redact_text(message),
        request_id=request_id,
        retryable=retryable,
        details=safe_details if isinstance(safe_details, dict) else {},
    )


class SekiraDomainError(Exception):
    """Base for all domain errors mapped to the API error envelope."""

    code = "INTERNAL_ERROR"
    status_code = 500
    retryable = False

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def envelope(self, request_id: str) -> ErrorEnvelope:
        return make_envelope(self.code, self.message, request_id, self.retryable, self.details)


class UnauthenticatedError(SekiraDomainError):
    code = "UNAUTHENTICATED"
    status_code = 401


class ForbiddenError(SekiraDomainError):
    code = "FORBIDDEN"
    status_code = 403


class StepUpRequiredError(SekiraDomainError):
    code = "STEP_UP_REQUIRED"
    status_code = 403


class ScopeViolation(SekiraDomainError):
    code = "SCOPE_VIOLATION"
    status_code = 403


class StateConflictError(SekiraDomainError):
    code = "STATE_CONFLICT"
    status_code = 409


class InvalidRequestError(SekiraDomainError):
    code = "VALIDATION_ERROR"
    status_code = 400


class BudgetExceededError(SekiraDomainError):
    code = "BUDGET_EXCEEDED"
    status_code = 409


class NotFoundError(SekiraDomainError):
    code = "NOT_FOUND"
    status_code = 404


class VerificationRejected(SekiraDomainError):
    code = "POLICY_REJECTED"
    status_code = 422


class PersistedStateConflict(StateConflictError):
    """409 conflict whose side effects (expiry/invalidation) must be committed."""

    persist = True
