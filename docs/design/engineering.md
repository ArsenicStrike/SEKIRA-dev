# Rekayasa Perangkat Lunak dan Struktur Repo

Tujuan dokumen: menjaga sistem tetap dapat dipahami, diuji, dan diaudit saat
loop, verifier, tool, dan skema terus bertambah.

## 1. Prinsip dan Aturan Konkret

| Prinsip | Aturan konkret |
| --- | --- |
| **Separation of concerns** | Modul `planning`, `verification`, `execution`, `evaluation`, `graph`, `reporting` terpisah; tidak ada file utils raksasa. |
| **Modularity & cohesion** | Satu modul satu alasan berubah; perubahan format ATT&CK tidak menyentuh executor. |
| **Information hiding** | Hanya `contracts/` dan `ports/` diekspor; repository, tabel, prompt internal tidak diimpor modul lain. |
| **Loose coupling** | Antar modul lewat port/event; tidak ada query lintas tabel modul lain. |
| **Explicit dependencies** | Dependency injection di composition root; tidak ada service locator global. |
| **KISS & YAGNI** | Konstruksi paling sederhana yang memenuhi kontrak; abstraksi/fitur harus punya use case dan test. |
| **DRY** | Skema action/event/verdict didefinisikan sekali di `contracts/`; aturan bersama menjadi domain service. |
| **SOLID & composition** | Interface kecil (`VerifierLayer`, `ToolAdapter`, `LLMClient`); komposisi komponen, bukan hierarki kelas dalam. |
| **Fail fast, partial failure** | Validasi di boundary; error kontrak langsung; kegagalan satu tool tidak menjatuhkan mission. |
| **Least privilege** | Modul eksekusi tanpa akses DB penuh; sandbox tanpa secret/host socket; API key LLM hanya di adapter. |
| **Profile before optimizing** | Ukur bottleneck (search, token, sandbox) sebelum mengubah algoritma; benchmark menyediakan metrik. |
| **Incremental evolution** | PR kecil, migrasi bertahap, feature flag untuk perubahan loop/verifier. |
| **Continuous validation** | CI menjalankan lint, typecheck, import boundaries, unit, contract, integration, dan benchmark smoke. |

## 2. Repo: Monorepo, Hybrid Slicing

Repo adalah **monorepo** dengan **modular monolith** Python dan satu frontend
TypeScript. Slice vertikal mengikuti kemampuan bisnis; slice horizontal
menyediakan platform bersama.

```mermaid
flowchart TB
    subgraph REPO["SEKIRA monorepo"]
        subgraph BE["backend/sekira/ — Python modular monolith"]
            APP["app/ — composition root, entrypoints<br/>api, ws, mission worker, execution worker, cli"]
            subgraph MOD["modules/ — vertical slices"]
                MISSION["mission/"]
                ORCH["orchestration/"]
                SUBS["subtasks/"]
                PLAN["planning/"]
                VERIFY["verification/"]
                EXEC["execution/"]
                ART["artifacts/"]
                EVAL["evaluation/"]
                GRAPH["graph/"]
                KNOW["knowledge/"]
                REPORT["reporting/"]
                MEMORY["memory/"]
                EXPL["transparency/"]
            end
            subgraph PLAT["platform/ — horizontal"]
                CONTRACTS["contracts/"]
                PERSIST["persistence/"]
                EVENTS["events/"]
                LLM["llm/ (LiteLLM adapter)"]
                SEC["security/"]
                OBS["observability/"]
            end
        end
        subgraph FE["frontend/ — TypeScript"]
            UIAPP["src/app/ routes"]
            FEAT["src/features/<br/>mission, graph, terminal,<br/>findings, approvals, explorer,<br/>reports, operations"]
            SHARED["src/shared/ (api client, ws, ui kit)"]
        end
        CONT["contracts/ (JSON Schema + contoh)"]
        MIG["migrations/ (skema PostgreSQL berversi)"]
        DOCS["docs/"]
        TESTS["backend/tests/ + frontend/src/**/*.test.tsx<br/>(unit, contract, integration, simulation, e2e)"]
        DEPLOY["Dockerfile, docker-compose.yml, deploy/"]
    end
```

**Aturan struktur:**

- `backend/sekira/modules/<modul>/` minimal berisi `domain/`, `application/`,
  `adapters/`, dan `__init__.py` yang mengekspor port publik saja.
- `backend/sekira/platform/` tidak boleh mengimpor `modules/`;
  `backend/sekira/app/` merakit implementasi konkret (composition root).
- `contracts/` adalah skema bersama (tipe Python + JSON Schema); frontend
  mengimpor skema yang sama atau tipe hasil generate.
- Modul tidak saling mengimpor adapter; akses data modul lain lewat port query
  atau event.

```mermaid
flowchart LR
    subgraph Allowed["Arah dependensi yang diizinkan"]
        ADAPTERS["adapters<br/>(DB, Redis, Neo4j, Docker, LLM)"] --> APP_PORT["application<br/>(use case)"]
        APP_PORT --> DOMAIN["domain<br/>(entity, aturan, port)"]
        APP_PORT --> CONTRACTS["contracts<br/>(shared kernel)"]
        DOMAIN --> CONTRACTS
    end
    subgraph Forbidden["Dilarang"]
        D1["domain -> framework/DB/LLM"]
        D2["modul A -> tabel/adapter modul B"]
        D3["platform -> modules"]
        D4["frontend -> detail internal backend"]
    end
```

Panah = arah dependensi compile-time (`X → Y` berarti X bergantung pada Y);
`contracts/` adalah shared kernel tanpa dependensi ke modul lain. Penegakan:
review + pemeriksaan impor otomatis (import-linter/AST check) di CI. Aturan sedikit tetapi ditegakkan lebih baik daripada konvensi banyak tanpa
pemeriksaan.

## 3. Standar Koding

| Area | Aturan |
| --- | --- |
| **Python** | Versi terkunci di `pyproject.toml`; dependency via `uv`; lint + format `ruff`; test `pytest`; type hint wajib di batas publik; clock/seed di-inject agar deterministik. |
| **Error & log** | Error domain eksplisit (`ScopeViolation`, `VerificationRejected`) dipetakan ke API; tanpa `print`; logger terstruktur membawa `mission_id`, `turn_id`, `attempt_id`. |
| **Konfigurasi** | Typed settings dari environment; dibaca dan divalidasi sekali di startup; tanpa global mutable. |
| **TypeScript** | Strict mode; tipe sinkron dengan `contracts/`; store ternormalisasi; komponen tidak memanggil `fetch` langsung; tanpa HTML injection dari data target. |
| **Kontrak & ID** | JSON Schema/tipe berversi untuk action, event, verdict, reward; breaking change = versi baru + migrasi; ID ULID/UUID tidak pernah di-reuse. |
| **LLM adapter** | Satu port `LLMClient` via LiteLLM; routing per peran; structured output JSON Schema; timeout/budget; redaksi input; hash prompt; fallback dicatat; LLM tanpa akses tool/state. |
| **Verifier** | Policy dan verifikasi sebagai fungsi murni atas snapshot state + waktu + konfigurasi; V3 memakai port `Preflight`; dapat diuji tanpa Docker/LLM. |

## 4. Strategi Testing

```mermaid
flowchart TB
    E2E["E2E / benchmark smoke<br/>sedikit, lambat, realistis"] --> INT["Integration<br/>Postgres/Redis/Neo4j/sandbox"]
    INT --> CON["Contract tests<br/>schema, event, tool adapter"]
    CON --> UNIT["Unit tests<br/>domain, verifier, reward, planner logic"]
    UNIT --> STATIC["Static checks<br/>ruff, typecheck, import boundaries"]
```

| Level | Fokus | Contoh |
| --- | --- | --- |
| **Unit** | Aturan murni deterministik | Scope deny-by-default; verdict V0–V2; reward; PUCT tree kecil; grounding klaim. |
| **Contract** | Skema/interface | Envelope event; input/output tool adapter; pesan WS; kompatibilitas versi. |
| **Integration** | Komponen nyata | Outbox → Redis → projector Neo4j; siklus sandbox/tmux; crash/resume dari checkpoint. |
| **Simulation** | Loop tanpa target nyata | World model + tool adapter palsu; 100+ turn, stagnasi, refleksi, budget, fork-join, spill/grep. |
| **E2E/benchmark** | Range/lab terisolasi | Skenario DCR; MSR, recovery, parallel speedup, nol pelanggaran scope, duplicate rate 0. |

Test wajib yang tidak boleh hilang:

- Regression test untuk setiap bug verifier/scope.
- Test loop memakai waktu palsu dan seed tetap; tanpa `sleep` lama.
- Keamanan: scope bypass, redirect keluar scope, prompt injection output,
  approval replay, kill switch mid-turn.
- Invariant paralel: tidak ada state-changing paralel; `branch_key` unik; join
  terurut deterministik; retry tidak menggandakan attempt; session
  single-writer.
- Interaktif: PTY/tmux start→input→output→interrupt→close, prompt spoofing,
  timeout/idle, session revoke saat scope berubah, input bersamaan ditolak.
- Output: output/`read_file` besar selalu spill; preview dibatasi; grep/read_slice
  berhalaman dan tidak melebihi batas; klaim merujuk artifact + line range.
- Transparansi: Action punya intent/plan; Fact/edge punya evidence/derived_from;
  lineage explorer benar; objek tanpa lineage ditolak saat commit.

Definition of Done: test, dokumentasi kontrak, observability (event/log yang
relevan), dan pembaruan ADR bila keputusan arsitektur berubah.

## 5. Alur Pengembangan

```mermaid
flowchart LR
    ISSUE["Issue / objective kecil"] --> ADR{"Keputusan arsitektur?"}
    ADR -->|ya| WRITE["Tulis ADR singkat"]
    ADR -->|tidak| CODE["Implementasi + test"]
    WRITE --> CODE
    CODE --> CHECK["ruff + pytest + typecheck<br/>+ import boundaries"]
    CHECK --> REVIEW["Review: kontrak, keamanan,<br/>dampak pada loop"]
    REVIEW -->|"ubah loop/algo"| BENCH["Benchmark smoke / ablation"]
    REVIEW -->|"biasa"| MERGE["Merge"]
    BENCH --> MERGE
    MERGE --> DOC["Perbarui docs bila kontrak berubah"]
```

## 6. Konfigurasi dan Rahasia

- Semua konfigurasi divalidasi saat startup (fail fast); default tidak pernah
  membuka akses (auth wajib, CORS eksplisit).
- Rahasia (DB, LLM key, secret store) tidak pernah masuk repo; contoh
  lingkungan tanpa nilai asli.
- Model routing LiteLLM per peran dicatat per mission; perubahan model =
  konfigurasi baru, bukan edit kode.
- Data pack ATT&CK, image Docker, dan prompt template dipin/divalidasi
  checksum/versinya saat startup.

## 7. Observability sebagai Kontrak

- **Log terstruktur:** `timestamp`, `level`, `service`, `mission_id`,
  `event_id`/`attempt_id`, `actor`, pesan; redaksi di sumber.
- **Metrik:** durasi turn, jumlah kandidat search, rasio reject verifier,
  token per peran, latensi dispatch→output, antrean event, sesi PTY aktif,
  rasio spill vs inline, cabang paralel/penolakan duplikat.
- **Trace:** `correlation_id` (turn) dan `causation_id` menghubungkan action →
  verdict → attempt → evidence → reward.
- **Audit:** event log adalah sumber utama; metrik tidak menggantikan audit
  trail.

## 8. Dokumentasi dan Utang Teknis

- Dokumen desain menjelaskan perilaku dan kontrak; ADR mencatat keputusan mahal
  (modular monolith, PostgreSQL SSOT, Neo4j proyeksi, fail-closed verifier,
  model-agnostic via LiteLLM, bounded parallelism, PTY+bounded output,
  transparansi).
- Setiap perubahan loop, algoritma, atau skema event memperbarui dokumen
  terkait dalam PR yang sama.

Utang teknis yang diterima (v0.1): routing/prompt belum dioptimalkan per
provider; adapter DCR eksternal masih berupa kontrak + simulator internal; UI
graf skala sangat besar disempurnakan setelah pola query terbukti; multi-tenant
dan SSO ditunda (batas autentikasi sudah disiapkan).
