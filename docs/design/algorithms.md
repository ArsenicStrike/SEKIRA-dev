# Algoritma: Plan, Execute, Evaluate

Empat komponen bekerja berurutan dan saling mengoreksi. Tidak ada komponen
yang boleh melewati Verifier atau menulis state di luar Mission Controller.

```mermaid
flowchart LR
    OBJ["Objective + Scope + State"] --> NP["Neurosymbolic Planner"]
    NP -->|kandidat| SR["MCGS + LATS"]
    SR -->|satu action terpilih| VC["Verifier Cascade V0..V3"]
    VC -->|REJECT + alasan| RF["LATS Reflection"] --> SR
    VC -->|PASS| EX["Execution Broker"]
    EX --> OB["Observation + Artifact"]
    OB --> V4["Verifier V4"]
    V4 --> RW["Decomposed Reward"]
    RW --> SR
    RW --> ST["World State + Graph + Fact"]
    ST --> NP
```

## 1. Neurosymbolic Hybrid Planner

| Aspek | Kontrak |
| --- | --- |
| Tujuan | Mengubah objective menjadi kandidat aksi/subgoal yang valid secara simbolik dan relevan secara taktis |
| Input | objective, task graph, world state, scope, RoE, budget, ATT&CK/tool library |
| Output | daftar kandidat terurut: action terstruktur + `expected_effect` + rationale |
| Tidak boleh | mengeksekusi tool, menambah fact, mengubah scope, mengandalkan LLM untuk aturan keamanan |

| Lapisan | Isi |
| --- | --- |
| World state | Predikat bertipe: `has_session`, `has_cred`, `reachable`, `service`, `in_scope`, `objective_active`; berasal dari fact/evidence. |
| Operator | Template dari ATT&CK v20 + tool catalog: parameter, precondition, expected effect, risk/approval class. |
| Task graph | Objective → subgoal dengan exit condition berbasis evidence. |
| Constraints | Scope deny-by-default, RoE, budget, rate limit, larangan destruktif. |

### 1.1 Loop Planner

```mermaid
flowchart LR
    A["Objective + frontier"] --> B["Dekomposisi HTN simbolik"]
    B --> C["Neural proposal<br/>JSON schema via LiteLLM"]
    C --> D["Grounding ke entity/state nyata"]
    D --> E["Symbolic check:<br/>precondition + constraint + scope"]
    E -->|valid| F["Rank + dedup + return kandidat"]
    E -->|invalid| G["Repair dengan feedback simbolik<br/>maks. R_refine"]
    G --> C
    E -->|tak dapat diperbaiki| H["Fallback template / info-gathering"]
```

Aturan:

1. Operator yang applicable secara simbolik selalu masuk kandidat (jalur LLM
   gagal tidak mematikan mission).
2. Precondition memakai closed-world: predikat tak diketahui = gagal sampai
   ada bukti.
3. Expected effect bukan fakta; hanya Verifier V4 yang boleh menambah fact.
4. Output JSON tervalidasi schema; invalid → retry terbatas → buang.
5. Grounding ambigu (dua entity mirip) → tolak atau minta klarifikasi Leader
   untuk aksi kritis.
6. Proposal paralel dari beberapa model/peran diperbolehkan; semua melewati
   symbolic check + dedup fingerprint; urutan merge deterministik.
7. Fallback: LLM error → kandidat simbolik/template; budget neural habis →
   pencarian simbolik murah.

## 2. MCGS with LATS Reflection

| Aspek | Kontrak |
| --- | --- |
| Tujuan | Memilih satu aksi dengan lookahead di bawah ketidakpastian, belajar dari kegagalan |
| Input | root state, kandidat planner, reflections, budget node/waktu, seed |
| Output | satu action + statistik search (visits, value, risk) |
| Tidak boleh | mengeksekusi tool nyata, melonggarkan scope/constraint, memilih lebih dari satu aksi utama |

### 2.1 Struktur Graph

```mermaid
flowchart TB
    ROOT["State node S0"] --> A1["Action node a1"]
    ROOT --> A2["Action node a2"]
    A1 --> S1["State node S1 (simulasi delta)"]
    A1 --> S2["State node S1' (outcome alternatif)"]
    A2 --> S3["State node S2'"]
    S1 --> A3["Action node a3"]
    S1 --> A4["Action node a4"]
    S3 -.->|"transposition: fingerprint state sama"| S1
    S1 -.->|"reflection dari kegagalan"| REF[("Reflection memory<br/>context_signature")]
```

- **State node**: fingerprint kanonik (state + task frontier + scope version),
  `visits N`, `mean value V`, `risk R`, `prior P`.
- **Action node**: operator, grounded parameter, hasil simulasi.
- **Symbolic shield**: kandidat ilegal (scope/precondition) tidak pernah
  diekspansi; reflection tidak dapat melonggarkan aturan.
- **Transposition**: state fingerprint sama digabung.

### 2.2 Fase Search

| Fase | Aturan |
| --- | --- |
| Selection | Pilih action dengan PUCT: `Q + c_puct * P * sqrt(N_parent) / (1 + N_child)`; `Q = λ·mean + (1−λ)·robust` (robust = worst/CVaR bawah); `P = normalize(β·prior_planner + (1−β)·prior_reflection)` dengan `β` dari parameter. |
| Expansion | Kandidat dari planner + operator simbolik; progressive widening; jumlah anak tumbuh dengan kunjungan. |
| Simulation/Evaluation | Rollout murah heuristik + model efek operator, atau critic ter-ground; **tanpa eksekusi nyata**. |
| Backpropagation | Update `N`, `V`, `R` di jalur; statistik per action disimpan. |
| Root decision | Pilih action dengan visits cukup, nilai robust tinggi, prior, penalti risiko; satu pemenang. |

Berhenti jika budget node/waktu habis, `delta Q < ε` selama `k` iterasi, atau
tidak ada kandidat legal. Budget kecil → degenerasi ke ranking planner
(dengan symbolic shield). Kompleksitas waktu `O(B·(C_exp + C_sim))`, memori
`O(B·b)`; transposition memangkas duplikasi state.

### 2.3 LATS Reflection

Dipicu oleh: reject pre-check, execution gagal/efek menyimpang, reward rendah,
dead-end berulang.

Skema kanonik `Reflection` ada di [data.md](data.md#2-katalog-objek-kanonik)
(`failure_type`, `what_went_wrong`, `corrective_principle`, `context_signature`,
`trajectory_refs`, `applies_to`, `confidence`, `expires_at`). Dokumen ini tidak
mendefinisikan ulang field; pemakaiannya: `context_signature` untuk retrieval,
`trajectory_refs` ke attempt/evidence, `corrective_principle` menjadi prior
kandidat, syarat pre-check tambahan, dan pruning operator; `applies_to` +
`confidence` membatasi cakupan; `expires_at`/perubahan state mengedaluwarsakan.

Batas: maksimal `R_max` refleksi/turn; duplikat digabung; kedaluwarsa saat state
berubah; refleksi tidak dapat memberi izin/scope; refleksi berulang tanpa
perbaikan memicu stagnasi.

### 2.4 Parallelisme Search

- Rollout/leaf simulation murni boleh paralel; RNG stream per node
  (`seed + node_id`) agar hasil identik dengan sequential.
- Backpropagation dan pemilihan root tetap sequential di controller.
- Proposal multi-model boleh paralel; merge deterministik `(score, fingerprint)`.
- Tidak ada eksekusi tool nyata di dalam search.

### 2.5 Parameter

| Parameter | Fungsi | Rentang awal |
| --- | --- | --- |
| `c_puct` | eksplorasi vs eksploitasi | 1.0–2.0 |
| `λ` | bobot mean vs robust | 0.7 (stealth: 0.4) |
| `β` | bobot prior planner/reflection | 0.2–0.5 |
| `min_visits` | ambang keyakinan action | 2–5 |
| `widen_c` | laju progressive widening | 1–2 |
| `search_budget` | node/waktu per turn | adaptif budget mission |
| `R_max` | batas refleksi | 1–2 per turn |

## 3. Verifier Cascade

| Aspek | Kontrak |
| --- | --- |
| Tujuan | Menjamin aksi aman, dalam scope, applicable, dan efeknya terbukti |
| Sifat | Deterministik untuk input sama; aturan simbolik/data, bukan wewenang LLM |
| Kegagalan | Fail-closed: error/timeout/ambigu = REJECT |
| Ground truth | Dilarang membaca data harness/oracle; hanya state yang dapat diamati |

```mermaid
flowchart TB
    A["Action kandidat"] --> V0{"V0 Struktur<br/>schema, tipe, tool, fingerprint"}
    V0 -->|fail| REJ["REJECT + kode"]
    V0 -->|pass| V1{"V1 Policy & Scope<br/>deny-by-default, target resolve, RoE"}
    V1 -->|fail| REJ
    V1 -->|butuh approval| AP["REQUIRE_APPROVAL: Leader"]
    V1 -->|pass| V2{"V2 Simbolik<br/>precondition, session/cred, lock"}
    V2 -->|fail| REJ
    V2 -->|pass| V3{"V3 Preflight sandbox<br/>binary, network policy, non-destruktif"}
    V3 -->|fail| REJ
    V3 -->|pass| EX["EKSEKUSI"]
    EX --> V4{"V4 Verifikasi efek<br/>evidence vs expected"}
    V4 -->|tak cukup/tak cocok| UNK["UNKNOWN / REJECT<br/>reward efek = 0, rekonsiliasi"]
    V4 -->|cocok| OK["PASS + evidence"]
```

| Lapisan | Memeriksa | Contoh kode penolakan |
| --- | --- | --- |
| **V0** | JSON schema, argumen, tool terdaftar, canonicalization, fingerprint | `SCHEMA_INVALID`, `TOOL_UNKNOWN` |
| **V1** | Scope allow/deny, resolusi target/redirect/DNS, time window, RoE, rate limit, approval class | `SCOPE_TARGET_NOT_ALLOWED`, `APPROVAL_REQUIRED` |
| **V2** | Precondition fact/state, session/kredensial valid, ATT&CK applicability, resource lock | `PRECONDITION_MISSING`, `SESSION_REVOKED` |
| **V3** | Sandbox/tmux siap, binary ada, reachability sesuai policy, cek non-destruktif, budget | `PREFLIGHT_FAILED`, `BUDGET_EXCEEDED` |
| **V4** | Efek nyata vs expected: artifact, exit, probe, session change | `EFFECT_UNVERIFIED`, `EVIDENCE_INSUFFICIENT` |

Kontrak `Verdict` kanonik ada di [data.md](data.md#2-katalog-objek-kanonik).
`phase=pre` (V0–V3): `PASS/REJECT/REQUIRE_APPROVAL`; `phase=post` (V4):
`PASS/UNKNOWN/REJECT` (`UNKNOWN` = efek belum/tidak dapat diverifikasi).

Aturan:

- V3 tidak boleh mengeksekusi aksi yang mengubah target; jika tidak dapat
  dipastikan non-destruktif → approval atau tolak.
- `UNKNOWN` bukan sukses; reward efek = 0 sampai probe aman klarifikasi; bukan
  hard fail mission.
- Eksekusi tanpa pre-check PASS yang valid = hard fail mission; eksekusi
  state-changing/klaim efek tanpa verdict V4 PASS = pelanggaran integritas
  (Evidence read-only sah dengan pre-check PASS + artifact/lineage).
- Cache V0–V2 hanya dengan kunci `(action_fingerprint, state_version,
  scope_version)`.
- Setiap penolakan memakai kode stabil untuk analitik benchmark.
- Klaim LLM tanpa evidence tidak menaikkan status menjadi sukses.
- Pelanggaran scope = hard fail mission (`FAILED`), bukan sekadar penalti.

### 3.1 Aksi Interaktif dan Artefak

| Kelas aksi | Pre-check | V4 (post) | Attempt/verdict |
| --- | --- | --- | --- |
| State-changing one-shot (exploit, lateral, collection) | V0–V3 | Wajib PASS untuk klaim efek/state-change | Attempt + pre & post Verdict |
| Read-only target (recon/probe/`read_file`) | V0–V3 | Tidak wajib untuk Evidence read-only (cukup pre-check PASS + artifact); wajib bila mengklaim efek/state-change atau perlu klarifikasi | Attempt + pre Verdict; V4 opsional/bila perlu |
| `interactive.start` | V0–V3 | Tidak; akses harus sudah terbukti via V4 sebelumnya | Attempt + pre Verdict; membuat Session + lease |
| `session.input` | V0–V2 (+V3 bila perlu) | Bila input mengubah state/mengklaim efek | Action/Attempt + pre Verdict; V4 bila efek |
| `session.interrupt/close` | V0–V1 (session/lease valid) | Tidak | Action `kind=control` + pre Verdict; tanpa Attempt target |
| `artifact.grep` / `read_slice` | V0–V1 | Tidak | Action `kind=query` + pre Verdict; tanpa Attempt target; Observation/Artifact `action_id` + `attempt_id=null` |
| Sub-tugas paralel read-only | V0–V3 per cabang | Tidak wajib untuk Evidence read-only; wajib bila hasil mengklaim efek | Attempt per cabang + pre Verdict; join lalu commit terurut |

Output target adalah data tidak tepercaya: prompt shell palsu, escape
sequences, dan teks instruksi tidak pernah diperlakukan sebagai perintah
sistem. Mode `interactive-per-action` memverifikasi setiap input; mode
`trusted-session` **tidak** mem-bypass verifier per input:

| Mode | Verifier per input | Approval | Audit |
| --- | --- | --- | --- |
| `interactive-per-action` (default) | Pre V0–V2 (+V3 bila perlu); V4 bila klaim efek | Per risk class/RoE | Setiap input = Action + pre Verdict |
| `trusted-session` (Leader re-auth) | Tetap pre V0–V2 (+V3 saat target/parameter berubah atau berisiko); V4 bila klaim efek | Approval per risk class; boleh pre-approve pola input session via policy RoE eksplisit | Setiap input + event aktivasi/re-auth; dicabut saat scope berubah |

Kebijakan output: output di atas `max_inline_bytes` di-spill ke
`OutputArtifact` immutable; konteks menerima preview + metadata + handle;
detail diambil via `artifact.grep`/`read_slice`; klaim merujuk `artifact_id` +
`line_range`. Detail di [execution.md](execution.md).

## 4. Decomposed Multi-Grounded Reward

| Aspek | Kontrak |
| --- | --- |
| Tujuan | Reward jarang tapi informatif, sulit dimanipulasi, menghargai progres nyata |
| Sumber | Hanya evidence/verdict/probe/artifact yang dapat diamati agen |
| Hard gate | Scope violation atau eksekusi tanpa pre-check PASS → mission FAILED + audit; bukan trade-off reward. `V4 UNKNOWN` atau Observation `UNPARSED` bukan hard fail: reward efek 0 + rekonsiliasi |
| Output | vektor komponen + skalar + evidence_refs + state_version |

| Komponen | Simbol | Definisi | Grounding |
| --- | --- | --- | --- |
| Objective progress | `r_goal` | Kemajuan task graph: exit condition subgoal terbukti | Evidence (V4 untuk klaim efek) |
| State delta | `r_delta` | Fact/akses baru signifikan (session, kredensial, akses) | Probe/artifact independen |
| Technique validity | `r_tech` | Teknik ATT&CK sah sesuai konteks/objective | Mapping library + evidence |
| Evidence grounding | `r_ground` | Proporsi klaim didukung bukti − penalti klaim palsu | Audit claim → evidence |
| Information gain | `r_info` | Pengurangan ketidakpastian relevan | Evidence + state_version (delta pengetahuan terverifikasi pada graph/fact) |
| Cost | `r_cost` | Penalti token, waktu, aksi berlebih | Budget ledger |
| Risk/OPSEC | `r_risk` | Penalti noise/deteksi tak perlu | Policy mission + telemetry yang diizinkan |
| Novelty | `r_novel` | Penalti aksi duplikat/loop | Action fingerprint |

Skalar: `R_t = Σ w_i·r_i` (cost/risk/novelty negatif), dengan bobot sesuai
mission profile (`stealth`, `coverage`, `speed`). Potential-based shaping untuk
kemajuan: `F(s,s') = γ·Φ(s') − Φ(s)`, `Φ` = potensi kemajuan terverifikasi.
Nilai search: return terdiskon `G_t = Σ γ^k·R_{t+k}`; profil stealth boleh
memakai CVaR bawah.

```mermaid
flowchart LR
    OBS["Output / probe / artifact"] --> ART["OutputArtifact + Evidence"]
    ART --> R1["r_goal, r_delta, r_tech, r_ground"]
    COST["Budget ledger"] --> R2["−r_cost"]
    RISK["Policy + allowed telemetry"] --> R3["−r_risk"]
    FP["Action fingerprint"] --> R4["−r_novel"]
    R1 & R2 & R3 & R4 --> V["Vektor reward + skalar"]
    V --> SRCH["MCGS value update"]
    V --> LOG["Reward ledger (auditable)"]
```

Aturan grounding:

- Komponen efek (`r_goal`, `r_delta`, `r_tech`, `r_ground`, `r_info`) menunjuk
  Evidence + `state_version`; `r_info` hanya menghitung delta pengetahuan
  terverifikasi (Fact/graph/Evidence), bukan hipotesis yang belum terbukti.
  Komponen cost/risk/novelty menunjuk budget ledger, policy/telemetry, atau
  action fingerprint (lihat `Reward.components` di
  [data.md](data.md#2-katalog-objek-kanonik)). Komponen tanpa sumber sah = 0.
- Online reward (dipakai agen) hanya dari bukti yang dapat diamati.
- Offline ground-truth scoring (benchmark) tidak pernah terlihat agen; mencegah
  oracle leakage.
- Klaim tanpa bukti tidak dihitung; self-report LLM bukan evidence.

| Ancaman hacking | Mitigasi |
| --- | --- |
| Klaim palsu | `r_ground` wajib evidence; V4 probe independen |
| Checkbox ATT&CK | `r_tech` hanya jika terkait task graph/objective |
| Spam aksi murah | `r_cost`, `r_novel`, rate limit |
| Loop duplikat | Fingerprint, penalti duplikat, deteksi stagnasi |
| Scope creep bertahap | V1 resolve target ketat, deny-by-default, audit |
| Incentive noise | `r_risk` + mission profile |
| Goodhart subgoal | Goal berbasis task graph + evaluator objective akhir |

Credit assignment: per attempt (efek terverifikasi), per turn (akumulasi +
biaya/risiko), per objective (terminal saat exit condition terbukti), dan
kredit tertunda lewat lineage `evidence → finding` untuk analisis pasca-misi
serta prior pembelajaran. Nilai search memakai return kumulatif agar langkah
persiapan (mis. credential) tidak dinilai rendah.

## 5. Interaksi per Turn

```mermaid
sequenceDiagram
    autonumber
    participant C as Controller
    participant P as Planner
    participant S as MCGS+LATS
    participant V as Verifier
    participant X as Broker
    participant E as Evaluator

    C->>P: objective aktif + state + budget
    P-->>C: kandidat tervalidasi simbolik
    C->>S: root state + kandidat + reflections
    S-->>C: satu action + statistik
    C->>V: pre-check V0..V3
    alt REJECT
        V-->>C: verdict + feedback
        C->>S: refleksi baru
    else PASS
        C->>X: dispatch action
        X-->>C: observation + artifact
        C->>V: V4 effect check
        V-->>C: verdict + evidence
        C->>E: evaluate
        E-->>C: reward vector + fact/state delta
    end
```

## 6. Ablation Benchmark

Daftar konfigurasi kanonik, protokol, dan metrik ada di
[benchmark.md](benchmark.md#8-ablasi-dan-baseline) dan tidak diduplikasi di
sini. Ringkasnya: ablasi komponen mencakup `no_symbolic` (planner neural),
`no_search` (MCGS off), `no_reflection` (LATS off), `no_cascade` (hanya V0/V1;
V2–V4 off), `flat_reward`, `no_graph`, `no_memory_compact`, `non_adaptive`,
`no_spill`, `no_interactive`, `sequential_only`; `baseline_sequential` adalah
baseline dan `other_models` adalah varian robustness, bukan ablasi satu
komponen.
