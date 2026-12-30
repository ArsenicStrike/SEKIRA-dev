# Loop dan Orkestrasi Long-Horizon

## 1. Invarian Loop

| Invarian | Aturan |
| --- | --- |
| Single-writer | Satu Mission Controller aktif per mission; hanya controller yang commit state domain. |
| Satu aksi utama | Pada satu waktu hanya satu aksi state-changing berjalan per mission. |
| Evidence-driven | Keputusan berikutnya membaca state dari SSOT + evidence, bukan hanya riwayat chat. |
| Fail-closed | Tidak ada eksekusi sebelum Verifier Cascade lulus dan scope cocok. |
| Bounded work | Setiap turn/cabang dibatasi budget node search, token, waktu, dan jumlah aksi. |
| Resumable | State di-checkpoint setiap batas turn dan transisi status mission penting; crash/pause dilanjutkan dari checkpoint. |
| Deterministic join | Hasil cabang paralel diurutkan `branch_key` lalu di-commit berurutan. |

## 2. Tiga Skala Waktu

```mermaid
flowchart TB
    MACRO["MACRO: Mission — objective Leader, RoE, budget<br/>jam–hari, ratusan–ribuan turn"]
    MESO["MESO: Objective / Campaign — subgoal terverifikasi<br/>puluhan–ratusan turn"]
    MICRO["MICRO: Turn — observe → orient → plan → verify → execute → evaluate → reflect"]
    MACRO -->|dekomposisi| MESO -->|dekomposisi| MICRO
    MICRO -->|evidence, reward, fact| MESO -->|progress, finding| MACRO
```

## 3. Empat Mode Loop

| Mode | Kapan dipakai | Karakter |
| --- | --- | --- |
| **Sequential** | Aksi tunggal terencana, tugas mekanis, pipeline offline/backfill | Urutan tetap, deterministik, baseline |
| **Closed-loop** | Mode utama mission | Observasi mengubah belief; keputusan berikutnya bergantung bukti |
| **Event-driven** | Selalu aktif untuk hasil async, approval, scope, timer | Antrean persisten; handler idempoten; preemption event kritis |
| **Multi-agent** | Pemisahan peran/model | Peran berbagi blackboard; kontrak terstruktur; model-agnostic via LiteLLM |

### 3.1 Closed-Loop

```mermaid
flowchart TB
    O["OBSERVE: event, output, artifact, probe"] --> OR["ORIENT: update world state, graph, fact, hipotesis"]
    OR --> G{"Objective terbukti?"}
    G -->|ya| DONE["COMPLETED + laporan"]
    G -->|tidak| B{"Budget/izin tersedia?"}
    B -->|tidak| STOP["PAUSED/FAILED/ABORTED"]
    B -->|ya| P["PLAN + SELECT<br/>satu aksi utama"]
    P --> V["VERIFY V0..V3"]
    V -->|REJECT| R["REFLECT + simpan kegagalan"]
    R --> P
    V -->|REQUIRE_APPROVAL| H["WAITING_APPROVAL: Leader"]
    H -->|deny/expired/invalid| R
    H -->|approve: re-check V0..V3<br/>+ state_version/fingerprint| X["EXECUTE sequential"]
    V -->|PASS| X
    X --> EV["EVALUATE: V4 + reward + fact/evidence"]
    EV --> R2["REFLECT + MEMORY + CHECKPOINT"]
    R2 --> O
```

### 3.2 Event-Driven

```mermaid
flowchart LR
    SRC["tool.result, approval.decided, scope.changed,<br/>timer, kill_switch, subtask.joined"] --> BUS["Redis Streams per mission<br/>at-least-once + seq"]
    BUS --> ROUTE{"Prioritas"}
    ROUTE -->|1. preempt| K["kill_switch / scope.changed / abort"]
    ROUTE -->|1b. graceful| PZ["pause: berhenti di batas turn"]
    ROUTE -->|2. pending| A["lanjutkan approval / turn"]
    ROUTE -->|3. hasil| E["evaluasi observation / subtask join"]
    ROUTE -->|4. tick| T["mulai turn baru bila idle"]
    ROUTE -->|duplikat/usang| N["idempotent no-op + ACK"]
```

Aturan event:

- Event preemptif (`kill_switch`, `scope.changed`, `abort`) membatalkan turn
  dan mengirim sinyal cancel ke sandbox/session (scope.changed juga mencabut
  session target terdampak).
- `pause` bersifat graceful: tidak membatalkan aksi/cabang yang sedang berjalan;
  scheduler berhenti di batas turn/join, checkpoint, lalu `PAUSED`. Tidak ada
  fork/dispatch baru setelah pause diminta.
- Event lain (approval, hasil tool, subtask join, tick) masuk inbox persisten
  dan diproses di batas turn; event memiliki `event_id` unik dan `seq` monoton
  per mission, duplikat/`seq` lebih kecil diabaikan.
- Timer (timeout tool, deadline approval, heartbeat) dimodelkan sebagai event;
  `approval.expired`/`approval.invalidated` mengembalikan mission ke `RUNNING`
  untuk refleksi/replan.

### 3.3 Multi-Agent Model-Agnostic

```mermaid
flowchart LR
    L["Leader"] --> CMD["Commander / Controller"]
    CMD <--> BB[("Blackboard: Mission State + Event + Evidence")]
    PLAN["Planner"] <--> BB
    SEARCH["Searcher/Critic (MCGS+LATS)"] <--> BB
    ANA["Analyst"] <--> BB
    REP["Reporter"] <--> BB
    CMD -->|assign task + budget| PLAN --> SEARCH
    SEARCH -->|action terpilih| CMD
    CMD -->|dispatch terverifikasi| OPS["Operator / Broker"]
    PLAN & SEARCH & ANA & REP -.-> LLM["LiteLLM<br/>routing per peran"]
```

| Aturan peran | Alasan |
| --- | --- |
| Peran = kontrak input/output JSON tervalidasi | Tidak ada percakapan bebas tanpa batas |
| Satu penulis per field; hanya controller/evaluator commit | Mencegah konflik state |
| Planner/reflector tanpa akses tool | Eksekusi hanya lewat verifier + broker |
| Context tiap peran hanya slice relevan | Hemat token, kurangi drift dan injection |
| Model per peran dicatat; fallback simbolik tersedia | Model-agnostic dan tahan kegagalan provider |
| Peran tidak dapat menyetujui approval | Tidak ada self-approval; hanya Leader atau policy RoE eksplisit |

## 4. Algoritma Scheduler Turn

Urutan pemrosesan per kesempatan:

1. Drain event: `kill_switch`/scope/abort → preempt; `pause` → berhenti setelah
   turn berjalan; `approval`/hasil tool → lanjutkan.
2. Ambil lock single-writer mission (PostgreSQL); jika mission tidak RUNNING
   atau pause/kill diminta, berhenti.
3. Build working context: objective aktif, frontier, ringkasan, guidance,
   evidence relevan (retrieval), refleksi terindeks.
4. Jika rencana/frontier aktif memiliki pekerjaan independen yang layak dan
   tidak ada pause/kill: fork sub-tugas bounded, tunggu join/`fanout_timeout`,
   commit hasil per `branch_key`.
5. Planner + search memilih **satu** aksi utama (atau `NONE` → stagnasi).
6. Verifier pre-check; jika butuh approval, checkpoint + `WAITING_APPROVAL`.
7. Dispatch aksi ke broker; tunggu observation/event; V4; reward.
8. Commit transisi + event + checkpoint; perbarui refleksi/memory.
9. Ulangi sampai objective terbukti atau stop condition.

Scheduler adil antar mission: round-robin berbobot budget, kuota sandbox/LLM
global, satu mission tidak memonopoli worker.

## 5. Parallelisme Terbatas, Inti Sequential

| Boleh paralel (bounded) | Tidak boleh paralel |
| --- | --- |
| Probe/enumerasi read-only independen pada target berbeda dalam scope | Aksi state-changing (exploit, persistence, lateral, collection) |
| Parsing/grep output, analisis artefak, kompresi memori, render laporan | Input ke session/tmux yang sama (single-writer) |
| Simulasi/rollout MCGS dan evaluasi kandidat (tanpa tool nyata) | Langkah yang precondition-nya bergantung cabang lain |
| Proposal kandidat beberapa model/peran | Scope change, approval, kill switch |
| Preflight non-destruktif beberapa kandidat | Aksi dengan resource lock sama |

### 5.1 Fork–Join Deterministik

```mermaid
sequenceDiagram
    autonumber
    participant C as Controller (sequential)
    participant S as Subtask Coordinator
    participant BR as Execution Broker
    participant B1 as Branch 1 read-only
    participant B2 as Branch N read-only
    participant V as Verifier
    participant DB as PostgreSQL

    C->>S: fork(subtasks) + plan/intent/fingerprint unik
    S->>V: pre-check tiap subtask
    S->>BR: minta dispatch(tiap subtask, branch_key, budget)
    par bounded parallel
        BR->>B1: dispatch + lease + budget
    and
        BR->>B2: dispatch + lease + budget
    end
    B1-->>BR: result + artifact
    B2-->>BR: result + artifact
    BR-->>S: hasil cabang (lease/attempt dimiliki broker)
    S->>S: join barrier (all/fanout_timeout), sort by branch_key
    S-->>C: hasil terurut
    loop commit berurutan
        C->>DB: observation/evidence/fact + event
    end
    C->>C: pilih satu aksi utama berikutnya
```

Aturan:

1. Cabang tidak menulis state domain; hanya mengembalikan observation/artefak.
2. Join menunggu semua cabang atau `fanout_timeout`; default `best_effort`,
   status per cabang `done/failed/timeout/cancelled`.
3. `abort`/kill switch membatalkan semua cabang; `pause` menunggu join/timeout
   lalu checkpoint (`PAUSED`). Hasil parsial ditandai `PARTIAL`, bukan sukses.
4. `max_parallel` dibatasi per mission, per target, dan global.
5. Kuota tidak tersedia → tunggu atau batal, bukan melampaui batas.

### 5.2 Anti-Duplikasi

| Lapis | Mekanisme |
| --- | --- |
| Intent | Satu intent aktif per tujuan; duplikat digabung/ditolak |
| Fingerprint | `action_fingerprint = hash(canonical(action))`; in-flight/sukses ditolak untuk state sama |
| Idempotency | `branch_key`/`idempotency_key` per job; retry mengembalikan hasil sama |
| Lock | Lock per `target_ref`/`session_id`/`resource_key`; read-read boleh, write exclusive; otoritatif di PostgreSQL |
| Lease | Job/session punya lease TTL + heartbeat; otoritatif di PostgreSQL; Redis hanya event/cache |
| Join dedup | Hasil dengan `branch_key` sama digabung sebelum commit |
| Single writer | Hanya controller yang commit state |

Aksi yang sama setelah state berubah = attempt baru dengan `state_version` baru
(tercatat, bukan duplikat tersembunyi). Interval eksplorasi paralel mengurangi
waktu recon, tetapi speedup dibatasi bagian sequential.

## 6. State Machine Mission

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> SCOPED: validate sukses (commit)
    DRAFT --> ABORTING: abort Leader (draft dibatalkan)
    SCOPED --> RUNNING: Leader start (revalidasi)
    SCOPED --> ABORTING: abort Leader
    RUNNING --> WAITING_APPROVAL: aksi butuh approval
    WAITING_APPROVAL --> RUNNING: approve (re-check) / deny / expired / invalidated
    WAITING_APPROVAL --> PAUSED: Leader pause / error tak terduga
    WAITING_APPROVAL --> FAILED: budget/waktu habis
    WAITING_APPROVAL --> ABORTING: abort Leader
    RUNNING --> PAUSED: Leader pause (batas turn) / budget guard / error tak terduga (fail-safe)
    PAUSED --> RUNNING: resume dari checkpoint
    PAUSED --> ABORTING: abort Leader
    PAUSED --> FAILED: budget/waktu habis
    RUNNING --> STUCK: stagnasi berulang
    STUCK --> RUNNING: guidance Leader / resume
    STUCK --> FAILED: batas stagnasi
    STUCK --> ABORTING: abort Leader
    RUNNING --> ABORTING: abort Leader / kill switch
    ABORTING --> ABORTED: cleanup selesai
    ABORTING --> FAILED: cleanup gagal/timeout
    RUNNING --> COMPLETED: semua objective terbukti
    RUNNING --> FAILED: budget habis / hard fail (scope violation, eksekusi tanpa pre-check PASS)
    COMPLETED --> [*]
    FAILED --> [*]
    ABORTED --> [*]
```

Transisi wajib menulis event `mission.status_changed` + aktor + alasan;
checkpoint dibuat pada setiap batas turn dan transisi status penting.
`COMPLETED` hanya lewat evaluasi exit condition berbasis bukti. `scope.changed`
tidak otomatis membatalkan mission: sesi target terdampak dicabut, scope baru
diverifikasi ulang, lalu loop lanjut/replan (atau berhenti bila tidak ada
target valid). `V4 UNKNOWN` bukan hard fail; reward efek 0 + rekonsiliasi.
Error tak terduga memakai jalur fail-safe `PAUSED` dengan alasan tercatat
sehingga tidak pernah meninggalkan state tak jelas; abort dari
`DRAFT`/`SCOPED` juga melalui `ABORTING` dengan cleanup minimal.

## 7. Long-Horizon: Risiko dan Mekanisme

| Risiko horizon panjang | Mekanisme kontrol |
| --- | --- |
| Lupa objective setelah banyak turn | Objective/task graph di SSOT; working context dibangun ulang tiap turn |
| Mengulang aksi gagal | Fingerprint, riwayat attempt, penalti duplikat, refleksi tersimpan |
| Rencana basi | Replan tiap turn; event perubahan state/dunia memicu invalidasi |
| Klaim sukses palsu | Reward/evidence grounded; V4 butuh bukti independen |
| Konteks penuh output mentah | Output spill + preview + grep/read_slice (lihat [execution.md](execution.md)) |
| Crash/pause kehilangan progres | Checkpoint atomik + event sourcing + rekonsiliasi lease/session |
| Eksplorasi tanpa akhir | Budget ledger, batas turn/aksi, deteksi stagnasi |
| Lookahead tidak realistis | Dekomposisi hierarkis; search dibatasi budget node/waktu |
| Sesi interaktif hilang | tmux persisten + lease + rekonsiliasi; session `LOST` memicu probe |

### 7.1 Memori Bertingkat

| Lapis | Isi | Sifat |
| --- | --- | --- |
| Working context | objective aktif, frontier, evidence terpilih, refleksi | per turn |
| Episode summary | ringkasan 10–20 turn | berkala, menyimpan `source_event_ids` |
| Objective summary | status subgoal + pelajaran | selama mission |
| Reflection | kegagalan, prinsip korektif, `context_signature`, expires | terindeks |
| Raw history | event log + artifacts | permanen sesuai retensi; sumber kebenaran |

Kompresi tidak menghapus raw history. Setiap ringkasan menyimpan referensi
event agar dapat diverifikasi/dibangun ulang.

### 7.2 Stagnasi

```mermaid
flowchart TB
    T["Turn selesai"] --> P{"Ada progress<br/>terverifikasi?"}
    P -->|ya| R["Reset counter stagnasi"]
    P -->|tidak| C["Naikkan counter:<br/>plateau, repeat_rate, reject_rate, budget_burn"]
    C --> Q{"Ambang?"}
    Q -->|ringan| A["Pivot kandidat / eksplorasi lebih luas"]
    Q -->|sedang| B["Refleksi LATS + batasan baru"]
    Q -->|berat| H["STUCK: eskalasi Leader atau FAILED/ABORTED"]
```

Sinyal stagnasi: `progress_plateau` (N turn tanpa reward positif),
`repeat_rate` (fingerprint berulang), `verify_reject_rate`, `budget_burn`.
Respons bertingkat: ganti kandidat → naikkan eksplorasi → refleksi → minta
Leader → berhenti. Tidak ada loop tanpa kondisi stop.

## 8. Event Penting

| Event | Efek loop |
| --- | --- |
| `mission.created`, `mission.status_changed` | Transisi/audit |
| `scope.changed` | Re-evaluasi scope; sesi target dicabut menjadi `REVOKED` |
| `turn.started`, `turn.finished` | Batas satu iterasi sequential |
| `action.proposed`, `verification.completed` | Kandidat/verdict; reject → refleksi |
| `approval.requested`, `approval.decided`, `approval.expired`, `approval.invalidated` | Checkpoint + WAITING_APPROVAL / lanjut dengan refleksi |
| `guidance.recorded` | Konteks Leader baru; `STUCK → RUNNING` |
| `subtask.forked`, `subtask.joined` | Fork/join deterministik |
| `sandbox.status_changed`, `state.reconciled` | Lifecycle sandbox + hasil rekonsiliasi |
| `execution.dispatched`, `execution.output`, `execution.completed` | Status attempt + preview output |
| `session.created`, `session.status_changed`, `session.input`, `session.closed` | Interaksi PTY/tmux |
| `observation.spilled` | Preview + handle artefak untuk grep |
| `fact.recorded`, `intent.updated`, `plan.versioned` | Perubahan pengetahuan/rencana |
| `evidence.recorded`, `reward.evaluated` | Grounding + update graph/search |
| `reflection.created` | Memori pelajaran |
| `kill_switch.activated` | Preempt + cleanup |

## 9. Antipola Terlarang

- LLM mengeksekusi tool atau menulis state langsung.
- Dua aksi state-changing paralel dalam satu mission.
- Branch paralel menulis state/commit di luar controller.
- Loop tanpa budget, heartbeat, timeout, dan stop condition.
- Menyimpan state hanya di prompt/riwayat chat.
- Approval ditebak atau di-approve otomatis oleh model/UI (auto-approval hanya sah sebagai kebijakan RoE Leader yang tercatat).
- Output besar dimasukkan utuh ke konteks model.
- Retry efek samping tanpa idempotency key.
- Session/tmux menerima dua penulis bersamaan.

## 10. Ukuran Keberhasilan Loop

- Objective completion rate end-to-end pada horizon panjang (bukti valid).
- Turns-to-goal, progress per turn, recovery rate setelah gangguan.
- Resume correctness setelah crash/pause; nol duplikasi aksi.
- Nol pelanggaran scope; nol eksekusi tanpa verdict.
- Biaya token/waktu/sandbox terhadap hasil.
- Rincian protokol di [benchmark.md](benchmark.md).
