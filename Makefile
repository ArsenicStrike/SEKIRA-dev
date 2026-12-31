SHELL := /bin/bash
UV := uv run --project backend
PNPM := pnpm --dir frontend

.PHONY: bootstrap format lint typecheck test build contracts contracts-check \
	check-boundaries check-docs check-compose check migrate migration dev-backend \
	dev-frontend compose-up compose-down compose-logs clean

bootstrap:
	uv sync --project backend
	$(PNPM) install --frozen-lockfile

format:
	$(UV) ruff format backend scripts
	$(UV) ruff check --fix backend scripts
	$(PNPM) exec eslint . --fix

lint:
	$(UV) ruff check backend scripts
	$(UV) ruff format --check backend scripts
	$(PNPM) lint

typecheck:
	$(UV) mypy backend/sekira
	$(PNPM) typecheck

test:
	$(UV) pytest
	$(PNPM) test

build:
	$(PNPM) build

contracts:
	$(PNPM) contracts:generate

contracts-check:
	$(PNPM) contracts:generate
	git diff --exit-code -- frontend/src/shared/contracts/generated.ts

check-boundaries:
	python3 scripts/check_boundaries.py

check-docs:
	python3 scripts/check_docs.py

check-compose:
	docker compose config -q

check: lint typecheck test build contracts-check check-boundaries check-docs check-compose

migrate:
	$(UV) alembic -c alembic.ini upgrade head

migration:
	@test -n "$(m)" || (echo "Usage: make migration m=\"deskripsi\"" && exit 1)
	$(UV) alembic -c alembic.ini revision --autogenerate -m "$(m)"

dev-backend:
	$(UV) uvicorn sekira.app.main:create_app --factory --reload --host 127.0.0.1 --port 8000

dev-frontend:
	$(PNPM) dev

compose-up:
	docker compose up --build

compose-down:
	docker compose down

compose-logs:
	docker compose logs -f

clean:
	rm -rf backend/.pytest_cache backend/.mypy_cache backend/.ruff_cache frontend/dist frontend/coverage
