from fastapi import FastAPI

from sekira import __version__
from sekira.app.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory; fails fast if required configuration is absent."""

    cfg = settings or get_settings()
    docs_enabled = cfg.environment != "production"
    app = FastAPI(
        title="SEKIRA API",
        version=__version__,
        docs_url="/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.settings = cfg

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "sekira", "version": __version__}

    return app
