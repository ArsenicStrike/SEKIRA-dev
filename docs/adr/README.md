# Architecture Decision Records

ADR mencatat keputusan arsitektur yang penting beserta alasan dan
konsekuensinya. Format ringkas: **Konteks → Keputusan → Konsekuensi**.
Keputusan baru tidak menghapus ADR lama; ADR baru dapat menggantikannya.

| ID | Keputusan | Status |
| --- | --- | --- |
| [0001](0001-modular-monolith-monorepo.md) | Modular monolith, monorepo, hybrid slicing | Accepted |
| [0002](0002-ssot-storage.md) | PostgreSQL SSOT, Redis Streams, Neo4j proyeksi | Accepted |
| [0003](0003-fail-closed-verifier.md) | Scope deny-by-default & Verifier Cascade fail-closed | Accepted |
| [0004](0004-model-agnostic-agents.md) | Peran multi-agent model-agnostic via LiteLLM | Accepted |
| [0005](0005-long-horizon-loop.md) | Loop closed-loop event-driven, MCGS+LATS, grounded reward | Accepted |
| [0006](0006-execution-isolation.md) | Eksekusi hanya lewat sandbox Docker + tmux + broker | Accepted |
| [0007](0007-bounded-parallelism.md) | Paralelisme terbatas dengan inti sequential, anti-duplikat | Accepted |
| [0008](0008-interactive-pty-bounded-output.md) | Shell interaktif PTY/tmux + output terbatas spill/grep | Accepted |
| [0009](0009-transparent-structured-entities.md) | Objek terstruktur & lineage penuh untuk semua data | Accepted |
| [0010](0010-stack-implementasi.md) | Stack implementasi dan kontrak bersama | Accepted |

## Menulis ADR Baru

1. Salin nomor berikutnya: `NNNN-judul-singkat.md`.
2. Isi: Konteks, Keputusan, Konsekuensi (positif/negatif), Alternatif yang
   ditolak, dan dampak pada dokumen/kontrak.
3. Tambahkan baris ke tabel di atas dalam PR yang sama.
