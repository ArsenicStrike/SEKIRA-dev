<!--
Judul PR: <tipe>(<scope>): <ringkasan singkat>
Contoh: feat(mission): tambah state machine mission; fix(frontend): perbaiki resync WS
Tipe: feat, fix, docs, refactor, test, chore, ci, security
-->

## Ringkasan

Jelaskan perubahan ini, alasan, dan dampaknya.

## Issue Terkait

Closes #

## Jenis Perubahan

- [ ] Perbaikan bug
- [ ] Fitur baru
- [ ] Perubahan kontrak/skema/migrasi
- [ ] Perubahan deployment/CI/Dependabot
- [ ] Dokumentasi/ADR/komunitas
- [ ] Perubahan keamanan atau kontrol keselamatan

## Cakupan BE → FE

- [ ] Backend: domain/application/adapters/API/WS
- [ ] Frontend: route/store/UI/klien kontrak
- [ ] Kontrak bersama: `contracts/schemas/sekira.schema.json` + `generated.ts`
- [ ] Migrasi database + uji `upgrade`/`downgrade`
- [ ] Dokumentasi desain/ADR diperbarui dalam perubahan yang sama
- [ ] Tidak menyentuh fitur di luar lingkup PR ini

## Kontrak dan Kompatibilitas

- [ ] Tidak ada perubahan kontrak API/event/WS/skema.
- [ ] Ada perubahan kontrak: tipe TypeScript sudah diregenerasi (`pnpm --dir frontend contracts:generate`) dan di-commit.
- [ ] Ada perubahan kontrak/event/skema: dokumen terkait (`docs/design/data.md`, `api.md`, `architecture.md`, dll.) sudah diperbarui.
- [ ] Ada migrasi: migrasi `upgrade` dan `downgrade` sudah diuji.
- [ ] Ada perubahan breaking: versi kontrak/event dan rencana rollout dijelaskan.

## Bukti Pengujian

- [ ] `make check` lulus di lokal.
- [ ] Test baru/regresi ditambahkan untuk perubahan perilaku.
- [ ] Test kontrak/integrasi yang relevan lulus (PostgreSQL/Redis/Neo4j/Docker/WS reconnect bila terdampak).
- [ ] Bukti tambahan (log ringkas, screenshot UI, atau skenario manual yang sudah diredaksi):

## Checklist Keselamatan SEKIRA

- [ ] Perubahan tidak melemahkan scope deny-by-default, fail-closed verifier, approval manusia, sandbox, audit, atau kill switch.
- [ ] Kapabilitas full-spektrum yang ditambahkan/diubah tetap terikat pada objective, scope, RoE, verifier, approval, sandbox, audit, dan kill switch.
- [ ] Tidak ada perubahan yang memungkinkan eksekusi di luar salinan/lab terotorisasi atau terhadap sistem produksi dengan pengguna nyata.
- [ ] Tidak ada secret, token, kredensial, data dari sistem produksi, atau data pribadi nyata dalam diff/log/fixture.
- [ ] Jika menyentuh keamanan/kontrol keselamatan, dampak dan test-nya dijelaskan.

## Checklist Kontribusi

- [ ] PR dibuat dari branch baru berbasis `main` (bukan commit langsung ke `main`).
- [ ] Saya sudah membaca [CONTRIBUTING.md](../CONTRIBUTING.md), [ETHICS.md](../ETHICS.md), dan [SECURITY.md](../SECURITY.md).
- [ ] Jika ada keputusan arsitektur: ADR ditambahkan menggunakan [template ADR](adr-template.md) dan barisnya ditambahkan di `docs/adr/README.md`.
- [ ] Perubahan sudah sesuai dengan aturan boundary modul (`scripts/check_boundaries.py`).
- [ ] Required check CI sudah lulus dan siap ditinjau.
