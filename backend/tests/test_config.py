import pytest
from pydantic import ValidationError

from sekira import __version__
from sekira.app.config import Settings


def test_settings_require_secrets() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url="postgresql+psycopg://sekira:test@127.0.0.1:5432/sekira_test",
            redis_url="redis://127.0.0.1:6379/15",
            neo4j_uri="bolt://127.0.0.1:7687",
            neo4j_user="neo4j",
            neo4j_password="test",
        )


def test_settings_validation_bounds(settings: Settings) -> None:
    assert settings.max_inline_bytes == 65_536
    assert settings.environment == "test"
    values = settings.model_dump()
    values["max_parallel"] = 0
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_version_matches_repository_file(repo_root) -> None:
    assert (repo_root / "VERSION").read_text(encoding="utf-8").strip() == __version__


def test_app_health(settings: Settings) -> None:
    from fastapi.testclient import TestClient

    from sekira.app.main import create_app

    client = TestClient(create_app(settings))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
