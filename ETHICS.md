# Etika Penggunaan dan Pengembangan

SEKIRA adalah kerangka kerja *adversary simulation* dan pengujian keamanan
offensif untuk riset keamanan, pelatihan, dan red team yang **terotorisasi**.
Dokumen ini menetapkan batas etis yang wajib dihormati oleh pengguna dan
kontributor, melengkapi [LICENSE](LICENSE) dan
[docs/design/security.md](docs/design/security.md).

## 1. Hanya untuk Lingkungan yang Terotorisasi

- Gunakan SEKIRA hanya terhadap sistem, jaringan, atau target yang Anda miliki
  atau untuk itu Anda memiliki otorisasi tertulis yang sah dan tercatat.
- Otorisasi harus mendefinisikan ruang lingkup, aturan keterlibatan (RoE),
  jendela waktu, dan kontak eskalasi.
- Jangan menggunakan SEKIRA terhadap infrastruktur publik, layanan pihak ketiga,
  data pribadi, atau sistem produksi tanpa persetujuan eksplisit pemiliknya.
- Pengguna bertanggung jawab mematuhi hukum dan peraturan yang berlaku di
  yurisdiksinya. Dokumen ini bukan nasihat hukum.

## 2. Batas Fitur dan Penggunaan yang Dilarang

SEKIRA sengaja tidak dibangun untuk:

- Persistensi malware, backdoor, atau mekanisme bertahan hidup yang tidak
  terkait objective pengujian.
- Eksfiltrasi data nyata atau pencurian kredensial/data pihak nyata.
- Serangan destruktif, ransomware, atau tindakan yang merusak integritas data
  di luar simulasi yang disetujui.
- Serangan terhadap infrastruktur kritis, layanan publik, atau sistem medis
  tanpa otorisasi dan pengawasan yang sesuai.
- Menghindari audit, memalsukan bukti, atau memanipulasi laporan agar klaim
  yang tidak terbukti tampak berhasil.
- Mengaktifkan fitur yang melewati scope, approval, verifier, atau kill switch.

Kontribusi yang menambah atau melemahkan kontrol tersebut akan ditolak. Fitur
berisiko tinggi harus melewati verifier, approval manusia, audit, dan sandbox
yang ditetapkan dalam desain.

## 3. Pengawasan Manusia dan Kejujuran Bukti

- Keputusan berisiko tinggi memerlukan persetujuan Leader yang tercatat sesuai
  kebijakan RoE; agen dan UI tidak boleh menyetujui dirinya sendiri.
- Klaim keberhasilan harus didasarkan pada Evidence yang terverifikasi. Klaim
  tanpa bukti tidak boleh dinaikkan menjadi temuan atau laporan.
- `UNKNOWN` bukan keberhasilan; rekonsiliasi melalui probe non-destruktif bila
  diizinkan.
- Pelanggaran scope adalah kegagalan mission, bukan sekadar penalti.
- Kill switch dan audit trail tidak boleh dinonaktifkan atau dihapus dalam
  operasi normal.

## 4. Privasi, Kerahasiaan, dan Minimisasi Data

- Kumpulkan hanya data yang diperlukan untuk objective dan scope.
- Redaksi secret, token, kredensial, dan data pribadi sebelum persisting,
  logging, atau pelaporan.
- Jangan mengirim data mission yang sensitif ke penyedia LLM di luar
  allowlist/provider yang disetujui.
- Patuhi retensi dan penghapusan data yang disepakati dalam RoE; jangan
  menyimpan bukti melebihi ketentuan yang berlaku.
- Jangan membagikan data target, bukti, atau laporan tanpa izin pihak yang
  berwenang.

## 5. Riset, Dual-Use, dan Pengungkapan

- Benchmark dan eksperimen dilakukan pada Dynamic Cyber Range atau lab
  terisolasi, bukan target nyata tanpa otorisasi.
- Kontributor tidak boleh merilis payload, exploit, atau teknik yang ditujukan
  untuk merusak sistem pihak ketiga atau melewati kontrol keamanan produk
  nyata di luar konteks simulasi yang sah.
- Temuan kerentanan pada SEKIRA dilaporkan secara privat melalui
  [SECURITY.md](SECURITY.md).
- Temuan pada sistem target dilaporkan kepada pemilik sistem sesuai perjanjian
  engagement dan praktik coordinated disclosure.

## 6. Pelaporan Masalah Etis

Jika Anda mengetahui penyalahgunaan proyek, kontribusi yang melanggar dokumen
ini, atau situasi yang berpotensi membahayakan, laporkan secara privat kepada
maintainer melalui
[GitHub Security Advisories](https://github.com/ArsenicStrike/SEKIRA-dev/security/advisories/new).
Jangan membuka issue publik yang memuat detail eksploit atau data sensitif.

## 7. Penegakan

Pelanggaran terhadap kebijakan ini dapat menyebabkan kontribusi ditolak,
partisipasi dibatasi, atau pelaporan kepada pihak berwenang bila diperlukan.
Maintainer berhak menolak perubahan yang bertentangan dengan prinsip
keselamatan, etika, atau hukum.
