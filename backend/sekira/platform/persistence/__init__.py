"""Persistence layer: PostgreSQL SSOT, event log, outbox, and idempotency helpers."""

from sekira.platform.persistence.db import Base, Database
from sekira.platform.persistence.events import (
    EventRecord,
    append_event,
    compute_event_hash,
    last_seq,
    verify_event_chain,
)
from sekira.platform.persistence.idempotency import (
    IdempotencyConflict,
    IdempotencyRecord,
    lookup_idempotency,
    store_idempotency,
)

__all__ = [
    "Base",
    "Database",
    "EventRecord",
    "IdempotencyConflict",
    "IdempotencyRecord",
    "append_event",
    "compute_event_hash",
    "last_seq",
    "lookup_idempotency",
    "store_idempotency",
    "verify_event_chain",
]
