# 0009 — Objek Terstruktur dan Lineage Penuh untuk Semua Data

## Konteks

Operator, auditor, dan benchmark membutuhkan jawaban atas “apa yang
diketahui, direncanakan, dieksekusi, dan dibuktikan” tanpa membaca log bebas
atau bergantung pada narasi model. Data yang tersebar di prompt/log membuat
verifikasi, replanning, dan debugging long-horizon sulit.

## Keputusan

- Semua data domain dimodelkan sebagai objek kanonik berversi dengan envelope
  umum: `id`, `type`, `schema_version`, `mission_id`, `state_version`,
  `status`, `source`, `links`, `sensitivity`.
- Objek inti mencakup Mission, Objective/Subgoal, ScopeRule/ScopeProposal,
  Guidance, Asset/Target, AssetRelation, Fact, Hypothesis, Intent, Plan, Action,
  SubTask, Turn, Checkpoint, Sandbox, Session/Input, Lease, Lock, Attempt,
  OutputArtifact, Observation, Verdict, Evidence, Finding, Reward, Reflection,
  Approval, BudgetLedger, Report, Event (katalog kanonik di
  [data.md](../design/data.md#2-katalog-objek-kanonik)).
- Lineage wajib: Action → Intent/Plan; Attempt → Action/Verdict;
  Evidence → Observation/Artifact/Verdict; Fact → Evidence/derived_from;
  Relation/Graph edge → Evidence; Finding → Evidence; Report → Finding/Evidence;
  Reward → Evidence + state_version. Pengecualian: komponen cost/risk/novelty
  merujuk budget ledger, policy/telemetry, atau action fingerprint.
- Fakta dan riwayat tidak ditimpa; koreksi = record/versi baru yang merujuk
  yang lama. Semua perubahan lewat transaksi + event log.
- Data Explorer (UI) dan endpoint/lineage API menyediakan tampilan
  terstruktur, filter, pencarian, raw JSON, dan penelusuran hulu-hilir dengan
  deep link.
- Redaksi/masking tetap berlaku; raw artifact hanya untuk Leader berwenang
  dan tercatat di audit.

## Konsekuensi

**Positif:** transparansi dan audit penuh; debugging loop dan benchmark lebih
mudah; planner/evaluator bekerja dari fakta terstruktur; laporan dapat
diverifikasi otomatis.

**Negatif:** disiplin skema dan lineage harus ditegakkan di kode/CI; volume
data lebih besar; query explorer perlu pagination/index.

**Alternatif ditolak:** log teks bebas sebagai sumber utama (tidak
terstruktur/tidak dapat ditelusuri); menyimpan fakta hanya di konteks LLM
(tidak auditabel); Neo4j sebagai satu-satunya sumber (tidak cukup untuk
audit/transaksi).

**Dampak:** [data.md](../design/data.md), [api.md](../design/api.md),
[frontend.md](../design/frontend.md).
