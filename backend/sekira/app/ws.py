"""WebSocket gateway: auth, hello, replay, error envelope (issue #28).

The gateway exposes pure helpers (authenticate, build_hello, build_error,
replay_events, make_deduplicator) that are testable without a live
WebSocket connection. The Starlette WS endpoint wires these helpers
into a real socket; it lives in `wire_socket` at the bottom.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select

from sekira.platform.persistence.db import Database
from sekira.platform.persistence.models import EventRow


class WsGateway:
    """Pure gateway helpers. No framework imports beyond the DB layer."""

    def __init__(self, database: Database) -> None:
        self._db = database

    # ------------------------------------------------------------------ auth

    def authenticate(self, *, mission_id: str, credential: dict[str, Any]) -> tuple[bool, int]:
        """Mission credential check: credential.mission_id must match.

        Returns (ok, close_code). Close code 4403 = credential/mission
        mismatch (docs/design/api.md §3.1).
        """
        cred_mission = credential.get("mission_id")
        if cred_mission is None or cred_mission != mission_id:
            return False, 4403
        return True, 1000

    # ----------------------------------------------------------------- hello

    @staticmethod
    def build_hello(
        *,
        mission_id: str,
        last_seq: int,
        state_version: int,
        stream_epoch: str,
    ) -> dict[str, Any]:
        """WsHelloMessage shape (contract: WsHelloMessage)."""
        return {
            "kind": "hello",
            "last_seq_available": last_seq,
            "state_version": state_version,
            "stream_epoch": stream_epoch,
        }

    # ----------------------------------------------------------------- error

    @staticmethod
    def build_error(
        *,
        request_id: str,
        code: str,
        message: str,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """WsErrorMessage shape (contract: WsErrorMessage / ErrorEnvelope)."""
        error: dict[str, Any] = {
            "code": code,
            "message": message,
            "request_id": request_id,
            "retryable": retryable,
        }
        if details:
            error["details"] = details
        return {"kind": "error", "request_id": request_id, "error": error}

    # ---------------------------------------------------------------- replay

    def replay_events(self, mission_id: str, since_seq: int = 0) -> list[dict[str, Any]]:
        """Replay events with seq > since_seq, in seq order.

        Each message is the WsEventMessage shape (EventRow.to_ws_message()).
        """
        with self._db.session() as session:
            rows = (
                session.execute(
                    select(EventRow)
                    .where(EventRow.mission_id == mission_id, EventRow.seq > since_seq)
                    .order_by(EventRow.seq)
                )
                .scalars()
                .all()
            )
        return [row.to_ws_message() for row in rows]

    # ---------------------------------------------------------------- dedup

    @staticmethod
    def make_deduplicator() -> EventDeduplicator:
        return EventDeduplicator()

    # ---------------------------------------------------------------- wire

    async def wire_socket(
        self,
        websocket: Any,
        *,
        mission_id: str,
        credential: dict[str, Any],
        stream_prefix: str,
        sink: Any = None,
    ) -> None:
        """Full WS session: auth → hello → subscribe loop → live events.

        ponytail: live-stream subscription from Redis is wired via `sink`;
        if sink is None the loop only serves replay (no live updates).
        """

        ok, close_code = self.authenticate(mission_id=mission_id, credential=credential)
        if not ok:
            await websocket.close(code=close_code)
            return

        # send hello
        from sekira.platform.persistence import last_seq

        with self._db.session() as session:
            ls = last_seq(session, mission_id)

        await websocket.send_text(
            json.dumps(
                self.build_hello(
                    mission_id=mission_id,
                    last_seq=ls,
                    state_version=ls,
                    stream_epoch="1",
                )
            )
        )

        # command loop
        try:
            while True:
                raw = await websocket.receive_text()
                try:
                    command = json.loads(raw)
                except json.JSONDecodeError:
                    await websocket.send_text(
                        json.dumps(
                            self.build_error(
                                request_id="?",
                                code="VALIDATION_ERROR",
                                message="invalid JSON",
                            )
                        )
                    )
                    continue

                cmd_type = command.get("type", "")
                request_id = command.get("request_id", "")

                if cmd_type == "subscribe":
                    since_seq = command.get("since_seq", 0)
                    events = self.replay_events(mission_id, since_seq)
                    dedup = self.make_deduplicator()
                    for event in events:
                        if not dedup.seen(event["event_id"]):
                            await websocket.send_text(json.dumps(event))
                    # live stream: read from Redis if available
                    if sink is not None:
                        for _id, fields in sink.xrange(
                            f"{stream_prefix}:{mission_id}", start=f"{since_seq}-0"
                        ):
                            msg = json.loads(fields.get("message", "{}"))
                            if not dedup.seen(msg.get("event_id", "")):
                                await websocket.send_text(json.dumps(msg))

                elif cmd_type == "ping":
                    await websocket.send_text(
                        json.dumps({"kind": "pong", "request_id": request_id})
                    )

                elif cmd_type == "approval.decision":
                    # P0: approval decisions via WS go through the same
                    # validation as REST (api.md §3.3); full impl with #33.
                    await websocket.send_text(
                        json.dumps(
                            self.build_error(
                                request_id=request_id,
                                code="APPROVAL_REQUIRED",
                                message="approval via WS requires re_auth_token (see /auth/reauth)",
                                retryable=False,
                            )
                        )
                    )
                else:
                    await websocket.send_text(
                        json.dumps(
                            self.build_error(
                                request_id=request_id,
                                code="VALIDATION_ERROR",
                                message=f"unknown command type: {cmd_type!r}",
                            )
                        )
                    )
        except Exception:
            pass  # connection closed


class EventDeduplicator:
    """Per-session dedup set (api.md §3.4: dup events ignored by event_id)."""

    def __init__(self) -> None:
        self._seen: set[str] = set()

    def seen(self, event_id: str) -> bool:
        """Returns True if already seen (first call → False and records it)."""
        if event_id in self._seen:
            return True
        self._seen.add(event_id)
        return False


def create_ws_gateway(database: Database) -> WsGateway:
    return WsGateway(database)
