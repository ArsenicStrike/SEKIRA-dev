# 0001 — Modular Monolith, Monorepo, Hybrid Slicing

## Konteks

SEKIRA menggabungkan loop agentik, verifier keamanan, eksekusi sandbox, graf,
dan UI real-time. Microservice sejak awal akan menambah beban operasional dan
konsistensi tanpa kebutuhan skala yang terbukti. Namun kode juga tidak boleh
menjadi satu gumpalan yang tidak berbatas.

## Keputusan

- Satu **monorepo** berisi backend Python, frontend TypeScript, docs, dan
  deployment.
- Backend adalah **modular monolith** dengan batas modul yang ditegakkan
  (vertical slices: mission, orchestration, subtasks, planning, verification,
  execution, artifacts, evaluation, graph, knowledge, reporting, memory,
  transparency; horizontal platform: contracts, persistence, events, llm,
  security, observability).
- Satu deployment, beberapa entrypoint proses (API, worker, execution worker,
  CLI) dari image yang sama.
- Frontend memakai **hybrid slicing** berdasarkan fitur (mission, graph,
  terminal, findings, approvals, explorer, reports, operations).

## Konsekuensi

**Positif:** transaksi sederhana, debugging lintas modul mudah, deployment
ringan, kontrak bersama.

**Negatif:** disiplin batas modul harus dijaga lewat review dan pemeriksaan
impor; satu proses yang crash dapat memengaruhi lebih banyak fungsi (mitigasi:
pemisahan worker dan fail-closed).

**Alternatif ditolak:** microservice per komponen (terlalu berat untuk v0.1);
satu paket tanpa boundary (sulit diuji dan dirawat); polyrepo (kontrak
frontend/backend sulit disinkronkan).

**Dampak:** aturan dependensi di [engineering.md](../design/engineering.md)
dan [architecture.md](../design/architecture.md).
