"""Security application layer: session and re-auth token stores (port + Postgres adapter wiring)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class LeaderIdentity:
    leader_id: str
    username: str


@dataclass(frozen=True)
class SessionRecord:
    session_id: str
    leader_id: str
    token: str
    csrf_token: str
    created_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class ReauthToken:
    token: str
    leader_id: str
    expires_at: datetime
    used_at: datetime | None = None


@runtime_checkable
class SessionStore(Protocol):
    """Port: session persistence. Adapter: Postgres (multi-worker safe)."""

    def create(self, record: SessionRecord) -> None: ...

    def get(self, session_id: str) -> SessionRecord | None: ...

    def revoke(self, session_id: str) -> None: ...

    def get_by_token(self, token: str) -> SessionRecord | None: ...


class InMemorySessionStore:
    """In-memory SessionStore for tests and single-process dev.

    ponytail: not multi-process safe; upgrade to PostgresSessionStore when
    deploying with multiple workers.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, SessionRecord] = {}

    def create(self, record: SessionRecord) -> None:
        self._sessions[record.session_id] = record

    def get(self, session_id: str) -> SessionRecord | None:
        record = self._sessions.get(session_id)
        if record is None:
            return None
        from datetime import UTC

        if record.expires_at < datetime.now(UTC):
            self._sessions.pop(session_id, None)
            return None
        return record

    def get_by_token(self, token: str) -> SessionRecord | None:
        for record in list(self._sessions.values()):
            if record.token == token:
                return self.get(record.session_id)
        return None

    def revoke(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)


class PostgresSessionStore:
    """Postgres-backed SessionStore (adapter, issue #26).

    ponytail: in-memory would suffice for single-process dev; Postgres keeps
    sessions shared across mission_worker/execution_worker processes.
    """

    def __init__(self, db_url: str) -> None:
        from sqlalchemy import create_engine, text

        self._engine = create_engine(db_url, future=True)
        self._text = text

    def _exec(self, sql: str, **params: object) -> None:
        with self._engine.begin() as conn:
            conn.execute(self._text(sql), params)

    def create(self, record: SessionRecord) -> None:
        self._exec(
            """
            INSERT INTO leader_sessions
                (session_id, leader_id, token, csrf_token, created_at, expires_at)
            VALUES (:sid, :lid, :tok, :csrf, :created, :expires)
            ON CONFLICT (session_id) DO NOTHING
            """,
            sid=record.session_id,
            lid=record.leader_id,
            tok=record.token,
            csrf=record.csrf_token,
            created=record.created_at,
            expires=record.expires_at,
        )

    def get(self, session_id: str) -> SessionRecord | None:
        from sqlalchemy import text as _text

        with self._engine.connect() as conn:
            row = (
                conn.execute(
                    _text(
                        """
                    SELECT leader_id, token, csrf_token, created_at, expires_at
                    FROM leader_sessions
                    WHERE session_id = :sid AND expires_at > now()
                    """
                    ),
                    {"sid": session_id},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return SessionRecord(
            session_id=session_id,
            leader_id=row["leader_id"],
            token=row["token"],
            csrf_token=row["csrf_token"],
            created_at=row["created_at"],
            expires_at=row["expires_at"],
        )

    def get_by_token(self, token: str) -> SessionRecord | None:
        from sqlalchemy import text as _text

        with self._engine.connect() as conn:
            row = (
                conn.execute(
                    _text(
                        """
                    SELECT session_id, leader_id, token, csrf_token, created_at, expires_at
                    FROM leader_sessions
                    WHERE token = :tok AND expires_at > now()
                    """
                    ),
                    {"tok": token},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return SessionRecord(
            session_id=row["session_id"],
            leader_id=row["leader_id"],
            token=row["token"],
            csrf_token=row["csrf_token"],
            created_at=row["created_at"],
            expires_at=row["expires_at"],
        )

    def revoke(self, session_id: str) -> None:
        self._exec(
            "DELETE FROM leader_sessions WHERE session_id = :sid",
            sid=session_id,
        )

    def dispose(self) -> None:
        self._engine.dispose()


class PostgresReauthStore:
    """Postgres-backed ReauthTokenStore (adapter, issue #26)."""

    def __init__(self, db_url: str) -> None:
        from sqlalchemy import create_engine, text

        self._engine = create_engine(db_url, future=True)
        self._text = text

    def _exec(self, sql: str, **params: object) -> None:
        with self._engine.begin() as conn:
            conn.execute(self._text(sql), params)

    def issue(self, token: str, leader_id: str, expires_at_unix: int) -> None:

        self._exec(
            """
            INSERT INTO reauth_tokens (token, leader_id, expires_at)
            VALUES (:tok, :lid, to_timestamp(:exp))
            ON CONFLICT (token) DO NOTHING
            """,
            tok=token,
            lid=leader_id,
            exp=expires_at_unix,
        )

    def consume(self, token: str, leader_id: str) -> bool:
        from sqlalchemy import text as _text

        now_unix = int(__import__("time").time())
        with self._engine.begin() as conn:
            result = conn.execute(
                _text(
                    """
                    UPDATE reauth_tokens
                    SET used_at = now()
                    WHERE token = :tok
                      AND leader_id = :lid
                      AND used_at IS NULL
                      AND expires_at > to_timestamp(:now)
                    RETURNING 1
                    """,
                ),
                {"tok": token, "lid": leader_id, "now": now_unix},
            )
            return result.first() is not None

    def dispose(self) -> None:
        self._engine.dispose()
