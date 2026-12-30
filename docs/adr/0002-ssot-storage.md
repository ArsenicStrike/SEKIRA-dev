# 0002 — PostgreSQL SSOT, Redis Streams, Neo4j sebagai Proyeksi

## Konteks

Loop long-horizon menghasilkan banyak event, bukti, dan perubahan graf.
Diperlukan sumber kebenaran yang transaksional dan dapat diaudit, event bus
untuk koordinasi real-time, serta query graf untuk living attack graph.

## Keputusan

- **PostgreSQL** adalah Single Source of Truth untuk state domain dan event
  log (pola outbox dalam transaksi yang sama).
- **Redis Streams** adalah event bus dan transport ephemeral (consumer
  group, wakeup, cache); **bukan** otoritas lock/lease—keduanya otoritatif di
  PostgreSQL. Redis boleh hilang dan dibangun ulang.
- **Neo4j** menyimpan living attack graph sebagai proyeksi yang dapat
  di-rebuild dari event; bukan jalur tulis utama.
- **Object store** menyimpan artefak bukti immutable dengan hash.
- Memory/context LLM bukan sumber kebenaran.

## Konsekuensi

**Positif:** tidak ada state berubah tanpa event; audit dan replay mungkin;
Neo4j/Redis tidak menjadi titik kehilangan data; UI dapat resync.

**Negatif:** proyeksi eventually consistent; perlu projector idempoten dan
monitoring backlog; event schema harus kompatibel.

**Alternatif ditolak:** Neo4j sebagai SSOT (transaksi lintas entitas dan
audit lebih sulit); event bus saja tanpa DB (kehilangan data); menyimpan
state hanya di memori agent (tidak dapat resume/audit).

**Dampak:** [data.md](../design/data.md), [api.md](../design/api.md).
