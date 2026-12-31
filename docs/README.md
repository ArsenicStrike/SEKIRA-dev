# Dokumentasi SEKIRA

SEKIRA (**Synthetic Entity for Kill-chain Reasoning & Attack**) adalah framework
*agentic offensive security* untuk **simulasi adversary full-spektrum** (APT
grade) yang terotorisasi: objective dari Leader, eksekusi hanya dalam scope,
loop long-horizon untuk seluruh kill chain — termasuk persistence/backdoor, C2,
lateral movement, collection, exfiltration, dan impact — serta data yang dapat
ditelusuri. SEKIRA bersifat dual-use; kapabilitasnya hanya untuk sistem
salinan, lab, atau cyber range terisolasi yang disiapkan untuk diuji.

> [!WARNING]
> Authorized copy/lab use only. Semua aksi wajib berada dalam scope eksplisit,
> RoE, dan melalui verifier. Jangan menjalankan SEKIRA terhadap sistem produksi
> yang dipakai pengguna nyata atau sistem pihak ketiga tanpa izin tertulis.

## Dokumen

| Dokumen | Isi |
| --- | --- |
| [architecture.md](design/architecture.md) | Batas sistem, komponen, modul backend dan kepemilikan data, deployment, NFR |
| [loops.md](design/loops.md) | **Inti**: sequential core, bounded parallelism, closed/event-driven loop, long-horizon |
| [algorithms.md](design/algorithms.md) | **Inti**: Neurosymbolic Planner, MCGS+LATS, Verifier Cascade, Decomposed Reward |
| [workflow.md](design/workflow.md) | Mission lifecycle, kill chain adaptif, ATT&CK v20 library, finding/report, fitur |
| [execution.md](design/execution.md) | Broker, sandbox Docker, tmux/PTY interaktif, browser, output spill/grep |
| [data.md](design/data.md) | SSOT, katalog objek kanonik (mission/objective, action, attempt, verdict, evidence, dll.), status/enum, lineage, event log, explorer/transparansi |
| [api.md](design/api.md) | REST, WebSocket, approval, error model, keamanan API |
| [security.md](design/security.md) | Scope deny-by-default, kill switch, threat model, isolasi, audit |
| [benchmark.md](design/benchmark.md) | Protokol DCR, metrik, gate keamanan, ablation, anti-cheat |
| [frontend.md](design/frontend.md) | Tema, tata letak, layar, sinkronisasi, keamanan UI |
| [engineering.md](design/engineering.md) | Prinsip, struktur repo, boundary, testing, DoD |
| [operations.md](design/operations.md) | Konfigurasi, observability, failure mode, runbook, backup |
| [adr/README.md](adr/README.md) | Register keputusan arsitektur |

## Prinsip Wajib

| Prinsip | Aturan |
| --- | --- |
| Authorized & scoped | Tanpa objective+scope valid, mission tidak bisa RUNNING; hanya pada sistem salinan/lab terotorisasi, bukan produksi dengan pengguna nyata. Tidak ada target di luar allowlist. |
| Sequential core | Satu Mission Controller, single-writer, satu aksi state-changing per mission pada satu waktu. |
| Bounded parallelism | Hanya sub-tugas read-only/independen/analisis/simulasi yang boleh paralel; join deterministik; anti-duplikat. |
| Closed-loop | Setiap aksi dievaluasi terhadap bukti; hasil mengubah world state dan keputusan berikutnya. |
| Fail-closed | Verifier/scope/penyimpanan bukti gagal → aksi ditolak. |
| Interactive shell | Shell/PTY/tmux mendukung bash, sliver, nc, REPL; input bertahap, satu writer per sesi. |
| Bounded output | Output/`read_file` besar di-spill ke artefak; agent memakai preview + grep/read_slice. |
| Evidence-grounded | Komponen efek reward, finding, dan report hanya dari bukti terverifikasi; klaim tanpa bukti bernilai nol. Pengecualian eksplisit: komponen cost/risk/novelty bersumber dari budget ledger, policy/telemetry, atau action fingerprint. |
| Transparan | Asset, relationship, fact, intent, plan, eksekusi, evidence dapat dilihat dan ditelusuri lineage-nya. |
| Model-agnostic | Semua model lewat LiteLLM; model dicatat per panggilan; model tidak punya akses tool langsung. |

## Glosarium

| Istilah | Definisi |
| --- | --- |
| **Leader** | Satu-satunya peran manusia: objective, scope, RoE, approval, kill switch. |
| **Mission** | Satu engagement lengkap: objective, scope, budget, bukti, laporan. |
| **Turn** | Satu iterasi mikro: observe → orient → plan/select → verify → execute → evaluate → reflect/commit. |
| **Intent** | Niat spesifik yang dapat diaudit; setiap Action wajib merujuk Intent. |
| **Fact** | Proposisi atomik (predikat + args) dengan status keyakinan dan bukti. |
| **Evidence** | Artefak/probe terverifikasi yang mendukung atau menyangkal klaim. |
| **OutputArtifact** | Output mentah immutable; dapat di-grep/read_slice secara terbatas. |
| **SSOT** | PostgreSQL + event log + object store; Redis/Neo4j/UI adalah proyeksi. |
| **Bounded parallelism** | Fork/join sub-tugas independen; keputusan dan commit utama tetap sequential. |

Versi dokumen: `0.1.x`. Perubahan kontrak (API, event, skema data) harus
memperbarui dokumen terkait dalam perubahan yang sama.
