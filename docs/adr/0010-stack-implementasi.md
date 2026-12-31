# 0010 — Stack Implementasi dan Kontrak Bersama

## Konteks

Dokumen desain menetapkan backend Python modular monolith, frontend TypeScript
strict, `uv`/`ruff`/`pytest`, dan Docker Compose, tetapi belum memilih
framework, library, package manager frontend, atau cara sinkronisasi kontrak.
Fondasi harus menjaga single source of truth kontrak dan quality gate yang
ketat sejak awal.

## Keputusan

- **Backend:** Python 3.12 (`>=3.12,<3.14`), FastAPI + Uvicorn, Pydantic v2
  dan `pydantic-settings`, SQLAlchemy 2 + psycopg 3 + Alembic, klien Redis
  dan Neo4j, serta `jsonschema` untuk validasi kontrak. LiteLLM dan Docker SDK
  menjadi extra opsional (`llm`, `execution`) agar composition root tetap
  ringan.
- **Frontend:** React 19 + Vite 8 + TypeScript 5.9 strict, `pnpm`, Vitest +
  Testing Library, dan ESLint. Routing memakai React Router (`react-router-dom`),
  store ternormalisasi memakai Zustand; pemanggilan REST/WS dibungkus klien
  `shared/`. Tema memakai token CSS Dark/Light/Red dengan enam tingkat alpha dan
  palet status terpisah dengan skala alpha yang sama.
- **Kontrak bersama:** JSON Schema Draft 2020-12 di
  `contracts/schemas/sekira.schema.json` adalah sumber kanonik. Backend
  memvalidasi instance dengan `jsonschema`; frontend menghasilkan tipe
  TypeScript lewat `json-schema-to-typescript`. Tipe hasil generate disimpan di
  repo dan CI memeriksa bahwa hasil regenerasi tidak berbeda.
- **Konfigurasi dan batas:** konfigurasi runtime divalidasi sekali saat startup;
  batas dependensi ditegakkan dengan pemeriksaan AST di CI. Quality gate
  dijalankan lewat Makefile dan GitHub Actions.

## Konsekuensi

**Positif:** satu kontrak untuk REST/WS/event/verdict; tipe Python dan
TypeScript dapat diuji bersama; toolchain ringan dan dapat dijalankan lokal
serta di container.

**Negatif:** perubahan skema mengharuskan regenerasi tipe dan commit hasilnya;
generator TypeScript mungkin tidak mengekspresikan seluruh validasi runtime
sehingga backend tetap wajib memvalidasi; versi framework perlu dipin dan
diperbarui berkala; stack frontend/backend belum mencakup autentikasi sesi
Leader yang akan ditambahkan pada tahap fitur.
