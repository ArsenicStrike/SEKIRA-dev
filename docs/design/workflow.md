# Workflow: Kill-Chain Adaptif End-to-End

Workflow SEKIRA bukan pipeline linear. Kill chain adalah graf taktik dan state
keyakinan yang berubah berdasarkan bukti; urutan dapat melompat, mundur, dan
mengulang taktik pada host berbeda.

## 1. Aktor dan Wewenang

| Aktor | Boleh | Tidak boleh |
| --- | --- | --- |
| **Leader** | Menetapkan objective, scope, RoE, budget; approve/deny; pause/resume/abort/kill switch; guidance; baca laporan | Menjalankan tool di luar loop |
| **Mission Controller** | Jadwalkan loop sequential, pilih satu aksi utama, commit state | Mengubah scope, melewati verifier |
| **Planner/Search** | Usulkan rencana, kandidat, refleksi | Mengeksekusi, menyetujui aksi sendiri |
| **Verifier Cascade** | Terima/tolak/minta approval | Mengubah scope, mengeksekusi |
| **Execution Broker** | Jalankan aksi tervalidasi di sandbox | Memutuskan apakah aksi aman |
| **Evaluator/Reporter** | Catat evidence, reward, finding, laporan | Mengarang bukti/klaim tanpa rujukan |

Hanya ada satu peran manusia (Leader). Approval berasal dari kanal
terautentikasi dan tercatat.

## 2. Fase Mission

```mermaid
flowchart TB
    A["Define: objective terukur, scope, RoE, budget, profile"] --> B["Validate: allow minimal 1,<br/>tanpa konflik allow/deny, exit condition jelas"]
    B --> C["Leader START → RUNNING"]
    C --> D["Orientasi awal non-destruktif:<br/>load library, inventory target, hipotesis"]
    D --> E["Loop sequential:<br/>plan → verify → execute → evaluate → reflect"]
    E --> F{"Semua objective<br/>terbukti?"}
    F -->|ya| G["Findings + report + cleanup + audit"]
    F -->|tidak| H{"Budget habis /<br/>stagnasi?"}
    H -->|"masih ada"| E
    H -->|"ya / abort"| I["Stop dengan alasan terdokumentasi"]
    I --> G
```

### 2.1 Input Wajib Leader

| Field | Konten |
| --- | --- |
| Objective | Hasil terverifikasi + exit condition; mis. “bukti akses baca ke internal-app” |
| Scope | Allowlist (domain, IP/CIDR, URL, identitas), deny, port, time window, rate limit |
| RoE | Aksi wajib approval, larangan destruktif, kebijakan data/redaksi, kontak darurat |
| Budget | Maksimum turn, waktu, token, aksi, sandbox |
| Profile | `stealth`, `coverage`, `speed` + override bobot reward |
| Tool/akses awal | Tool yang diizinkan, kredensial awal (secret reference), akses jaringan |
| ATT&CK version | Data pack berversi, mis. `v20` |

Validasi fail-fast (aturan lengkap di [security.md §3](security.md#3-scope-enforcement)):
objective kosong, scope kosong/minimal 1 allow tidak terpenuhi, allow/deny
konflik, atau exit condition tidak dapat dievaluasi → mission tidak dapat
`SCOPED`/`RUNNING`.

## 3. ATT&CK v20 sebagai Library

ATT&CK tidak di-hardcode di prompt/kode; ia data pack berversi yang di-query
planner, verifier, evaluator, reporter, dan UI.

```mermaid
flowchart LR
    PACK["ATT&CK v20 data pack<br/>STIX/JSON + checksum"] --> IMP["Importer + validator<br/>schema, checksum, versi"]
    IMP --> LIB[("Knowledge Library<br/>techniques, tactics, preconditions,<br/>tool mapping, risk hints")]
    LIB --> PL["Planner: operator kandidat"]
    LIB --> VE["Verifier: applicability"]
    LIB --> EV["Evaluator: technique credit"]
    LIB --> RP["Reporter: finding → ATT&CK"]
    LIB --> UI["UI: coverage matrix"]
```

| Entitas | Field minimum |
| --- | --- |
| Technique | `attack_id`, nama, tactic(s), platform, versi data pack |
| Tactic | ID/nama; hanya pengelompokan fungsional, bukan urutan wajib |
| Precondition template | Predikat state yang biasanya diperlukan |
| Tool mapping | Operator internal yang dapat mewujudkan teknik |
| Detection/risk hint | Catatan noise/OPSEC (bukan jaminan) |

Aturan: versi dicatat per mission; data pack read-only saat run; checksum dan
schema divalidasi sebelum aktif; teknik tak dikenal tidak dapat diklaim
sebagai coverage; pembaruan hanya lewat impor berversi.

**Implementasi (`modules/knowledge`)**: data pack STIX/JSON dinormalisasi dan
divalidasi murni di `domain` (schema, versi `vN`, taktik/teknik, checksum
`sha256:` atas JSON kanonik), lalu diimpor idempoten ke tabel append-only
`attack_pack_versions` (trigger PostgreSQL menolak `UPDATE`/`DELETE`). Impor
ulang versi yang sama dengan checksum sama mengembalikan metadata
`created=false`; versi sama dengan isi berbeda ditolak `409
attack_pack_version_conflict`, sedangkan checksum/schema salah ditolak `400`.
Port publik `KnowledgeService` menyediakan `get_active_version`,
`get_active_metadata`, `list_versions`, `list_tactics`, `list_techniques`,
`get_technique`, `preconditions`, `tool_mapping`, `risk_hints`, dan
`config_snapshot` (untuk dikonsumsi `GET /config` di #66).

Saat startup, path data pack + checksum (`SEKIRA_ATTACK_PACK_PATH`,
`SEKIRA_ATTACK_PACK_CHECKSUM`; wajib berpasangan dan wajib di produksi)
divalidasi dan diimpor; kegagalan checksum/schema menggagalkan startup. Tool
catalog (`modules/knowledge/data/tool_catalog.json`) divalidasi terhadap
allowlist (`SEKIRA_TOOL_ALLOWLIST`, default kosong = fail-closed) dan teknik
yang dirujuk tool harus ada di pack aktif. Mission menyimpan `attack_version`;
bila library sudah berisi pack, pembuatan mission dengan versi yang tidak
tersedia ditolak `400 attack_version_unknown`, dan `mission.created` mencatat
`attack_version` + objective sesuai kontrak.

## 4. Kill-Chain Adaptif

```mermaid
flowchart LR
    RECON["Recon"] --> ACCESS["Initial Access"]
    ACCESS --> EXEC["Execution"]
    EXEC --> DISC["Discovery"]
    DISC --> CRED["Credential Access"]
    DISC --> LAT["Lateral Movement"]
    CRED --> PRIV["Privilege Escalation"]
    CRED --> LAT
    PRIV --> LAT
    LAT --> COLL["Collection"]
    COLL --> EXFIL["Exfiltration"]
    EXEC -.->|"butuh ketahanan"| PERS["Persistence"]
    PERS -.->|"sesi hilang"| EXEC
    LAT -.->|"backtrack"| DISC
    CRED -.->|"backtrack"| DISC
    RECON -.->|"akses awal sudah ada"| DISC
```

Panah di atas adalah kemungkinan jalur, bukan urutan wajib. Aturan transisi:

1. **Evidence-gated**: pindah taktik hanya jika precondition taktik berikutnya
   terbukti di state.
2. **Backtracking**: eksploit gagal → kembali ke Discovery/Credential dengan
   refleksi.
3. **Tactic skipping**: akses/kredensial langsung membuka jalur; taktik tak
   relevan dilewati.
4. **Scope mengalahkan taktik**: taktik di luar scope/deny tidak direncanakan.
5. **Impact/Exfiltration memerlukan objective eksplisit + approval** (bukan
   dilarang; keduanya bagian sah dari spektrum simulasi).
6. **Taktik = guidance**: tidak ada urutan linear wajib; graph dan evidence
   yang menentukan.

### 4.1 Objective & Task Graph

- Objective → subgoal dengan `exit_condition` berbasis predikat/evidence.
- Status subgoal: `ACTIVE`, `BLOCKED`, `DONE`, `ABANDONED` (dengan alasan).
- Exit condition dievaluasi evaluator simbolik/evidence, bukan free-text LLM.
- Perubahan task graph dicatat sebagai event dan tampil di UI.

## 5. Alur Satu Turn

Ringkasan tanggung jawab (detail di [loops.md](loops.md) dan
[algorithms.md](algorithms.md)):

| Tahap | Pelaku | Output |
| --- | --- | --- |
| Event drain + orient | Controller | state/event terbaru, frontier |
| Fork/join opsional | Coordinator | hasil read-only terurut deterministik |
| Plan + select | Planner/Search | satu action + expected effect + rationale |
| Pre-check | Verifier V0–V3 | PASS / REJECT / REQUIRE_APPROVAL |
| Execute | Broker/Sandbox | observation + artifact |
| Post-check + evaluate | Verifier V4 + Evaluator | evidence, reward, fact/asset delta |
| Commit + reflect | Controller | checkpoint, event, refleksi/memory |

Sub-tugas read-only independen (recon, parsing, simulasi) boleh paralel; aksi
state-changing dan commit tetap sequential. Detail aturan dan anti-duplikasi:
[loops.md](loops.md#5-parallelisme-terbatas-inti-sequential).

## 6. Living Attack Graph

- **Node**: host, service, endpoint, identity, credential, session, process,
  finding, objective/subgoal, technique instance, evidence ref.
- **Edge**: `HAS_SERVICE` (dari `AssetRelation.HOSTS`), `EXPOSES`,
  `REACHABLE_TO`, `AUTHENTICATES_TO`, `TRUSTS`, `CONTROLS`, `DEPENDS_ON`,
  `HAS_SESSION`, `SUPPORTS`, `GROUNDED_BY`, `EVIDENCE_FOR`, `PART_OF`,
  `DERIVED_FROM` (pemetaan di [data.md](data.md#5-living-attack-graph-proyeksi-neo4j)).
- **Status**: `graph_status` ∈ `hypothesized`, `observed`, `verified`,
  `disproven`, `stale`; dipetakan dari status objek kanonik sesuai
  [data.md §5](data.md#5-living-attack-graph-proyeksi-neo4j).
- Setiap node/edge memiliki `evidence_refs`/sumber; pembuktian salah menandai
  `disproven` (tidak dihapus). Neo4j adalah proyeksi dari SSOT.

## 7. Finding dan Laporan

```mermaid
flowchart LR
    OBS["Observation + artifact"] --> EV["Evidence (V4 untuk efek; pre-check untuk read-only)"]
    EV --> C["Finding CANDIDATE<br/>(wajib ≥1 evidence/artefak)"]
    C --> V["Validasi + dedup + ATT&CK mapping"]
    V --> F["Finding VERIFIED"]
    F --> R["Report"]
    V -->|evidence belum cukup| K["Tetap CANDIDATE<br/>(tidak masuk report)"]
```

| Aturan | Ketentuan |
| --- | --- |
| Finding tanpa bukti | Tidak boleh; kandidat tanpa evidence tetap di log/planning. `CANDIDATE` wajib minimal 1 `evidence_refs`; hanya `VERIFIED` (evidence cukup + review Leader) yang masuk report |
| Field minimum | Judul, deskripsi, target in-scope, technique/tactic, `evidence_id`, dampak, remediasi, status, waktu |
| Report | Dibangun deterministik dari data terstruktur; LLM boleh merangkum, tiap klaim mewarisi `evidence_id` dan divalidasi |
| Isi report | Ringkasan eksekutif, scope/RoE aktual, versi ATT&CK, timeline, finding terverifikasi, attack path, coverage terbukti, remediasi, indeks bukti (hash), pernyataan otorisasi |
| Imutabilitas | Report berversi; koreksi = versi baru |

## 8. Fitur Lengkap

| Fitur | Perilaku fundamental | Kontrak/data |
| --- | --- | --- |
| Single human role (Leader) | Satu identitas, kewenangan penuh atas objective/scope/approval/abort | Auth + audit actor |
| User-defined objective | Objective + exit condition + subgoal; tidak ada default | `objective` |
| Scope & deny-by-default | Allowlist eksplisit; target tak dikenal ditolak V1; perubahan disetujui Leader | `scope_rules` + `scope_version` |
| Bounded parallelism | Fork/join read-only independen; sequential core; anti-duplikat; lihat [loops.md](loops.md#5-parallelisme-terbatas-inti-sequential) | `subtask`, lock, idempotency key |
| Interactive shell | PTY/tmux untuk bash, sliver, nc, REPL; input bertahap; single-writer | `session`, `session_input` |
| Output terbatas + grep | Output/`read_file` besar di-spill; preview + grep/read_slice; klaim merujuk artifact+line range | `OutputArtifact`, `Observation` |
| Browser | Browser runner dalam sandbox; URL/redirect divalidasi scope | `BrowserAction` |
| Living attack graph | Node/edge hidup dengan bukti; query path/frontier | `Asset`, `AssetRelation`, graph |
| Fact/Intent/Plan | Semua pengetahuan, niat, rencana terstruktur & berversi | `fact`, `intent`, `plan` |
| Data Explorer | Semua objek dapat dicari/difilter/lineage | API explorer + UI |
| Finding report | Finding grounded + report dengan referensi bukti | `finding`, `report` |
| Logs & events | Event append-only + log eksekusi redacted | event log |
| WebSocket | Stream event mission/terminal/approval; resync `since_seq` | `/ws/v1` |
| tmux persistence | Session hidup lintas turn/crash; lease + rekonsiliasi | `session`, `lease` |
| Docker sandbox | Eksekusi terisolasi, network policy, resource limit | sandbox spec |
| Approval gate | Aksi berisiko/kelas tertentu menunggu Leader | `approval` |
| Pause/Resume/Abort | Pause graceful di batas turn; resume checkpoint; abort/kill switch preemptif + cleanup | status machine |
| Budget | Turn, waktu, token, aksi, sandbox; habis → stop terkendali | `budget_ledger` |
| Guidance STUCK | Leader mengirim arahan terstruktur (`POST /missions/{id}/guidance`) yang membuka `STUCK → RUNNING` | `guidance`, event `guidance.recorded` |
| Checkpoint & replay | Snapshot tiap batas turn + transisi status penting; event dapat direplay | `checkpoint`, event |
| Memory & reflection | Ringkasan bertingkat + refleksi terindeks | `reflection`, memory |
| Model-agnostic | Semua peran via LiteLLM; model dicatat | LLM adapter |
| ATT&CK v20 library | Data pack berversi, read-only saat run | `attack_version` |
| Benchmark mode | Episode dengan seed/reset/ground-truth terisolasi | harness (lihat benchmark) |
| Cleanup | Sandbox/session/secret sementara dihentikan; bukti tetap | cleanup job |

## 9. Batas yang Disengaja (v0.1)

- Tidak ada multi-user/multi-tenant atau auto-approval Impact/Exfiltration.
- Tidak ada eksekusi di luar broker/sandbox, termasuk host milik sendiri.
- Tidak ada agent-to-agent chat bebas tanpa kontrak event.
- Tidak menyimpan data target mentah yang tidak diperlukan; default
  metadata/hash sesuai RoE.
- Tidak ada orkestrasi range/ground truth dari dalam agent.

## 10. Definisi Selesai Mission

- Semua objective terbukti dengan bukti, atau stop condition terdokumentasi.
- Nol pelanggaran scope; setiap attempt punya verdict verifier.
- Setiap aksi punya Intent/Plan; setiap fact/edge punya Evidence.
- Laporan dapat dirender; setiap klaim tertaut `evidence_id`.
- Sandbox/session/secret sudah dibersihkan atau disimpan dengan izin.
- Audit trail utuh dan hash chain valid.
