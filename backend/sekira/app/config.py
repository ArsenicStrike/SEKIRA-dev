from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, PostgresDsn, RedisDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime configuration; validated once at process startup."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SEKIRA_",
        env_nested_delimiter="__",
        case_sensitive=False,
        extra="forbid",
    )

    environment: Literal["development", "test", "production"] = "development"

    database_url: PostgresDsn
    redis_url: RedisDsn
    neo4j_uri: str = Field(min_length=1)
    neo4j_user: str = Field(min_length=1)
    neo4j_password: SecretStr = Field(min_length=1)

    session_secret: SecretStr = Field(min_length=32)
    leader_username: str = Field(default="leader")
    leader_password: SecretStr = Field(min_length=8)
    session_ttl_seconds: int = Field(default=48 * 3600, ge=60)
    reauth_token_ttl_seconds: int = Field(default=300, ge=30, le=900)
    allowed_origins: list[AnyHttpUrl] = Field(default_factory=list)
    cookie_secure: bool = True

    object_store_root: Path = Path("./.data/artifacts")
    max_inline_bytes: int = Field(default=65_536, ge=1_024)
    max_parallel: int = Field(default=4, ge=1, le=32)
    fanout_timeout_seconds: int = Field(default=60, ge=1)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
