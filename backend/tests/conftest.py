from collections.abc import Iterator
from pathlib import Path

import pytest

from sekira.app.config import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url="postgresql+psycopg://sekira:test@127.0.0.1:5432/sekira_test",
        redis_url="redis://127.0.0.1:6379/15",
        neo4j_uri="bolt://127.0.0.1:7687",
        neo4j_user="neo4j",
        neo4j_password="test-neo4j-password",
        session_secret="test-session-secret-that-is-at-least-32-chars",
        allowed_origins=["http://localhost:5173"],
        cookie_secure=False,
    )


@pytest.fixture
def repo_root() -> Iterator[Path]:
    yield Path(__file__).resolve().parents[2]
