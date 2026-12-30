# 0007 — Paralelisme Terbatas dengan Inti Sequential

## Konteks

Sebagian pekerjaan (recon read-only pada banyak target, parsing/grep output,
simulasi search, proposal model) mahal secara waktu dan independen. Namun
kontrol utama mission harus tetap dapat diprediksi, mudah dilacak, dan tidak
menghasilkan aksi ganda atau race pada state.

## Keputusan

- Setiap mission memiliki **satu Mission Controller** (single-writer) yang
  memilih aksi utama dan melakukan commit state secara sequential.
- **Paralelisme terbatas (fork–join)** hanya untuk sub-tugas independen yang
  non-mutating/low-impact read-only atau analisis/simulasi murni.
- Sub-tugas tidak menulis state domain; hasilnya di-join secara deterministik
  (urut `branch_key`) lalu di-commit controller.
- Aksi state-changing, perubahan scope, approval, dan input ke session yang
  sama tidak pernah paralel.
- Duplikasi dicegah berlapis: intent unik, `action_fingerprint`, idempotency
  key, resource/session lock, lease, dan dedup saat join.
- Kuota `max_parallel`, timeout cabang (`fanout_timeout`), pembatalan
  fork/dispatch baru saat pause, dan pembatalan cabang berjalan hanya saat
  abort/kill switch (pause menunggu join/timeout lalu checkpoint).

## Konsekuensi

**Positif:** wall-clock lebih cepat untuk langkah read-only/recon dan
analisis; urutan keputusan/commit tetap deterministik dan auditable; tidak ada
eksekusi ganda.

**Negatif:** perlu koordinator cabang, lock, dan join barrier; kegagalan
parsial harus ditangani eksplisit; speedup terbatas oleh Amdahl (bagian
sequential tetap dominan pada aksi utama).

**Alternatif ditolak:** semua sequential (lambat untuk recon/analisis);
paralel penuh termasuk aksi state-changing (race, duplikasi, sulit diaudit);
paralel tanpa join (state tidak konsisten).

**Dampak:** [loops.md](../design/loops.md),
[execution.md](../design/execution.md), [benchmark.md](../design/benchmark.md).
