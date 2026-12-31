# Berkontribusi ke SEKIRA

Terima kasih atas minat Anda untuk berkontribusi. Kontribusi yang baik menjaga
SEKIRA tetap dapat diaudit, aman, dan sesuai dengan prinsip desain:
single-writer, deny-by-default, fail-closed, evidence-grounded, transparansi,
dan pengujian yang memadai.

Sebelum berkontribusi, baca:

- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Etika penggunaan dan pengembangan](ETHICS.md)
- [Kebijakan keamanan](SECURITY.md)
- [Panduan dukungan](SUPPORT.md)
- [Dokumentasi desain](docs/README.md) dan [ADR](docs/adr/README.md)

> **Hanya untuk sistem salinan/lab yang terotorisasi.** SEKIRA adalah kerangka
> simulasi adversary full-spektrum (termasuk persistence/backdoor, C2, lateral
> movement, collection, exfiltration, dan impact) untuk riset keamanan dan red
> team yang memiliki izin eksplisit. Gunakan hanya pada salinan, lab, atau
> cyber range terisolasi yang Anda miliki atau miliki otorisasi tertulis —
> **bukan pada sistem produksi yang dipakai pengguna nyata** — dan jangan pernah
> melemahkan kontrol scope, verifier, approval, sandbox, audit, atau kill
> switch.

## Lingkungan Pengembangan

Prasyarat:

- Python 3.12 dengan [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+ dengan `pnpm` 10.34
- Docker Engine dan Docker Compose (untuk stack lokal)

Siapkan lingkungan dan jalankan quality gate:

```bash
make bootstrap
make check
```

Perintah lain yang tersedia:

| Perintah | Kegunaan |
| --- | --- |
| `make dev-backend` | Menjalankan API lokal di `127.0.0.1:8000` |
| `make dev-frontend` | Menjalankan Vite dev server di `127.0.0.1:5173` |
| `make contracts` | Meregenerasi tipe TypeScript dari JSON Schema |
| `make migrate` | Menjalankan migrasi PostgreSQL (butuh `SEKIRA_DATABASE_URL`) |
| `make compose-up` | Menjalankan stack lokal Docker Compose |
| `make build` | Build frontend produksi |

Salin `.env.example` menjadi `.env` untuk pengembangan lokal; jangan pernah
meng-commit secret atau kredensial nyata.

## Struktur Repo dan Batas Modul

```text
backend/sekira/
  app/        composition root dan entrypoint proses
  modules/    vertical slices (domain/application/adapters)
  platform/   shared kernel lintas modul
frontend/src/
  app/        shell aplikasi
  features/   fitur per kemampuan bisnis
  shared/     kontrak, tema, serta klien API/WS bersama
contracts/    JSON Schema dan contoh kontrak bersama
docs/         desain sistem dan ADR
migrations/   migrasi PostgreSQL berversi
deploy/       konfigurasi deployment
```

Aturan penting yang ditegakkan oleh `scripts/check_boundaries.py` dan review:

- `domain/` tidak boleh mengimpor framework, database, atau LLM.
- `application/` tidak boleh mengimpor `adapters/`.
- Modul lain hanya boleh diakses lewat port publik `__init__.py`; internal
  `domain/application/adapters` modul lain dilarang.
- `platform/` tidak boleh mengimpor `modules/` atau `app/`.
- `modules/` tidak boleh mengimpor `app/`.
- Akses data lintas modul melalui port query atau event, bukan query tabel
  langsung.

Detail lengkap ada di
[engineering.md](docs/design/engineering.md#2-repo-monorepo-hybrid-slicing).

## Alur Kontribusi

`main` dilindungi: semua perubahan — termasuk dokumentasi dan perbaikan kecil —
harus masuk melalui **branch baru dan pull request**. Jangan commit atau push
langsung ke `main`.

1. Untuk perubahan non-sepele, buka diskusi di
   [GitHub Discussions](https://github.com/ArsenicStrike/SEKIRA-dev/discussions)
   atau issue terlebih dahulu agar lingkup dan pendekatan dapat didiskusikan.
2. Buat branch baru dari `main` dengan nama deskriptif (misalnya `feat/...`,
   `fix/...`, `docs/...`, atau `chore/...`). Jaga perubahan tetap kecil dan
   terfokus; satu PR sebaiknya berisi satu tujuan.
3. Implementasikan perubahan beserta test yang relevan.
4. Jika mengubah kontrak, skema, atau perilaku yang terdokumentasi, perbarui
   dokumen desain dan kontrak dalam perubahan yang sama.
5. Jalankan `make check` sebelum membuat pull request.
6. Commit ke branch tersebut, push branch ke remote, lalu buka pull request ke
   `main`. Isi [template pull request](.github/PULL_REQUEST_TEMPLATE.md) dengan
   jelas.
7. Semua required check CI harus lulus dan review yang dipersyaratkan harus
   disetujui sebelum merge. Merge ke `main` dilakukan melalui pull request,
   bukan push langsung. Jangan merge PR sendiri tanpa review jika branch
   protection mewajibkan review.

## Standar Koding dan Pengujian

- **Python:** `ruff` untuk lint/format, `mypy` strict untuk `backend/sekira`,
  `pytest` untuk test. Type hint wajib di batas publik; hindari `print`; gunakan
  logger terstruktur dan inject clock/seed agar deterministik.
- **TypeScript:** strict mode, ESLint, Vitest. Komponen tidak memanggil `fetch`
  langsung; gunakan klien di `shared/`. Jangan render data target sebagai HTML
  tanpa sanitasi.
- **Kontrak:** `contracts/schemas/sekira.schema.json` adalah sumber kanonik.
  Setelah mengubahnya, jalankan `pnpm --dir frontend contracts:generate` dan
  commit hasil regenerasi. Jangan mengedit `generated.ts` secara manual.
- **Test wajib:** tambahkan regression test untuk bug, terutama pada verifier,
  scope, approval, kill switch, output spill/grep, dan boundary modul.
- **Keselamatan:** jangan melemahkan fail-closed, deny-by-default, approval
  manusia, audit, atau kill switch tanpa ADR yang disetujui maintainer.
- **Kapabilitas full-spektrum:** kontribusi yang menambah atau memperbaiki
  kapabilitas offensive (termasuk persistence/backdoor, C2, collection, dan
  exfiltration) dipersilakan selama tetap berada dalam kontrak keselamatan dan
  memiliki test yang sesuai.
- **Data sensitif:** jangan menyertakan secret, token, data dari sistem
  produksi, atau data pribadi nyata dalam issue, PR, log, fixture, atau commit.

## Keputusan Arsitektur (ADR)

Keputusan arsitektur yang mahal atau berdampak luas dicatat sebagai ADR:

1. Salin [template ADR](.github/adr-template.md) menjadi
   `docs/adr/NNNN-judul-singkat.md` dengan nomor berikutnya.
2. Isi konteks, keputusan, konsekuensi, alternatif yang ditolak, dan dampak
   terhadap dokumen/kontrak.
3. Tambahkan baris ke tabel di [docs/adr/README.md](docs/adr/README.md) dalam PR
   yang sama.

## Pelaporan Keamanan

Jangan membuka issue publik untuk kerentanan keamanan. Ikuti prosedur di
[SECURITY.md](SECURITY.md).

## Lisensi Kontribusi

Dengan berkontribusi, Anda menyetujui bahwa kontribusi Anda dilisensikan di
bawah [Apache License 2.0](LICENSE), kecuali dinyatakan lain secara tertulis.
