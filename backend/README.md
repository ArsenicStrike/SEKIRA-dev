# Backend

Modular monolith Python 3.12 dengan `uv`. Package utama ada di `sekira/`:

- `sekira/app/` — composition root dan entrypoint proses (`api`, `ws`,
  `mission_worker`, `execution_worker`, `cli`).
- `sekira/modules/<modul>/{domain,application,adapters}/` — vertical slice;
  hanya port publik yang diekspor lewat `__init__.py` modul.
- `sekira/platform/` — shared kernel (`contracts`, `persistence`, `events`,
  `llm`, `security`, `observability`); dilarang mengimpor `modules/`.

Aturan dependensi ditegakkan oleh `scripts/check_boundaries.py` dan dijalankan
di CI. Domain murni tidak boleh mengimpor framework, database, atau LLM.

Perintah dari root repo:

```bash
uv sync --project backend
uv run --project backend pytest
uv run --project backend ruff check backend scripts
uv run --project backend mypy backend/sekira
uv run --project backend uvicorn sekira.app.main:create_app --factory --reload
```
