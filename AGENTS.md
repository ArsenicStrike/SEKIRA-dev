# AGENTS.md — Panduan Singkat untuk Agent & Kontributor

## 1. Tujuan

**SEKIRA** (Synthetic Entity for Kill-chain Reasoning & Attack) adalah framework
*agentic offensive security* untuk simulasi adversary APT-grade yang terotorisasi
dan ter-batas scope: satu **Mission Controller** (single-writer) menjalankan
long-horizon closed-loop (observe → orient → plan → verify → execute →
evaluate → reflect/commit) yang melintasi seluruh kill chain.

Prinsip wajib: *authorized & scoped* (deny-by-default), *sequential core*,
*bounded parallelism*, *fail-closed verifier*, *evidence-grounded* (klaim tanpa
bukti bernilai nol), *transparansi lineage*, dan *model-agnostic* via LiteLLM.

> DUAL-USE: hanya untuk sistem salinan/lab/cyber-range terotorisasi. Tidak
> pernah menarget sistem produksi nyata. Lihat `README.md` & `ETHICS.md`.

## 2. Arsitektur (Monorepo)

| Direktori | Isi |
| --- | --- |
| `backend/sekira/app/` | Composition root & entrypoint: `api.py`, `ws.py`, `mission_worker.py`, `execution_worker.py`, `cli.py`, `config.py` (typed settings, fail-fast) |
| `backend/sekira/modules/<m>/` | 13 slice vertikal: `artifacts, evaluation, execution, graph, knowledge, memory, mission, orchestration, planning, reporting, subtasks, transparency, verification`. Masing-masing punya `domain/`, `application/`, `adapters/` + `__init__.py` port publik |
| `backend/sekira/platform/` | Horizontal: `contracts/`, `persistence/`, `events/`, `llm/` (LiteLLM), `security/`, `observability/` |
| `frontend/` | React 19 + Vite + TS strict; `src/app/` (routes), `src/features/`, `src/shared/` (API client, WS, UI kit, `contracts/generated.ts` — hasil generate, **jangan edit**) |
| `contracts/` | JSON Schema Draft 2020-12 tunggal: `schemas/sekira.schema.json` + `examples/` (contract test) |
| `migrations/` | Alembic, skema PostgreSQL berversi |
| `scripts/` | `check_boundaries.py` (import boundary AST), `check_docs.py` (link/anchor/fence validasi) |
| `deploy/` | nginx + docker-compose |

**Storage**: PostgreSQL = SSOT; Redis/Neo4j/UI adalah **proyeksi**.
**Arah dependensi (wajib)**: `adapters → application → domain → contracts`.

**Dilarang**:
- `domain/` mengimpor framework/DB/LLM
- Modul A mengimpor adapter/tabel Modul B
- `platform/` mengimpor `modules/`
- Komponen frontend memanggil `fetch` langsung

## 3. Konvensi Kode

- **Python 3.12, uv**. Lint+format: `ruff` (line-length 100, double quotes,
  `select E,F,I,UP,B,SIM,ASYNC,RUF`; ignore RUF001–003). Type: `mypy --strict`
  di `backend/sekira`. Type hint wajib di batas publik.
- **Error & log**: error domain eksplisit (`ScopeViolation`,
  `VerificationRejected`) dipetakan ke API; tanpa `print`; logger terstruktur
  bawa `mission_id`, `turn_id`, `attempt_id`.
- **TS strict**; tipe sinkron dengan `contracts/`; store ternormalisasi (zustand).
- **Kontrak**: breaking change pada skema/event = naikkan `version`/
  `schema_version` (jangan patch diam-diam). ID ULID/UUID tidak di-reuse.
- **Config**: pydantic-settings dari env, divalidasi sekali di startup;
  tanpa global mutable; default selalu fail-closed.
- **LLM**: satu port `LLMClient` (LiteLLM), routing per peran, structured
  output JSON Schema, timeout/budget, redaksi input, hash prompt. LLM tanpa
  akses tool/state.
- **Verifier**: fungsi murni atas snapshot state + waktu + config; dapat
  diuji tanpa Docker/LLM.

## 4. Perintah

```bash
make bootstrap     # uv sync backend + pnpm install frontend
make check         # lint + typecheck + test + build + contracts-check + check-boundaries + check-docs + check-compose
make test          # pytest + vitest
make typecheck     # mypy + tsc
make lint          # ruff + eslint
make contracts     # generate ulang frontend/src/shared/contracts/generated.ts
make contracts-check  # kontrak konsisten & committed

make migration m="deskripsi"   # alembic revision --autogenerate
make migrate                   # alembic upgrade head
make dev-backend               # uvicorn (port 8000)
make dev-frontend              # vite dev
```

- **Backend tests**: `uv run --project backend pytest` (contract tests validasi
  `contracts/examples/` terhadap `contracts/schemas/`).
- **Frontend**: `pnpm --dir frontend test` / `build`.

## 5. Lokasi Docs Penting

- `docs/README.md` — indeks, prinsip wajib, glosarium (Leader, Mission, Turn,
  Intent, Fact, Evidence, SSOT, Bounded parallelism).
- `docs/design/` — `architecture.md` (NFR, modul, deployment),
  `loops.md` (**inti** loop & parallelism), `algorithms.md` (**inti**: MCGS+LATS,
  Verifier Cascade, Decomposed Reward), `workflow.md` (mission lifecycle,
  ATT&CK v20, finding/report), `execution.md` (broker, sandbox Docker, tmux/PTY),
  `data.md` (**katalog objek & ID prefix kanonik**), `api.md` (REST, WS, error
  model), `security.md` (threat model, kill switch), `benchmark.md` (DCR,
  anti-cheat), `frontend.md`, `engineering.md` (standar & boundary di atas),
  `operations.md` (runbook, backup).
- `docs/adr/` — ADR 0001–0010 (modular monolith, SSOT Postgres, fail-closed,
  model-agnostic, long-horizon loop, execution isolation, bounded parallelism,
  PTY, transparansi, stack).
- `contracts/README.md` — aturan versi kontrak & perintah regenerate.
- `README.md` + `ETHICS.md` + `SECURITY.md` — penggunaan & pelaporan.

## 6. Aturan Agent

1. **JANGAN ubah `frontend/src/shared/contracts/generated.ts`** — jalankan
   `make contracts` setelah memodifikasi `contracts/`.
2. **JANGAN** bypass `check_boundaries.py`; pelanggaran boundary = CI gagal.
3. Perubahan skema/event = perbarui `contracts/` + `data.md`/`api.md` + ADR
   (jika arsitektur) dalam **satu PR**.
4. Loop/algo/skema = update test deterministik (waktu palsu, seed tetap);
   tidak ada `sleep` panjang di test.
5. Regressi: bug verifier/scope wajib punya regression test.
6. DoD: test + docs kontrak + observability (event/log relevan) + ADR
   bila keputusan arsitektur berubah.
7. Jangan commit `.env`, secret, atau kredensial; lihat `SECURITY.md` untuk
   pelaporan kerentanan.

## 7. Struktur Modul Detail

```
backend/sekira/
  app/            # composition root, DI, workers, entrypoints
  platform/       # contracts, persistence, events, llm, security, observability
  modules/
    <modul>/
      domain/        # entity, aturan, port (tanpa framework)
      application/   # use case (mengimplementasi port domain)
      adapters/      # DB, Redis, Neo4j, Docker, LLM (konkret)
      __init__.py    # export port publik saja
```

Arah import yang diizinkan (compile-time):
```
adapters → application → domain → contracts
                     ↘ (port query) ↗
```
