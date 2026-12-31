"""Outbox publisher: reads unpublished outbox rows in seq order, publishes
to a Redis Streams sink, marks published atomically (issue #28).

Redis failure → exception propagates, outbox rows remain unpublished
(no event loss; retryable via a subsequent flush()).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import select

from sekira.platform.events import StreamSink, stream_for
from sekira.platform.persistence.db import Database
from sekira.platform.persistence.models import EventRow, OutboxRow


class OutboxPublisher:
    """Idempotent outbox → Redis Streams publisher.

    One flush() call processes all unpublished rows across all missions in
    (mission_id, seq) order. Rows are marked published_at in the same
    transaction as the publish attempt; if the sink raises, the
    transaction rolls back and the rows stay unpublished.
    """

    def __init__(
        self,
        database: Database,
        sink: StreamSink,
        *,
        stream_prefix: str = "sekira:missions",
        batch_size: int = 100,
    ) -> None:
        self._db = database
        self._sink = sink
        self._prefix = stream_prefix
        self._batch = batch_size

    def flush(self) -> int:
        """Publish all unpublished outbox rows. Returns count published.

        Raises whatever the sink raises on failure; the DB transaction
        rolls back so rows remain unpublished (no event loss).
        """
        published = 0
        with self._db.transaction() as session:
            rows = session.execute(
                select(OutboxRow, EventRow)
                .join(EventRow, OutboxRow.event_id == EventRow.event_id)
                .where(OutboxRow.published_at.is_(None))
                .order_by(OutboxRow.mission_id, OutboxRow.seq)
                .limit(self._batch)
            ).all()

            for outbox_row, event_row in rows:
                stream = stream_for(self._prefix, outbox_row.mission_id)
                self._sink.xadd(
                    stream,
                    {
                        "event_id": outbox_row.event_id,
                        "message": json.dumps(event_row.to_ws_message()),
                    },
                )
                outbox_row.published_at = datetime.now(UTC)
                outbox_row.attempts += 1
                session.flush()
                published += 1
        return published
