# 0005 — Loop Closed-Loop Event-Driven untuk Horizon Panjang

## Konteks

Kill chain realistis membutuhkan puluhan hingga ratusan langkah yang saling
bergantung di lingkungan dinamis. Loop sekali-jalan atau percakapan tunggal
akan kehilangan tujuan, mengulang kegagalan, dan tidak dapat pulih dari
gangguan.

## Keputusan

- Loop utama adalah **closed-loop** (observe → orient → plan → verify →
  execute → evaluate → reflect) dengan tiga skala: macro mission, meso
  objective, micro turn.
- Eksekusi loop bersifat **event-driven** dan resumable: event kritis
  (kill switch, perubahan scope, approval, hasil tool) diproses lewat antrean
  persisten; state di-checkpoint setelah transisi.
- Perencanaan memakai **Neurosymbolic Hybrid Planner**; pemilihan aksi memakai
  **MCGS + LATS Reflection** dengan budget terbatas; refleksi gagal disimpan
  dan memengaruhi prior berikutnya.
- Penilaian memakai **Decomposed Multi-Grounded Reward**; komponen efek
  berbasis bukti terverifikasi dan klaim tanpa bukti bernilai nol, sedangkan
  komponen cost/risk/novelty berbasis budget ledger, policy/telemetry, atau
  action fingerprint (lihat kontrak `Reward` di `data.md`).
- Mekanisme anti-stagnasi, kompresi memori bertingkat, dan kondisi terminasi
  eksplisit wajib ada.

## Konsekuensi

**Positif:** dapat menangani horizon panjang, pulih dari crash, beradaptasi
pada range dinamis, dan dapat diukur/ablasi per komponen.

**Negatif:** implementasi lebih kompleks daripada pipeline linear; memerlukan
disiplin state/transaksi; biaya search dan refleksi harus dibatasi.

**Alternatif ditolak:** ReAct/percakapan linear tanpa state persisten (tidak
resumable); rencana statis sekali jalan (tidak adaptif); tree search tanpa
refleksi (mengulang kesalahan); reward dari self-report (rentan hacking).

**Dampak:** [loops.md](../design/loops.md),
[algorithms.md](../design/algorithms.md), [benchmark.md](../design/benchmark.md).
