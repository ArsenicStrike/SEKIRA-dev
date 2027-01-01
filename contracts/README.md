# Kontrak Bersama

`contracts/` adalah sumber tunggal untuk skema yang dipakai backend dan
frontend. Skema diturunkan dari [data.md](../docs/design/data.md) dan
[api.md](../docs/design/api.md); jika kontrak berubah, dokumen desain, skema di
sini, dan tipe hasil generate diperbarui dalam perubahan yang sama.

| Artefak | Isi |
| --- | --- |
| `schemas/sekira.schema.json` | JSON Schema Draft 2020-12: enum kanonik, `ObjectEnvelope`, `EventEnvelope`, pesan/command WebSocket, `GraphUpdatedMessage`, `GraphFrontierResponse`, `Action`, `Verdict`, `Reward`, `ScopeRule`, `ScopeResponse`, `ScopeProposalListResponse`, `ScopeDecisionResponse`, `ApprovalListResponse`, `ApprovalDecisionResponse`, `GuidanceListResponse`, `ReauthCheckResponse` |
| `examples/` | Contoh valid untuk contract test backend |
| `frontend/src/shared/contracts/generated.ts` | Tipe TypeScript hasil generate (jangan diedit manual) |

## Aturan Versi

- Breaking change pada event/command/skema = naikkan `version`/`schema_version`
  atau buat definisi baru; pembaca lama mengabaikan field tambahan.
- `EventType` harus sama dengan katalog event kanonik di `data.md`; sinkronisasi
  diperiksa oleh test backend.
- ID mengikuti prefix kanonik di `data.md`; jangan membuat prefix baru tanpa
  memperbarui katalog.

## Perintah

```bash
# regenerasi tipe TypeScript ke frontend
cd frontend && pnpm contracts:generate

# validasi schema + contoh dari backend
cd backend && uv run pytest tests/test_contracts.py
```
