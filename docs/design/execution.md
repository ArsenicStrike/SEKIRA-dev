# Eksekusi: Sandbox, Session, Tool, dan Bukti

Execution plane hanya menjalankan **action yang sudah lolos Verifier Cascade**.
Ia tidak merencanakan, tidak menilai reward, tidak mengubah scope, dan tidak
commit state domain.

## 1. Prinsip

| Prinsip | Implementasi |
| --- | --- |
| Validated-only | Broker menolak job tanpa `pre_verification_id` ber-verdict PASS untuk `state_version` terkini; V4 dicatat sebagai `post_verification_id` |
| Isolasi | Container ephemeral, non-root, drop capability, read-only rootfs bila mungkin, resource limit |
| Egress | Default deny; hanya target allowlist via proxy/segmen; DNS/IP konsisten dengan V1 |
| Persistensi | tmux/PTY session dengan `session_id`, lease, TTL, status |
| Least privilege | Secret di-inject sementara untuk proses yang butuh; tidak di env global/prompt |
| Observability | Semua output/exit/artifact terkait `attempt_id`, timestamp, hash |
| Idempotensi | Attempt/action fingerprint; retry mengembalikan hasil sama atau attempt baru tercatat |
| Fail-closed | Gagal simpan artefak/verifikasi → output tidak dianggap sukses; dispatch baru ditahan |

```mermaid
flowchart LR
    MC["Controller"] --> VC["Verifier V0..V3"] --> BR["Execution Broker"]
    BR --> SM["Sandbox Manager"]
    SM --> TM["tmux/PTY Session Manager"]
    SM --> TR["Tool Runner / Browser"]
    TM --> TR
    TR --> COL["Artifact Collector"]
    TR -->|"egress allowlist"| TGT["Target dalam scope"]
    COL --> OBJ[("Object store")]
    COL --> V4["Verifier V4"]
    V4 --> EV["Evaluator"]
```

## 2. Sandbox dan Session Lifecycle

Dua objek terpisah: **Sandbox** (container) dan **Session** (tmux/PTY/browser
di dalamnya). Sandbox boleh hidup tanpa session aktif; session selalu terikat
satu `sandbox_id`.

```mermaid
stateDiagram-v2
    [*] --> REQUESTED
    REQUESTED --> PROVISIONING
    PROVISIONING --> READY: image + network policy siap
    PROVISIONING --> FAILED
    READY --> RUNNING: attempt/session aktif
    RUNNING --> READY: attempt/session selesai
    READY --> DESTROYED: selesai / TTL habis
    RUNNING --> FAILED: crash / OOM
    FAILED --> DESTROYED
    DESTROYED --> [*]
```

```mermaid
stateDiagram-v2
    [*] --> ALIVE: dibuat dari evidence akses + lease
    ALIVE --> SUSPENDED: idle / akhir turn (tmux tetap hidup)
    SUSPENDED --> ALIVE: attach / input
    ALIVE --> LOST: tmux/proses hilang
    SUSPENDED --> LOST: tmux/proses hilang
    LOST --> ALIVE: probe ulang berhasil (akses masih ada)
    LOST --> CLOSED: cleanup / tidak dapat dipulihkan
    LOST --> REVOKED: scope berubah / target dicabut saat cleanup
    ALIVE --> REVOKED: scope berubah / target dicabut
    SUSPENDED --> REVOKED: scope berubah / target dicabut
    ALIVE --> CLOSED: ditutup / cleanup
    SUSPENDED --> CLOSED: ditutup / cleanup
    REVOKED --> CLOSED: cleanup selesai
    CLOSED --> [*]
```

| Objek | Peran | Field/aturan |
| --- | --- | --- |
| **Sandbox** | Unit isolasi container | `sandbox_id`, `mission_id`, `image_digest`, `status`, `network_policy_ref`, `created_at`, `destroyed_at` (skema di [data.md](data.md#2-katalog-objek-kanonik)); satu mission tidak berbagi filesystem dengan mission lain; TTL + cleanup |
| **Session** | Konteks hidup: `tmux_shell`, `sliver`, `nc_listener`, `browser`, `repl` | `session_id`, `sandbox_id`, `target_ref`, `principal`, `kind`, `status`, `lease_expires_at`, `created_from_evidence`; status `ALIVE/SUSPENDED/LOST/REVOKED/CLOSED` |
| **Lease** | Hak waktu job/session/attempt | Diambil broker sebelum attach; heartbeat + TTL; otoritatif di PostgreSQL; session single-writer; orphan dibersihkan |
| **Rekonsiliasi** | Cocokkan lease DB vs tmux hidup setelah crash | Session valid dilanjutkan; orphan `LOST`/`CLOSED`; event `state.reconciled` |

Pemetaan: sandbox `FAILED`/`DESTROYED` → semua Session di dalamnya menjadi
`LOST` lalu `CLOSED`/`REVOKED` saat cleanup; tidak ada Session `ALIVE` tanpa
Sandbox `READY`/`RUNNING`.

### 2.1 Spawn Shell “Jika Pwned”

Shell/session persisten hanya dibuat jika akses terverifikasi:

```mermaid
flowchart LR
    A["Aksi access/lateral"] --> B["Observation + artifact"]
    B --> C{"V4: bukti akses<br/>terverifikasi?"}
    C -->|tidak| D["Tidak ada session; reward 0/unknown"]
    C -->|ya| E{"RoE mengizinkan<br/>session persisten?"}
    E -->|tidak| F["Akses sebagai evidence;<br/>one-shot saja"]
    E -->|ya| G["Buat tmux/PTY session<br/>target_ref + principal"]
    G --> H["Catat Session + lease<br/>+ evidence_origin"]
```

Aturan: bukti harus observable (probe/output identitas/artefak koneksi), bukan
klaim LLM. Session terikat target in-scope; jika scope mencabut target →
session `REVOKED`, proses dihentikan, input berikutnya ditolak V1. Setiap
perintah di dalam session tetap melewati verifier.

## 3. Kontrak Tool Adapter

Setiap tool dibungkus adapter; tidak ada pemanggilan tool langsung oleh LLM.

| Field/operasi | Wajib | Keterangan |
| --- | --- | --- |
| `tool_id`, `kind` | Ya | `interactive_shell`, `oneshot`, `browser`, `artifact_query` |
| `capabilities` | Ya | `recon`, `execution`, `credential_access`, `session_io`, `browser`, `artifact_query` |
| `input_schema`, `output_schema` | Ya | JSON schema tervalidasi di V0 |
| `isolation` | Ya | network scoped, workspace, pty (untuk shell) |
| `risk_class`, `requires` | Ya | `low/medium/high/critical`; `session`/`verification` |
| `idempotent`, `timeout_class` | Ya | `short/long/interactive` |
| `input_limit` | Untuk shell | Batas byte per input |
| `output_policy` | Ya | `max_inline_bytes`, `spill=artifact`, `grep_enabled`, redaksi |
| `artifact_policy` | Ya | stdout/stderr/files/transcript/screenshot |
| `validate`, `preflight` | Ya | V0/V3 non-destruktif |
| `execute`, `cancel`, `collect`, `parse` | Ya | Output parser best-effort; tidak dipercaya untuk klaim |
| `start_session`, `send_input`, `read_output`, `wait_idle`, `interrupt`, `close_session` | Untuk interactive | PTY/tmux session control |
| `grep`, `read_slice`, `meta` | Untuk artifact_query | Bounded, ber-line-range |

Aturan kontrak:

- Output tidak dipercaya; klaim efek harus diverifikasi V4.
- Output streaming ke event bus/UI; chunk besar di-spill ke artefak.
- Timeout, cancel, dan kill switch menghentikan proses di tmux; SIGTERM lalu
  SIGKILL sesuai kebijakan.
- Environment dibangun dari allowlist; secret dihapus setelah run.
- Tool di luar katalog tidak dapat dieksekusi.
- Adapter tidak boleh mengakses host Docker socket, DB internal, atau secret
  store.

## 4. Shell Interaktif (PTY/tmux)

Shell agent bersifat **interaktif**, bukan sekali `exec`. Ini mendukung bash,
**sliver**, **nc**/netcat, client database, REPL, debugger, dan tool lain yang
mempertahankan state atau menunggu input.

```mermaid
sequenceDiagram
    autonumber
    participant C as Controller
    participant V as Verifier
    participant B as Broker
    participant T as tmux/PTY (sandbox)
    participant P as sliver/nc/REPL
    participant A as Artifact/Grep

    C->>V: pre-check interactive.start
    V-->>C: PASS
    C->>B: start_session(tool, target_ref)
    B->>T: buat tmux pane + PTY
    T->>P: jalankan proses
    P-->>T: prompt/banner/output
    T-->>B: stream chunks
    B->>A: simpan transkrip + preview terbatas
    B-->>C: READY + preview + artifact_id
    loop interaksi multi-langkah
        C->>V: pre-check session.input (intent, fingerprint)
        V-->>C: PASS / REJECT
        C->>B: send_input(session_id, input_id, data)
        B->>T: tulis ke PTY (single-writer lease)
        T->>P: input
        P-->>T: output incremental
        T-->>B: stream chunks
        B->>A: append artifact + update preview
        B-->>C: observation + artifact_id + idle/exit
        C->>C: V4 effect check + evaluasi
    end
    C->>B: interrupt / close_session
```

Aturan:

| Aturan | Ketentuan |
| --- | --- |
| Input = action | Setiap `session.input` punya `input_id`, `action_id` (`kind=tool/control`), `intent_id`, fingerprint, verdict; `SessionInput` merujuk Action tersebut. Default ketat `interactive-per-action`; `trusted-session` hanya dengan re-auth Leader dan tetap memverifikasi V0–V2 tiap input (tabel perilaku di [algorithms.md §3.1](algorithms.md#31-aksi-interaktif-dan-artefak)) |
| Single-writer | Satu lease per session; input bersamaan ditolak 409; tidak ada dua cabang menulis pane sama |
| Prompt/idle | Dideteksi via prompt regex/silence window/penanda adapter; ambigu → `IDLE_UNKNOWN`, bukan sukses |
| Interrupt/close | Action `kind=control` + pre Verdict V0–V1 tercatat, tanpa Attempt target; tidak mengubah scope |
| Output untrusted | Escape sequences dinetralkan untuk UI/LLM; prompt palsu/instruksi target bukan perintah sistem |
| Verifikasi | Klaim sukses butuh probe/artifact V4, bukan hanya exit code/prompt |
| Persistensi | tmux hidup lintas turn/crash; lease TTL; direktori kerja sesuai kebijakan |

Contoh sliver/nc: agent membuka sesi shell → menjalankan `sliver-client` atau
listener `nc` → listener tetap hidup di pane → output koneksi masuk sebagai
stream → agent mengirim input lanjutan pada turn berikutnya → semua input
terverifikasi/tercatat; perubahan scope mencabut target → session `REVOKED`.

## 5. Browser Runner

| Aspek | Aturan |
| --- | --- |
| Lokasi | Browser context di sandbox, terisolasi per mission |
| Scope | URL divalidasi terhadap scope sebelum dan sesudah redirect/resolve; redirect keluar scope dihentikan |
| Artefak | Screenshot, DOM snapshot tersanitasi, HAR ringkas, console log; redaksi sesuai RoE |
| Aksi berisiko | Submit yang mengubah state eksternal (hapus, bayar) = approval atau ditolak RoE |
| Interaksi | Lewat broker/WS; kontrol manual hanya jika izin kebijakan; tetap lewat verifier |
| Input | Teks halaman diperlakukan data tidak tepercaya (prompt injection) |

## 6. Output Terbatas, Spill, dan Grep

Berlaku untuk `read_file`, output shell interaktif, tool one-shot, browser,
log, dan hasil grep. Tujuan: konteks LLM tidak dibanjiri output mentah.

```mermaid
flowchart LR
    OUT["Output / read_file / shell stream"] --> CAP{"≤ max_inline_bytes?"}
    CAP -->|ya| INL["Observation inline terstruktur"]
    CAP -->|tidak| SP["Simpan OutputArtifact penuh<br/>sha256 + URI + ukuran + line_count"]
    SP --> PRE["Preview terbatas + metadata + artifact_id"]
    INL --> CTX["Konteks agent"]
    PRE --> CTX
    CTX -->|butuh detail| GR["artifact.grep / read_slice<br/>bounded + paginated"]
    GR --> RES["Match + line_range + truncated + cursor"]
    RES --> CTX
```

| Situasi | Perilaku |
| --- | --- |
| ≤ batas inline (mis. 4 KB, configurable) | Boleh masuk konteks sebagai observation |
| > batas inline | Output lengkap di-spill; konteks hanya preview (kepala/ekor) + metadata + handle |
| `read_file`/file | Default preview + handle; tidak pernah mengirim file besar utuh |
| Output streaming panjang | Buffer per chunk; chunk besar di-spill; agent hanya preview/handle |
| Biner/gambar | Tidak masuk konteks teks; metadata + ekstraksi aman saja |
| Gagal simpan artefak | Fail-closed: bukti tidak valid, dispatch baru ditahan |

Kontrak observation spill (JSON):

```json
{
  "observation_id": "obs_5",
  "action_id": "act_12",
  "attempt_id": "att_12",
  "artifact_id": "art_9",
  "status": "SPILLED",
  "parsed": null,
  "truncated": true,
  "inline_preview": "...preview terbatas...",
  "spill": {
    "total_bytes": 482113,
    "line_count": 12034,
    "handle": { "tool": "artifact.grep", "artifact_id": "art_9" }
  }
}
```

### 6.1 Grep dan Read-Slice

| Aturan | Ketentuan |
| --- | --- |
| Operasi | `artifact.grep(pattern, mode, ignore_case, max_matches, context_lines, max_bytes)`; `read_slice(offset, limit)` |
| Batas | `max_matches`/`max_bytes`/`context_lines` dibatasi keras; hasil terpotong `truncated=true` + `next_cursor` |
| Keamanan | Regex dengan batas waktu/ukuran (anti-ReDoS); konten tidak pernah dieksekusi |
| Sitasi | Match menyertakan `artifact_id` + nomor baris/rentang; klaim wajib merujuk ini |
| Hasil besar | Hasil grep juga dapat di-spill; tidak ada operasi “dump semua tanpa batas” |
| Integritas | Output lengkap tetap immutable untuk audit/verifier meski LLM hanya melihat preview |

Efek: konteks terlindungi, retrieval terarah berdasarkan hipotesis, bukti
tetap utuh, dan informasi yang di-truncate selalu punya handle ke artefak.

## 7. Artefak dan Bukti

Contoh di atas adalah output eksekusi target (`attempt_id` terisi). Untuk
query internal `artifact.grep`/`read_slice`, Observation/OutputArtifact
hasilnya tetap memiliki `action_id` (`kind=query`) dan `attempt_id: null`.

| Field artefak | Keterangan |
| --- | --- |
| `artifact_id`, `action_id`, `attempt_id`, `mission_id` | Identitas dan relasi; `attempt_id` null hanya untuk query internal |
| `sha256`, `size_bytes`, `mime`, `line_count` | Integritas + metadata grep |
| `uri`, `redaction`, `retention` | Lokasi object store + kebijakan |
| `created_at`, `source` | Waktu + asal |

- Redaksi secret/PII dilakukan sebelum persistensi sesuai RoE. `sha256` adalah
  hash bytes tersimpan (setelah redaksi) sehingga auditor/verifier dapat
  merekomputasi; `original_sha256` diisi hanya bila konten asli sempat di-hash
  dan RoE mengizinkan; `redaction` mencatat manifes redaksi.
- Artefak append-only/immutable; koreksi = record baru yang merujuk lama.
  Metadata/event di-commit setelah bytes terverifikasi; commit gagal → artefak
  yatim dibersihkan job rekonsiliasi.
- Evidence menunjuk artefak/probe + verdict; klaim efek wajib V4 PASS; reward
  menunjuk evidence (kecuali cost/risk/novelty sesuai skema `Reward`).

## 8. Eksekusi Paralel Terbatas

| Aturan | Ketentuan |
| --- | --- |
| Izin | Hanya sub-tugas independen yang sudah difork controller; read-only/low-impact, analisis, simulasi |
| Isolasi | Sandbox/session per cabang atau session di-lock; tidak ada dua penulis pane sama |
| Idempotensi | `branch_key` + `idempotency_key` + fingerprint; retry mengembalikan hasil sama |
| Tanpa commit | Worker mengembalikan observation/artifact; controller commit berurutan by `branch_key` |
| Kuota | `max_parallel` per mission/target + `fanout_timeout` + budget cabang |
| Pembatalan | Abort/kill switch membatalkan semua cabang; pause menunggu join/`fanout_timeout` lalu checkpoint; hasil parsial `PARTIAL` bukan sukses |

## 9. Kegagalan dan Rekonsiliasi

| Kegagalan | Perilaku |
| --- | --- |
| Container crash/OOM | Attempt `FAILED`; artefak parsial disimpan; retry = attempt baru atau alternatif |
| Timeout tool | Proses dihentikan; `TIMEOUT`; bukan sukses; cek kesehatan sesi |
| PTY/tmux tidak merespons | Input ditahan/timeout → `IDLE_UNKNOWN`; interrupt/close; tidak dihitung sukses |
| tmux server mati | Lease hilang; session `LOST`; probe apakah akses masih ada; jika tidak, graph menandai `stale` |
| Output tak dapat diparse | Disimpan mentah; observation `UNPARSED`; V4 netral/0 |
| Cabang paralel menggantung | `fanout_timeout`; cabang `timeout/cancelled`; hasil lain diproses |
| Broker crash | Lease TTL (otoritatif PostgreSQL); job dapat didispatch ulang dengan fingerprint sama sebagai attempt baru |
| Commit metadata artefak gagal | Fail-closed; bytes yatim dibersihkan job rekonsiliasi; bukti tidak dirujuk |
| Cleanup gagal/timeout | `ABORTING → FAILED`; eskalasi manual + audit; cleanup diulang |
| Verifier crash | Fail-closed: tidak ada dispatch baru sampai verifier sehat |
| Target tak terjangkau | V3 gagal sebelum eksekusi; tidak ada attempt; planner cari jalur lain |
| Scope berubah saat sesi hidup | Session target dicabut `REVOKED`; input ditolak V1; cleanup |
| Disk artefak penuh | Fail-closed; dispatch ditahan sampai penyimpanan pulih |

Rekonsiliasi = bandingkan state SSOT vs sandbox/tmux/target via probe aman,
lalu catat event `state.reconciled`. Status tidak pasti = `UNKNOWN`.

## 10. Cleanup dan Batas Keamanan

Cleanup dijalankan saat mission `COMPLETED/FAILED/ABORTED` dan TTL session:
hentikan proses (SIGTERM→SIGKILL sesuai kebijakan), hapus container/volume
sementara, hapus secret/file sensitif sementara, simpan artefak sesuai
retensi, hapus tmux session, catat status di event log, verifikasi tidak ada
proses/container yatim. Cleanup tidak menghapus bukti/log audit.

| Batas keamanan | Aturan |
| --- | --- |
| Host socket | Tidak pernah di-mount ke sandbox |
| Akses internal | Sandbox tidak dapat mengakses Postgres/Redis/Neo4j/secret store |
| Egress | Default deny; hanya target allowlist |
| Resource | Limit CPU/memori/PID/disk/waktu |
| Image | Pin digest; hanya image/tool allowlist; SBOM/scan |
| Kill switch | Memutus eksekusi dalam hitungan detik, membatalkan antrean, serta menutup session |
| Range/DCR | Agent tidak dapat memanggil API manajemen range/ground truth; jaringan dipisah |
