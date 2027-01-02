"""WebSocket gateway: auth, hello, replay, live tail, error envelope (#28).

The gateway exposes pure helpers (authenticate, build_hello, build_error,
replay_events, make_deduplicator) that are testable without a live
WebSocket connection. The Starlette WS endpoint wires these helpers
into a real socket via `wire_socket`.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

from sqlalchemy import select

from sekira.platform.contracts.errors import PersistedStateConflict, SekiraDomainError
from sekira.platform.observability.request_id import request_id_scope
from sekira.platform.persistence.audit import record_mutation_audit
from sekira.platform.persistence.db import Database
from sekira.platform.persistence.models import EventRow
from sekira.platform.security import ReauthTokenStore


class WsGateway:
    """Gateway helpers + socket loop. Framework-agnostic (duck-typed socket)."""

    def __init__(self, database: Database, reauth_store: ReauthTokenStore | None = None) -> None:
        self._db = database
        self._reauth_store = reauth_store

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

    def replay_events(
        self,
        mission_id: str,
        since_seq: int = 0,
        *,
        types: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Replay events with seq > since_seq, in seq order.

        Each message is the WsEventMessage shape (EventRow.to_ws_message()).
        """
        with self._db.session() as session:
            stmt = select(EventRow).where(
                EventRow.mission_id == mission_id, EventRow.seq > since_seq
            )
            if types:
                stmt = stmt.where(EventRow.type.in_(types))
            rows = session.execute(stmt.order_by(EventRow.seq)).scalars().all()
        return [row.to_ws_message() for row in rows]

    def _events_after(
        self, mission_id: str, after_seq: int, *, limit: int = 500
    ) -> list[dict[str, Any]]:
        """Fetch unfiltered events after a cursor so live filtering advances it."""
        with self._db.session() as session:
            rows = (
                session.execute(
                    select(EventRow)
                    .where(EventRow.mission_id == mission_id, EventRow.seq > after_seq)
                    .order_by(EventRow.seq.asc())
                    .limit(limit)
                )
                .scalars()
                .all()
            )
        return [row.to_ws_message() for row in rows]

    def _mission_snapshot(self, mission_id: str) -> tuple[int, int]:
        from sekira.platform.persistence import last_seq
        from sekira.platform.persistence.mission_models import MissionRow

        with self._db.session() as session:
            mission = session.get(MissionRow, mission_id)
            if mission is None:
                return 0, 0
            return last_seq(session, mission_id), mission.state_version

    # ---------------------------------------------------------------- dedup

    @staticmethod
    def make_deduplicator() -> EventDeduplicator:
        return EventDeduplicator()

    # ------------------------------------------------- approval.decision
    def handle_approval_decision(
        self,
        *,
        leader_id: str,
        request_id: str,
        command: dict[str, Any],
    ) -> dict[str, Any]:
        """Thin WS transport over the same application decision service as REST."""
        from sekira.modules.mission.application import ScopeService
        from sekira.platform.persistence.mission_models import ApprovalRow

        approval_id = str(command.get("approval_id") or "")
        decision = str(command.get("decision") or "")
        reason = str(command.get("reason") or "")
        token = command.get("re_auth_token")
        if not approval_id or decision not in ("approve", "deny"):
            return self.build_error(
                request_id=request_id,
                code="VALIDATION_ERROR",
                message="approval.decision requires approval_id and decision approve/deny",
            )
        if not isinstance(token, str) or not token:
            token = None

        service = ScopeService()
        try:
            with self._db.session() as session:
                approval = session.get(ApprovalRow, approval_id)
                if approval is None:
                    return self.build_error(
                        request_id=request_id,
                        code="NOT_FOUND",
                        message=f"approval not found: {approval_id}",
                    )
                mission_id = approval.mission_id
                requires_step_up = (
                    service.requires_step_up(session, approval_id=approval_id)
                    and approval.status == "PENDING"
                )
        except SekiraDomainError as exc:
            return self.build_error(
                request_id=request_id,
                code=exc.code,
                message=exc.message,
                retryable=exc.retryable,
                details=exc.details,
            )

        if requires_step_up:
            if token is None or self._reauth_store is None:
                return self.build_error(
                    request_id=request_id,
                    code="STEP_UP_REQUIRED",
                    message="re_auth_token required for this sensitive approval",
                    details={"reason": "reauth_required"},
                )
            if not self._reauth_store.consume(token, leader_id):
                return self.build_error(
                    request_id=request_id,
                    code="STEP_UP_REQUIRED",
                    message="re_auth_token is invalid, expired, or already used",
                    details={"reason": "reauth_invalid"},
                )

        audit_path = f"/ws/v1/missions/{mission_id}"
        try:
            with self._db.session() as session:
                tx = session.begin()
                try:
                    with request_id_scope(request_id):
                        service.approval_decision(
                            session,
                            leader_id=leader_id,
                            approval_id=approval_id,
                            decision=decision,
                            reason=reason,
                            action_fingerprint=command.get("action_fingerprint"),
                        )
                    record_mutation_audit(
                        session,
                        request_id=request_id,
                        actor_kind="leader",
                        actor_id=leader_id,
                        method="WS",
                        path=audit_path,
                        ip=None,
                        status_code=200,
                        result="success",
                        mission_id=mission_id,
                    )
                    tx.commit()
                except PersistedStateConflict:
                    record_mutation_audit(
                        session,
                        request_id=request_id,
                        actor_kind="leader",
                        actor_id=leader_id,
                        method="WS",
                        path=audit_path,
                        ip=None,
                        status_code=409,
                        result="client_error",
                        mission_id=mission_id,
                    )
                    tx.commit()
                    raise
                except Exception:
                    tx.rollback()
                    raise
        except SekiraDomainError as exc:
            return self.build_error(
                request_id=request_id,
                code=exc.code,
                message=exc.message,
                retryable=exc.retryable,
                details=exc.details,
            )

        with self._db.session() as session:
            event = (
                session.execute(
                    select(EventRow)
                    .where(
                        EventRow.mission_id == mission_id,
                        EventRow.type == "approval.decided",
                    )
                    .order_by(EventRow.seq.desc())
                    .limit(1)
                )
                .scalars()
                .first()
            )
        if event is None:  # pragma: no cover - event is written in same tx
            return self.build_error(
                request_id=request_id,
                code="INTERNAL_ERROR",
                message="approval decision event missing",
            )
        return event.to_ws_message()

    # ---------------------------------------------------------------- wire

    async def _send(self, websocket: Any, payload: dict[str, Any]) -> None:
        await websocket.send_text(json.dumps(payload))

    async def wire_socket(
        self,
        websocket: Any,
        *,
        mission_id: str,
        credential: dict[str, Any],
        stream_prefix: str,
        sink: Any = None,
    ) -> None:
        """Full WS session: auth → hello → subscribe loop → replay + live tail.

        Live events are tailed from PostgreSQL (SSOT) by sequence cursor so
        reconnect replay and live delivery never gap; optional Redis `sink`
        is accepted for adapter parity but DB remains authoritative.
        """
        ok, close_code = self.authenticate(mission_id=mission_id, credential=credential)
        accept = getattr(websocket, "accept", None)
        if accept is not None:
            await accept()
        if not ok:
            await websocket.close(code=close_code)
            return

        last_seq_available, state_version = self._mission_snapshot(mission_id)
        await self._send(
            websocket,
            self.build_hello(
                mission_id=mission_id,
                last_seq=last_seq_available,
                state_version=state_version,
                stream_epoch="1",
            ),
        )

        dedup = self.make_deduplicator()
        subscription: dict[str, Any] | None = None
        leader_id = str(credential.get("leader_id") or "leader")

        async def complete_approval(command: dict[str, Any], request_id: str) -> None:
            message = self.handle_approval_decision(
                leader_id=leader_id,
                request_id=request_id,
                command=command,
            )
            if message.get("kind") == "event":
                dedup.seen(str(message.get("event_id") or ""))
            await self._send(websocket, message)

        async def handle_command(command: Any) -> None:
            nonlocal subscription
            if not isinstance(command, dict):
                await self._send(
                    websocket,
                    self.build_error(
                        request_id="?",
                        code="VALIDATION_ERROR",
                        message="command must be a JSON object",
                    ),
                )
                return
            cmd_type = command.get("type", "")
            raw_req = command.get("request_id", "")
            request_id = raw_req if isinstance(raw_req, str) and raw_req else "?"

            if cmd_type == "subscribe":
                raw_since = command.get("since_seq", 0)
                if isinstance(raw_since, bool) or not isinstance(raw_since, int) or raw_since < 0:
                    await self._send(
                        websocket,
                        self.build_error(
                            request_id=request_id,
                            code="VALIDATION_ERROR",
                            message="since_seq must be a non-negative integer",
                        ),
                    )
                    return
                raw_types = command.get("types")
                if raw_types is not None and (
                    not isinstance(raw_types, list)
                    or not all(isinstance(t, str) and t for t in raw_types)
                ):
                    await self._send(
                        websocket,
                        self.build_error(
                            request_id=request_id,
                            code="VALIDATION_ERROR",
                            message="types must be an array of event type strings",
                        ),
                    )
                    return
                types_set = set(raw_types) if raw_types else None
                events = self.replay_events(mission_id, raw_since, types=raw_types)
                cursor = raw_since
                for event in events:
                    cursor = max(cursor, int(event["seq"]))
                    if not dedup.seen(str(event["event_id"])):
                        await self._send(websocket, event)
                subscription = {"types": types_set, "cursor": cursor}
            elif cmd_type == "ping":
                await self._send(websocket, {"kind": "pong", "request_id": request_id})
            elif cmd_type == "approval.decision":
                await complete_approval(command, request_id)
            elif cmd_type in ("session.input", "session.interrupt"):
                await self._send(
                    websocket,
                    self.build_error(
                        request_id=request_id,
                        code="DEPENDENCY_UNAVAILABLE",
                        message=f"{cmd_type} requires execution broker (not yet available)",
                        retryable=True,
                    ),
                )
            else:
                await self._send(
                    websocket,
                    self.build_error(
                        request_id=request_id,
                        code="VALIDATION_ERROR",
                        message=f"unknown command type: {cmd_type!r}",
                    ),
                )

        async def pump_live() -> None:
            if subscription is None:
                return
            cursor = int(subscription["cursor"])
            events = await asyncio.to_thread(self._events_after, mission_id, cursor)
            types_set: set[str] | None = subscription["types"]
            for event in events:
                cursor = max(cursor, int(event["seq"]))
                if types_set is not None and event["type"] not in types_set:
                    continue
                if not dedup.seen(str(event["event_id"])):
                    await self._send(websocket, event)
            subscription["cursor"] = cursor

        recv_task: asyncio.Task[str] | None = None
        try:
            recv_task = asyncio.create_task(websocket.receive_text())
            while True:
                done, _pending = await asyncio.wait({recv_task}, timeout=0.05)
                if recv_task in done:
                    try:
                        raw = recv_task.result()
                    except Exception:
                        break
                    if raw is None:
                        break
                    try:
                        command = json.loads(raw)
                    except json.JSONDecodeError:
                        await self._send(
                            websocket,
                            self.build_error(
                                request_id="?",
                                code="VALIDATION_ERROR",
                                message="invalid JSON",
                            ),
                        )
                    else:
                        await handle_command(command)
                    recv_task = asyncio.create_task(websocket.receive_text())
                await pump_live()
        except Exception:
            pass  # connection closed / cancelled
        finally:
            if recv_task is not None:
                recv_task.cancel()
                with contextlib.suppress(BaseException):
                    await recv_task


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


def create_ws_gateway(
    database: Database, reauth_store: ReauthTokenStore | None = None
) -> WsGateway:
    return WsGateway(database, reauth_store)
