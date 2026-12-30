# 0008 — Shell Interaktif PTY/tmux dan Output Terbatas + Grep

## Konteks

Tool ofensif nyata tidak selalu one-shot: shell, sliver, nc, client database,
dan REPL membutuhkan sesi hidup dengan input bertahap, prompt, dan output
streaming. Di sisi lain, output besar (dump, log, `read_file`) dapat
membanjiri konteks model, menurunkan kualitas long-horizon, dan membuka jalur
prompt injection.

## Keputusan

- Tool shell dan tool interaktif dijalankan dalam **PTY di dalam Docker
  sandbox**, dikelola tmux sebagai session persisten.
- Adapter interaktif mendukung `start_session`, `send_input`, `read_output`,
  `wait_idle`, `interrupt`, `close_session`; setiap input adalah action
  terverifikasi dengan `input_id`/idempotency dan single-writer lease.
- Session dibuat/di-attach hanya oleh broker; UI/agent tidak pernah
  terhubung langsung ke container.
- Semua output (termasuk `read_file`, output shell, DOM, log) tunduk pada
  **batas inline**. Output di atas batas disimpan penuh sebagai
  `OutputArtifact` immutable; konteks hanya menerima preview + metadata +
  handle.
- Agent mengakses detail melalui `artifact.grep` (regex/literal, batas match/
  byte/waktu, context lines, pagination) dan `artifact.read_slice`; klaim
  harus merujuk `artifact_id` + `line_range`.
- Output target diperlakukan tidak tepercaya; kontrol terminal dinetralkan dan
  efek tetap diverifikasi V4.

## Konsekuensi

**Positif:** mendukung tool nyata (sliver/nc/REPL), konteks model terlindungi,
audit output lengkap via artefak, retrieval terarah dan hemat token, risiko
prompt injection dari output besar berkurang.

**Negatif:** latensi session/PTY, manajemen lease dan cleanup lebih kompleks,
kebijakan redaksi/spill harus konsisten, grep perlu batas resource.

**Alternatif ditolak:** one-shot exec saja (tidak cukup untuk tool
interaktif); memberi output penuh ke LLM (context bloat + injection);
menyimpan output hanya di memori (tidak dapat diaudit/di-grep); terminal
langsung dari browser ke container (tidak aman/tidak terverifikasi).

**Dampak:** [execution.md](../design/execution.md),
[algorithms.md](../design/algorithms.md), [api.md](../design/api.md).
