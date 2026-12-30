# Frontend: Tata Letak, Tema, dan Layar

UI adalah **view terstruktur atas SSOT**: tidak menyimpan state domain, tidak
mengarang progres, dan tidak pernah menghubungkan browser langsung ke sandbox
atau target.

## 1. Tata Letak

| Area | Isi |
| --- | --- |
| **Top Bar** | Toggle sidebar kiri/kanan, logo SEKIRA, pemilih Engagement, breadcrumb, search global, status koneksi (`Offline/Connecting/Live`), notifikasi, profil |
| **Sidebar Kiri (WORKSPACE)** | Dashboard, Mission Control, Objectives, Attack Graph, Sessions, Findings, Reports, Logs & Events, Data Explorer, Artifacts & Outputs, Memory |
| **Konten Utama** | Fokus layar aktif; melebar saat sidebar disembunyikan |
| **Sidebar Kanan (OPERATIONS)** | Kill Switch, Approvals, Budget, Loop Inspector, Scope, Model & Tools, Connection, System Health |

Kedua sidebar dapat disembunyikan terpisah. Konten utama menyesuaikan lebar.

## 2. Tema dan Warna

Tema gelap: **Dark** untuk latar, **Light** untuk teks/elemen antarmuka, **Red**
sebagai satu-satunya aksen. Setiap warna memiliki enam tingkat alpha: `1`,
`0.8`, `0.6`, `0.4`, `0.2`, `0.08` (dari solid ke sangat transparan).

| Palet | Warna dasar | Peran |
| --- | --- | --- |
| **Dark** | `rgb(17, 24, 39)` | Latar utama; `dark1` solid → `dark6` alpha `0.08` |
| **Light** | `rgb(255, 255, 255)` | Teks dan elemen antarmuka |
| **Red** | `rgb(220, 38, 38)` | Aksen utama (satu-satunya aksen) |

Warna status terpisah dari tema, khusus menandai kondisi:

| Status | Warna dasar | Makna |
| --- | --- | --- |
| **Danger** | `rgb(244, 63, 94)` | Error, gagal, tindakan destruktif |
| **Warning** | `rgb(249, 115, 22)` | Masalah yang perlu segera ditangani |
| **Caution** | `rgb(234, 179, 8)` | Perlu diperhatikan |
| **Success** | `rgb(34, 197, 94)` | Berhasil, selesai, aktif |
| **Info** | `rgb(59, 130, 246)` | Informasi umum, sedang diproses |
| **Neutral** | `rgb(156, 163, 175)` | Draf, nonaktif, belum diketahui |

Setiap status memakai skala alpha yang sama (`1 → 0.08`) seperti palet tema.
Warna status bukan satu-satunya pembeda kondisi; selalu ada ikon atau label.

## 3. Prinsip UI

| Prinsip | Aturan |
| --- | --- |
| **Truthful** | Hanya menampilkan state server; progres berasal dari evidence, bukan klaim LLM. |
| **Traceable** | Setiap finding, reward, dan keputusan dapat diklik ke event/attempt/evidence asal. |
| **Real-time, resumable** | Event via WebSocket; reconnect meminta replay dari `last_seq` lalu rekonsiliasi snapshot. |
| **Safety-first** | Aksi berisiko selalu lewat modal approval berisi target dan konsekuensi; kill switch selalu terlihat saat `RUNNING`. |
| **Long-horizon readable** | Timeline dapat difilter per objective/taktik; ringkasan bertingkat, bukan dinding teks. |
| **Model-agnostic** | Menampilkan peran dan kontribusi, bukan menyebut model tertentu sebagai “otak”. |

## 4. State dan Sinkronisasi

```mermaid
flowchart LR
    WS["WebSocket event stream"] --> STORE["Client store<br/>normalized entities + cursor"]
    REST["REST snapshot<br/>GET /missions/{id}/state"] --> STORE
    STORE --> VIEWS["Views:<br/>Mission, Graph, Terminal, Findings"]
    STORE --> CURSOR["last_seq + state_version"]
    CURSOR -->|"reconnect: subscribe since_seq"| WS
```

- **Store ternormalisasi:** entity mission, objective, action, attempt,
  evidence, finding, session disimpan by ID; event meng-update entity.
- **Ordering:** event diterapkan berurutan `seq`; duplikat `event_id` diabaikan.
- **Gap detection:** `seq` melompat → minta replay; terlalu jauh → ambil
  snapshot `GET /missions/{id}/state` lalu subscribe live.
- **Optimistic UI:** hanya untuk aksi lokal non-kritis; keputusan
  mission/approval menunggu server.
- **Backpressure:** stream output terminal di-buffer/di-throttle; event
  status/approval/kill switch tidak pernah dijatuhkan.
- **Graph rendering:** update incremental; posisi node lama dipertahankan;
  graf besar memakai agregasi/filter dan render on-demand.

## 5. Layar Utama

### 5.1 Mission Control

```mermaid
flowchart TB
    HEAD["Header: nama mission, status, budget, tombol pause/abort"]
    OBJ["Objective & progress bar<br/>evidence-based"]
    TURN["Turn timeline:<br/>plan → verify → execute → evaluate"]
    APP["Approval banner<br/>jika menunggu"]
    PANEL["Panel operasi:<br/>loop inspector + log stream"]
    HEAD --> OBJ --> TURN --> APP --> PANEL
```

Menampilkan status loop dan alasan berhenti (`STUCK`, `WAITING_APPROVAL`,
budget habis). `Pause` berlaku di batas turn; `Abort` memanggil kill switch
`scope=mission` dan menampilkan status cleanup.

### 5.2 Living Attack Graph

- Node/edge diberi warna sesuai `graph_status` (`observed`, `verified`,
  `hypothesized`, `disproven`, `stale`) dan tipe; edge berlabel relasi; mapping
  status objek → graph ada di [data.md §5](data.md#5-living-attack-graph-proyeksi-neo4j).
- Klik node menampilkan evidence dan attempt asal.
- Panel samping: filter, path query source → objective, frontier
  (`GET /missions/{id}/graph/frontier`), legenda.
- `graph.updated` (delta turunan dengan `graph_version`/`source_seq`)
  memperbarui node/edge tanpa mengubah posisi node lama secara mendadak; bila
  tertinggal jauh ambil snapshot `GET /missions/{id}/graph`.

### 5.3 Terminal & Sessions

- Daftar session tmux/PTY/browser dengan status `ALIVE/SUSPENDED/LOST/REVOKED/CLOSED`
  dan jenis (shell, sliver, nc, browser, REPL).
- Terminal membaca/menulis via WebSocket; menampilkan mode
  (`interactive-per-action` vs `trusted-session`), lease single-writer, dan
  peringatan sebelum input dikirim. `trusted-session` tetap memverifikasi
  V0–V2 tiap input (lihat [algorithms.md §3.1](algorithms.md#31-aksi-interaktif-dan-artefak)).
- Setiap input tampil sebagai action tersendiri (`input_id`, verdict, waktu).
- Output panjang hanya preview + tautan artefak; tombol cari memanggil grep
  berhalaman di backend, bukan memuat seluruh output.
- Browser view menampilkan screenshot/DOM stream; kontrol hanya jika diizinkan
  kebijakan dan tetap melewati verifier.

### 5.4 Data Explorer & Lineage

```mermaid
flowchart LR
    TABS["Tab objek:<br/>Assets · Relationships · Facts · Hypotheses ·<br/>Intents · Plans · Subtasks · Turns · Actions · Attempts ·<br/>Sessions · Sandboxes · Artifacts · Observations ·<br/>Evidence · Findings · TechniqueInstances · Rewards ·<br/>Reflections · Approvals · Checkpoints · Guidance"] --> TABLE["Tabel terfilter<br/>status, waktu, target, teknik"]
    TABLE --> DETAIL["Detail objek<br/>field + raw JSON"]
    DETAIL --> LIN["Lineage:<br/>upstream / downstream"]
    DETAIL --> EVT["Event & attempt terkait"]
```

- Semua objek kanonik (lihat [data.md](data.md#2-katalog-objek-kanonik))
  memiliki halaman detail dengan deep link stabil.
- **Fact ledger:** predikat, status keyakinan, bukti, asal derivasi.
- **Intent board:** niat aktif/tercapai/gagal beserta relasi ke plan/action.
- **Plan inspector:** versi, langkah, dependensi, diff antar versi.
- **Relationship/Asset view:** canonical key, scope status, keyakinan, bukti.
- **Lineage panel:** klik Fact → Evidence → Verdict → Attempt → Action →
  Intent → Plan → Subgoal.
- Data sensitif termask; raw artifact hanya dengan izin dan tercatat.

### 5.5 Parallel Branch & Output Spill

- Cabang paralel tampil sebagai grup `fork/join` dengan status per `branch_key`
  (`pending`, `running`, `done`, `failed`, `timeout`, `cancelled`), penanda
  hasil `PARTIAL` bila join terpotong, dan commit berurutan.
- Observation spill menampilkan `artifact_id`, ukuran total, `truncated`,
  preview, serta aksi grep / baca irisan via API terbatas.
- Tidak ada tombol “kirim seluruh output ke model”; UI hanya menyajikan data
  terstruktur dan pencarian.

### 5.6 Approvals

- Antrean berisi action, target in-scope, expected effect, risk class, alasan
  planner, evidence terkait, dan waktu kedaluwarsa.
- `Approve`/`Deny` dengan konfirmasi; keputusan mengirim `approval.decided` dan
  mencatat identitas Leader. Untuk risk `critical`/scope proposal, UI meminta
  step-up re-auth (`/auth/reauth`) dan mengirim `re_auth_token` sekali pakai.
- UI dan model tidak dapat menyetujui otomatis.

### 5.7 Findings & Report

- Finding kandidat ditandai jelas; hanya finding terverifikasi masuk laporan.
- Setiap finding menampilkan `evidence_id`, technique/tactic, target, severity,
  dan keyakinan.
- Report view merender laporan terstruktur; daftar versi lewat
  `GET /report/versions` dan versi tertentu via `GET /report/versions/{v}`;
  ekspor PDF/Markdown/JSON via backend.

### 5.8 Logs & Events

- Filter event berdasarkan tipe event, objective, attempt; filter `level`
  berlaku untuk log eksekusi (`GET /logs`, log terstruktur), bukan objek Event.
- Tampilan `raw` dan `timeline`; tautan ke evidence dan session.
- Data sensitif sudah diredaksi server-side; UI tidak pernah menerima secret.

### 5.9 Layar dan Panel Pendukung

| Layar/Panel | Isi minimum |
| --- | --- |
| Dashboard | Ringkasan mission aktif, status safety, budget, tren progress/recovery; tautan ke Mission Control |
| Objectives | Task graph objective/subgoal, exit condition, status, evidence; read-only (objective ditetapkan saat mission dibuat) |
| Artifacts & Outputs | Daftar metadata artefak mission, preview, grep/read-slice via API, retensi/redaksi |
| Memory | Ringkasan episode/objective (`GET /missions/{id}/memory`, Summary + `source_event_ids`, rebuildable) dan refleksi terindeks; read-only |
| Kill Switch | Tombol darurat global/per-mission (REST step-up re-auth) dengan konfirmasi + status cleanup |
| Approvals | Antrean + status `PENDING/DECIDED/EXPIRED/INVALIDATED` (detail di §5.6) |
| Budget | Batas vs pemakaian turn/waktu/token/aksi/sandbox dari budget ledger (`GET /missions/{id}/budget`) |
| Loop Inspector | Timeline turn (`GET /turns`), statistik search (`GET /search-stats`), refleksi, sinyal stagnasi, keputusan berhenti |
| Scope | Scope aktif + `scope_version`, daftar proposal + status, aksi approve/reject (Leader) |
| Model & Tools | Model per peran (LiteLLM), fallback, tool catalog + allowlist (`GET /config`) |
| Connection | Status WS (`Offline/Connecting/Live`), `last_seq`, `state_version`, reconnect |
| System Health | Readiness dependency, antrean event, sandbox/lease yatim, alert aktif |

## 6. Keamanan Frontend

- Token sesi di cookie `HttpOnly`/`Secure`; tidak di `localStorage`; WS browser memakai cookie same-origin + Origin allowlist, tanpa token di URL.
- Mutasi via REST/WS tervalidasi; CSRF token untuk request berbasis cookie.
- Konten target (output tool, halaman web, nama host) dirender sebagai teks
  ter-escape; tidak pernah HTML mentah.
- Tidak ada eksekusi perintah dari browser; input terminal selalu via backend.
- CSP ketat; tidak ada script pihak ketiga yang tidak diperlukan.
- Event approval dan kill switch tidak terpengaruh throttling.

## 7. Aksesibilitas dan Ergonomi

- Kontras teks memadai; warna status selalu disertai ikon/label.
- Keyboard shortcut untuk pause, fokus approval, dan toggle sidebar.
- State kosong/loading/error jelas; error koneksi menampilkan status dan
  langkah pemulihan.
- Tema gelap adalah default; nilai warna di bagian 2 adalah sumber desain.
