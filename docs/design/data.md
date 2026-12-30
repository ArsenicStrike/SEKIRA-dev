# Data, SSOT, Lineage, dan Transparansi

Semua data SEKIRA harus **terstruktur, sistematis, dapat dicari, dan punya
lineage**. PostgreSQL + object store adalah sumber kebenaran; Redis, Neo4j,
memory, dan UI adalah proyeksi yang dapat dibangun ulang. Tidak ada state
penting yang hanya hidup di prompt/riwayat chat.

## 1. Pembagian Storage

| Store | Isi | Boleh hilang? | SSOT? |
| --- | --- | --- | --- |
| **PostgreSQL** | Mission, scope, objective, plan, intent, action, subtask, attempt, session/input, verdict, evidence, fact, asset/relation, finding, reward, reflection, approval, report, event log, checkpoint, budget, lineage index | Tidak | Ya |
| **Object store** | `OutputArtifact`/artefak bukti (immutable, hash, redaksi) | Tidak sesuai retensi | Ya untuk artefak |
| **Redis Streams** | Event bus, consumer group, lease, lock, cache | Ya (rebuild) | Tidak |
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

## 2. Katalog Objek Kanonik

| Objek | Menjawab | Field kunci / aturan |
| --- | --- | --- |
| **Mission** | Tujuan, batas, status keseluruhan | `mission_id`, objective, scope, RoE, profile, status, budget, `state_version`, `scope_version`, `seed`, `attack_version` |
| **Objective/Subgoal** | Hasil yang harus dibuktikan | `objective_id`, exit condition, status, `evidence_refs` |
| **Plan** | Rencana yang dipertimbangkan | `plan_id`, version, parent, steps, dependencies, assumptions, valid_until, status, rationale; immutable per versi |
| **Intent** | Niat spesifik agen | `intent_id`, type, target_refs, parent_intent, plan_id, rationale, expected_effect, constraints, status |
| **Action** | Aksi konkret yang diusulkan | `action_id`, tool_id, parameters, target_ref, fingerprint, `intent_id`, `plan_id`, expected_effect, risk/approval class |
| **SubTask** | Cabang paralel terbatas | `subtask_id`, parent_turn_id, kind, branch_key, dependencies, join_policy, status, result_ref, lease_id |
| **Attempt** | Eksekusi nyata | `attempt_id`, `action_id`, `verification_id`, sandbox_id, session_id, start/end, exit, status, artifact_ids |
| **Session** | Sesi interaktif hidup | `session_id`, kind, target_ref, principal, status, lease_expires_at, `created_from_evidence` |
| **SessionInput** | Input interaktif | `input_id`, session_id, attempt_id, data (redacted), timestamp |
| **OutputArtifact** | Output mentah | `artifact_id`, attempt_id, sha256, mime, size_bytes, line_count, uri, redaction, retention |
| **Observation** | Interpretasi output | `observation_id`, attempt_id, artifact_id, parsed, inline_preview, truncated, status |
| **Verdict** | Keputusan verifier | `verification_id`, layer, verdict, code, state_version, message |
| **Evidence** | Bukti klaim | `evidence_id`, claim, support (`supports/refutes/neutral`), artifact/probe refs, verifier_id, confidence, immutable_hash |
| **Fact** | Pengetahuan atomik | `fact_id`, predicate, args, status, confidence, evidence_refs, derived_from, valid_from_state_version |
| **Hypothesis** | Dugaan yang diuji | `hypothesis_id`, statement, status, tests, evidence_refs |
| **Asset/Target** | Entitas dunia target | `asset_id`, kind, canonical_key, attributes, scope_status, confidence, first_seen_state_version |
| **AssetRelation** | Relasi aset | `relation_id`, from_asset, type, to_asset, status, confidence, evidence_refs |
| **Finding** | Masalah keamanan terbukti | `finding_id`, severity, target_ref, technique_ids, evidence_refs, status |
| **Reward** | Penilaian kemajuan | `reward_id`, vector, scalar, evidence_refs, state_version, weights_profile |
| **Reflection** | Pelajaran kegagalan | `reflection_id`, failure_type, principle, context_signature, refs, expires_at |
| **Approval** | Persetujuan Leader | `approval_id`, action_id, decision, actor, reason, expires_at |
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

Prefix ID: `mis_`, `obj_`, `sg_`, `plan_`, `intent_`, `act_`, `sub_`, `att_`,
`ses_`, `inp_`, `art_`, `obs_`, `fact_`, `hyp_`, `ev_`, `vd_`, `rew_`, `ref_`,
`fnd_`, `rep_`, `apr_`, `rel_`, `evt_`.

### 2.1 Semantik Penting

| Objek | Aturan |
| --- | --- |
| **Fact** | Tidak ditimpa; revisi = fact baru dengan `supersedes`. Status: `hypothesized`, `observed`, `verified`, `disproven`, `stale`. `verified` hanya dari evidence atau `derived_from` yang seluruh premisnya valid. |
| **Intent** | Lifecycle `proposed → active → achieved/failed/abandoned`; denial/kegagalan tetap dicatat. Tidak ada Action tanpa Intent. |
| **Plan** | Replan membuat versi baru + diff; rencana lama tetap ada. Kandidat search teratas dapat disimpan (statistik + alasan) untuk transparansi keputusan. |
| **Asset** | `canonical_key` stabil: `host:10.20.0.10`, `service:10.20.0.10:445/tcp`, `identity:LAB\\svc_backup`, `url:https://app.lab.local`; `scope_status` `in_scope/denied/unknown`. |
| **AssetRelation** | Tipe: `HOSTS`, `EXPOSES`, `REACHABLE_TO`, `AUTHENTICATES_TO`, `TRUSTS`, `CONTROLS`, `DEPENDS_ON`, `DERIVED_FROM`; wajib `evidence_refs` atau sumber impor. |
| **OutputArtifact** | Immutable; output besar di-spill; metadata cukup untuk grep tanpa memuat isi ke DB. |
| **Evidence** | Hanya dari artifact/probe + verdict; klaim tanpa sumber tidak dapat menjadi evidence. |
| **Finding/Report** | Finding hanya dari Evidence; Report hanya dari Finding/Evidence; koreksi laporan = versi baru. |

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
    OBS --> VD["Verdict V0..V4"]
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
2. `Attempt` memiliki `action_id` + `verification_id` pre-check.
3. `Evidence` hanya dari artifact/probe + verdict; klaim tanpa sumber tidak
   dapat menjadi evidence.
4. `Fact` memiliki `evidence_refs` atau `derived_from`.
5. Node/edge graph memiliki `evidence_refs` atau sumber impor eksplisit.
6. `Finding` hanya dari Evidence; `Report` hanya dari Finding/Evidence.
7. `Reward` merujuk Evidence (kecuali penalti cost/risk yang merujuk
   ledger/policy).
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

| Event penting | Ringkasan payload |
| --- | --- |
| `mission.created`, `mission.status_changed` | mission, from/to, reason |
| `scope.changed` | `scope_version` baru, diff, actor |
| `objective.updated`, `plan.versioned`, `intent.updated` | status/versi/refs |
| `turn.started`, `turn.finished` | turn_id, budget, outcome |
| `action.proposed`, `verification.completed` | action, verdict, layer, code |
| `approval.requested`, `approval.decided` | action_id, decision, actor |
| `subtask.forked`, `subtask.joined` | subtask_id, branch_key, status, result_ref |
| `execution.dispatched`, `execution.output`, `execution.completed` | attempt_id, stream/preview, status |
| `session.created`, `session.input`, `session.closed` | session_id, input_id (redacted), status |
| `observation.spilled` | observation_id, artifact_id, total_bytes, handle |
| `evidence.recorded`, `fact.recorded` | claim/fact, evidence_refs, status |
| `reward.evaluated`, `finding.updated`, `graph.updated` | vector/scalar, refs, delta |
| `reflection.created`, `checkpoint.created` | reflection / checkpoint_id, state_version |
| `kill_switch.activated` | actor, scope |

### 4.1 Transaksi dan Idempotensi

- Satu turn = beberapa transaksi pendek: klaim attempt (tx) → eksekusi (luar
  tx) → commit observation/verdict/evidence/reward/checkpoint (tx).
- `SELECT ... FOR UPDATE`/advisory lock per mission menjamin single-writer.
- Klaim job memakai `FOR UPDATE SKIP LOCKED` atau consumer group Redis; lease
  TTL + heartbeat.
- Semua perintah tulis menerima `request_id`/`Idempotency-Key`; replay
  mengembalikan respons sama.
- Event diproses idempoten berdasarkan `event_id`; attempt idempoten
  berdasarkan `action_fingerprint + attempt_no`.

## 5. Living Attack Graph (Proyeksi Neo4j)

| Aspek | Ketentuan |
| --- | --- |
| Node | `Host`, `Service`, `Endpoint`, `Identity`, `Credential`, `Session`, `Process`, `Objective`, `Subgoal`, `TechniqueInstance`, `Finding`, `EvidenceRef` |
| Edge | `HAS_SERVICE`, `REACHABLE_TO`, `AUTHENTICATES_TO`, `HAS_SESSION`, `CONTROLS`, `SUPPORTS`, `GROUNDED_BY`, `EVIDENCE_FOR`, `PART_OF`, `DERIVED_FROM` |
| Proyeksi | Projector memproses event urut `seq`, menyimpan `last_applied_seq` per mission; upsert by `stable_key` |
| Status | `hypothesized`, `observed`, `verified`, `disproven`, `stale`; node/edge tidak dihapus saat terbantah |
| Rebuild | Hapus proyeksi mission, replay event dari `seq=1`; proyeksi boleh tertinggal tanpa memengaruhi kebenaran |
| Akses | Hanya dibaca lewat Graph Service; tidak ada jalur tulis UI/planner |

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
| `GET /missions/{id}/{type}` | Koleksi terstruktur (`assets`, `relationships`, `facts`, `intents`, `plans`, `subtasks`, `actions`, `attempts`, `sessions`, `observations`, `evidence`, `findings`, `events`) |
| `GET /missions/{id}/search?q=&types=` | Pencarian lintas objek |
| `GET /artifacts/{id}/meta` | Metadata artefak |
| `POST /artifacts/{id}/grep` | Pencarian bounded + pagination |
| `GET /artifacts/{id}/slice?offset=&limit=` | Baca irisan terbatas |
| `GET /artifacts/{id}/download` | Unduh penuh (Leader berwenang, diaudit) |

Respons daftar memuat `id`, `type`, `status`, `summary`, `updated_at`,
`next_cursor`; detail memuat `_links` lineage.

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
