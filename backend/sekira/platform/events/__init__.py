"""Event bus: outbox → Redis Streams publisher (issue #28).

Publisher is idempotent: rows are marked published in the same transaction
that reads them; Redis failures leave rows unpublished (no data loss).
"""

from __future__ import annotations

from typing import Any, Protocol

from sekira.platform.persistence.db import Database


class StreamSink(Protocol):
    """Port: Redis Streams sink (xadd/xlen). Concrete adapter: redis-py client."""

    def xadd(self, stream: str, fields: dict[str, Any]) -> str: ...

    def xlen(self, stream: str) -> int: ...

    def xrange(
        self, stream: str, start: str = "-", end: str = "+", count: int | None = None
    ) -> list[tuple[str, dict[str, str]]]: ...


def stream_for(prefix: str, mission_id: str) -> str:
    return f"{prefix}:{mission_id}"
