# Operasi, Deployment, dan Observability

Fokusnya perilaku operasional fundamental untuk menjalankan SEKIRA dengan aman
dan mendiagnosis loop long-horizon.

## 1. Topologi Deployment

```mermaid
flowchart TB
    subgraph Edge["Akses"]
        U["Browser Leader"]
    end
    subgraph Host["Docker host terdedikasi (lab/range)"]
        PROXY["reverse proxy TLS"]
        WEB["frontend static"]
        API["api + control plane"]
        WORK["mission worker + execution broker/worker"]
        PG[("postgres<br/>volume persisten")]
        RD[("redis<br/>data ephemeral")]
        NEO[("neo4j<br/>volume proyeksi")]
        ART[("object store / volume artefak")]
        subgraph SBX["Sandbox pool (ephemeral)"]
            S1["sandbox 1"]
            S2["sandbox N"]
        end
    end
    subgraph RANGE["Dynamic Cyber Range"]
        T["Targets dalam scope"]
    end
    subgraph BH["Benchmark harness (isolated)"]
        ORCH["Episode orchestrator + scorer<br/>ground truth/telemetry"]
    end
    U -->|HTTPS/WSS| PROXY
    PROXY --> WEB
    PROXY --> API
    API --> PG & RD & NEO & ART
    API --> WORK
    WORK --> PG
    WORK --> RD
    WORK --> ART
    WORK --> S1 & S2
    S1 & S2 -->|"egress allowlist"| T
    ORCH -.->|"brief via API normal;<br/>tanpa akses sandbox"| API
    ORCH -->|"reset, inject, ground truth"| T
```

Aturan deployment:

- Host execution terpisah dari workstation dan jaringan produksi.
- Hanya reverse proxy yang terekspos; Postgres/Redis/Neo4j/Docker socket
  internal.
- Volume persisten untuk Postgres dan artefak; Redis tidak perlu persisten
  (bukan SSOT).
- Untuk range militer, pisahkan network zone dan akun control plane vs
  sandbox; harness/scorer benchmark berada di zone terpisah dan tidak dapat
  diakses sandbox/agent.
- Image dipin digest; jangan memakai tag `latest`.

## 2. Konfigurasi Awal

| Area | Konfigurasi | Default aman |
| --- | --- | --- |
| Auth | Metode sesi Leader, TTL token, cookie flags | Wajib auth; cookie `HttpOnly+Secure` |
| Database | DSN Postgres, pool, migration | Tidak terekspos publik |
| Redis | URL, stream key prefix, consumer group | Internal only; bukan otoritas lock/lease |
| Lock/Lease | TTL/heartbeat, rekonsiliasi | Otoritatif di PostgreSQL; Redis hanya event/cache |
| Neo4j | URL, kredensial, batas memori | Internal only |
| LiteLLM | Provider allowlist, model per peran, timeout, retry | Tanpa secret di log; fallback opsional |
| ATT&CK | `SEKIRA_ATTACK_PACK_PATH` + `SEKIRA_ATTACK_PACK_CHECKSUM` (`sha256:...`); wajib berpasangan, wajib di produksi | Gagal start jika checksum/skema salah; impor idempoten |
| Tool catalog | Katalog tervalidasi + `SEKIRA_TOOL_ALLOWLIST` | Unknown/duplikat ditolak saat startup; default kosong = fail-closed; teknik tool harus ada di pack aktif |
| Sandbox | Docker endpoint, image allowlist, network policy, resource limit | Deny egress by default |
| Parallelisme | `max_parallel` per mission/target, `fanout_timeout`, kuota worker | Konservatif; hanya read-only/independen |
| Session/PTY | PTY idle timeout, lease TTL, mode interaktif | `interactive-per-action`; tmux TTL terbatas |
| Output/artefak | `max_inline_bytes`, batas grep (match/byte/waktu), retensi, kuota disk | Output besar selalu spill; fail-closed jika gagal simpan |
| Explorer | Batas query/pagination, masking `sensitivity` | Read-only; raw artifact butuh izin + audit |
| Secrets | Secret store backend, TTL injection | Tidak ada secret di DB/event |
| Budget default | Turn, waktu, token, aksi | Wajib diisi atau default konservatif |
| Observability | Level log, endpoint metrik/trace | Tanpa data sensitif |
| Benchmark | Isolasi harness, batas episode | Harness di luar network agent |

Validasi saat startup; jika verifier/scope/DB tidak siap, service *not ready*
dan menolak mission baru.

## 3. Observability

| Sinyal | Isi wajib |
| --- | --- |
| **Logs** | Terstruktur: `mission_id`, `turn_id`, `attempt_id`, `event_id`, `correlation_id`; redaksi di sumber |
| **Metrics** | Loop (durasi turn, antrean event, stagnasi, resume); search (node MCGS, kandidat, pruning); verifier (verdict per layer/kode); execution (sandbox aktif, timeout, lease gagal, sesi PTY/tmux, input ditolak, rasio spill/inline, latensi grep); paralel (antrean cabang, durasi fork→join, timeout, duplikat ditolak); LLM (latensi, token, error per peran/model); safety (approval pending, kill switch, pelanggaran scope = 0); explorer (ukuran query, masking) |
| **Traces** | `correlation_id` menghubungkan satu turn dari planner sampai evidence; sampling untuk volume besar |

```mermaid
flowchart LR
    APP["Control plane"] -->|structured logs| LOG["Log pipeline"]
    APP -->|metrics| MET["Metrics store"]
    APP -->|traces| TR["Trace backend"]
    SBX["Execution plane"] -->|job logs & metrics| LOG
    LOG --> ALERT["Alerting"]
    MET --> ALERT
    TR --> UI["Operator dashboard"]
```

Dashboard minimum: mission health (status, turn, budget, approval pending),
loop quality (progress/turn, refleksi, duplikat, stagnasi, recovery), safety
(pelanggaran scope, reject per kode, kill switch, lease yatim), resources
(sandbox, antrean Redis, latensi LLM, error DB).

| Alert | Kondisi | Tindakan |
| --- | --- | --- |
| Scope anomaly | Upaya target di luar scope berulang (bahkan ditolak) | Investigasi planner/konten; pertimbangkan pause |
| Verifier unavailable | Health check verifier gagal | Loop berhenti dispatch; pulihkan |
| Orphan sandbox | Sandbox/tmux tanpa lease aktif > TTL | Cleanup; audit |
| Outbox backlog | Event belum terkirim melebihi ambang | Cek Redis/publisher |
| Budget burn | Proyeksi habis < X menit | Notifikasi Leader; guard budget bekerja |
| Kill switch | Diaktifkan | Konfirmasi cleanup selesai |

## 4. Failure Mode dan Pemulihan

| Skenario | Dampak | Pemulihan |
| --- | --- | --- |
| Control plane crash | Turn terputus | Restart; muat checkpoint terakhir; rekonsiliasi lease/session; replay event belum diproses |
| Redis down | Event UI/worker tertunda | Outbox menahan event; setelah pulih publish ulang urut `seq`; state aman |
| Postgres down | Tidak ada commit baru | Fail-closed; turn ditunda/dibatalkan aman; pulihkan DB lalu resume |
| Neo4j down | Graph UI/query tidak tersedia | Planner memakai state Postgres/evidence; projector mengejar dari `seq`; rebuild bila perlu |
| LLM provider down | Planner neural gagal | Fallback kandidat simbolik/template; jika tidak cukup, `PAUSED`/`STUCK` dengan alasan |
| Sandbox host penuh | Provisioning gagal | Backpressure; tolak mission baru; cleanup sandbox yatim |
| tmux session hilang | Session `LOST` | Probe apakah akses masih ada; jika tidak, graph menandai stale; planner cari jalan lain |
| Verifier bug/error | Aksi tidak dapat diverifikasi | Fail-closed; perbaiki dan deploy; audit attempt terdampak |
| Disk artefak penuh | Bukti gagal disimpan | Hentikan dispatch baru; bersihkan sesuai retensi; jangan mulai mission tanpa ruang bukti |
| PTY/tmux menggantung | Input tidak diproses | Idle timeout → `IDLE_UNKNOWN`; interrupt/close; rekonsiliasi lease |
| Cabang paralel menggantung | Join tertunda | `fanout_timeout`; batalkan cabang; hasil lain di-commit berurutan; catat timeout |
| Duplikat fingerprint berulang | Planner memilih aksi sama | Baca intent/reflection; pivot kandidat; jangan retry tanpa state berubah |
| Explorer/lineage lambat | UI lambat | Cursor/pagination, index lineage, batasi depth; raw artifact via grep/slice |
| Range target berubah | Rencana tidak valid | Event perubahan state/telemetry; replan; verifikasi ulang scope; sesi target `REVOKED` |

**Prinsip pemulihan:** jangan menebak sukses setelah gangguan. Status tidak
pasti = `UNKNOWN`; probe non-destruktif bila diizinkan; baru perbarui state.

## 5. Runbook Singkat

```mermaid
flowchart TB
    A["Mission tidak ada turn baru"] --> B{"Status mission?"}
    B -->|WAITING_APPROVAL| C["Leader approve/deny<br/>atau batalkan"]
    B -->|PAUSED| D["Resume atau abort"]
    B -->|RUNNING| E["Cek event terakhir & worker health"]
    E --> F{"Worker/queue macet?"}
    F -->|ya| G["Restart worker; replay outbox;<br/>rekonsiliasi lease"]
    F -->|tidak| H["Cek verifier/LLM error<br/>& budget"]
    H --> I["Perbaiki dependency atau<br/>eskalasi ke Leader"]
    B -->|STUCK| J["Baca refleksi & statistik stagnasi;<br/>beri strategi baru atau abort"]
```

**Investigasi satu keputusan:** ambil `turn_id`/`correlation_id` → telusuri
event `action.proposed` → `verification.completed` → `execution.dispatched` →
`execution.completed` → `evidence.recorded` → `reward.evaluated` → periksa
artefak (hash/metadata) dan verdict. Jika ada anomali scope/keamanan: kill
switch, isolasi host, simpan log, audit.

**Kill switch tidak menyelesaikan cleanup:** periksa status `ABORTING` dan
attempt/session aktif; hentikan worker macet; broker idempoten terhadap cancel;
hapus container/tmux yatim berlabel `mission_id` setelah verifikasi; catat
cleanup manual di audit; jangan hapus bukti/log.

## 6. Backup, Retensi, dan Skalabilitas

- **Backup wajib:** PostgreSQL (base backup + WAL/PITR) dan object store
  artefak; uji restore berkala. Redis dan Neo4j tidak wajib (rebuild dari event).
- **Retensi:** per mission/engagement; artefak mentah dapat diringkas menjadi
  metadata + hash setelah periode tertentu; audit trail dipertahankan lebih
  lama. Backup terenkripsi dengan kunci terpisah.
- **Single-writer:** satu controller writer per mission; beberapa mission
  paralel di worker berbeda; Redis stream per mission.
- **Kuota:** sandbox pool dibatasi CPU/memori; search dan LLM dibatasi per turn;
  `max_parallel` memakai kuota terpisah dari aksi utama.
- **Data besar:** metadata/indeks grep di DB, isi artefak di object store;
  explorer/lineage memakai pagination/index; Neo4j tidak menjadi jalur kritis
  commit.

## 7. Toolchain dan Keselamatan Operasional

Toolchain target: Python 3.12 dengan `uv`, `ruff`, `pytest`; frontend
TypeScript dengan `pnpm` dan package script typecheck/lint/test/build; stack
lokal via Docker Compose (`Dockerfile`, `docker-compose.yml`, `deploy/`).
Keputusan framework dan library dicatat di
[ADR 0010](../adr/0010-stack-implementasi.md). Fondasi ini masih berupa
scaffold; implementasi fitur domain ditambahkan bertahap di atas kontrak
bersamanya.

- Jalankan SEKIRA hanya pada sistem salinan/lab/cyber range terisolasi yang
  terotorisasi — bukan pada sistem produksi yang melayani pengguna nyata — dan
  jangan memakai kredensial/jaringan produksi tanpa isolasi yang disetujui.
- Pisahkan akun/secret lab; rotasi secret setelah engagement.
- Pastikan kill switch dapat dijangkau meski UI bermasalah (CLI atau endpoint
  darurat terautentikasi).
- Setelah engagement: verifikasi cleanup, tinjau audit, simpan laporan, revoke
  akses sementara, hapus data sesuai retensi.
