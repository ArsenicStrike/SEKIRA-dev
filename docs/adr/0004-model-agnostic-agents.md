# 0004 — Multi-Agent Berbasis Peran, Model-Agnostic via LiteLLM

## Konteks

Kualitas dan biaya model berubah cepat. SEKIRA membutuhkan beberapa kemampuan
(perencanaan, kritik/refleksi, ekstraksi, penulisan laporan) tanpa mengikat
arsitektur pada satu vendor atau model.

## Keputusan

- Agen didefinisikan sebagai **peran** dengan kontrak input/output
  terstruktur (Commander, Planner, Searcher/Critic, Operator, Verifier,
  Analyst, Reporter), bukan persona chatbot bebas.
- Semua panggilan model melalui **LiteLLM** dengan routing per peran;
  model yang dipakai dicatat per panggilan/mission.
- Komunikasi antar peran melalui **blackboard** (Mission State + event),
  dengan satu penulis per field; tidak ada percakapan bebas tanpa batas.
- Planner/reflector tidak memiliki akses tool; eksekusi hanya lewat broker
  setelah verifier.
- Bila model gagal, tersedia fallback simbolik/template; model bukan satu-
  satunya jalur kritis keselamatan.

## Konsekuensi

**Positif:** dapat menukar model/provider, mengukur kontribusi per peran,
menggunakan model murah untuk tugas sederhana, dan mengisolasi prompt
injection dari jalur eksekusi.

**Negatif:** kontrak peran harus dipelihara; routing menambah kompleksitas
konfigurasi; kualitas dapat bervariasi antar model dan harus diuji benchmark.

**Alternatif ditolak:** satu agen monolitik dengan semua tool (sulit diaudit
dan rentan prompt injection); framework multi-agent bebas (sulit dijamin);
vendor lock-in.

**Dampak:** [loops.md](../design/loops.md), [architecture.md](../design/architecture.md),
[engineering.md](../design/engineering.md).
