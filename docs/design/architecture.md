# Arsitektur Sistem

## 1. Tujuan dan Batas

| Bidang | Tanggung jawab | Tidak boleh |
| --- | --- | --- |
| **Control plane** (modular monolith) | Objective, scope, loop, planning/search, verifikasi, evaluasi, graph, memory, report, API/WS | Mengeksekusi tool langsung di host |
| **Execution plane** | Sandbox Docker, tmux/PTY, tool runner, browser, artifact collector | Merencanakan, mengubah scope, commit state domain |
| **Data plane** | PostgreSQL SSOT+event log, object store, Redis Streams, Neo4j projection | Menjadi sumber kebenaran selain PostgreSQL+object store |

Di luar ruang lingkup v0.1: multi-tenant, multi-user role, dan eksekusi di luar
sandbox. Persistence/backdoor, C2, lateral movement, collection, exfiltration,
dan impact termasuk spektrum simulasi yang didukung selama berada dalam
objective, scope, dan RoE pada sistem salinan/lab terotorisasi; Impact dan
Exfiltration tetap memerlukan objective eksplisit dan approval.

## 2. Prinsip Arsitektur

| Prinsip | Aturan teknis |
| --- | --- |
| Separation of concerns | Modul bisnis (`mission`, `orchestration`, `subtasks`, `planning`, `verification`, `execution`, `artifacts`, `evaluation`, `graph`, `transparency`, `knowledge`, `memory`, `reporting`) tidak saling mengimpor internal. |
| Information hiding | Hanya `contracts/` dan port publik yang diekspor; tabel, prompt, adapter internal disembunyikan. |
| Loose coupling | Lintas modul lewat port/event; dilarang query tabel modul lain. |
| Sequential core | Satu `Mission Controller` + satu penulis state per mission. |
| Bounded parallelism | Fork/join hanya untuk sub-tugas read-only/independen; commit tetap sequential. |
| Fail-closed | Verifier/scope/storage gagal → tidak ada eksekusi. |
| SSOT | Semua perubahan state lewat transaksi PostgreSQL + event outbox. |
| Transparency | Setiap objek punya ID, tipe, versi, sumber, lineage. |
| Least privilege | Sandbox tanpa host socket, DB internal, atau secret store. |
| KISS/YAGNI | Satu deployment, satu DB otoritatif; tidak ada microservice prematur. |

## 3. Komponen

```mermaid
flowchart TB
    L["Leader: Web UI / CLI / API"]

    subgraph CP["Control Plane"]
        API["API + WebSocket Gateway"]
        CTRL["Mission Controller<br/>sequential scheduler, single writer"]
        COORD["Subtask Coordinator<br/>fork/join, lock, idempotency"]
        PLAN["Neurosymbolic Planner + MCGS/LATS"]
        VER["Verifier Cascade V0..V4"]
        EXECG["Execution Broker"]
        ART["Artifact & Grep Service"]
        EVAL["Evaluator + Evidence/Fact + Reward"]
        GRAPH["Attack Graph Service"]
        KNOW["ATT&CK v20 Library + Tool Catalog"]
        MEM["Memory + Reflection"]
        REP["Report & Finding Engine"]
        EXPL["Data Explorer & Lineage"]
    end

    subgraph EX["Execution Plane"]
        SBX["Docker Sandbox Manager"]
        TMUX["tmux/PTY Session Manager"]
        RUN["Tool Runners + Browser"]
        COL["Artifact Collector"]
    end

    subgraph DATA["Data"]
        PG[("PostgreSQL<br/>SSOT + event log/outbox")]
        REDIS[("Redis Streams<br/>bus, cache")]
        NEO[("Neo4j<br/>graph projection")]
        OBJ[("Object Store<br/>immutable artifacts")]
    end

    T["Target / Dynamic Cyber Range"]

    L <-->|HTTPS/WSS| API
    API --> CTRL
    CTRL --> COORD & PLAN & VER & EVAL & REP
    COORD --> EXECG
    PLAN --> KNOW
    VER --> EXECG
    EXECG --> SBX --> TMUX --> RUN
    RUN --> COL
    RUN -->|"egress allowlist"| T
    COL --> ART
    ART --> OBJ
    ART --> VER
    VER -->|"V4 verdict + evidence"| EVAL
    EVAL --> GRAPH
    GRAPH <--> NEO
    CTRL <--> MEM
    CTRL --> PG
    PG -->|outbox publisher| REDIS
    REDIS -->|event| CTRL
    REDIS -->|event| API
    EXPL --> PG
    EXPL --> NEO
    PG -->|outbox seq| GRAPH
```

| Komponen | Tanggung jawab utama |
| --- | --- |
| **Mission Controller** | Menjalankan loop sequential, memilih satu aksi utama, commit state, budget, pause/resume/abort. |
| **Subtask Coordinator** | Fork sub-tugas independen, dedup fingerprint, resource/session lock, join deterministik by `branch_key`; tidak commit state. |
| **Planner/Search** | Planner neuro-simbolik + MCGS/LATS; menghasilkan kandidat/aksi terpilih; tidak mengeksekusi. |
| **Verifier Cascade** | Gate V0–V4; pre-check `PASS/REJECT/REQUIRE_APPROVAL`; V4 post-check `PASS/UNKNOWN/REJECT` + evidence; fail-closed; tidak membaca ground truth. |
| **Execution Broker** | Dispatch aksi tervalidasi, lease sandbox/PTY session, cancel, kumpulkan output. |
| **Artifact & Grep** | Spill output besar, metadata, preview, grep/read_slice berhalaman, retensi. |
| **Evaluator** | Reward terdekomposisi, fact/asset/relationship, task graph, finding; klaim efek grounded pada Evidence V4, klaim read-only pada pre-check PASS + artifact/lineage (komponen cost/risk/novelty memakai ledger/policy/fingerprint sesuai algorithms). |
| **Data Explorer** | Query objek kanonik dan lineage hulu-hilir (read-only). |
| **Knowledge** | ATT&CK v20 berversi, operator/precondition template, tool catalog. |

## 4. Alur Utama

```mermaid
sequenceDiagram
    autonumber
    participant L as Leader
    participant C as Controller
    participant S as Subtask Coordinator
    participant P as Planner/Search
    participant V as Verifier
    participant X as Broker/Sandbox
    participant E as Evaluator
    participant DB as PostgreSQL

    L->>C: objective, scope, RoE, budget, start
    C->>DB: commit mission RUNNING + event
    loop setiap turn (sequential)
        C->>S: fork read-only subtasks dari rencana aktif
        S-->>C: hasil join terurut deterministik
        C->>P: plan + select satu aksi utama
        P-->>C: action + expected effect
        C->>V: pre-check V0..V3
        alt butuh approval
            C-->>L: approval request
            L->>C: approve/deny (tercatat)
        end
        alt PASS
            C->>X: execute (sequential)
            X-->>C: observation + artifact ref
            C->>V: V4 effect check
            V-->>C: verdict + evidence
            alt V4 PASS (efek terbukti)
                C->>E: evaluate(evidence)
                E-->>C: reward + fact/state delta + evidence
            else V4 UNKNOWN / REJECT
                C->>E: evaluate(efek 0, verdict)
                E-->>C: reward efek 0 + catatan rekonsiliasi
                C->>DB: commit state.reconciled + event
            end
        else REJECT
            V-->>C: kode + feedback refleksi
        end
        C->>DB: commit state + evidence + event + checkpoint
    end
```

## 5. Batas Modul dan Dependensi

```mermaid
flowchart LR
    ENTRY["entrypoints: api, ws, mission worker,<br/>execution worker, cli"] --> APP["application / use case"]
    APP --> DOM["domain: entity, aturan, port"]
    INFRA["adapters: Postgres, Redis, Neo4j, Docker, LiteLLM"] --> APP
    CONTRACT["contracts: action, event, verdict, scope, lineage"]
    APP --> CONTRACT
    DOM --> CONTRACT
```

Panah = arah dependensi compile-time (`X → Y` berarti X bergantung pada Y);
`contracts/` adalah shared kernel tanpa dependensi ke modul lain.

Aturan yang ditegakkan di CI/review:

1. `domain/` tidak mengimpor framework, DB, atau LLM SDK.
2. `application/` hanya bergantung pada `domain/`, `contracts/`, dan port; adapter dirakit di
   composition root (`app/wiring`).
3. Modul tidak mengakses tabel modul lain; gunakan port query atau event.
4. `platform/` tidak mengimpor `modules/`.
5. Skema action/event/verdict/lineage didefinisikan sekali di `contracts/`.

### 5.1 Modul dan Kepemilikan Data

| Modul | Port publik utama | Data yang dimiliki |
| --- | --- | --- |
| **mission** | `create_mission`, `change_scope`, `get_state`, `transition`, `guidance` | `missions`, `objectives`, `scope_rules`, `scope_proposals`, `guidance`, `approvals`, `budget_ledger` |
| **orchestration** | `run_turn`, `resume`, `handle_event`, `pause/abort` | `turns`, `checkpoints`, event outbox (via platform) |
| **subtasks** | `fork`, `join`, `claim_locks` | `subtasks`, `locks`; dispatch/attempt/lease lewat broker `execution` |
| **planning** | `plan(context)`, `search(root, candidates)`, `reflect(failure)` | `plans`, `intents`, `hypotheses`, `search_stats` (opsional) |
| **verification** | `pre_check`, `post_check` | `verdicts` |
| **execution** | `dispatch`, `send_input`, `cancel`, `sessions` | `attempts`, `sandboxes`, `sessions`, `session_inputs`, `leases` |
| **artifacts** | `store_spill`, `grep`, `read_slice`, `meta` | metadata artefak; bytes di object store |
| **evaluation** | `evaluate`, `record_evidence`, `record_fact` | `evidence`, `facts`, `rewards`, `findings`, `assets`, `asset_relations`, `technique_instances` |
| **graph** | `frontier`, `path`, `upsert_from_event` | proyeksi Neo4j; tanpa tabel SSOT |
| **transparency** | `get_entity`, `lineage`, `search` | read-only view atas SSOT + lineage index |
| **knowledge** | `technique`, `operators`, `tool` | metadata `attack_pack_versions` |
| **memory** | `build_context`, `add_reflection`, `search` | `reflections` (SSOT PostgreSQL), `summaries` (proyeksi yang dapat di-rebuild) |
| **reporting** | `compose`, `render` | `reports`, `report_sections` |

**Runtime:** satu image menghasilkan beberapa proses (`api`, `ws`, mission
worker, execution worker, `cli` darurat terautentikasi). Tidak ada modul yang
query tabel modul lain; orchestration memanggil port query atau bereaksi pada
event.

**Aturan implementasi kritis:**

- Semua model melalui port `LLMClient` (LiteLLM): routing per peran, structured
  output JSON Schema, timeout/budget, redaksi input, hash prompt, pencatatan
  model/fallback; LLM tidak punya akses tool atau tulis state.
- Policy dan verifikasi adalah fungsi murni atas snapshot state + waktu +
  konfigurasi (V3 memakai port `Preflight`), sehingga dapat diuji tanpa Docker
  atau LLM.
- Error domain memiliki `code`, `message`, `retryable`; dependency gagal pada
  verifier/eksekusi dipetakan ke `REJECT`/`UNAVAILABLE` (fail-closed); error
  tak terduga menandai mission `PAUSED` (fail-safe) dengan alasan, bukan state
  tak jelas.

Struktur repo: **monorepo**, backend modular monolith, frontend TypeScript,
slice vertikal per kemampuan dan slice horizontal untuk platform bersama.
Detail di [engineering.md](engineering.md).

## 6. Deployment

```mermaid
flowchart TB
    B["Leader browser"] -->|HTTPS/WSS| P["reverse proxy TLS"]
    P --> WEB["frontend static"]
    P --> API["api + control plane"]
    API --> PG[("postgres")]
    API --> RD[("redis")]
    API --> NEO[("neo4j")]
    API --> OBJ[("object store")]
    API --> WORK["execution worker"]
    WORK --> PG
    WORK --> RD
    WORK --> OBJ
    WORK --> SBX["sandbox pool (ephemeral)"]
    SBX -->|"egress allowlist"| RANGE["target / DCR"]
    HARNESS["benchmark harness + scorer<br/>(network/account terpisah)"] -.->|"brief via API normal;<br/>tanpa akses sandbox"| API
    HARNESS -->|"reset, telemetry, ground truth"| RANGE
```

Aturan deployment:

- Satu host Docker terdedikasi untuk sandbox; pisahkan dari jaringan/akun
  produksi dan dari harness DCR.
- Hanya reverse proxy yang terekspos; Postgres/Redis/Neo4j/Docker socket
  internal.
- Image dipin digest; sandbox non-root, capability minimal, resource limit,
  egress default deny.
- Frontend dan API dari image yang sama atau image terpisah yang terverifikasi.

## 7. Konsistensi, Transaksi, Konkurensi

| Aspek | Aturan |
| --- | --- |
| Transaksi | Satu turn terdiri dari transaksi pendek: (1) klaim action + attempt RUNNING + event outbox, (2) eksekusi di luar transaksi, (3) commit observation/verdict/evidence/reward/checkpoint + event. |
| Single writer | Lock per mission (`FOR UPDATE`/advisory lock di PostgreSQL); hanya satu worker memproses turn mission. Lock resource/session dan lease job/session juga otoritatif di PostgreSQL; Redis hanya event/cache. |
| Idempotensi | `request_id`/`Idempotency-Key`, `attempt_id`, `event_id`, `action_fingerprint` unik; replay mengembalikan hasil sama. |
| Event bus | Redis Streams at-least-once; consumer idempoten; Redis boleh hilang, outbox mengirim ulang. |
| Proyeksi | Neo4j, UI, dan `Summary`/embedding memory dapat di-rebuild dari event; `Reflection` tetap SSOT di PostgreSQL; proyeksi tidak pernah jalur tulis utama. |
| Kegagalan | Dependency gagal → fail-closed; state tidak pasti ditandai `UNKNOWN`, direkonsiliasi lewat probe aman. |

Detail data, event, dan lineage ada di [data.md](data.md).

## 8. Kebutuhan Non-Fungsional

| Kategori | Target |
| --- | --- |
| Keamanan | 0 eksekusi target tanpa pre-check verdict PASS + scope match; 0 klaim efek/state-change tanpa V4 PASS; Evidence read-only sah via pre-check PASS + artifact/lineage; 0 Evidence tanpa sumber; 0 oracle access; audit tamper-evident. |
| Long-horizon | Mission ratusan–ribuan turn dapat checkpoint/resume; state dipadatkan tanpa kehilangan bukti. |
| Keandalan | Crash control plane dapat dilanjutkan dari checkpoint; retry tidak menduplikasi aksi. |
| Performa | Event UI end-to-end < 1 detik pada beban normal; pencarian dibatasi budget node/waktu. |
| Skalabilitas | Beberapa mission paralel dengan isolasi sandbox; satu mission = satu penulis; kuota global worker/LLM. |
| Reproduksibilitas | Versi ATT&CK, model, prompt hash, image digest, seed, konfigurasi dicatat per mission. |
| Transparansi | Semua objek domain/operasional dapat diquery + lineage lengkap; objek internal (Lock/Lease/SearchStats/Summary/ReportSection) tetap dapat dibaca via entity/debug. |

## 9. Peta Fitur

| Fitur | Komponen | Dokumen |
| --- | --- | --- |
| Objective & scope dari Leader | Mission, Verifier V1 | [workflow](workflow.md), [security](security.md) |
| Closed-loop + event-driven | Controller, Redis Streams | [loops](loops.md) |
| Bounded parallelism anti-duplikat | Subtask Coordinator, lock, idempotency | [loops](loops.md) |
| Neurosymbolic planning | Planner, Knowledge | [algorithms](algorithms.md) |
| MCGS + LATS Reflection | Search, Memory | [algorithms](algorithms.md) |
| Verifier Cascade | Verifier V0–V4 | [algorithms](algorithms.md) |
| Decomposed reward | Evaluator, Evidence | [algorithms](algorithms.md) |
| ATT&CK v20 library | Knowledge data pack | [workflow](workflow.md) |
| Shell interaktif (sliver/nc) | PTY/tmux, Interactive adapter | [execution](execution.md) |
| Output terbatas + grep | Artifact & Grep Service | [execution](execution.md) |
| Browser | Browser runner di sandbox | [execution](execution.md) |
| Living attack graph | Graph Service + Neo4j | [data](data.md), [workflow](workflow.md) |
| Fact/Intent/Plan/Asset/Finding | SSOT + Data Explorer | [data](data.md) |
| Logs & WebSocket | API Gateway + Streams | [api](api.md) |
| Approvals & kill switch | Leader + policy | [security](security.md) |
| Benchmark DCR | Harness + Scorer | [benchmark](benchmark.md) |
