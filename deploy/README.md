# Deploy

Fondasi deployment lokal:

- `../Dockerfile` — image backend (API, migrasi, dan nanti worker/CLI).
- `../frontend/Dockerfile` — build static frontend dan serve via nginx.
- `../docker-compose.yml` — PostgreSQL, Redis, Neo4j, migrasi, API, frontend.
- `nginx/default.conf` — reverse proxy SPA, `/api/`, `/ws/`, `/health`.

Semua port host di-bind ke `127.0.0.1`. Kredensial di Compose hanya default
pengembangan dan wajib diganti lewat environment variable untuk deployment
nyata. Jangan menjalankan stack ini di host produksi atau jaringan target tanpa
isolasi yang disetujui.

```bash
make bootstrap
docker compose config
make compose-up
```

Image produksi harus dipin digest dan ditempatkan di belakang reverse proxy
TLS; PostgreSQL, Redis, Neo4j, object store, dan Docker socket tidak boleh
terekspos publik sesuai `docs/design/operations.md`.
