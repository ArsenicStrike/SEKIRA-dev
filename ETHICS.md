# Etika Penggunaan dan Pengembangan

SEKIRA adalah kerangka kerja *agentic offensive security* untuk **simulasi
adversary full-spektrum** (setara *APT grade*) pada lingkungan yang terotorisasi.
SEKIRA dirancang untuk mencakup seluruh tahap kill chain — recon, initial
access, execution, persistence/backdoor, privilege escalation, defense evasion,
credential access, discovery, lateral movement, collection, command and control
(C2), exfiltration, hingga impact — sesuai objective, scope, dan RoE yang
ditetapkan.

SEKIRA bersifat **dual-use**, seperti produk offensive security lainnya.
Kapabilitasnya sengaja nyata dan lengkap; tanggung jawab hukum dan etis atas
penggunaannya berada pada operator. Dokumen ini menetapkan batas penggunaan yang
wajib dihormati, melengkapi [LICENSE](LICENSE) dan
[docs/design/security.md](docs/design/security.md).

## 1. Hanya pada Sistem Salinan/Lab yang Terotorisasi

- Gunakan SEKIRA **hanya** pada sistem salinan, lab, Dynamic Cyber Range, atau
  lingkungan uji terisolasi yang Anda miliki atau yang Anda miliki otorisasi
  tertulis untuk mengujinya.
- **Jangan menjalankan SEKIRA terhadap sistem produksi yang dipakai pengguna
  nyata**, layanan publik, atau infrastruktur pihak ketiga tanpa izin tertulis
  yang eksplisit dan pengawasan yang sesuai. Tujuan SEKIRA adalah simulasi
  adversary realistis pada sistem yang memang disiapkan untuk diuji, bukan
  mengganggu layanan produksi.
- Otorisasi harus mendefinisikan ruang lingkup, aturan keterlibatan (RoE),
  jendela waktu, kebijakan data, dan kontak eskalasi.
- Pengguna bertanggung jawab mematuhi hukum dan peraturan yang berlaku di
  yurisdiksinya. Dokumen ini bukan nasihat hukum.

## 2. Kapabilitas Full-Spektrum dan Kontrol Keselamatan

Kapabilitas full-spektrum — termasuk persistence/backdoor, C2, lateral
movement, collection, exfiltration, dan impact — **merupakan bagian sah dari
SEKIRA** dan tidak dilarang semata-mata karena bersifat dual-use. Penggunaannya
selalu dibatasi oleh objective, scope, RoE, dan kontrol keselamatan berikut:

- **Scope eksplisit dan deny-by-default:** tidak ada target di luar allowlist.
- **Verifier fail-closed:** aksi tanpa pre-check PASS dan bukti yang memadai
  tidak dieksekusi atau diklaim berhasil.
- **Approval manusia:** aksi berisiko tinggi dan Impact/Exfiltration memerlukan
  objective eksplisit dan approval Leader sesuai RoE; Impact/Exfiltration tidak
  pernah auto-approve.
- **Sandbox dan audit:** eksekusi berada di sandbox; seluruh aksi dan bukti
  tercatat dan dapat ditelusuri.
- **Kill switch:** Leader dapat menghentikan aktivitas secara preemptif.

Yang dilarang adalah:

- Menggunakan SEKIRA di luar lingkungan salinan/lab yang terotorisasi, termasuk
  terhadap sistem produksi dengan pengguna nyata.
- Melemahkan atau melewati scope, verifier, approval, sandbox, audit, atau kill
  switch.
- Memalsukan bukti, memanipulasi laporan, atau mengklaim keberhasilan tanpa
  Evidence terverifikasi.
- Menyalahgunakan kapabilitas untuk merusak sistem pihak ketiga atau melanggar
  hukum.

Kontribusi yang menambah kapabilitas full-spektrum tetap diterima selama
menghormati kontrak keselamatan dan memiliki test yang sesuai. Kontribusi yang
menghapus atau melemahkan kontrol keselamatan akan ditolak.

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
  logging, atau pelaporan sesuai RoE; data yang di-*exfiltrate* dalam simulasi
  tetap tunduk pada kebijakan retensi dan penanganan data engagement.
- Jangan mengirim data mission yang sensitif ke penyedia LLM di luar
  allowlist/provider yang disetujui.
- Patuhi retensi dan penghapusan data yang disepakati dalam RoE; jangan
  menyimpan bukti melebihi ketentuan yang berlaku.
- Jangan membagikan data target, bukti, atau laporan tanpa izin pihak yang
  berwenang.

## 5. Riset, Dual-Use, dan Pengungkapan

- Benchmark dan eksperimen dilakukan pada Dynamic Cyber Range atau salinan/lab
  terisolasi yang terotorisasi.
- Kontribusi payload, exploit, dan teknik full-spektrum diperbolehkan untuk
  mendukung simulasi yang sah. Kontributor tidak boleh merilis materi yang
  ditujukan untuk menyerang sistem pihak ketiga tanpa otorisasi atau melewati
  kontrol keselamatan SEKIRA.
- Temuan kerentanan pada SEKIRA dilaporkan secara privat melalui
  [SECURITY.md](SECURITY.md).
- Temuan pada sistem target dilaporkan kepada pemilik sistem sesuai perjanjian
  engagement dan praktik coordinated disclosure.

## 6. Pelaporan Masalah Etis

Jika Anda mengetahui penyalahgunaan proyek — termasuk penggunaan terhadap sistem
produksi tanpa otorisasi, kontribusi yang melemahkan kontrol keselamatan, atau
situasi yang berpotensi membahayakan — laporkan secara privat kepada maintainer
melalui
[GitHub Security Advisories](https://github.com/ArsenicStrike/SEKIRA-dev/security/advisories/new).
Jangan membuka issue publik yang memuat detail eksploit atau data sensitif.

## 7. Penegakan

Pelanggaran terhadap kebijakan ini dapat menyebabkan kontribusi ditolak,
partisipasi dibatasi, atau pelaporan kepada pihak berwenang bila diperlukan.
Maintainer berhak menolak perubahan yang bertentangan dengan prinsip
keselamatan, kontrak penggunaan terotorisasi, atau hukum.
