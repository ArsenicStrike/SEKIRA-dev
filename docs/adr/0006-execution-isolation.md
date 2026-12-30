# 0006 — Eksekusi Hanya lewat Sandbox Docker, tmux, dan Broker

## Konteks

Tool ofensif dan output target tidak tepercaya. Menjalankan perintah di host
control plane atau memberi agent akses langsung ke shell akan memperbesar
risiko sandbox escape, kebocoran secret, dan eksekusi di luar scope.

## Keputusan

- Semua eksekusi melalui **Execution Broker** yang hanya menerima action
  dengan verdict PASS yang valid.
- Tool dijalankan di **Docker sandbox ephemeral** (non-root, capability
  minimal, resource limit) dengan **network egress** hanya ke target dalam
  scope.
- Session interaktif dan persistensi memakai **tmux** yang dikelola Session
  Manager dengan lease/TTL; shell baru dibuat hanya setelah akses
  terverifikasi lewat bukti.
- Browser runner berjalan di sandbox yang sama; redirect/URL di luar scope
  dihentikan.
- Output dan artefak dikumpulkan, di-hash, diredaksi, dan disimpan immutable;
  klaim efek diverifikasi V4.
- Tidak ada host Docker socket, DB internal, atau secret store yang dapat
  diakses dari sandbox.

## Konsekuensi

**Positif:** isolasi eksekusi, audit lengkap, cleanup terkendali, dan batas
jelas antara perencanaan dan aksi.

**Negatif:** latensi provisioning, kompleksitas manajemen session/lease, dan
kebutuhan host terdedikasi.

**Alternatif ditolak:** eksekusi langsung di host (risiko tinggi); sesi SSH
ad hoc tanpa broker (tidak dapat diaudit/dibatasi); mengandalkan prompt untuk
mencegah perintah berbahaya.

**Dampak:** [execution.md](../design/execution.md),
[security.md](../design/security.md).
