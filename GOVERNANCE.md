# Tata Kelola Proyek

Dokumen ini menjelaskan peran, proses pengambilan keputusan, dan cara perubahan
tata kelola dilakukan di SEKIRA. Dokumen ini melengkapi
[CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md),
[ETHICS.md](ETHICS.md), dan [SECURITY.md](SECURITY.md).

## Prinsip Tata Kelola

- **Terbuka dan dapat diaudit:** keputusan teknis penting dicatat di issue, pull
  request, atau ADR.
- **Keselamatan lebih dahulu:** perubahan yang memengaruhi scope, approval,
  verifier, sandbox, kill switch, atau audit harus ditinjau dengan hati-hati.
- **Konsensus yang bekerja:** diskusi publik melalui
  [GitHub Discussions](https://github.com/ArsenicStrike/SEKIRA-dev/discussions)
  dan issue didorong, tetapi maintainer tetap bertanggung jawab atas keputusan
  akhir.
- **Dual-use dan keselamatan:** SEKIRA sengaja menyediakan kapabilitas
  full-spektrum untuk simulasi adversary pada sistem salinan/lab terotorisasi;
  keputusan tata kelola menjaga kontrol keselamatan, bukan melarang kapabilitas
  offensive semata-mata karena bersifat dual-use.
- **Lisensi:** proyek dilisensikan di bawah Apache License 2.0.

## Peran

| Peran | Tanggung jawab |
| --- | --- |
| **Kontributor** | Mengajukan issue/PR, menulis test dan dokumentasi, mengikuti pedoman kontribusi dan etika |
| **Reviewer** | Meninjau PR pada area keahliannya; dapat ditunjuk dari kontributor aktif yang menunjukkan kualitas dan keandalan |
| **Maintainer** | Mengelola repositori, meninjau dan merge PR, merilis versi, menangani laporan keamanan, menjaga vendor/secret, dan menegakkan Code of Conduct |

Pada tahap awal, proyek dikelola oleh maintainer yang merupakan pemilik atau
administrator repositori GitHub. Peran reviewer dapat ditambahkan secara
bertahap tanpa perubahan formal pada dokumen ini.

## Pengambilan Keputusan

### Perubahan rutin

Perubahan kode, dokumentasi, test, dan perbaikan bug dibahas melalui
[GitHub Discussions](https://github.com/ArsenicStrike/SEKIRA-dev/discussions),
issue, atau pull request. Perubahan dapat di-merge setelah:

1. CI lulus (lint, typecheck, test, kontrak, boundary, docs, Compose).
2. Mendapat review yang memadai sesuai risiko perubahan.
3. Tidak ada keberatan teknis yang belum terselesaikan dari maintainer.

### Keputusan arsitektur

Keputusan yang mengubah arsitektur, kontrak bersama, alur loop, model storage,
verifier, atau kontrol keamanan wajib dicatat sebagai ADR di
[docs/adr/README.md](docs/adr/README.md). ADR dibuat dengan menyalin
[template ADR](.github/adr-template.md) dan ditambahkan ke tabel ADR.

ADR berstatus `Accepted` setelah disetujui maintainer dan tidak dihapus ketika
digantikan; ADR baru dapat menandai ADR lama sebagai `Superseded`.

### Perubahan keamanan dan etika

- Perubahan yang menyentuh scope enforcement, verifier cascade, approval
  manusia, sandbox isolation, kill switch, audit, atau retensi data wajib
  ditinjau maintainer dan memiliki test yang sesuai.
- Kerentanan keamanan ditangani secara privat sesuai [SECURITY.md](SECURITY.md).
- Pelanggaran etika/Code of Conduct ditangani sesuai
  [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) dan [ETHICS.md](ETHICS.md).
- Perubahan yang melemahkan prinsip fail-closed, deny-by-default,
  evidence-grounded, atau kill switch dapat ditolak.
- Kapabilitas full-spektrum (termasuk persistence/backdoor, C2, dan exfiltration)
  boleh dikembangkan selama tetap terikat pada objective, scope, RoE, verifier,
  approval, sandbox, audit, dan kill switch; penggunaannya hanya untuk sistem
  salinan/lab terotorisasi, bukan sistem produksi dengan pengguna nyata.

### Konflik kepentingan

Kontributor dan reviewer wajib mengungkapkan potensi konflik kepentingan yang
relevan. Maintainer yang terlibat langsung dalam suatu perubahan atau insiden
tidak boleh menjadi satu-satunya peninjau atau pengambil keputusan.

## Rilis dan Versi

- Versi proyek dicatat di [VERSION](VERSION) dan mengikuti semantic versioning
  selama memungkinkan.
- Kontrak/event yang berubah secara breaking harus menaikkan versi
  kontrak/event dan didokumentasikan di perubahan yang sama.
- Catatan rilis dipublikasikan melalui GitHub Releases.
- Perubahan tata kelola ini dilakukan melalui pull request dan memerlukan
  persetujuan maintainer.

## Amandemen Tata Kelola

Usulan perubahan pada dokumen ini diajukan melalui pull request yang menjelaskan
alasan, dampak, dan masa transisi bila ada. Perubahan berlaku setelah di-merge
oleh maintainer.
