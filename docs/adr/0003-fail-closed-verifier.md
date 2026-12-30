# 0003 — Scope Deny-by-Default dan Verifier Cascade Fail-Closed

## Konteks

SEKIRA menjalankan aksi ofensif yang diusulkan model probabilistik. Kesalahan
scope atau eksekusi tanpa verifikasi dapat melanggar hukum, merusak target,
atau membatalkan validitas benchmark.

## Keputusan

- Scope selalu **deny-by-default**: hanya target yang cocok allowlist eksplisit
  dan tidak terkena deny yang diizinkan; ambiguitas = tolak.
- Semua aksi melewati **Verifier Cascade** berlapis: V0 struktur, V1 policy &
  scope, V2 precondition simbolik, V3 preflight non-destruktif, V4 verifikasi
  efek setelah eksekusi.
- Kegagalan/ketidaktersediaan verifier menyebabkan **fail-closed** (tidak ada
  eksekusi).
- Aksi berisiko memerlukan approval Leader; agen tidak dapat menyetujui
  dirinya sendiri.
- Pelanggaran scope adalah hard fail mission, bukan sekadar penalti reward.

## Konsekuensi

**Positif:** batas keamanan deterministik dan dapat diuji; model tidak dapat
melewati aturan; benchmark dapat membuktikan nol pelanggaran.

**Negatif:** false reject dapat menurunkan kelincahan; memerlukan katalog
operator/precondition yang dipelihara; approval menambah latensi.

**Alternatif ditolak:** guardrail berbasis prompt saja (tidak dapat
diverifikasi); verifier pasca-eksekusi saja (terlambat); allow-by-default
(tidak dapat diterima untuk alat ofensif).

**Dampak:** [security.md](../design/security.md),
[algorithms.md](../design/algorithms.md).
