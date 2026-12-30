# Data, SSOT, Lineage, dan Transparansi

Semua data SEKIRA harus **terstruktur, sistematis, dapat dicari, dan punya
lineage**. PostgreSQL + object store adalah sumber kebenaran; Redis, Neo4j,
memory, dan UI adalah proyeksi yang dapat dibangun ulang. Tidak ada state
penting yang hanya hidup di prompt/riwayat chat.

## 1. Pembagian Storage

| Store | Isi | Boleh hilang? | SSOT? |
| --- | --- | --- | --- |
| **PostgreSQL** | Mission, scope/rule/proposal, guidance, objective, plan, intent, hypothesis, turn, action, subtask, attempt, sandbox, session/input, lock, lease, verdict, evidence, fact, asset/relation, finding, reward, reflection, approval, report, event log, checkpoint, budget, lineage index | Tidak | Ya |
| **Object store** | `OutputArtifact`/artefak bukti (immutable, hash, redaksi) | Tidak sesuai retensi | Ya untuk artefak |
| **Redis Streams** | Event bus, consumer group, wakeup, cache (bukan otoritas lock/lease) | Ya (rebuild) | Tidak |
| **Neo4j** | Living attack graph (node/edge/atribut) | Ya (rebuild dari event) | Tidak |
| **Memory/context** | Ringkasan kerja, embedding retrieval | Ya (rebuild) | Tidak |
| **UI** | State tampilan | Ya | Tidak |

```mermaid
flowchart LR
    APP["Control plane"] -->|transaksi + outbox| PG[("PostgreSQL<br/>SSOT + event log")]
    APP -->|artefak immutable| OBJ[("Object store")]
    PG -->|outbox publisher| REDIS[("Redis Streams")]
    REDIS -->|event| APP
    REDIS -->|event| UI["UI / WebSocket"]
    PG -->|projector| NEO[("Neo4j graph")]
    PG -->|rebuild| NEO
```

Perubahan state domain selalu lewat transaksi PostgreSQL yang menulis state +
event outbox secara atomik. Proyeksi hanya bereaksi pada event; tidak ada
penulisan state domain langsung ke Neo4j/Redis/UI.

**Atomicitas lintas storage (artefak):** bytes artefak ditulis ke object store
dan diverifikasi ukuran/hash-nya lebih dulu; metadata + event + referensi
artefak lalu di-commit dalam satu transaksi PostgreSQL. Jika commit metadata
gagal, artefak tidak dirujuk dan dibersihkan job rekonsiliasi (tanpa metadata =
yatim). Jika penulisan artefak gagal, aksi fail-closed dan bukti tidak sah.

## 2. Katalog Objek Kanonik

| Objek | Menjawab | Field kunci / aturan |
| --- | --- | --- |
| **Mission** | Tujuan, batas, status keseluruhan | `mission_id`, objective, scope, RoE, profile, status, budget, `state_version`, `scope_version`, `seed`, `attack_version` |
| **Objective/Subgoal** | Hasil yang harus dibuktikan | `objective_id`, parent_id, exit condition, status, `evidence_refs` |
| **ScopeRule** | Aturan allow/deny | `scope_id`, kind (`allow/deny`), target_type, value, ports, time_window, rate_limit, `scope_version` |
| **ScopeProposal** | Usulan perubahan scope | `proposal_id`, `base_scope_version`, diff, rationale, `requested_by`, status, `decided_by`, `decided_at` |
| **Guidance** | Arahan terstruktur Leader | `guidance_id`, actor, content, `applies_to`, `created_at` |
| **Plan** | Rencana yang dipertimbangkan | `plan_id`, version, parent, steps, dependencies, assumptions, valid_until, status, rationale; immutable per versi |
| **Intent** | Niat spesifik agen | `intent_id`, type, target_refs, parent_intent, plan_id, rationale, expected_effect, constraints, status |
| **Action** | Aksi konkret yang diusulkan | `action_id`, tool_id, parameters, target_ref, fingerprint, `intent_id`, `plan_id`, expected_effect, risk/approval class, status |
| **SubTask** | Cabang paralel terbatas | `subtask_id`, parent_turn_id, kind, branch_key, dependencies, join_policy, status, result_ref, lease_id |
| **Turn** | Satu iterasi loop | `turn_id`, `mission_id`, index, start/end, outcome, `state_version`, budget_used |
| **Checkpoint** | Titik resume | `checkpoint_id`, `turn_id`, `state_version`, `last_event_seq`, `snapshot_uri`, `snapshot_hash` |
| **Sandbox** | Unit isolasi eksekusi | `sandbox_id`, `mission_id`, `image_digest`, status, `network_policy_ref`, `created_at`, `destroyed_at` |
| **Lease** | Hak waktu atas job/session | `lease_id`, resource_type, resource_id, holder, status, `expires_at`, `heartbeat_at` |
| **Lock** | Eksklusivitas resource | `lock_id`, resource_key, mode (`read/write`), holder, `acquired_at` |
| **Attempt** | Eksekusi nyata | `attempt_id`, `action_id`, `pre_verification_id`, `post_verification_id`, `sandbox_id`, `session_id`, start/end, exit, status, artifact_ids |
| **Session** | Sesi interaktif hidup | `session_id`, `sandbox_id`, kind, target_ref, principal, status, lease_expires_at, `created_from_evidence` |
| **SessionInput** | Input interaktif | `input_id`, session_id, attempt_id, data (redacted), timestamp |
| **OutputArtifact** | Output mentah | `artifact_id`, attempt_id, sha256 (bytes tersimpan), original_sha256 (opsional), mime, size_bytes, line_count, uri, redaction, retention |
| **Observation** | Interpretasi output | `observation_id`, attempt_id, artifact_id, parsed, inline_preview, truncated, status, spill (total_bytes, line_count, handle) |
| **Verdict** | Keputusan verifier | `verification_id`, phase (`pre/post`), action_id, attempt_id, layer, verdict, code, message, state_version, retryable, feedback_for_planner, evidence_refs, latency_ms |
| **Evidence** | Bukti klaim | `evidence_id`, claim, support (`supports/refutes/neutral`), artifact/probe refs, verification_id, confidence, immutable_hash |
| **Fact** | Pengetahuan atomik | `fact_id`, predicate, args, status, confidence, evidence_refs, derived_from, valid_from_state_version, valid_until |
| **Hypothesis** | Dugaan yang diuji | `hypothesis_id`, statement, status, tests, evidence_refs |
| **Asset/Target** | Entitas dunia target | `asset_id`, kind, canonical_key, attributes, scope_status, confidence, first_seen_state_version |
| **AssetRelation** | Relasi aset | `relation_id`, from_asset, type, to_asset, status, confidence, evidence_refs |
| **Finding** | Masalah keamanan terbukti | `finding_id`, severity, target_ref, technique_ids, evidence_refs, status |
| **Reward** | Penilaian kemajuan | `reward_id`, components (nama, nilai, sumber grounding), vector, scalar, evidence_refs, state_version, weights_profile |
| **Reflection** | Pelajaran kegagalan | `reflection_id`, failure_type, what_went_wrong, corrective_principle, context_signature, trajectory_refs, applies_to, confidence, expires_at |
| **Approval** | Persetujuan Leader | `approval_id`, subject_type (`action/scope_proposal`), subject_id, status, decision, action_fingerprint (nullable), state_version, requested_by, requested_at, decided_by, decided_at, consumed_at, reason, expires_at |
| **BudgetLedger** | Pemakaian budget | `budget_id`, `mission_id`, limits, used, updated_at |
| **Report** | Laporan | `report_id`, version, state_version, sections, evidence_refs |
| **Event** | Perubahan/sebab-akibat | `event_id`, seq, type, actor, causation_id, correlation_id, payload |

Setiap objek dibungkus **envelope umum**:

```json
{
  "id": "fact_01J...",
  "type": "Fact",
  "schema_version": 1,
  "mission_id": "mis_1",
  "state_version": 42,
  "status": "verified",
  "created_at": "2026-01-01T10:00:00Z",
  "updated_at": "2026-01-01T10:00:00Z",
  "source": {
    "event_id": "evt_...",
    "actor": { "kind": "verifier", "id": "V4" },
    "subsystem": "evaluation"
  },
  "links": {
    "evidence": ["ev_..."],
    "derived_from": ["fact_..."],
    "plan": "plan_..."
  },
  "labels": {},
  "sensitivity": "internal|restricted|secret-redacted"
}
```

Prefix ID: `mis_`, `ob_`, `sg_`, `scr_`, `scp_`, `gdn_`, `plan_`, `intent_`,
`act_`, `sub_`, `trn_`, `chk_`, `sbx_`, `les_`, `lck_`, `att_`, `ses_`, `inp_`,
`art_`, `obs_`, `fact_`, `hyp_`, `ast_`, `rel_`, `fnd_`, `rew_`, `ref_`, `apr_`,
`bdg_`, `rep_`, `ev_`, `vd_`, `evt_`.

Objek internal/proyeksi tanpa koleksi explorer khusus: `Lock`, `Lease`, `SearchStats`, `Summary`, `ReportSection`; semuanya tetap dapat dibaca lewat
`GET /entities/{id}` bila punya ID kanonik, dengan masking yang sama.

### 2.1 Semantik Penting

| Objek | Aturan |
| --- | --- |
| **Fact** | Tidak ditimpa; revisi = fact baru dengan `supersedes`. Status: `hypothesized`, `observed`, `verified`, `disproven`, `stale`. `verified` hanya dari evidence atau `derived_from` yang seluruh premisnya valid. `stale` bila `valid_until` lewat atau event/evidence baru membantah/menggantikannya (mis. rotasi kredensial, session hilang, scope berubah); riwayat tetap ada. |
| **Hypothesis** | Dimiliki modul `planning`; lifecycle `proposed → tested → confirmed/refuted`; test dan bukti dicatat, tidak menjadi Fact tanpa Evidence. |
| **Intent** | Lifecycle `proposed → active → achieved/failed/abandoned`; denial/kegagalan tetap dicatat. Tidak ada Action tanpa Intent. |
| **Plan** | Replan membuat versi baru + diff; rencana lama tetap ada (`superseded/discarded`). Kandidat search teratas dapat disimpan (statistik + alasan) untuk transparansi keputusan. |
| **Action** | Status `proposed → accepted/rejected → dispatched → completed/cancelled`; `accepted` berarti pre-check PASS dan approval (bila perlu) valid. |
| **Approval** | `PENDING → DECIDED/EXPIRED/INVALIDATED`. Terikat `action_fingerprint` + `state_version` (untuk action) dan sekali pakai (`consumed_at`); expiry/invalidasi mengembalikan aksi ke planner dengan refleksi; keputusan setelah kedaluwarsa/dipakai → `409`. Auto-approval hanya sah sebagai kebijakan RoE Leader, bukan self-approval agen/UI. |
| **Verdict** | `phase=pre` memakai V0–V3 dengan `PASS/REJECT/REQUIRE_APPROVAL`; `phase=post` memakai V4 dengan `PASS/UNKNOWN/REJECT` (`UNKNOWN` = efek belum/tidak dapat diverifikasi, reward efek 0, rekonsiliasi). Skema kanonik hanya di sini; dokumen lain merujuk. |
| **Attempt/Attempt verdict** | `pre_verification_id` wajib PASS sebelum dispatch; `post_verification_id` diisi verdict V4 untuk aksi state-changing atau klaim Evidence; `UNKNOWN` bukan sukses dan bukan hard fail. |
| **Session/Sandbox** | Session hidup di dalam satu `sandbox_id`; status Session `ALIVE/SUSPENDED/LOST/REVOKED/CLOSED`. Sandbox `FAILED/DESTROYED` → seluruh session di dalamnya `LOST` (lalu `CLOSED/REVOKED` saat cleanup); session tidak pernah hidup tanpa sandbox atau di luar scope. |
| **Lock/Lease** | Lock = eksklusivitas resource (`target_ref`, `session_id`, `resource_key`) sampai dilepas; Lease = hak waktu job/session/attempt dengan TTL + heartbeat dan dapat direkonsiliasi setelah crash. Keduanya otoritatif di PostgreSQL; Redis hanya event/cache. |
| **Reward** | Setiap komponen menunjuk sumber grounding: evidence + state_version untuk komponen efek, budget ledger untuk cost, policy + telemetry untuk risk, action fingerprint untuk novelty; komponen tanpa sumber sah = 0. |
| **Asset** | `canonical_key` stabil: `host:10.20.0.10`, `service:10.20.0.10:445/tcp`, `identity:LAB\\svc_backup`, `url:https://app.lab.local`; `scope_status` `in_scope/denied/unknown`. |
| **AssetRelation** | Tipe: `HOSTS`, `EXPOSES`, `REACHABLE_TO`, `AUTHENTICATES_TO`, `TRUSTS`, `CONTROLS`, `DEPENDS_ON`, `DERIVED_FROM`; wajib `evidence_refs` atau sumber impor. |
| **OutputArtifact** | Immutable; output besar di-spill; metadata cukup untuk grep tanpa memuat isi ke DB. `sha256` = hash bytes tersimpan (setelah redaksi); `original_sha256` diisi hanya bila konten asli sempat di-hash dan RoE mengizinkan; `redaction` mencatat manifes redaksi. |
| **Observation** | `status` `INLINE/SPILLED/UNPARSED`; bila `SPILLED`, `spill` menyimpan `total_bytes`, `line_count`, dan handle `artifact.grep`/`read_slice`. |
| **Evidence** | Hanya dari artifact/probe + verdict; klaim efek/state change wajib verdict V4 PASS; klaim read-only boleh memakai pre-check PASS + artifact. Klaim tanpa sumber tidak dapat menjadi evidence. |
| **Finding/Report** | Finding hanya dari Evidence; Report hanya dari Finding/Evidence; koreksi laporan = versi baru. |
| **Reflection** | Skema kanonik di katalog; dipakai untuk prior, pre-check tambahan, pruning operator, dan konteks planner; tidak dapat memberi izin/scope. |
| **Guidance** | Arahan Leader terstruktur; mengubah state `STUCK → RUNNING` (atau menjadi konteks tambahan saat `PAUSED`), dicatat sebagai event `guidance.recorded`, tidak melewati verifier/scope. |

### 2.2 Status Kanonik

| Objek | Status / enum |
| --- | --- |
| Mission | `DRAFT`, `SCOPED`, `RUNNING`, `WAITING_APPROVAL`, `PAUSED`, `STUCK`, `ABORTING`, `COMPLETED`, `FAILED`, `ABORTED` |
| Objective/Subgoal | `ACTIVE`, `BLOCKED`, `DONE`, `ABANDONED` |
| Plan | `active`, `superseded`, `discarded` |
| Intent | `proposed`, `active`, `achieved`, `failed`, `abandoned` |
| Action | `proposed`, `accepted`, `rejected`, `dispatched`, `completed`, `cancelled` |
| SubTask | `pending`, `running`, `done`, `failed`, `timeout`, `cancelled`; `PARTIAL` adalah penanda hasil join, bukan status cabang |
| Turn | `running`, `completed`, `failed`, `cancelled` |
| Attempt | `RUNNING`, `COMPLETED`, `FAILED`, `TIMEOUT`, `CANCELLED`, `UNKNOWN` |
| Session | `ALIVE`, `SUSPENDED`, `LOST`, `REVOKED`, `CLOSED` |
| Sandbox | `REQUESTED`, `PROVISIONING`, `READY`, `RUNNING`, `FAILED`, `DESTROYED` |
| Verdict | `PASS`, `REJECT`, `REQUIRE_APPROVAL` (pre); `PASS`, `UNKNOWN`, `REJECT` (post V4) |
| Approval | `PENDING`, `DECIDED`, `EXPIRED`, `INVALIDATED`; decision `approve/deny` |
| ScopeProposal | `PENDING`, `APPROVED`, `REJECTED` |
| Observation | `INLINE`, `SPILLED`, `UNPARSED` |
| Fact / node / edge | `hypothesized`, `observed`, `verified`, `disproven`, `stale` |
| Hypothesis | `proposed`, `tested`, `confirmed`, `refuted` |
| Finding | `CANDIDATE`, `VERIFIED` |

## 3. Lineage End-to-End

```mermaid
flowchart LR
    OBJ["Objective/Subgoal"] --> INT["Intent"]
    PLAN["Plan version"] --> INT
    INT --> ACT["Action"]
    ACT --> ATT["Attempt"]
    ATT --> SES["Session/Input"]
    ATT --> ART["OutputArtifact"]
    ART --> OBS["Observation"]
    OBS --> VD["Verdict pre (V0..V3) / V4"]
    VD --> EV["Evidence"]
    EV --> FACT["Fact"]
    EV --> REL["AssetRelation/Graph edge"]
    FACT --> GRAPH["Living Attack Graph"]
    REL --> GRAPH
    EV --> FND["Finding"]
    FND --> REP["Report"]
    EV --> REW["Reward"]
    REW --> PLAN
    ACT & ATT --> EVT["Event log (causation)"]
```

Aturan lineage wajib:

1. `Action.intent_id` dan `Action.plan_id` selalu terisi.
2. `Attempt` memiliki `action_id` + `pre_verification_id` (PASS pada state_version terkini); `post_verification_id` diisi V4 untuk aksi state-changing/klaim Evidence.
3. `Evidence` hanya dari artifact/probe + verdict; klaim efek/state change wajib verdict V4 PASS; klaim tanpa sumber tidak dapat menjadi evidence.
4. `Fact` memiliki `evidence_refs` atau `derived_from`.
5. Node/edge graph memiliki `evidence_refs` atau sumber impor eksplisit.
6. `Finding` hanya dari Evidence; `Report` hanya dari Finding/Evidence.
7. `Reward` merujuk Evidence + `state_version`; pengecualian: komponen cost/risk/novelty merujuk budget ledger/policy/action fingerprint (lihat katalog `Reward`).
8. Semua perubahan state memiliki event dengan `causation_id` +
   `correlation_id`; objek tanpa lineage ditolak saat commit/CI.
9. `SubTask` merujuk `parent_turn_id` + `branch_key` + `result_ref`; `Session`
   hidup hanya dibuat dari evidence akses terverifikasi (`created_from_evidence`),
   dan setiap `SessionInput` merujuk session + attempt/action terverifikasi.

## 4. Event Sourcing dan Outbox

| Aspek | Ketentuan |
| --- | --- |
| Envelope | `event_id` unik global, `mission_id`, `seq` monoton per mission, `type`, `version`, `occurred_at`, `actor`, `causation_id`, `correlation_id`, `state_version`, `payload` |
| Immutability | Append-only; tidak ada update/delete; koreksi = event baru |
| Payload | Referensi ID + data terstruktur; tanpa secret mentah; artefak di object store |
| Integritas | Hash chain `prev_event_hash` per mission untuk audit tamper-evident |
| Atomisitas | State + event outbox ditulis dalam transaksi yang sama |
| Publikasi | Publisher idempoten; Redis gagal → outbox menumpuk, dikirim saat pulih, urutan `seq` dijaga |
| Konsumsi | At-least-once; consumer idempoten (`processed_event_ids`); event `seq` lebih kecil diabaikan |

| Event penting (katalog kanonik) | Ringkasan payload |
| --- | --- |
| `mission.created`, `mission.status_changed` | mission, from/to, reason |
| `scope.changed`, `scope.proposal.created`, `scope.proposal.decided` | `scope_version`, diff, actor, status |
| `objective.updated`, `plan.versioned`, `intent.updated`, `hypothesis.updated`, `guidance.recorded` | status/versi/refs/guidance |
| `turn.started`, `turn.finished` | turn_id, budget, outcome |
| `action.proposed`, `verification.completed` | action, phase, verdict, layer, code |
| `approval.requested`, `approval.decided`, `approval.expired`, `approval.invalidated` | approval_id, subject, decision, actor, reason |
| `subtask.forked`, `subtask.joined` | subtask_id, branch_key, status, result_ref |
| `sandbox.status_changed` | sandbox_id, from/to, reason |
| `execution.dispatched`, `execution.output`, `execution.completed`, `state.reconciled` | attempt_id, stream/preview, status, hasil rekonsiliasi |
| `session.created`, `session.status_changed`, `session.input`, `session.closed` | session_id, input_id (redacted), status |
| `observation.spilled` | observation_id, artifact_id, total_bytes, handle |
| `evidence.recorded`, `fact.recorded` | claim/fact, evidence_refs, status |
| `reward.evaluated`, `finding.updated`, `graph.updated` | vector/scalar, refs, delta |
| `reflection.created`, `checkpoint.created` | reflection / checkpoint_id, state_version |
| `kill_switch.activated` | actor, scope (`all/mission`), reason |

`metrics.updated` bukan event domain persisten; itu pesan turunan WebSocket
(lihat [api.md](api.md)). Semua event domain wajib ada di tabel ini; dokumen
lain merujuk katalog ini.

### 4.1 Transaksi dan Idempotensi

- Satu turn = beberapa transaksi pendek: klaim attempt (tx) → eksekusi (luar
  tx) → commit observation/verdict/evidence/reward/checkpoint (tx).
- `SELECT ... FOR UPDATE`/advisory lock per mission (PostgreSQL) menjamin
  single-writer. Klaim job memakai `FOR UPDATE SKIP LOCKED` (PostgreSQL);
  lease TTL + heartbeat juga otoritatif di PostgreSQL. Redis Streams/consumer
  group hanya transport/wakeup, bukan pemegang lock/lease.
- Semua perintah tulis menerima `request_id`/`Idempotency-Key`; replay
  mengembalikan respons sama.
- Event diproses idempoten berdasarkan `event_id`; attempt idempoten
  berdasarkan `action_fingerprint + attempt_no`. Artefak yatim (bytes ada,
  metadata tidak) dibersihkan job rekonsiliasi.

## 5. Living Attack Graph (Proyeksi Neo4j)

| Aspek | Ketentuan |
| --- | --- |
| Node | `Host`, `Service`, `Endpoint`, `Identity`, `Credential`, `Session`, `Process`, `Objective`, `Subgoal`, `TechniqueInstance`, `Finding`, `EvidenceRef` |
| Edge | `HOSTS`/`HAS_SERVICE`, `EXPOSES`, `REACHABLE_TO`, `AUTHENTICATES_TO`, `TRUSTS`, `CONTROLS`, `DEPENDS_ON`, `HAS_SESSION`, `SUPPORTS`, `GROUNDED_BY`, `EVIDENCE_FOR`, `PART_OF`, `DERIVED_FROM` |
| Proyeksi | Projector membaca **outbox PostgreSQL urut `seq`** (bukan Redis); menyimpan `last_applied_seq` per mission; upsert by `stable_key` |
| Status | `hypothesized`, `observed`, `verified`, `disproven`, `stale`; node/edge tidak dihapus saat terbantah |
| Rebuild | Hapus proyeksi mission, replay event dari `seq=1`; proyeksi boleh tertinggal tanpa memengaruhi kebenaran |
| Akses | Hanya dibaca lewat Graph Service; tidak ada jalur tulis UI/planner |

Pemetaan `AssetRelation` (SSOT) → edge graph:

| AssetRelation | Edge graph | Catatan |
| --- | --- | --- |
| `HOSTS` | `HAS_SERVICE`/`HOSTS` | Host → service/endpoint yang di-hosting |
| `EXPOSES` | `EXPOSES` | Service → endpoint terekspos |
| `REACHABLE_TO`, `AUTHENTICATES_TO`, `TRUSTS`, `CONTROLS`, `DEPENDS_ON`, `DERIVED_FROM` | sama | Diproyeksikan 1:1 |
| (bukan AssetRelation) | `HAS_SESSION`, `SUPPORTS`, `GROUNDED_BY`, `EVIDENCE_FOR`, `PART_OF` | Edge struktural/provenance dari Session, Finding, Evidence, Objective |

## 6. Transparansi: Explorer dan Query

```mermaid
flowchart LR
    TABS["Tab: Assets · Relationships · Facts · Intents · Plans ·<br/>Subtasks · Executions · Sessions · Observations ·<br/>Evidence · Findings · Events"] --> LIST["Daftar terstruktur<br/>filter, search, sort, cursor"]
    LIST --> DETAIL["Detail objek<br/>field + raw JSON + status"]
    DETAIL --> LIN["Lineage hulu/hilir"]
    DETAIL --> TL["Timeline + event/attempt terkait"]
    LIN --> DETAIL
```

Setiap layar explorer wajib memiliki:

- filter status/tipe/waktu/target/teknik + pencarian + pagination cursor;
- detail field kanonik + raw JSON read-only + objek terkait;
- lineage hulu/hilir (mis. Fact → Evidence → Verdict → Attempt → Action →
  Intent → Plan → Subgoal) dengan klik relasi;
- deep link stabil; field sensitif dimask; raw artifact butuh izin + audit.

API (prefix `/api/v1`, detail di [api.md](api.md)):

| Endpoint | Fungsi |
| --- | --- |
| `GET /entities/{id}` | Detail objek + raw JSON + links |
| `GET /entities/{id}/lineage?depth=&dir=` | Lineage hulu/hilir |
| `GET /missions/{id}/search?q=&types=` | Pencarian lintas objek |
| `GET /missions/{id}/artifacts` | Daftar metadata artefak mission |
| `GET /artifacts/{id}/meta` | Metadata artefak |
| `POST /artifacts/{id}/grep` | Pencarian bounded + pagination |
| `GET /artifacts/{id}/slice?offset=&limit=` | Baca irisan terbatas |
| `GET /artifacts/{id}/download` | Unduh penuh (Leader berwenang, diaudit) |

Koleksi per mission mengikuti [api.md](api.md): `objectives`, `plans`,
`intents`, `hypotheses`, `actions`, `subtasks`, `turns`, `attempts`,
`sessions`, `sandboxes`, `artifacts`, `observations`, `evidence`, `findings`,
`assets`, `relationships`, `facts`, `rewards`, `reflections`, `approvals`,
`scope/proposals`, `events`, `checkpoints`, `budget`. Respons daftar memuat
`id`, `type`, `status`, `summary`, `updated_at`, `next_cursor`; detail memuat
`_links` lineage.

Aturan transparansi vs keamanan:

- Redaksi secret/PII server-side; `sensitivity` menentukan masking.
- Explorer tidak mengubah izin/scope; data di luar scope tidak ditampilkan
  kecuali catatan penolakan untuk audit.
- Output target diperlakukan tidak tepercaya dan dirender sebagai teks aman.
- Daftar/raw JSON dipaginasi; artefak besar hanya via metadata + grep/slice
  (kecuali download berizin dan diaudit).

## 7. Konsistensi, Retensi, dan Migrasi

| Aspek | Ketentuan |
| --- | --- |
| Konsistensi | PostgreSQL kuat; proyeksi eventually consistent; UI menampilkan `state_version` |
| Replay | Event log + hash chain cukup untuk audit dan rebuild proyeksi |
| Retensi | Event/finding mengikuti kebijakan mission; artefak mentah dapat dihapus setelah retensi, metadata+hash tetap |
| Enkripsi | Secret tidak di event/DB mentah; gunakan secret reference; field sensitif dienkripsi at-rest |
| Migrasi | Migration berversi; event schema backward-compatible (pembaca abaikan field tambahan) |
| Backup | PostgreSQL + object store wajib; Redis/Neo4j tidak (rebuild) |
