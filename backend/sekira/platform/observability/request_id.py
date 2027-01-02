"""request_id propagation via contextvar (issue #26).

Every request gets a canonical `req_`-prefixed id; the API layer puts it in
the error envelope and structured logs. Never include tokens or cookie
values in logs (docs/design/api.md §6).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from sekira.platform.persistence.ulid import new_id

_request_id: ContextVar[str | None] = ContextVar("sekira_request_id", default=None)


@contextmanager
def request_id_scope(request_id: str) -> Iterator[None]:
    """Bind an externally supplied request/correlation id for nested work (WS)."""

    token = _request_id.set(request_id)
    try:
        yield
    finally:
        _request_id.reset(token)


def current_request_id() -> str:
    value = _request_id.get()
    if value is None:
        return new_id("req")
    return value


def new_request_id() -> str:
    value = new_id("req")
    _request_id.set(value)
    return value


def log_context() -> dict[str, Any]:
    """Fields every structured log record carries (api.md §6 audit)."""
    value = _request_id.get()
    return {"request_id": value} if value else {}
