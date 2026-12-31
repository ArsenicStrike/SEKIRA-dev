# Kebijakan Keamanan

Keamanan adalah bagian inti SEKIRA. Proyek ini menangani perencanaan dan
eksekusi simulasi adversary, sehingga kerentanan pada kontrol scope, approval,
sandbox, verifier, atau audit diperlakukan serius.

## Versi yang Didukung

SEKIRA masih berada pada tahap pra-1.0. Perbaikan keamanan diberikan secara
*best effort* untuk branch `main` dan rilis terbaru.

| Versi | Didukung |
| --- | --- |
| `0.1.x` / `main` | Ya, best effort |
| Versi lebih lama | Tidak |

## Melaporkan Kerentanan

**Jangan membuka issue publik, diskusi publik, atau pull request untuk
kerentanan keamanan.**

Laporkan secara privat melalui
[GitHub Security Advisories](https://github.com/ArsenicStrike/SEKIRA-dev/security/advisories/new).
Sertakan sebanyak mungkin informasi berikut tanpa data sensitif:

- Deskripsi kerentanan dan komponen/versi/commit yang terdampak.
- Dampak keamanan dan prasyarat eksploitasi.
- Langkah reproduksi pada lingkungan lokal/lab yang Anda miliki.
- Proof-of-concept minimal bila aman untuk dibagikan.
- Saran perbaikan bila ada.

Jangan menyertakan secret, token, kredensial, data pribadi, atau data target
nyata dalam laporan. Redaksi log dan artefak sebelum dilampirkan.

## Cakupan

Dalam cakupan:

- Kode backend, frontend, kontrak, migrasi, dan script di repositori ini.
- Container image, konfigurasi Docker Compose, dan konfigurasi reverse proxy
  bawaan repo.
- Kelemahan desain/implementasi pada scope enforcement, verifier cascade,
  approval, kill switch, sandbox isolation, output spill/grep, lineage/audit,
  dan penanganan secret.

Di luar cakupan:

- Target, sistem, atau data pihak ketiga; jangan menguji sistem yang tidak Anda
  miliki atau tidak memiliki otorisasi tertulis.
- Deployment yang dimodifikasi atau dikonfigurasi tidak aman oleh operator.
- Serangan social engineering terhadap maintainer/kontributor.
- Kerentanan pada dependensi pihak ketiga yang belum berdampak khusus pada
  SEKIRA; laporkan juga ke proyek hulu terkait.

## Proses

- Laporan ditinjau secara privat oleh maintainer.
- Maintainer akan berupaya mengonfirmasi penerimaan dan memberi pembaruan
  secara wajar, tetapi tidak ada SLA atau program bug bounty.
- Perbaikan dikoordinasikan secara privat sebelum publikasi.
- Pengungkapan publik dilakukan setelah perbaikan tersedia atau berdasarkan
  kesepakatan dengan pelapor. Kredit diberikan bila diinginkan.

## Safe Harbor untuk Riset

Riset keamanan yang dilakukan dengan itikad baik pada salinan lokal/lab milik
Anda dan mengikuti [ETHICS.md](ETHICS.md) dipersilakan. Jangan mengakses data
orang lain, mengganggu layanan, atau menggunakan teknik yang melanggar hukum.
Kebijakan ini bukan nasihat hukum dan tidak memberi otorisasi atas sistem pihak
ketiga.

## Desain Keamanan

Prinsip dan kontrol keamanan dirinci di:

- [docs/design/security.md](docs/design/security.md)
- [ADR 0003 — Fail-closed verifier](docs/adr/0003-fail-closed-verifier.md)
- [ADR 0006 — Isolasi eksekusi](docs/adr/0006-execution-isolation.md)
- [ADR 0008 — PTY interaktif dan output terbatas](docs/adr/0008-interactive-pty-bounded-output.md)
