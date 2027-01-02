# Data, SSOT, Lineage, dan Transparansi

Semua data SEKIRA harus **terstruktur, sistematis, dapat dicari, dan punya
lineage**. PostgreSQL + object store adalah sumber kebenaran; Redis, Neo4j,
memory, dan UI adalah proyeksi yang dapat dibangun ulang. Tidak ada state
penting yang hanya hidup di prompt/riwayat chat.

## 1. Pembagian Storage

| Store | Isi | Boleh hilang? | SSOT? |
| --- | --- | --- | --- |
| **PostgreSQL** | Mission, scope/rule/proposal, guidance, objective, plan, intent, hypothesis, turn, action, subtask, attempt, sandbox, session/input, lock, lease, verdict, evidence, fact, asset/relation, technique_instance, finding, reward, reflection, approval, report, event log, checkpoint, budget, lineage index, attack pack versions | Tidak | Ya |
| **Object store** | `OutputArtifact`/artefak bukti (immutable, hash, redaksi) | Tidak sesuai retensi | Ya untuk artefak |
| **Redis Streams** | Event bus, consumer group, wakeup, cache (bukan otoritas lock/lease) | Ya (rebuild) | Tidak |
| **Neo4j** | Living attack graph (node/edge/atribut) | Ya (rebuild dari event) | Tidak |
| **Memory/context** | `Summary` proyeksi + embedding retrieval (tanpa `Reflection`; Reflection SSOT di PostgreSQL) | Ya (rebuild) | Tidak |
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

**Semantik versi:** `state_version` adalah counter monoton per mission yang
naik pada setiap commit transaksi state domain (satu transaksi dapat menulis
satu atau lebih event dengan `state_version` yang sama); `scope_version`
terpisah dan hanya naik saat scope berubah. `state_version` dipakai untuk
validasi approval, cache verifikasi, dan konsistensi proyeksi.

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
| **ScopeProposal** | Usulan perubahan scope | `proposal_id`, `base_scope_version`, diff, rationale, `requested_by`, status, `approval_id`, `decided_by`, `decided_at`, `expires_at` |
| **Guidance** | Arahan terstruktur Leader | `guidance_id`, mission_id, actor, content (summary/hints/constraints/technique_ids/objective_id), `applies_to`, `state_version`, `created_at` |
| **Plan** | Rencana yang dipertimbangkan | `plan_id`, version, parent, steps, dependencies, assumptions, valid_until, status, rationale; immutable per versi |
| **Intent** | Niat spesifik agen | `intent_id`, type, target_refs, parent_intent, plan_id, rationale, expected_effect, constraints, status |
| **Action** | Aksi konkret yang diusulkan | `action_id`, `kind` (`tool/control/query`), tool_id, parameters, target_ref, fingerprint, `intent_id`, `plan_id`, expected_effect, risk/approval class, status |
| **SubTask** | Cabang paralel terbatas | `subtask_id`, parent_turn_id, kind, branch_key, dependencies, join_policy, status, result_ref, lease_id |
| **Turn** | Satu iterasi loop | `turn_id`, `mission_id`, index, start/end, outcome, `state_version`, budget_used |
| **Checkpoint** | Titik resume | `checkpoint_id`, `turn_id`, `state_version`, `last_event_seq`, `snapshot_uri`, `snapshot_hash` |
| **Sandbox** | Unit isolasi eksekusi | `sandbox_id`, `mission_id`, `image_digest`, status, `network_policy_ref`, `created_at`, `destroyed_at` |
| **Lease** | Hak waktu atas job/session | `lease_id`, resource_type, resource_id, holder, status, `expires_at`, `heartbeat_at` |
| **Lock** | Eksklusivitas resource | `lock_id`, resource_key, mode (`read/write`), holder, `acquired_at` |
| **Attempt** | Eksekusi nyata | `attempt_id`, `action_id`, `pre_verification_id`, `post_verification_id`, `sandbox_id`, `session_id`, start/end, exit, status, artifact_ids |
| **Session** | Sesi interaktif hidup | `session_id`, `sandbox_id`, kind, target_ref, principal, status, lease_expires_at, `created_from_evidence` |
| **SessionInput** | Input interaktif | `input_id`, session_id, action_id, attempt_id (nullable untuk control), data (redacted), timestamp |
| **OutputArtifact** | Output mentah | `artifact_id`, action_id, attempt_id (nullable untuk query internal), sha256 (bytes tersimpan), original_sha256 (opsional), mime, size_bytes, line_count, uri, redaction, retention |
| **Observation** | Interpretasi output | `observation_id`, action_id, attempt_id (nullable untuk query internal), artifact_id, parsed, inline_preview, truncated, status, spill (total_bytes, line_count, handle) |
| **Verdict** | Keputusan verifier | `verification_id`, phase (`pre/post`), action_id, attempt_id (nullable untuk pre-check/query internal), layer, verdict, code, message, state_version, retryable, feedback_for_planner, evidence_refs, latency_ms |
| **Evidence** | Bukti klaim | `evidence_id`, claim, support (`supports/refutes/neutral`), artifact/probe refs, verification_id, confidence, immutable_hash |
| **Fact** | Pengetahuan atomik | `fact_id`, predicate, args, status, confidence, evidence_refs, derived_from, valid_from_state_version, valid_until |
| **Hypothesis** | Dugaan yang diuji | `hypothesis_id`, statement, status, tests, evidence_refs |
| **Asset/Target** | Entitas dunia target | `asset_id`, kind (`host/service/endpoint/identity/credential/process/url`), canonical_key, attributes, scope_status, status, confidence, first_seen_state_version |
| **AssetRelation** | Relasi aset | `relation_id`, from_asset, type, to_asset, status, confidence, evidence_refs, source_type (`evidence/import/hypothesis`) |
| **TechniqueInstance** | Penerapan teknik ATT&CK terverifikasi pada target | `technique_instance_id`, mission_id, technique_id, tactic, target_ref, attempt_id, evidence_refs, status |
| **Finding** | Masalah keamanan terbukti | `finding_id`, severity, target_ref, technique_ids, evidence_refs, status |
| **Reward** | Penilaian kemajuan | `reward_id`, components (nama, nilai, sumber grounding), vector, scalar, evidence_refs, state_version, weights_profile |
| **Reflection** | Pelajaran kegagalan | `reflection_id`, failure_type, what_went_wrong, corrective_principle, context_signature, trajectory_refs, applies_to, confidence, expires_at |
| **Approval** | Persetujuan Leader | `approval_id`, subject_type (`action/scope_proposal`), subject_id, status, decision (`approve/deny`), action_fingerprint (nullable), risk_class (nullable, critical → step-up), state_version, requested_by, requested_at, decided_by, decided_at, consumed_at, reason, expires_at |
| **BudgetLedger** | Pemakaian budget | `budget_id`, `mission_id`, limits, used (turns/time_seconds/tokens/actions/sandboxes), `remaining`, `exhausted`, `updated_at` |
| **Report** | Laporan | `report_id`, version, state_version, sections, evidence_refs |
| **Event** | Perubahan/sebab-akibat | `event_id`, seq, type, actor, causation_id, correlation_id, state_version, payload, prev_event_hash, event_hash |
| **Summary** | Ringkasan memori proyeksi | `summary_id`, mission_id, scope (`mission/objective/episode`), content, source_event_ids, state_version, rebuildable |
| **SearchStats** | Statistik search per turn | `stats_id`, mission_id, turn_id, candidates, expanded_nodes, depth, selected, created_at |
| **ReportSection** | Bagian laporan | `section_id`, report_id, order, title, content_ref, evidence_refs |
| **AttackPackVersion** | Library ATT&CK read-only berversi | `attack_version` (PK), name, schema_version, source_format (`stix/json`), checksum `sha256:...`, imported_by, imported_at, tactic_count, technique_count, tactics, techniques; append-only, perubahan = impor versi baru |

Kontrak input Leader untuk mission ada di `MissionCreateRequest`: `objective`
berisi `title` + `exit_condition` terstruktur (`fact` atau `evidence` dengan
`min_count`), `scope` berisi `ScopeRuleSpec` (`kind`, `target_type` ∈
`domain/ip/cidr/url/identity`, `value`, `ports`, `time_window`, `rate_limit`),
`roe` berisi `authorization_statement`, `environment`
(`authorized_copy/isolated_lab/cyber_range`), `approval_classes`,
`destructive_allowed`, `data_policy`, dan `budget` berisi limit eksplisit
(`max_turns`, `max_time_seconds`, `max_tokens`, `max_actions`,
`max_sandboxes`, `max_parallel`). Respons lifecycle memakai `Mission`,
`MissionStateResponse`, `MissionValidateResponse`, dan
`MissionLifecycleResponse`; payload event penting ada di
`MissionCreatedPayload`, `MissionStatusChangedPayload`, dan
`KillSwitchActivatedPayload`.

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
`art_`, `obs_`, `fact_`, `hyp_`, `ast_`, `rel_`, `tci_`, `fnd_`, `rew_`, `ref_`,
`apr_`, `bdg_`, `rep_`, `sum_`, `sts_`, `rsc_`, `ev_`, `vd_`, `evt_`.

Objek internal/proyeksi tanpa koleksi explorer khusus: `Lock`, `Lease`,
`SearchStats`, `Summary`, `ReportSection`; semuanya punya ID kanonik dan dapat
dibaca lewat `GET /entities/{id}` (dengan masking yang sama), selain endpoint
khususnya (`/missions/{id}/memory`, `/missions/{id}/search-stats`, detail report).

### 2.1 Semantik Penting

| Objek | Aturan |
| --- | --- |
| **Fact** | Tidak ditimpa; revisi = fact baru dengan `supersedes`. Status: `observed`, `verified`, `disproven`, `stale` (tanpa `hypothesized`; dugaan belum terbukti adalah `Hypothesis` milik planning). `verified` hanya dari evidence atau `derived_from` yang seluruh premisnya valid. `stale` bila `valid_until` lewat atau event/evidence baru membantah/menggantikannya (mis. rotasi kredensial, session hilang, scope berubah); riwayat tetap ada. |
| **Hypothesis** | Dimiliki modul `planning`; lifecycle `proposed → tested → confirmed/refuted`; test dan bukti dicatat, tidak menjadi Fact tanpa Evidence. |
| **Intent** | Lifecycle `proposed → active → achieved/failed/abandoned`; denial/kegagalan tetap dicatat. Tidak ada Action tanpa Intent. |
| **Plan** | Replan membuat versi baru + diff; rencana lama tetap ada (`superseded/discarded`). Kandidat search teratas dapat disimpan (statistik + alasan) untuk transparansi keputusan. |
| **Action** | `kind=tool` menjalani pre-check → Attempt → dispatch; `kind=control` (interrupt/close/abort) dan `kind=query` (`artifact.grep`/`read_slice`) tetap punya `intent_id` + `plan_id` + pre Verdict V0–V1, tetapi tanpa Attempt target (`attempt_id` null). Status `proposed → accepted/rejected → dispatched → completed/cancelled`; `accepted` berarti pre-check/approval valid. |
| **Approval** | `PENDING → DECIDED/EXPIRED/INVALIDATED`. Terikat `action_fingerprint` + `state_version` (untuk action) dan sekali pakai (`consumed_at`); expiry/invalidasi mengembalikan aksi ke planner dengan refleksi; keputusan setelah kedaluwarsa/dipakai → `409`. Auto-approval hanya sah sebagai kebijakan RoE Leader, bukan self-approval agen/UI. |
| **Verdict** | `phase=pre` memakai V0–V3 dengan `PASS/REJECT/REQUIRE_APPROVAL`; `phase=post` memakai V4 dengan `PASS/UNKNOWN/REJECT` (`UNKNOWN` = efek belum/tidak dapat diverifikasi, reward efek 0, rekonsiliasi). Skema kanonik hanya di sini; dokumen lain merujuk. |
| **Attempt/Attempt verdict** | Urutan: `Action` → pre Verdict (`phase=pre`, `action_id`, `attempt_id=null`) → `Attempt` (`pre_verification_id`) → dispatch → Observation/Artifact → post Verdict V4 (`attempt_id` wajib). `post_verification_id` diisi untuk aksi state-changing/klaim efek; read-only tidak wajib V4. `UNKNOWN` bukan sukses dan bukan hard fail. |
| **SessionInput** | Input = Action (`kind=tool` atau `control`) dengan `action_id`; `attempt_id` terisi untuk input yang dieksekusi ke target dan null untuk control murni; data diredaksi. |
| **ScopeProposal/Approval** | `ScopeProposal` adalah agregat status usulan; `Approval` (`subject_type=scope_proposal`) adalah catatan keputusan 1:1 yang terikat `base_scope_version` + `proposal_hash`. Approve/reject = satu transaksi PostgreSQL yang mengubah proposal + approval + (bila approved) `ScopeRule`/`scope_version` baru, lalu menulis event terkait. Expiry/invalidasi → Approval `EXPIRED`/`INVALIDATED` + proposal `EXPIRED` + event; perubahan `scope_version` membatalkan proposal `PENDING`. |
| **Session/Sandbox** | Session hidup di dalam satu `sandbox_id`; status Session `ALIVE/SUSPENDED/LOST/REVOKED/CLOSED`. Sandbox `FAILED/DESTROYED` → seluruh session di dalamnya `LOST` (lalu `CLOSED/REVOKED` saat cleanup); session tidak pernah hidup tanpa sandbox atau di luar scope. |
| **Lock/Lease** | Lock = eksklusivitas resource (`target_ref`, `session_id`, `resource_key`) sampai dilepas; Lease = hak waktu job/session/attempt dengan TTL + heartbeat dan dapat direkonsiliasi setelah crash. Keduanya otoritatif di PostgreSQL; Redis hanya event/cache. |
| **Reward** | Setiap komponen menunjuk sumber grounding: evidence + state_version untuk komponen efek, budget ledger untuk cost, policy + telemetry untuk risk, action fingerprint untuk novelty; komponen tanpa sumber sah = 0. |
| **Asset** | `kind` ∈ `host`, `service`, `endpoint`, `identity`, `credential`, `process`, `url`; `canonical_key` stabil: `host:10.20.0.10`, `service:10.20.0.10:445/tcp`, `endpoint:10.20.0.10:445/tcp`, `identity:LAB\\svc_backup`, `credential:<redacted-ref>`, `process:<host>/<pid-or-name>`, `url:https://app.lab.local`; `scope_status` `in_scope/denied/unknown`; `status` mengikuti enum node/edge. |
| **AssetRelation** | Tipe: `HOSTS` (host→service), `EXPOSES`, `REACHABLE_TO`, `AUTHENTICATES_TO`, `TRUSTS`, `CONTROLS`, `DEPENDS_ON`, `DERIVED_FROM`; wajib `evidence_refs` atau `source_type=import/hypothesis`. `hypothesized` hanya sah dengan sumber impor atau hipotesis planning (bukan Evidence); tanpa sumber ditolak. |
| **TechniqueInstance** | Dibuat hanya dari Evidence (V4 PASS untuk efek; pre-check PASS + artifact untuk read-only) yang memetakan teknik ATT&CK pada target; `technique_id` + `tactic` harus ada di library v20 mission; diproyeksikan sebagai node graph. |
| **OutputArtifact** | Immutable; output besar di-spill; metadata cukup untuk grep tanpa memuat isi ke DB. `action_id` wajib; `attempt_id` null untuk query internal (`artifact.grep`/`read_slice`). `sha256` = hash bytes tersimpan (setelah redaksi); `original_sha256` diisi hanya bila konten asli sempat di-hash dan RoE mengizinkan; `redaction` mencatat manifes redaksi. |
| **Observation** | `action_id` wajib; `attempt_id` null untuk query internal. `status` `INLINE/SPILLED/UNPARSED`; bila `SPILLED`, `spill` menyimpan `total_bytes`, `line_count`, dan handle `artifact.grep`/`read_slice`. |
| **Evidence** | Hanya dari artifact/probe + verdict; klaim efek/state change wajib verdict V4 PASS; Evidence read-only sah dengan pre-check PASS + artifact/lineage (V4 tidak wajib). Klaim tanpa sumber tidak dapat menjadi evidence. |
| **Finding/Report** | Finding hanya dari Evidence (`CANDIDATE` wajib minimal 1 evidence, belum cukup untuk `VERIFIED`); Report hanya dari Finding/Evidence; koreksi laporan = versi baru. |
| **Reflection** | Skema kanonik di katalog; dipakai untuk prior, pre-check tambahan, pruning operator, dan konteks planner; tidak dapat memberi izin/scope. |
| **Guidance** | Arahan Leader terstruktur; mengubah state `STUCK → RUNNING` (atau menjadi konteks tambahan saat `PAUSED`), dicatat sebagai event `guidance.recorded`, tidak melewati verifier/scope. |
| **AttackPackVersion** | Data pack STIX/JSON tervalidasi checksum + schema; baris immutable (trigger menolak update/delete), impor idempoten untuk versi+checksum sama, konflik versi `409`; hanya versi aktif yang di-query. Mission menyimpan `attack_version` yang mereferensikannya. |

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
| ScopeProposal | `PENDING`, `APPROVED`, `REJECTED`, `EXPIRED` |
| Observation | `INLINE`, `SPILLED`, `UNPARSED` |
| Fact | `observed`, `verified`, `disproven`, `stale` |
| Asset / AssetRelation / graph node-edge | `hypothesized`, `observed`, `verified`, `disproven`, `stale` (`hypothesized` khusus AssetRelation/Asset dengan `source_type=import` atau turunan Hypothesis; bukan Fact) |
| TechniqueInstance | `observed`, `verified`, `disproven`, `stale` |
| Hypothesis | `proposed`, `tested`, `confirmed`, `refuted` |
| Finding | `CANDIDATE`, `VERIFIED` |

## 3. Lineage End-to-End

```mermaid
flowchart LR
    OBJ["Objective/Subgoal"] --> INT["Intent"]
    PLAN["Plan version"] --> INT
    INT --> ACT["Action"]
    ACT --> PREVD["Verdict pre (V0..V3)"]
    PREVD --> ATT["Attempt"]
    ACT --> ATT
    ACT -.->|"query/control tanpa Attempt"| ART
    ATT --> SES["Session/Input"]
    ATT --> ART["OutputArtifact"]
    ART --> OBS["Observation"]
    OBS --> POSTVD["Verdict post V4"]
    ATT --> POSTVD
    POSTVD --> EV["Evidence"]
    EV --> FACT["Fact"]
    EV --> REL["AssetRelation"]
    EV --> TCI["TechniqueInstance"]
    EV --> GRAPH["Living Attack Graph"]
    FACT --> GRAPH
    REL --> GRAPH
    TCI --> GRAPH
    EV --> FND["Finding"]
    FND --> REP["Report"]
    EV --> REW["Reward"]
    REW --> PLAN
    ACT & ATT --> EVT["Event log (causation)"]
```

Aturan lineage wajib:

1. `Action.intent_id` dan `Action.plan_id` selalu terisi (termasuk `kind=control`/`query`).
2. Urutan: `Action` → pre Verdict (`action_id`, `attempt_id=null`) → `Attempt` (`pre_verification_id`, PASS pada `state_version` terkini) → dispatch → Observation/Artifact → post Verdict V4 (`attempt_id` wajib). `post_verification_id` diisi V4 untuk aksi state-changing/klaim efek; read-only tidak wajib V4.
3. `Evidence` hanya dari artifact/probe + verdict; klaim efek/state change wajib verdict V4 PASS; Evidence read-only sah dengan pre-check PASS + artifact/lineage (V4 tidak wajib). Klaim tanpa sumber tidak dapat menjadi evidence.
4. `Fact` memiliki `evidence_refs` atau `derived_from`; status `hypothesized` tidak ada di Fact (digunakan hanya pada AssetRelation/Asset dengan sumber impor/hipotesis).
5. Node/edge graph memiliki `evidence_refs` atau sumber impor eksplisit; node `TechniqueInstance` wajib `evidence_refs` + `technique_id` library v20.
6. `Finding` hanya dari Evidence (`CANDIDATE` minimal 1 evidence; `VERIFIED` butuh evidence cukup + review Leader); `Report` hanya dari Finding/Evidence.
7. `Reward` merujuk Evidence + `state_version`; pengecualian: komponen cost/risk/novelty merujuk budget ledger/policy/action fingerprint (lihat katalog `Reward`).
8. Semua perubahan state memiliki event dengan `causation_id` +
   `correlation_id`; objek tanpa lineage ditolak saat commit/CI.
9. `SubTask` merujuk `parent_turn_id` + `branch_key` + `result_ref`; `Session`
   hidup hanya dibuat dari evidence akses terverifikasi (`created_from_evidence`),
   dan setiap `SessionInput` merujuk `session_id` + `action_id` (+ `attempt_id` bila input dieksekusi); control action tercatat sebagai Action tanpa Attempt target.
10. Query internal (`artifact.grep`/`read_slice`) memakai `Action.kind=query` + pre Verdict; `OutputArtifact`/`Observation` hasilnya memiliki `action_id` dan `attempt_id=null`.

## 4. Event Sourcing dan Outbox

| Aspek | Ketentuan |
| --- | --- |
| Envelope | `event_id` unik global, `mission_id`, `seq` monoton per mission, `type`, `version`, `occurred_at`, `actor`, `causation_id`, `correlation_id`, `state_version`, `payload`, `prev_event_hash`, `event_hash` |
| Immutability | Append-only; tidak ada update/delete; koreksi = event baru |
| Payload | Referensi ID + data terstruktur; tanpa secret mentah; artefak di object store |
| Integritas | Hash chain `prev_event_hash` + `event_hash` per mission untuk audit tamper-evident |
| Atomisitas | State + event outbox ditulis dalam transaksi yang sama |
| Publikasi | Publisher idempoten; Redis gagal → outbox menumpuk, dikirim saat pulih, urutan `seq` dijaga |
| Konsumsi | At-least-once; consumer idempoten (`processed_event_ids`); event `seq` lebih kecil diabaikan |

| Event penting (katalog kanonik) | Ringkasan payload |
| --- | --- |
| `mission.created`, `mission.status_changed` | mission, from/to, reason |
| `scope.changed`, `scope.proposal.created`, `scope.proposal.decided`, `scope.proposal.expired` | `scope_version`, diff, actor, status |
| `objective.updated`, `plan.versioned`, `intent.updated`, `hypothesis.updated`, `guidance.recorded` | status/versi/refs/guidance (guidance_id, actor, content, applies_to, status_before/after, state_version) |
| `turn.started`, `turn.finished`, `budget.updated` | turn_id, budget/limits/used/delta/reason, outcome |
| `action.proposed`, `action.status_changed`, `verification.completed` | action, from/to, phase, verdict, layer, code |
| `approval.requested`, `approval.decided`, `approval.expired`, `approval.invalidated`, `approval.consumed` | approval_id, subject, decision, actor, reason, consumed_at |
| `subtask.forked`, `subtask.joined` | subtask_id, branch_key, status, result_ref |
| `lock.acquired`, `lock.released`, `lease.acquired`, `lease.released`, `lease.expired` | lock/lease id, resource, holder, expires_at |
| `sandbox.status_changed` | sandbox_id, from/to, reason |
| `execution.dispatched`, `execution.output`, `execution.completed`, `attempt.status_changed`, `state.reconciled` | attempt_id, stream/preview, from/to, status, hasil rekonsiliasi |
| `session.created`, `session.status_changed`, `session.input`, `session.closed` | session_id, input_id (redacted), action_id, status |
| `observation.spilled` | observation_id, artifact_id, total_bytes, handle |
| `evidence.recorded`, `fact.recorded`, `asset.updated`, `relation.updated`, `technique_instance.recorded` | claim/fact/asset/relation/technique, evidence_refs, status |
| `reward.evaluated`, `finding.updated`, `report.versioned` | vector/scalar, refs, status/versi |
| `reflection.created`, `checkpoint.created` | reflection / checkpoint_id, state_version |
| `kill_switch.activated` | actor, scope (`all/mission`), reason |

`finding.updated` mencakup perubahan `CANDIDATE`/`VERIFIED`; `approval.consumed`
mencatat pemakaian sekali pakai (`consumed_at`). `metrics.updated` dan
`graph.updated` **bukan** event domain persisten; keduanya pesan turunan
WebSocket (lihat [api.md](api.md) dan §5). Semua event domain wajib ada di tabel
ini; dokumen lain merujuk katalog ini.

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

### 4.2 Kontrak Checkpoint dan Resume

| Aspek | Ketentuan |
| --- | --- |
| Lokasi | Snapshot disimpan di object store (`checkpoint/<mission_id>/<checkpoint_id>.json`), metadata + pointer di PostgreSQL; enkripsi at-rest untuk data `restricted/secret-redacted` |
| Format | JSON berversi (`schema_version`), berisi snapshot penuh state domain mission (objective, scope, budget, plan/intent aktif, frontier, pending approval, ringkasan, posisi event) + `snapshot_hash` SHA-256 |
| Isi minimum | `checkpoint_id`, `mission_id`, `turn_id`, `state_version`, `last_event_seq`, `scope_version`, `budget_used`, `snapshot_hash`, `created_at` |
| Resume | Muat snapshot yang hash-nya valid → verifikasi terhadap PostgreSQL → replay outbox event dengan `seq > last_event_seq` secara idempoten → lanjutkan turn; event replay tidak menduplikasi efek |
| Retensi | Simpan checkpoint terakhir + checkpoint transisi penting per mission sesuai kebijakan retensi; checkpoint final disimpan bersama report |
| Kegagalan | Hash mismatch/versi tak dikenal/snapshot hilang → fail-closed, mission tetap `PAUSED`/`FAILED` dengan alasan; tidak ada resume dari snapshot rusak |

## 5. Living Attack Graph (Proyeksi Neo4j)

| Aspek | Ketentuan |
| --- | --- |
| Node | `Host`, `Service`, `Endpoint`, `Identity`, `Credential`, `Process`, `Session`, `Objective`, `Subgoal`, `TechniqueInstance`, `Finding`, `EvidenceRef` |
| Edge | `HAS_SERVICE`, `EXPOSES`, `REACHABLE_TO`, `AUTHENTICATES_TO`, `TRUSTS`, `CONTROLS`, `DEPENDS_ON`, `DERIVED_FROM`, `HAS_SESSION`, `SUPPORTS`, `GROUNDED_BY`, `EVIDENCE_FOR`, `PART_OF` |
| Proyeksi | Projector membaca **outbox PostgreSQL urut `seq`** dari event sumber (`asset.updated`, `relation.updated`, `fact.recorded`, `evidence.recorded`, `technique_instance.recorded`, `finding.updated`, `session.*`, `objective.updated`) — **bukan** `graph.updated`/`metrics.updated`; menyimpan `last_applied_seq` per mission; upsert by `stable_key` |
| Status | Node/edge menyimpan `object_status` + `graph_status` (`hypothesized`, `observed`, `verified`, `disproven`, `stale`); node/edge tidak dihapus saat terbantah, hanya berubah status |
| Rebuild | Hapus proyeksi mission, replay event sumber dari `seq=1`; proyeksi boleh tertinggal tanpa memengaruhi kebenaran |
| Akses | Hanya dibaca lewat Graph Service; tidak ada jalur tulis UI/planner |

Pemetaan node graph → objek SSOT:

| Node graph | Objek SSOT | Kunci |
| --- | --- | --- |
| `Host`, `Service`, `Endpoint`, `Identity`, `Credential`, `Process` | `Asset` (`kind` sesuai tipe) | `asset_id`/`canonical_key` |
| `Session` | `Session` | `session_id` |
| `Objective`, `Subgoal` | `Objective/Subgoal` | `objective_id` |
| `TechniqueInstance` | `TechniqueInstance` | `technique_instance_id` |
| `Finding` | `Finding` | `finding_id` |
| `EvidenceRef` | `Evidence` (node referensi read-only) | `evidence_id` |

Pemetaan status objek → `graph_status`:

| Tipe node/edge | Status objek | `graph_status` |
| --- | --- | --- |
| Asset, AssetRelation, TechniqueInstance | status objek sendiri | sama; `hypothesized` hanya dari Asset/AssetRelation ber-`source_type=import/hypothesis` |
| Fact | `observed`/`verified`/`disproven`/`stale` | sama |
| Session | `ALIVE`/`SUSPENDED` → `observed`; `LOST`/`REVOKED`/`CLOSED` → `stale` | turunan |
| Objective/Subgoal | `ACTIVE`/`BLOCKED` → `observed`; `DONE` → `verified`; `ABANDONED` → `stale` | turunan |
| Finding | `CANDIDATE` → `observed`; `VERIFIED` → `verified` | turunan |
| EvidenceRef | selalu terverifikasi | `verified` |
| Edge struktural (`HAS_SESSION`, `SUPPORTS`, `GROUNDED_BY`, `EVIDENCE_FOR`, `PART_OF`) | status objek sumber | `observed`/`verified`, atau `stale` bila sumber stale |

Pemetaan `AssetRelation` (SSOT) → edge graph:

| AssetRelation | Edge graph | Catatan |
| --- | --- | --- |
| `HOSTS` | `HAS_SERVICE` | Deterministik 1:1: host → service yang di-hosting |
| `EXPOSES` | `EXPOSES` | Service → endpoint terekspos |
| `REACHABLE_TO`, `AUTHENTICATES_TO`, `TRUSTS`, `CONTROLS`, `DEPENDS_ON`, `DERIVED_FROM` | sama | Diproyeksikan 1:1 |
| (bukan AssetRelation) | `HAS_SESSION`, `SUPPORTS`, `GROUNDED_BY`, `EVIDENCE_FOR`, `PART_OF` | Edge struktural/provenance dari Session, Finding, Evidence, Objective |

`graph.updated` adalah notifikasi turunan WebSocket (bukan event domain/outbox)
yang dihasilkan gateway dari perubahan proyeksi. Kontrak payload kanonik:

```json
{
  "type": "graph.updated",
  "mission_id": "mis_1",
  "graph_version": 12,
  "source_seq": 149,
  "nodes_upsert": [{ "id": "ast_1", "type": "Host", "graph_status": "verified" }],
  "nodes_remove": [],
  "edges_upsert": [{ "id": "rel_1", "type": "HAS_SERVICE", "from": "ast_1", "to": "ast_2", "graph_status": "verified" }],
  "edges_remove": []
}
```

Klien yang tertinggal jauh mengambil snapshot `GET /missions/{id}/graph` beserta
`graph_version`, lalu menerapkan delta dengan `source_seq` > snapshot; delta
duplikat diabaikan berdasarkan `source_seq`/id.

Respons `GET /missions/{id}/graph/frontier`:

```json
{
  "mission_id": "mis_1",
  "state_version": 42,
  "graph_version": 12,
  "frontier": [
    { "node_ref": "ast_2", "type": "Service", "graph_status": "observed", "score": 0.82, "reason": "kandidat eksploit terkait objective" }
  ],
  "generated_at": "2026-01-01T10:00:00Z"
}
```

## 6. Transparansi: Explorer dan Query

```mermaid
flowchart LR
    TABS["Tab: Assets · Relationships · Facts · Hypotheses ·<br/>Intents · Plans · Subtasks · Turns · Actions · Attempts ·<br/>Sessions · Sandboxes · Artifacts · Observations ·<br/>Evidence · Findings · TechniqueInstances · Rewards ·<br/>Reflections · Approvals · Checkpoints · Guidance"] --> LIST["Daftar terstruktur<br/>filter, search, sort, cursor"]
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
| `GET /artifacts/{aid}/meta` | Metadata artefak |
| `POST /artifacts/{aid}/grep` | Pencarian bounded + pagination |
| `GET /artifacts/{aid}/slice?offset=&limit=` | Baca irisan terbatas |
| `GET /artifacts/{aid}/download` | Unduh penuh (Leader berwenang, diaudit) |

Koleksi per mission mengikuti [api.md](api.md): `objectives`, `plans`,
`intents`, `hypotheses`, `guidance`, `actions`, `subtasks`, `turns`, `attempts`,
`sessions`, `sandboxes`, `artifacts`, `observations`, `evidence`, `findings`,
`assets`, `relationships`, `facts`, `technique-instances`, `rewards`,
`reflections`, `approvals`, `scope/proposals`, `events`, `checkpoints`, `budget`. `scope/proposals` adalah
koleksi usulan di bawah resource `/scope` (`GET/POST /missions/{id}/scope/proposals`);
`ScopeRule` aktif dibaca lewat `GET /missions/{id}/scope`. Events juga punya
layar khusus Logs & Events; tidak diulang sebagai tab explorer. Respons daftar
memuat `id`, `type`, `status`, `summary`, `updated_at`, `next_cursor`; detail
memuat `_links` lineage.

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
| Enkripsi | Secret tidak di event/DB mentah; gunakan secret reference (`secretref://<provider>/<name>`); field sensitif dienkripsi at-rest |
| Redaksi | Payload event, log, error, dan respons API diredaksi server-side; `sensitivity` (`internal`/`restricted`/`secret-redacted`) menentukan masking per peran; mutasi dicatat di `audit_logs` + actor event membawa `request_id` |
| Migrasi | Migration berversi; event schema backward-compatible (pembaca abaikan field tambahan) |
| Backup | PostgreSQL + object store wajib; Redis/Neo4j tidak (rebuild) |
