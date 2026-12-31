# Feature Slices

Frontend memakai hybrid slicing berdasarkan fitur. Setiap slice memiliki UI,
state turunan, dan pemanggilan API/WS lewat `shared/`; tidak ada `fetch`
langsung dari komponen.

| Slice | Cakupan utama |
| --- | --- |
| `mission/` | Dashboard, Mission Control, Objectives, Budget |
| `graph/` | Living Attack Graph, frontier, path query |
| `terminal/` | Sessions, PTY/tmux, preview output, grep |
| `findings/` | Findings, Evidence, Reports |
| `approvals/` | Approval queue, scope proposal, step-up re-auth |
| `explorer/` | Data Explorer, lineage, artifact browser |
| `reports/` | Versi laporan dan ekspor |
| `operations/` | Kill switch, health, model/tools, logs/events |

Slice dibuat saat fiturnya mulai diimplementasikan; jangan menaruh logika
domain server di frontend. Semua tipe kontrak berasal dari
`shared/contracts/generated.ts`.
