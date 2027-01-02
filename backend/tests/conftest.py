from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from sekira.app.config import Settings
from sekira.platform.persistence.db import Database

TEST_DATABASE_URL = os.environ.get(
    "SEKIRA_TEST_DATABASE_URL",
    "postgresql+psycopg://sekira:sekira@127.0.0.1:5432/sekira_test",
)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=TEST_DATABASE_URL,
        redis_url="redis://127.0.0.1:6379/15",
        neo4j_uri="bolt://127.0.0.1:7687",
        neo4j_user="neo4j",
        neo4j_password="test-neo4j-password",
        session_secret="test-session-secret-that-is-at-least-32-chars",
        leader_username="leader",
        leader_password="correct-password",
        allowed_origins=["http://localhost:5173"],
        cookie_secure=False,
    )


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _alembic_config(repo_root: Path) -> Config:
    config = Config(str(repo_root / "alembic.ini"))
    config.set_main_option("script_location", str(repo_root / "migrations"))
    return config


@pytest.fixture(scope="session")
def database_url(repo_root: Path) -> Iterator[str]:
    """Ensure the test database is at head; truncateable tables available."""

    previous = os.environ.get("SEKIRA_DATABASE_URL")
    os.environ["SEKIRA_DATABASE_URL"] = TEST_DATABASE_URL
    engine = create_engine(TEST_DATABASE_URL, future=True)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    command.upgrade(_alembic_config(repo_root), "head")
    try:
        yield TEST_DATABASE_URL
    finally:
        engine.dispose()
        if previous is None:
            os.environ.pop("SEKIRA_DATABASE_URL", None)
        else:
            os.environ["SEKIRA_DATABASE_URL"] = previous


@pytest.fixture
def database(database_url: str) -> Iterator[Database]:
    db = Database(database_url)
    with db.engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE missions, objectives, scope_rules, scope_proposals, "
                "approvals, events, outbox, "
                "idempotency_keys, leader_sessions, reauth_tokens, verdicts, audit_logs, "
                "attack_pack_versions "
                "RESTART IDENTITY CASCADE"
            )
        )
    try:
        yield db
    finally:
        db.dispose()
