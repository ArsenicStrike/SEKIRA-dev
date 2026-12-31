FROM python:3.15-slim-bookworm AS runtime

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./backend/
RUN uv sync --project backend --frozen --no-dev --no-install-project

COPY backend ./backend
COPY contracts ./contracts
COPY migrations ./migrations
COPY alembic.ini VERSION ./
RUN uv sync --project backend --frozen --no-dev \
    && groupadd --system sekira \
    && useradd --system --gid sekira --home-dir /app --shell /usr/sbin/nologin sekira \
    && mkdir -p /app/.data/artifacts \
    && chown -R sekira:sekira /app/.data

ENV PATH="/app/backend/.venv/bin:${PATH}"

USER sekira
EXPOSE 8000

CMD ["uvicorn", "sekira.app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
