# Kontrak API dan WebSocket

## 1. Prinsip

| Prinsip | Ketentuan |
| --- | --- |
| Auth | Semua endpoint kecuali health wajib sesi/token Leader; role `leader`. Service principal `benchmark-runner` hanya untuk harness benchmark, scoped ke mission yang dibuatnya (bukan peran manusia) |
| Default aman | Endpoint/field tak dikenal → 400/403; tidak ada fallback |
| Idempotensi | Mutasi menerima `Idempotency-Key`; replay → respons sama |
| Versioning | Path `/api/v1`; event punya `version`; breaking change = versi baru |
| Fail-closed | Verifier/scope/audit tidak tersedia → perintah berisiko ditolak |
| Audit | Mutasi mencatat actor, `request_id`, IP, hasil; event dihasilkan |
| Redaksi | Secret/kredensial tidak pernah dikembalikan penuh atau masuk log |

## 2. REST Endpoints

### Mission dan Kontrol

| Method | Path | Fungsi |
| --- | --- | --- |
| `POST` | `/missions` | Buat mission draft (objective, scope, RoE, budget, profile, `attack_version`) |
| `GET` | `/missions` | Daftar mission ringkas |
| `GET` | `/missions/{id}` | Detail + status + progres |
| `PATCH` | `/missions/{id}` | Hanya metadata `name`/`description`/`labels`; objective/scope/RoE/budget/profile tidak lewat PATCH |
| `POST` | `/missions/{id}/validate` | Validasi objective/scope/RoE; sukses → commit `DRAFT → SCOPED` + event; `dry_run=true` hanya cek |
| `POST` | `/missions/{id}/start` | `SCOPED → RUNNING` (Leader, revalidasi) |
| `POST` | `/missions/{id}/pause` | Pause graceful di batas turn (aksi/cabang berjalan ditunggu); event mencatat `pause_requested=true` untuk loop |
| `POST` | `/missions/{id}/resume` | Resume `PAUSED → RUNNING` dari checkpoint; `STUCK` ditolak `409` (hanya via guidance valid) |
| `POST` | `/missions/{id}/abort` | Abort mission + cleanup; ekuivalen kill switch `scope=mission`; wajib `re_auth_token` step-up (tanpa token valid → `403 STEP_UP_REQUIRED`); menulis `mission.status_changed` + `kill_switch.activated` via outbox |
| `POST` | `/missions/{id}/guidance` | Arahan terstruktur Leader (`content` wajib, `applies_to` opsional); membuka `STUCK → RUNNING` atau konteks saat `PAUSED`; hanya konteks — tidak melewati verifier/scope; event `guidance.recorded`; invalid → `400 VALIDATION_ERROR`, state terlarang → `409` |
| `GET` | `/missions/{id}/guidance` | Daftar guidance mission |
| `POST` | `/kill-switch` | Kill switch global (`scope=all`) atau per mission (`scope=mission`); wajib `re_auth_token` step-up (tanpa token valid → `403 STEP_UP_REQUIRED`); idempoten, preemptif, cleanup via outbox |
| `GET` | `/missions/{id}/state` | Snapshot state + `state_version` |
| `GET` | `/missions/{id}/turns` | Daftar turn untuk loop inspector |
| `GET` | `/missions/{id}/search-stats` | Statistik search per turn (candidates, expanded nodes, selected) |
| `GET` | `/missions/{id}/memory` | Ringkasan memori (`Summary`, `source_event_ids`, rebuildable) + refleksi terindeks |
| `GET` | `/missions/{id}/checkpoints` | Daftar checkpoint |
| `GET` | `/missions/{id}/checkpoints/{cid}` | Metadata + tautan unduh snapshot (Leader, diaudit) |
| `GET` | `/missions/{id}/budget` | Budget ledger (`limits`, `used`, `remaining`, `exhausted`, `exhausted_limits`); pemakaian dicatat transaksional + event `budget.updated`; tidak dapat negatif/melebihi limit → `409 BUDGET_EXCEEDED` |
| `GET` | `/missions/{id}/metrics` | Metrik mission berjalan |

### Scope dan Approval

| Method | Path | Fungsi |
| --- | --- | --- |
| `GET` | `/missions/{id}/scope` | Scope aktif + versi |
| `GET` | `/missions/{id}/scope/proposals` | Daftar usulan perubahan scope + status |
| `POST` | `/missions/{id}/scope/proposals` | Usulan perubahan scope (sistem/planner/Leader; tidak langsung aktif) |
| `POST` | `/missions/{id}/scope/proposals/{pid}/approve` | Leader setujui + `re_auth_token` sekali pakai → Approval `DECIDED` + `scope_version` baru; tanpa token valid → `403 STEP_UP_REQUIRED` |
| `POST` | `/missions/{id}/scope/proposals/{pid}/reject` | Leader tolak + alasan + `re_auth_token` sekali pakai; tanpa token valid → `403 STEP_UP_REQUIRED` |
| `GET` | `/missions/{id}/approvals` | Daftar approval pending/decided |
| `POST` | `/approvals/{id}/decision` | Body `ApprovalDecisionRequest` (`decision` `approve`/`deny`, `reason`, `re_auth_token`); Approval `critical`/scope proposal wajib `re_auth_token` sekali pakai, tanpa token valid → `403 STEP_UP_REQUIRED`; sekali pakai, terikat action_fingerprint+state_version; kedaluwarsa/invalid → `409` + event `approval.expired`/`approval.invalidated` |

Hanya Leader yang dapat approve/reject scope proposal; pembuat usulan dicatat
sebagai actor. Usulan tidak mengubah `scope_version` sampai disetujui.
Approve/reject menulis `ScopeProposal` + `Approval` + (`ScopeRule`/`scope_version`
bila approved) dalam satu transaksi atomik; expiry/invalidasi mengubah Approval
(`EXPIRED`/`INVALIDATED`) dan ScopeProposal (`EXPIRED`) sekaligus.

Respons REST memakai definisi kontrak `ScopeResponse`,
`ScopeProposalListResponse`, `ScopeDecisionResponse`, `ApprovalListResponse`,
`ApprovalDecisionResponse`, `GuidanceListResponse`, dan `ReauthCheckResponse`.
`Approval` mendukung field opsional `target`, `expected_effect`, `rationale`,
`evidence_refs`, dan `proposal_id` untuk detail antrean UI; field yang tidak
tersedia dari backend ditampilkan sebagai fallback eksplisit, bukan data
fabrikasi.

### Objective, Rencana, Graph, Bukti, Laporan

| Method | Path | Fungsi |
| --- | --- | --- |
| `GET` | `/missions/{id}/objectives` | Task graph/subgoal + exit condition + status |
| `GET` | `/missions/{id}/plans` | Versi rencana + langkah |
| `GET` | `/missions/{id}/intents` | Intent + status + relasi |
| `GET` | `/missions/{id}/hypotheses` | Hypothesis + status + tests |
| `GET` | `/missions/{id}/subtasks` | Cabang paralel, status, join policy |
| `GET` | `/missions/{id}/actions` | Riwayat action + status (paginated) |
| `GET` | `/missions/{id}/attempts` | Attempt + pre/post verdict |
| `GET` | `/missions/{id}/rewards` | Reward + komponen + grounding |
| `GET` | `/missions/{id}/reflections` | Refleksi + context signature |
| `GET` | `/missions/{id}/graph` | Snapshot/query living attack graph + `graph_version` |
| `GET` | `/missions/{id}/graph/frontier` | Frontier tugas/graph untuk planner + loop inspector (`state_version`, `graph_version`, kandidat) |
| `GET` | `/missions/{id}/graph/path` | Query path (filter status/keyakinan) |
| `GET` | `/missions/{id}/assets` | Asset/target + scope status + keyakinan |
| `GET` | `/missions/{id}/relationships` | Relasi aset + evidence |
| `GET` | `/missions/{id}/facts` | Fact ledger (predikat/status) |
| `GET` | `/missions/{id}/technique-instances` | TechniqueInstance + target/evidence/status |
| `GET` | `/missions/{id}/observations` | Observation + spill/handle |
| `GET` | `/missions/{id}/evidence` | Daftar evidence + artifact link |
| `GET` | `/missions/{id}/evidence/{eid}` | Detail evidence + claim |
| `GET` | `/missions/{id}/findings` | Finding candidate/verified |
| `POST` | `/findings/{fid}/verify` | Review Leader: body `{decision: verify/keep_candidate, reason}`; precondition Finding `CANDIDATE` dengan minimal 1 `evidence_refs`; sukses `200` → `VERIFIED`/tetap `CANDIDATE` + event `finding.updated`; `422` bila evidence kurang (tidak pernah override bukti), `409` bila status tidak sah |
| `GET` | `/missions/{id}/report` | Laporan terstruktur + ekspor versi aktif |
| `POST` | `/missions/{id}/report/render` | Render laporan final berversi + event `report.versioned` |
| `GET` | `/missions/{id}/report/versions` | Daftar versi laporan |
| `GET` | `/missions/{id}/report/versions/{v}` | Detail/ekspor versi laporan tertentu |

### Explorer, Lineage, Artefak

| Method | Path | Fungsi |
| --- | --- | --- |
| `GET` | `/entities/{id}` | Detail objek kanonik + raw JSON + links |
| `GET` | `/entities/{id}/lineage?depth=&dir=both` | Lineage hulu/hilir |
| `GET` | `/missions/{id}/search?q=&types=` | Pencarian lintas objek |
| `GET` | `/missions/{id}/artifacts` | Daftar metadata artefak mission |
| `GET` | `/artifacts/{aid}/meta` | Metadata artefak |
| `POST` | `/artifacts/{aid}/grep` | Grep bounded + pagination |
| `GET` | `/artifacts/{aid}/slice?offset=&limit=` | Baca irisan terbatas |
| `GET` | `/artifacts/{aid}/download` | Unduh penuh (Leader berwenang, diaudit) |

### Session, Event, Sistem

| Method | Path | Fungsi |
| --- | --- | --- |
| `GET` | `/missions/{id}/sessions` | Session interaktif (status, lease, kind, sandbox) |
| `GET` | `/missions/{id}/sandboxes` | Sandbox mission (status, image digest, cleanup) |
| `POST` | `/sessions/{sid}/input` | Input interaktif (idempoten, via verifier) |
| `POST` | `/sessions/{sid}/interrupt` | Interrupt/signal tercatat |
| `DELETE` | `/sessions/{sid}` | Tutup session + alasan |
| `POST` | `/sessions/{sid}/trusted-session` | Aktifkan mode `trusted-session` (Leader, `re_auth_token` sekali pakai + izin RoE; tetap verifikasi V0–V2 tiap input; dicabut saat scope berubah) |
| `GET` | `/missions/{id}/events` | Event log (seq/cursor, filter tipe) |
| `GET` | `/missions/{id}/logs` | Log eksekusi terstruktur (redacted) |
| `POST` | `/auth/session` | Login Leader (dev/test: kredensial konfigurasi); set cookie `sekira_session` HttpOnly/Secure + cookie `sekira_csrf`, mengembalikan `AuthSessionResponse` termasuk token bearer untuk otomasi |
| `GET` | `/auth/session` | Info sesi Leader aktif (tanpa token) |
| `DELETE` | `/auth/session` | Logout Leader; mencabut sesi + menghapus cookie |
| `POST` | `/auth/reauth` | Step-up re-auth Leader (verifikasi password + sesi aktif); menerbitkan `re_auth_token` sekali pakai TTL pendek untuk aksi sensitif/WS (token tidak pernah di query/log) |
| `POST` | `/auth/reauth/check` | Verifikasi/konsumsi `re_auth_token` dari body JSON (bukan query); respons `{valid}` |
| `GET` | `/health` | Liveness/readiness komponen |
| `GET` | `/config` | Versi, model terdaftar, fallback, tool catalog + allowlist, ATT&CK version (tanpa secret) |

Respons lifecycle mission memakai kontrak bersama: `Mission` untuk detail,
`MissionListResponse` untuk daftar, `MissionStateResponse` untuk
`GET /missions/{id}/state`, `MissionValidateResponse` untuk validate (memuat
`valid`, `dry_run`, `errors`), `MissionLifecycleResponse` untuk start/pause/
resume/abort, serta `KillSwitchRequest`/`KillSwitchResponse` untuk
`POST /kill-switch`.

Respons daftar: `id`, `type`, `status`, `summary`, `updated_at`,
`next_cursor`. Detail menyertakan `_links` lineage dan field terstruktur.
Mutasi mengembalikan `202` bila diproses async, `409` bila konflik state, `403`
bila scope/otoritas gagal.

## 3. WebSocket

### 3.1 Koneksi

- URL: `wss://host/ws/v1/missions/{id}` — tanpa token di query string.
- Browser: autentikasi via cookie sesi `HttpOnly+Secure+SameSite` + Origin allowlist saat handshake. Non-browser/otomasi: header `Authorization: Bearer`.
- Kredensial terikat mission; mission tidak cocok → tutup `4403`.
- Klien dapat subscribe ke tipe event atau menerima semua event mission.

### 3.2 Envelope Server → Klien

```json
{
  "kind": "event",
  "event_id": "evt_01H...",
  "mission_id": "mis_1",
  "seq": 149,
  "type": "execution.output",
  "version": 1,
  "occurred_at": "2026-01-01T10:00:05.120Z",
  "state_version": 149,
  "prev_event_hash": "sha256:...",
  "event_hash": "sha256:...",
  "payload": { "attempt_id": "att_5", "stream": "stdout", "chunk_index": 3, "preview": "...", "artifact_id": "art_9" }
}
```

### 3.3 Perintah Klien

| `type` | Payload (semua wajib `request_id`) | Efek |
| --- | --- | --- |
| `subscribe` | `{request_id, types?: [...], since_seq?: integer}` | Filter event + replay dari event store untuk `seq > since_seq` |
| `session.input` | `{request_id, session_id, input_id, data}` | Input ke PTY/tmux via verifier + lease |
| `session.interrupt` | `{request_id, session_id, signal}` | Interrupt tercatat (`kind=control`) |
| `approval.decision` | `{request_id, approval_id, decision, reason, re_auth_token?}` | Sama dengan REST approval; untuk approval risk `critical`/scope proposal wajib `re_auth_token` sekali pakai dari `/auth/reauth`, jika tidak → `403 STEP_UP_REQUIRED` |
| `ping` | `{request_id}` | Keepalive |

Abort/kill switch, aktivasi `trusted-session`, dan perubahan scope hanya lewat
REST dengan step-up re-auth, bukan perintah WS.

Respons berupa event hasil atau error dengan `request_id` yang sama. Error WS
memakai objek error yang sama dengan REST:

```json
{
  "kind": "error",
  "request_id": "req_123",
  "error": { "code": "SESSION_BUSY", "message": "Session ditulis pihak lain", "retryable": true }
}
```

### 3.4 Reconnect dan Resync

```mermaid
sequenceDiagram
    autonumber
    participant UI
    participant WS as WS Gateway
    participant DB as PostgreSQL
    participant BUS as Redis Streams

    UI->>WS: connect(cookie/bearer, mission_id)
    WS->>DB: verify auth + mission
    WS-->>UI: hello {last_seq_available, state_version, stream_epoch}
    UI->>WS: subscribe {since_seq: 120, types?: [...]}
    WS->>DB: replay events seq > 120
    WS->>BUS: live subscription
    BUS-->>WS: event seq 121...
    WS-->>UI: events berurutan
    Note over UI: gap/terlalu jauh → ambil snapshot /missions/{id}/state lalu subscribe
```

Aturan:

- Klien menyimpan `last_seq`; event duplikat diabaikan berdasarkan `event_id`.
- `subscribe.since_seq` opsional: bila ada, gateway replay event `seq > since_seq`
  lalu beralih ke live tanpa celah; `hello.last_seq_available`/`stream_epoch`
  menandai batas replay (epoch berubah saat event log di-reset/dimigrasi).
- Jika celah terlalu besar, klien mengambil `GET /missions/{id}/state` + subscribe live.
- Backpressure: output streaming boleh dijatuhkan sementara (tetap tersimpan
  sebagai artefak) dengan ringkasan akhir; event approval/status/kill switch
  tidak boleh dijatuhkan.

### 3.5 Event yang Di-stream

Daftar kanonik ada di [data.md](data.md#4-event-sourcing-dan-outbox). Yang
di-stream:

| Golongan | Event |
| --- | --- |
| Mission | `mission.created`, `mission.status_changed`, `turn.started`, `turn.finished`, `budget.updated`, `checkpoint.created` |
| Plan/Knowledge | `objective.updated`, `plan.versioned`, `intent.updated`, `hypothesis.updated`, `reflection.created`, `guidance.recorded` |
| Verification | `action.proposed`, `action.status_changed`, `verification.completed`, `approval.requested`, `approval.decided`, `approval.expired`, `approval.invalidated`, `approval.consumed` |
| Execution | `lock.acquired`, `lock.released`, `lease.acquired`, `lease.released`, `lease.expired`, `sandbox.status_changed`, `execution.dispatched`, `execution.output`, `execution.completed`, `attempt.status_changed`, `state.reconciled` |
| Session | `session.created`, `session.status_changed`, `session.input`, `session.closed` |
| Parallel | `subtask.forked`, `subtask.joined` |
| Artifact/Output | `observation.spilled` |
| Knowledge/Graph | `evidence.recorded`, `fact.recorded`, `asset.updated`, `relation.updated`, `technique_instance.recorded`, `finding.updated`, `reward.evaluated`, `report.versioned` |
| Control | `kill_switch.activated`, `scope.changed`, `scope.proposal.created`, `scope.proposal.decided`, `scope.proposal.expired` |

`metrics.updated` dan `graph.updated` adalah pesan turunan WebSocket
non-persisten (bukan event domain, tidak masuk event log). `graph.updated`
membawa delta proyeksi sesuai kontrak payload di
[data.md §5](data.md#5-living-attack-graph-proyeksi-neo4j).

## 4. Kontrol Interaktif

- UI tidak terhubung langsung ke container; input dikirim via WS/REST ke
  broker → tmux/PTY/browser.
- Setiap `session.input` adalah action dengan `input_id`/idempotency key,
  diverifikasi, dan dicatat. Input bersamaan ke session sama ditolak `409`.
- Mode default `interactive-per-action` (setiap input diverifikasi V0–V2, plus
  V3 bila perlu; V4 untuk klaim efek); `trusted-session` hanya bila Leader
  mengaktifkan eksplisit via `POST /sessions/{sid}/trusted-session` dengan
  `re_auth_token` dan **tetap** memverifikasi V0–V2 tiap input (V3 bila perlu,
  V4 bila klaim efek) serta dibatasi RoE; dicabut saat scope berubah.
- Output terminal di-stream ke UI; untuk agent/LLM hanya preview + handle
  artefak; detail lewat `artifacts/{id}/grep` atau `slice`.
- Browser view menampilkan screenshot/DOM stream; kontrol hanya jika
  diizinkan kebijakan dan tetap melewati verifier.

## 5. Error Model

```json
{
  "error": {
    "code": "SCOPE_VIOLATION",
    "message": "Target berada di luar scope aktif",
    "details": { "target": "10.20.9.9" },
    "request_id": "req_123",
    "retryable": false
  }
}
```

| HTTP | Kode umum | Arti |
| --- | --- | --- |
| 400 | `VALIDATION_ERROR` | Schema/argumen salah |
| 401 | `UNAUTHENTICATED` | Token tidak ada/kedaluwarsa |
| 403 | `FORBIDDEN`, `SCOPE_VIOLATION`, `STEP_UP_REQUIRED` | Tidak berwenang / di luar scope / perlu re-auth untuk aksi sensitif |
| 404 | `NOT_FOUND` | Entitas tidak ada |
| 409 | `STATE_CONFLICT`, `APPROVAL_REQUIRED`, `APPROVAL_EXPIRED`, `APPROVAL_INVALIDATED`, `SESSION_BUSY` | Transisi tidak sah / approval kedaluwarsa atau berubah / session ditulis pihak lain |
| 422 | `POLICY_REJECTED` | Verifier menolak (precondition/policy) |
| 429 | `RATE_LIMITED`, `BUDGET_EXCEEDED` | Batas tercapai |
| 500 | `INTERNAL_ERROR` | Kesalahan tak terduga; tetap memakai error envelope |
| 503 | `DEPENDENCY_UNAVAILABLE` | Verifier/DB/sandbox tidak siap → fail-closed |

## 6. Keamanan API

- TLS wajib; cookie sesi `HttpOnly + Secure + SameSite`; CSRF untuk mutasi
  berbasis cookie; bearer token untuk otomasi. Tidak ada token di query string
  atau log akses; WS browser memakai cookie + Origin allowlist, non-browser
  memakai header bearer.
- Rate limit per Leader/endpoint; aksi berisiko punya limit terpisah.
- Body dibatasi; JSON schema ketat; tolak field tak dikenal pada perintah
  kritis.
- Approval sekali pakai, terikat `action_fingerprint` + `state_version`;
  kedaluwarsa/invalid/terlambat → `409`; setelah approve aksi menjalani ulang
  cek V0–V3 sebelum dispatch.
- Re-auth wajib untuk aksi sensitif sesuai [security.md](security.md) (approve
  scope proposal, aktifkan `trusted-session`, abort/kill switch, approve aksi
  `critical`); gunakan `/auth/reauth` untuk `re_auth_token` sekali pakai.
  Approval `critical` via WS tanpa token valid ditolak `403 STEP_UP_REQUIRED`.
- Semua request mutasi diaudit (`audit_logs`: actor, `request_id`, IP, hasil,
  method/path, `mission_id`) dan event terkait membawa `request_id` di actor;
  field sensitif diredaksi server-side pada log, error, event, dan respons.
- Kredensial tidak boleh dikirim di query string (mis. `token`, `api_key`,
  `re_auth_token`); request seperti itu ditolak `400 VALIDATION_ERROR`
  (`details.reason=credential_in_query`) dan query tidak pernah dicatat di
  access log.
- Masking `sensitivity`: `restricted` hanya terlihat penuh oleh Leader,
  `secret-redacted` selalu dimask; `/auth/session` dan `/auth/reauth`
  dikecualikan untuk field token yang diterbitkan kontrak.
- Command WS yang memutasi state (`approval.decision`) dicatat di `audit_logs`
  dengan `request_id` command dan actor event memakai `request_id` yang sama.
