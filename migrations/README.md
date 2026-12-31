# Migrasi PostgreSQL

Migrasi memakai Alembic dan merupakan satu-satunya jalur perubahan skema
PostgreSQL (SSOT). Database tidak boleh diubah manual di luar migrasi.

- Konfigurasi: `alembic.ini` di root, environment membaca `SEKIRA_DATABASE_URL`.
- Revisi: `migrations/versions/`; satu revisi per perubahan skema logis.
- Nama constraint/index eksplisit mengikuti konvensi `pk_`, `fk_`, `uq_`, `ix_`,
  `ck_` agar diff dan rollback stabil.
- Kolom waktu memakai `timestamptz` UTC; ID memakai prefix kanonik di
  `docs/design/data.md` (disimpan sebagai teks) dan unik global.
- Event log/outbox append-only; koreksi adalah record/event baru, bukan update.
- Setiap migrasi harus reversible atau menyertakan alasan eksplisit di docstring
  bila downgrade destruktif.

Perintah:

```bash
make migrate
make migration m="tambah tabel mission"
```
