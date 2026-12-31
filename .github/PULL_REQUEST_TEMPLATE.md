## Ringkasan

Jelaskan perubahan ini dan alasan singkatnya.

## Issue Terkait

Closes #

## Jenis Perubahan

- [ ] Perbaikan bug
- [ ] Fitur baru
- [ ] Perubahan kontrak/skema/migrasi
- [ ] Perubahan deployment/CI
- [ ] Dokumentasi/ADR
- [ ] Perubahan keamanan atau kontrol keselamatan

## Checklist

- [ ] Saya telah membaca [CONTRIBUTING.md](../CONTRIBUTING.md), [ETHICS.md](../ETHICS.md), dan [SECURITY.md](../SECURITY.md).
- [ ] `make check` lulus di lingkungan lokal.
- [ ] Test ditambahkan/diperbarui untuk perubahan perilaku.
- [ ] Jika kontrak/skema berubah: `pnpm --dir frontend contracts:generate` dijalankan dan hasilnya di-commit; dokumen desain terkait diperbarui dalam PR ini.
- [ ] Jika ada migrasi database: migrasi `upgrade`/`downgrade` diuji.
- [ ] Jika ada keputusan arsitektur: ADR ditambahkan dan barisnya ditambahkan di `docs/adr/README.md`.
- [ ] Tidak ada secret, token, data target nyata, atau data pribadi dalam diff.
- [ ] Perubahan yang menyentuh scope, verifier, approval, sandbox, kill switch, atau audit telah dijelaskan dampaknya.
