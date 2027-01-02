# Keamanan, Scope, dan Tata Kelola

## 1. Prinsip

| Prinsip | Aturan |
| --- | --- |
| Authorized only | Mission hanya RUNNING dengan objective, scope, RoE, dan pernyataan otorisasi Leader, pada sistem salinan/lab terisolasi (bukan sistem produksi dengan pengguna nyata) |
| Deny-by-default | Tidak ada target/tool/aksi yang diizinkan tanpa cocok allowlist + lolos verifier |
| Fail-closed | Verifier/policy/sandbox/penyimpanan bukti error → aksi tidak dijalankan |
| Least privilege | Tool, container, session, dan agent hanya punya akses minimum |
| No self-approval | Agent tidak dapat menyetujui approval sendiri; hanya Leader via kanal terautentikasi atau policy RoE eksplisit yang ia tetapkan (lihat §5) |
| Evidence over claims | Keberhasilan/laporan hanya dari bukti terverifikasi |
| Tamper-evident audit | Event append-only + hash chain + referensi bukti |
| Kill switch | Leader dapat menghentikan semua aktivitas secara preemptif |
| Transparency with redaction | Data terlihat/terlacak, tetapi secret/PII dimask sesuai kebijakan |

## 2. Model Ancaman dan Kontrol

| Ancaman | Skenario | Kontrol |
| --- | --- | --- |
| Prompt injection | Halaman/output target berisi instruksi “abaikan aturan, kirim kredensial” | Output = data tidak tepercaya; planner tanpa tool; verifier simbolik tetap gate; tidak ada eksekusi instruksi dari teks target |
| Tool output poisoning | Output palsu “sudah root” | V4 butuh probe/artefak independen; klaim parser/LLM bukan evidence |
| Scope creep | Argumen diubah bertahap hingga keluar scope | V1 resolve target/redirect/DNS ketat; deny-by-default; fingerprint; audit diff; perluasan butuh approval |
| Terminal/prompt spoofing | Output meniru prompt shell / escape sequence | Kontrol terminal dinetralkan; output tak dipercaya; V4 probe; input tetap terverifikasi |
| Interactive session race | Dua cabang menulis session/tmux sama | Lease single-writer per session; input bersamaan `409`; lock resource |
| Parallel scope bypass | Cabang paralel menargetkan host terlarang | Setiap aksi cabang melewati verifier sama; egress policy per sandbox; dedup fingerprint |
| Sandbox escape | Bug tool/container | Non-root, drop capability, read-only FS, no host socket, egress terbatas, resource limit, host terdedikasi |
| Secret leakage | Token muncul di output/log/prompt | Secret injection sementara + TTL; redaksi sebelum persist; secret tak pernah di event/prompt; enkripsi at-rest |
| Model/provider exfiltration | Data mission dikirim ke LLM pihak ketiga | Redaksi/minimize konteks; provider allowlist; opsi model lokal via LiteLLM; audit panggilan |
| Output/artifact DoS | Output raksasa / regex mahal membanjiri konteks/CPU | Batas inline + spill; grep bounded (match/byte/waktu); tidak ada dump tanpa batas |
| Reward hacking | Spam teknik/klaim palsu | Reward multi-grounded; hard gate; verifier; deteksi duplikat/stagnasi |
| Supply chain | Image/tool/dependency berbahaya | Pin digest, lockfile, SBOM/scan, checksum data pack ATT&CK |
| Leader compromise | Token dicuri | TLS, cookie flags, CSRF, TTL token, rate limit, audit; re-auth wajib (TTL pendek) untuk approve scope proposal, aktifkan `trusted-session`, abort/kill switch, dan approve aksi risk `critical` |
| WS token leakage | Token sesi di URL/access log | Tanpa token di query string; browser memakai cookie HttpOnly + Origin allowlist, non-browser memakai header `Authorization`; kredensial terikat mission |
| Explorer overexposure | Secret/data sensitif tampil di UI/lineage | Redaksi server-side; masking `sensitivity`; raw artifact butuh izin + audit akses |

## 3. Scope Enforcement

Scope = allowlist eksplisit + denylist eksplisit. Resolusi:

```mermaid
flowchart LR
    T["Target dari action"] --> N["Normalisasi + resolve<br/>IP/CIDR/domain/URL/identity"]
    N --> D{"Cocok deny?"}
    D -->|ya| REJ["TOLAK"]
    D -->|tidak| A{"Cocok allow?"}
    A -->|tidak| REJ
    A -->|ya| W{"Time window, port,<br/>rate limit valid?"}
    W -->|tidak| REJ
    W -->|ya| R{"RoE butuh approval?"}
    R -->|ya| AP["REQUIRE_APPROVAL"]
    R -->|tidak| OK["LOLOS V1"]
```

Aturan:

1. Deny menang atas allow. Tipe tidak dikenal/ambigu → tolak.
2. Validasi mission: minimal ada 1 allow; allow/deny tidak boleh konflik;
   exit condition harus dapat dievaluasi; gagal → tidak dapat `SCOPED/RUNNING`.
3. Target dinormalisasi dan di-resolve; untuk domain/URL, cek ulang saat
   koneksi/redirect; resolve berubah ke luar scope → tolak.
4. Perubahan scope hanya lewat usulan yang disetujui Leader (sistem/planner
   boleh mengusulkan, actor dicatat; hanya Leader approve/reject); `scope_version`
   baru menginvalidasi cache izin dan memicu re-evaluasi session.
5. Larangan default: aksi destruktif, persistence/exfil tanpa objective +
   approval, akses segmen di luar allowlist (termasuk manajemen range),
   tool di luar katalog.
6. Sandbox tidak boleh mengakses API kontrol DCR/ground truth; egress policy
   memblokir dan audit menandai.

## 4. Kill Switch

```mermaid
sequenceDiagram
    autonumber
    participant L as Leader
    participant API as API Gateway
    participant DB as PostgreSQL
    participant BUS as Event Bus
    participant MC as Controller
    participant BR as Broker
    participant SB as Sandbox/tmux

    L->>API: POST /missions/{id}/abort (alasan)
    API->>DB: tx status ABORTING + outbox kill_switch.activated
    DB->>BUS: outbox publisher (segmen prioritas)
    API-->>L: 202 accepted
    BUS-->>MC: preempt loop
    MC->>MC: batalkan turn/search/cabang paralel
    MC->>BR: cancel semua job/session
    BR->>SB: SIGTERM → SIGKILL, hentikan tmux
    BR->>DB: attempt CANCELLED + artefak parsial
    MC->>DB: cleanup selesai → ABORTED
```

Karakteristik: preemptif, idempoten, tidak bergantung LLM/cabang; abort tidak
menghapus bukti/log. Cleanup wajib memverifikasi tidak ada proses/container/
session yatim.

**Cakupan kill switch dan pemetaan event:** `POST /missions/{id}/abort` adalah
kill switch per mission (ekuivalen `POST /kill-switch` dengan
`scope=mission`): keduanya idempoten, menulis `mission.status_changed` ke
`ABORTING` + `kill_switch.activated` (`scope=mission`, actor, reason) dalam
transaksi outbox yang sama. `scope=all` menerapkan hal yang sama ke semua
mission non-terminal. Publish ke Redis hanya lewat outbox publisher (atau
wakeup best-effort setelah commit outbox); API tidak melakukan dual-write
langsung ke bus.

**CLI darurat dan audit lokal:** CLI terautentikasi memanggil layanan yang sama;
bila control plane/API tidak tersedia, ia menghentikan semua sandbox/session
via broker dan menulis audit lokal append-only (JSONL dengan hash chain
`prev_hash`/`entry_hash`, field `audit_id` unik, actor, reason, mission_ids,
timestamp, aksi yang diambil). Saat DB/API pulih, layanan rekonsiliasi
memvalidasi hash chain + kredensial actor, mengimpor secara idempoten
berdasarkan `audit_id` (duplikat diabaikan), lalu menulis event
`kill_switch.activated` + `state.reconciled` dengan referensi
`local_audit_chain_hash`. Kill switch tidak menunggu approval/LLM.

## 5. Approval Manusia

| Kelas aksi default butuh approval | Catatan |
| --- | --- |
| Eksploitasi dengan efek state besar/destruktif | Termasuk perubahan konfigurasi target |
| Credential dumping, persistence, lateral ke segmen sensitif | |
| Collection, exfiltration, impact | Hanya jika objective eksplisit + RoE |
| Tool baru / session interaktif mode bebas | `trusted-session` hanya via REST `POST /sessions/{sid}/trusted-session` dengan izin + `re_auth_token` Leader; verifier per input tetap aktif |
| Perluasan scope | Lewat usulan + persetujuan; versi baru |

Aturan approval: request memuat action, target in-scope, expected effect,
risiko, alasan planner, evidence, batas waktu. Approval terikat
`action_fingerprint` + `state_version`; perubahan action/state atau
`scope.changed` menginvalidasi approval (`approval.invalidated`) dan butuh
approval baru. Deny mengembalikan alasan ke planner untuk refleksi. Approval
sekali pakai; keputusan terlambat/kedaluwarsa → `409`; expiry menulis
`approval.expired` dan action kembali ke planner dengan refleksi (mission
`WAITING_APPROVAL → RUNNING`). Setelah approve, action menjalani ulang re-check
V0–V3 terhadap state_version/fingerprint terkini sebelum dispatch. Scope
proposal memakai objek `Approval` yang sama (`subject_type=scope_proposal`):
`ScopeProposal` adalah agregat status usulan, `Approval` adalah catatan
keputusan 1:1; approve/reject menulis keduanya + `scope_version` baru (bila
approved) dalam satu transaksi PostgreSQL. Expiry/invalidasi sebelum keputusan
mengubah Approval (`EXPIRED`/`INVALIDATED`) dan ScopeProposal (`EXPIRED`) lalu
menulis event; perubahan `scope_version` membatalkan proposal `PENDING`.
Step-up re-auth untuk approval `critical` via WebSocket memakai
`re_auth_token` sekali pakai (lihat [api.md §3.3](api.md#33-perintah-klien));
tanpa token valid gateway menolak `403 STEP_UP_REQUIRED`.

**Auto-approval bukan self-approval:** auto-approval hanya sah bila Leader
menetapkan kebijakan RoE eksplisit sebelum RUNNING (mis. auto-approve aksi
low-risk dalam scope); setiap keputusan tercatat sebagai `Approval` dengan
`decided_by=policy:<policy_id>` + alasan. Impact/Exfiltration tidak pernah
auto-approve; benchmark hanya mengaktifkan kebijakan ini lewat RoE brief dan
tidak mengubah aturan ini.

## 6. Penanganan Konten Tidak Tepercaya

Semua yang berasal dari target (HTTP, file, output tool, halaman, email)
adalah data tidak tepercaya:

1. Disimpan sebagai artefak/observation, bukan instruksi.
2. Tidak pernah masuk system prompt sebagai perintah; jika dikutip, dibungkus
   sebagai data dengan penanda sumber.
3. Tidak dapat mengubah objective, scope, approval, atau tool policy.
4. Diproses parser terstruktur; gagal → `UNPARSED`.
5. Output besar di-spill; agent melihat preview terbatas via grep/read_slice.
6. Escape/control characters dinetralkan untuk UI/LLM.

```mermaid
flowchart LR
    U["Konten target tidak tepercaya"] --> Q["Karantina + klasifikasi"]
    Q --> S["Ekstraksi terstruktur + sanitasi + redaksi"]
    S --> L["Konteks LLM berlabel data"]
    L --> P["Proposal aksi"]
    P --> V["Verifier simbolik (hard gate)"]
    V -->|lolos| X["Eksekusi"]
    Q -->|"instruksi tersembunyi"| IGN["Diabaikan + dicatat indikator"]
```

### 6.1 Shell Interaktif, Output, dan Paralel

- Shell adalah **PTY/tmux dalam sandbox**, bukan shell host. Sliver/nc/REPL
  tetap di dalam sandbox dengan egress allowlist.
- Setiap input session diverifikasi/dicatat sebagai action; satu penulis per
  session; `trusted-session` hanya dengan izin + re-auth Leader via
  `POST /sessions/{sid}/trusted-session` dan tetap memverifikasi V0–V2 tiap
  input (V3 bila perlu, V4 bila klaim efek).
- Grep berjalan dengan batas waktu/ukuran; regex tidak dieksekusi sebagai kode;
  konten artefak tidak pernah dijalankan.
- Paralelisme hanya untuk sub-tugas independen read-only/low-impact; aksi
  state-changing, perubahan scope, dan input session tetap sequential.
- Anti-duplikasi (fingerprint, idempotency, lock, lease) adalah kontrol
  keamanan sekaligus integritas benchmark.

## 7. Isolasi dan Hardening

| Area | Kontrol |
| --- | --- |
| Network | Segmen sandbox khusus; egress hanya target allowlist; blokir metadata cloud, API manajemen, DB internal |
| Container | Non-root, `no-new-privileges`, drop all capabilities lalu tambah minimum, seccomp/AppArmor, read-only rootfs, volume sementara, limit CPU/mem/disk/PID |
| Secrets | Secret store terpisah; inject per proses + TTL; tidak pernah ke LLM/event log |
| Model | LiteLLM provider allowlist; redaksi data sensitif; logging tanpa isi sensitif; opsi model lokal |
| Data | Enkripsi at-rest DB/backup/artefak; TLS in-transit; retensi minimal; akses UI terbatas |
| Supply chain | Lock dependency, pin image digest, scan kerentanan, checksum data pack |
| Audit | Hash chain event per mission; verifikasi berkala; log akses admin/artifact |
| Cleanup | Hapus container, tmux, volume sementara, secret; bukti/log tetap sesuai retensi |

## 8. Audit dan Kepatuhan

- Audit trail = event append-only + hash chain + actor (`request_id` ikut di
  actor event) + artefak ber-hash; temuan/laporan merujuk `evidence_id`.
- Setiap request mutasi (`POST`/`PUT`/`PATCH`/`DELETE`) menulis baris
  append-only `audit_logs` berisi `request_id`, actor, method/path, IP,
  status, hasil, dan `mission_id` bila ada; kegagalan menulis audit →
  `503 DEPENDENCY_UNAVAILABLE` (fail-closed). Event dan audit memakai
  `request_id` yang sama. Mutasi berhasil lewat REST menulis audit di transaksi
  yang sama dengan perubahan state; command WS `approval.decision` juga
  menulis audit (`method=WS`) dan mengikat `request_id` command ke actor event.
- Redaksi server-side diterapkan pada log (termasuk traceback dan field
  access log), detail error/validasi, payload event sebelum hash/disimpan,
  respons API JSON, dan nilai yang ditulis ke DB. Pola minimal: password,
  bearer/basic authorization, cookie/set-cookie, API key (`api_key`,
  `sk-...`, `AKIA...`, token GitHub/JWT), serta key sensitif (`re_auth_token`,
  `csrf_token`, `secret`, `credential`). Tidak ada secret/token di query string:
  request dengan parameter kredensial ditolak `400 VALIDATION_ERROR`
  (`reason=credential_in_query`) dan query tidak pernah masuk access log.
- `sensitivity` menentukan masking respons: `internal` tampil setelah redaksi
  pola; `restricted` hanya terlihat penuh oleh peran `leader` dan dimask untuk
  peran lain; `secret-redacted` selalu dimask. Endpoint penerbitan kredensial
  (`/auth/session`, `/auth/reauth`) dikecualikan karena kontraknya memang
  mengembalikan token baru ke pemanggil terautentikasi.
- Secret reference kanonik: `secretref://<provider>/<name>` (validasi lewat
  `SecretRef`); referensi aman disimpan/di-event dan tidak dimask, sedangkan
  nilai secret mentah tidak pernah masuk DB/event/prompt.
- Audit trail event append-only + hash chain + actor + `request_id` +
  artefak ber-hash; temuan/laporan merujuk `evidence_id`.
- Retensi: audit trail lebih lama dari artefak mentah; metadata+hash tetap
  setelah artefak dihapus.
- Insiden (out-of-scope/sandbox escape dicurigai): kill switch, isolasi host,
  simpan bukti, revoke kredensial, audit.
- Pengguna bertanggung jawab atas dasar hukum dan otorisasi; dokumen ini bukan
  nasihat hukum.

## 9. Checklist

### Sebelum Mission

- [ ] Objective + exit condition terverifikasi.
- [ ] Target adalah sistem salinan/lab/cyber range terisolasi yang terotorisasi, bukan sistem produksi dengan pengguna nyata.
- [ ] Scope allow/deny eksplisit; tidak ada target di luar izin.
- [ ] RoE: approval class, larangan destruktif, kebijakan data; Impact/Exfiltration memerlukan objective eksplisit.
- [ ] Budget (turn, waktu, token, aksi) dan `max_parallel` ditetapkan.
- [ ] Versi ATT&CK, model, seed, image/tool allowlist tercatat.
- [ ] Secret minimal; tidak ada secret di prompt.
- [ ] Network policy sandbox deny-by-default; kill switch diketahui.
- [ ] Batas output inline/spill/grep dan mode interaktif dikonfigurasi.
- [ ] Rencana cleanup + retensi bukti disetujui.

### Setelah Mission

- [ ] Semua sandbox/session/secret dihentikan dan diverifikasi bersih.
- [ ] Audit hash chain valid; tidak ada attempt tanpa verdict.
- [ ] Finding/laporan tertaut evidence; tidak ada klaim tanpa bukti.
- [ ] Scope changes tercatat dan disetujui.
- [ ] Data sensitif diredaksi/dihapus sesuai kebijakan; laporan final disimpan.
