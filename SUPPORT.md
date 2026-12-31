# Dukungan

SEKIRA adalah proyek sumber terbuka yang dikelola komunitas secara *best
effort*. Tidak ada jaminan waktu respons, SLA, atau dukungan operasional untuk
penggunaan di luar lingkup yang dijelaskan di sini.

## Sebelum Membuka Issue

1. Baca [dokumentasi](docs/README.md), terutama
   [workflow](docs/design/workflow.md) dan [operations](docs/design/operations.md).
2. Cari issue dan [diskusi](https://github.com/ArsenicStrike/SEKIRA-dev/discussions)
   yang sudah ada untuk menghindari duplikasi.
3. Pastikan Anda menjalankan versi/commit terbaru dari branch `main`.
4. Untuk masalah build/test, jalankan `make bootstrap` lalu `make check` dan
   sertakan ringkasan error yang sudah diredaksi.

## Kanal Dukungan

| Kebutuhan | Kanal |
| --- | --- |
| Bug non-keamanan | [Buka issue bug](https://github.com/ArsenicStrike/SEKIRA-dev/issues/new/choose) dengan template yang tersedia |
| Pertanyaan umum, ide, dan diskusi desain | [GitHub Discussions](https://github.com/ArsenicStrike/SEKIRA-dev/discussions) |
| Usulan fitur/desain | [Buka issue fitur](https://github.com/ArsenicStrike/SEKIRA-dev/issues/new/choose), atau mulai diskusi di [GitHub Discussions](https://github.com/ArsenicStrike/SEKIRA-dev/discussions) untuk perubahan besar |
| Kerentanan keamanan | **Privat** melalui [GitHub Security Advisories](https://github.com/ArsenicStrike/SEKIRA-dev/security/advisories/new) — lihat [SECURITY.md](SECURITY.md) |
| Pelanggaran Code of Conduct | Privat kepada maintainer melalui [GitHub Security Advisories](https://github.com/ArsenicStrike/SEKIRA-dev/security/advisories/new) dengan awalan `[CoC]` — lihat [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) |
| Pertanyaan kontribusi | Baca [CONTRIBUTING.md](CONTRIBUTING.md) terlebih dahulu |

## Cakupan Dukungan Teknis

Pertanyaan teknis mengenai kapabilitas full-spektrum SEKIRA — termasuk
persistence/backdoor, C2, lateral movement, collection, exfiltration, dan impact
— didukung sejauh digunakan dalam simulasi terotorisasi pada sistem salinan,
lab, atau cyber range yang terisolasi.

## Yang Tidak Kami Dukung

- Penggunaan SEKIRA terhadap sistem tanpa otorisasi tertulis.
- Penggunaan terhadap sistem produksi yang melayani pengguna nyata atau
  layanan publik di luar lingkungan uji yang disiapkan.
- Permintaan bantuan untuk menyerang target nyata milik pihak ketiga atau
  melakukan aktivitas di luar hukum.
- Dukungan untuk menonaktifkan atau melemahkan scope, verifier, approval,
  sandbox, audit, atau kill switch.
- Troubleshooting lingkungan yang tidak mengikuti prasyarat di
  [CONTRIBUTING.md](CONTRIBUTING.md), kecuali Anda dapat memberikan reproduksi
  minimal pada salinan lokal.

## Informasi yang Perlu Disertakan

Saat melaporkan masalah, sertakan:

- Versi atau commit SHA (`git rev-parse HEAD`).
- Langkah reproduksi dan hasil yang diharapkan/aktual.
- Log/error yang sudah diredaksi dari secret, token, dan data sensitif.
- Komponen terkait: backend, frontend, kontrak, migrasi, deployment, atau docs.

Jangan pernah membagikan secret, kredensial, data pribadi, atau data sensitif
dari sistem produksi di issue publik.
