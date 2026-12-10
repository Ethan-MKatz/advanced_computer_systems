# Project 4 (A1): Advanced OS and CPU Feature Exploration: Methodology, Results, Limitations

**Mechanisms studied:** (1) SMT (simultaneous multithreading) interference and (2) transparent
huge pages (THP). **Interaction:** SMT × huge pages, i.e. whether a hyperthread sibling's
address-translation pressure slows a victim, and whether 2 MiB pages protect it.

Each section separates what was **measured** (timers, kernel statistics, sysfs/procfs values),
what was **derived** (ratios, differences) and what is **interpretation**. Numbers are medians
of 5 trials unless stated otherwise. Whiskers are interquartile ranges (IQR) unless a plot says
otherwise.

## 1. Environment (recorded in `results/raw/environment_*.txt`, before and after the runs)

| Item | Value |
|---|---|
| Machine / CPU | ThinkPad X1 Carbon Gen 13, Intel Core Ultra 7 255U (hybrid), 14 logical CPUs |
| SMT topology (sysfs `thread_siblings_list`) | CPUs 0–1 = P-core 0, CPUs 2–3 = P-core 1 (2 threads each); E-cores 4–11 and LP E-cores 12–13 have no SMT. `smt/control = on` |
| Caches (sysfs) | P-core: L1D 48 KiB and L2 2 MiB **per core, shared by both SMT threads**; L3 12 MiB shared by CPUs 0–11 |
| NUMA | one node (so the NUMA options in the feature menu do not apply on this machine) |
| CPUs allowed to this shell | 0–3, 12, 13 (inherited mask; not changed) |
| Roles | victim CPU 0; SMT sibling CPU 1; other P-core CPU 2 (control); monitor thread CPU 13. The run scripts compute sibling and other-core CPUs from sysfs (`scripts/lib.sh`); nothing is assumed from CPU numbering |
| OS / kernel / compiler | Ubuntu 24.04, Linux 6.17.0-1033-oem, g++ 13.3.0, `-std=c++17 -O2 -march=native -Wall -Wextra` |
| THP | `enabled = madvise`, `defrag = madvise`, `khugepaged/defrag = 1`; unprivileged `madvise(MADV_HUGEPAGE / MADV_NOHUGEPAGE)` per buffer |
| Frequency / power | intel_pstate, governor `powersave`, EPP `power`, platform profile `low-power`, turbo allowed. **On battery for every run** (44 % → 41 %, `ac_online = 0` in all 695 pair rows). Busy P-core clock ≈ 1.9 GHz. Nothing was changed |
| Background load | load average 5.6–6.6 during the campaign (desktop session, editor, security agent); median victim involuntary context switches ≈ 9/s solo and ≈ 40/s with a co-runner (`victim_nivcsw`, recorded per row) |
| Hardware counters | **Unavailable.** `perf_event_paranoid = 4`, no sudo, and no `perf` build for this kernel. `build/counter_probe` gets EACCES for hardware, cache, TLB and software events (`results/raw/counter_probe.csv`) |

**OS statistics used instead of counters:** minor page faults and involuntary context switches
(`getrusage`, per thread with `RUSAGE_THREAD`), `AnonHugePages` and `Rss`
(`/proc/self/smaps_rollup`), the CPU each thread ran on (`sched_getcpu`), and core frequency
(`scaling_cur_freq`, sampled every 10 ms from CPU 13).

## 2. Benchmarks

**`src/smt_pair.cpp`** (experiments 1, 2a, 3, 4). A *victim* thread does a fixed amount of work
on the victim CPU and is timed. An optional *aggressor* thread runs continuously on a chosen
CPU, or unpinned. A start barrier makes the aggressor warm (150 ms) and running before the
victim's timer starts. The aggressor counts the work it completes inside the victim's timed
window, so both sides' throughput is known for the same interval. The main thread sits on CPU 13
and samples the frequencies. Kernels are the same code in either role:

| Kernel | What it stresses | Unit |
|---|---|---|
| `alu` | 8 independent integer add/xor/shift chains kept in registers (no memory, no SIMD) | iteration |
| `chase:P:L:thp` | dependent pointer chase; L random lines in each of P 4 KiB slots, one random cycle. L = 64 → dense chase over P × 4 KiB; L = 1 → one line per page (translation-heavy, cache-light) | load |
| `stream:KiB:thp` | sequential read of one word per 64 B line, wrapping; independent and prefetchable | line |

Each buffer is mapped 2 MiB-aligned with `MADV_HUGEPAGE` or `MADV_NOHUGEPAGE` and touched
before timing. The growth in the process's `AnonHugePages` while each buffer is created is
recorded (`victim_huge_KiB`, `agg_huge_KiB`). That is measured evidence of the page size each
run actually got.

**`src/thp_tradeoff.cpp`** (experiments 2b, 2c). A fresh region is first-touched with one
write every *stride*. **Every touch is timed separately**, so page-fault cost shows up as a
latency distribution. The program also records the fault count, Rss growth and AnonHugePages
growth.

## 3. Hypotheses, design, results

### Mechanism 1: SMT interference (experiment 1; plots 1a, 1b, 1c)

- **Question.** What does sharing a physical core with another hardware thread cost a victim?
  Which shared resource is responsible: execution ports, L1D, L2, or memory-level
  parallelism?
- **Hypotheses.**
  - An ALU-bound victim slows down when the sibling also issues ALU work, because the two threads
    compete for ports.
  - A cache-resident victim slows down when the sibling's footprint pushes the shared L1D/L2 past
    capacity.
  - The same aggressors on *another* P-core do almost nothing, because only L3, DRAM and power
    are shared there.
  - Two latency-bound threads gain the most from SMT. Two throughput-bound threads gain the least.
- **Design.**
  - 5 victims: ALU; dense chase over 16 KiB (L1D-resident), over 1 MiB (L2-resident) and over
    64 MiB (DRAM); a 256 MiB stream.
  - 5 aggressors: ALU; streams over 16 KiB, 1 MiB and 256 MiB; a 64 MiB chase.
  - Each aggressor runs on the SMT sibling (CPU 1) or on the other P-core (CPU 2), plus a solo
    baseline: 55 configurations × 5 trials.
  - Trials are the outer loop and configurations are interleaved within each trial.
  - Every memory buffer uses THP (backing verified in all 420 THP buffers), so this experiment
    measures cache and port sharing, not translation.
- **Controlled variables.**
  - Victim pinned to CPU 0, with a migration check (`victim_cpu_seen`).
  - Fixed work per victim, about 0.3–0.7 s.
  - Same seeds per trial.
  - Same binary and flags for every configuration.
  - Page size verified per buffer.
- **Measured metrics.**
  - Victim ns per unit.
  - Aggressor ns per unit over the same window.
  - Victim and aggressor frequency.
  - Context switches.
- **Expected failure modes.**
  1. The second active thread changes core or package frequency, so a slowdown is attributed to
     SMT when DVFS caused it.
  2. The aggressor is not actually on the sibling.
  3. The aggressor is not running for the whole timed window.

  The other-core control, frequency sampling, `agg_cpus` and the barrier address these in turn.

**Measured (plot 1a, slowdown vs solo; sibling | other core):**

| Victim (solo) | ALU aggr. | stream 16 KiB | stream 1 MiB | stream 256 MiB | chase 64 MiB |
|---|---|---|---|---|---|
| ALU (3.3 ns/iter) | **1.78** \| 1.02 | 1.72 \| 0.99 | 1.77 \| 1.10 | **2.85** \| 1.07 | 1.18 \| 1.10 |
| chase 16 KiB (2.8 ns) | 1.22 \| 1.01 | 0.99 \| 1.01 | **3.24** \| 1.01 | 1.40 \| 1.01 | **3.13** \| 1.03 |
| chase 1 MiB (9.5 ns) | 1.09 \| 0.97 | 0.92 \| 0.95 | 1.17 \| 0.96 | **4.67** \| 1.00 | **3.81** \| 1.00 |
| chase 64 MiB (339 ns) | 0.93 \| 0.98 | 0.82 \| 0.97 | 0.82 \| 0.97 | 0.96 \| 1.07 | 1.05 \| 1.14 |
| stream 256 MiB (5.4 ns) | 1.08 \| 1.00 | 0.94 \| 1.04 | 1.16 \| 1.04 | **2.36** \| 1.50 | 1.38 \| 1.01 |

**Derived (plot 1c, SMT yield = (victim rate + aggressor rate) ÷ solo rate for two copies of
one kernel):**

| Kernel | Two threads on SMT siblings | Two threads on two P-cores |
|---|---|---|
| ALU | 1.13× | 1.96× |
| chase 64 MiB | 1.90× | 1.73× |
| stream 256 MiB | 0.95× | 1.31× |

**Interpretation.**

- **The other-core control stays within 0.95–1.14×, except stream-vs-stream at 1.50×.** That
  pair competes for DRAM bandwidth wherever it runs. Almost everything else in the sibling
  column is therefore attributable to sharing a core.
- **Ports.** An ALU victim loses about 43 % of its throughput (1.72–1.78×) to *any* sibling that
  keeps issuing instructions, even one with only a 16 KiB stream. The kernel already fills most
  integer ports, so the pair gains only 13 % in total (yield 1.13×).
- **The ALU victim's worst case is a DRAM-streaming sibling (2.85×).** It barely executes
  instructions, but it keeps many loads in flight. *Interpretation (no counters to confirm):*
  the stalled thread's waiting µops and outstanding misses occupy shared scheduler and
  load-buffer resources, which starves the ALU thread.
- **L1D.** A 16 KiB chase is unaffected by a 16 KiB sibling stream: 32 KiB total, under the
  48 KiB L1D. It slows down 3.1–3.2× when the sibling streams 1 MiB or chases 64 MiB through
  the same L1D. The ~9 ns/load it then takes matches the solo L2-resident chase (9.5 ns), which
  is consistent with the victim's lines being evicted to L2.
- **L2.** A 1 MiB chase is barely affected by a 1 MiB sibling stream (1.17×). The two footprints
  together just fit the 2 MiB L2. It slows down 3.8–4.7× when the sibling sweeps 64–256 MiB
  through the shared L2. No other-core aggressor affects it, because its data lives in the
  private L2.
- **Memory-level parallelism.** Two DRAM chases on one core deliver 1.90× the throughput of one,
  slightly more than on two cores (1.73×). Each chase leaves the core idle while it waits, which
  is exactly the slack SMT fills. Two streams on one core are *worse* than one (0.95×), because
  they already saturate the core's miss-handling and prefetch capacity.
- **The DRAM-chase victim runs *faster* with a sibling (0.82–0.96×).** This is the frequency
  confound, covered in experiment 4.

### Mechanism 2: transparent huge pages (experiment 2; plots 2a, 2b, 2c)

- **Question.** How much address-translation time do 2 MiB pages remove, as a function of the
  address span touched? What do they cost?
- **Hypotheses.**
  - With 4 KiB pages, time per load steps up once the number of pages exceeds the L1 dTLB reach,
    and again past the STLB reach, while the data stays cache-resident. THP removes those steps.
  - In exchange, each THP fault costs about 512× a 4 KiB fault, since it zeroes 2 MiB instead of
    4 KiB, and sparsely used memory is inflated to 2 MiB granularity.
- **Design.**
  - **2a:** one random line per 4 KiB slot, 16 to 65 536 slots (span 64 KiB to 256 MiB, data
    1 KiB to 4 MiB), 4 KiB pages vs THP, solo on CPU 0, 10 M loads, 5 trials. Data and access
    order are identical for both page sizes, so the difference measures translation only.
  - **2b:** dense first touch (one write per 4 KiB) of 8, 32, 128 and 512 MiB, 5 trials.
  - **2c:** sparse touch of a 512 MiB region with strides from 4 KiB to 2 MiB, 3 trials.
- **Measured metrics.**
  - ns per load.
  - Per-touch latency percentiles.
  - Total touch time.
  - Minor faults.
  - Rss and AnonHugePages growth.
- **Expected failure modes.**
  1. THP is best-effort, so a "THP" run may silently get 4 KiB pages.
  2. Large spans also leave the caches, mixing translation and data misses.
  3. Memory-stall downclocking at large spans.

  For (1), every row was checked: `victim_huge_KiB` equals the full 2 MiB-rounded span in all 65
  THP rows of 2a and is 0 in all 4 KiB rows. For 2b/2c, AnonHugePages growth equals the region
  size in all 38 THP rows. Across experiments 1–3, all 815 THP buffers were fully backed, no
  4 KiB buffer got huge pages, and no victim migrated.

**Measured (2a):**

- **Up to 64 slots (256 KiB span), both page sizes take 2.7–2.8 ns.**
- **At 128 slots (512 KiB span), the 4 KiB time jumps to 6.7 ns while THP stays at 2.7 ns
  (2.45×).** The data is only 8 KiB, so this step is translation.
- **From 512 KiB to 128 MiB spans, the 4 KiB / THP ratio stays at 1.5–2.75×.** The absolute
  translation cost grows from 4 ns to 27 ns per load.
- **The THP curve itself steps up at 4 MiB span (3.6 → 8.2 ns).** That point has 1024 lines =
  64 KiB of data, which exceeds the 48 KiB L1D. It is a data-cache step, not translation.
- **At 256 MiB (data 4 MiB > L2) the run is no longer translation-only.** Both sizes slow
  sharply (351 vs 140 ns), and the core clock fell to 0.66–0.88 GHz, so this point mixes in DRAM
  and DVFS.
- *Interpretation:* the 4 KiB step between 64 and 128 pages is consistent with a 64-entry-class
  L1 dTLB. The gradual rise from 2 MiB to 32 MiB of span is consistent with STLB misses whose
  page walks hit in cache. TLB sizes are published values for this core family, not measured
  here.

**Measured (2b, dense first touch):**

| Size | 4 KiB pages: time, faults | THP: time, faults |
|---|---|---|
| 8 MiB | 4.6 ms, 2048 | 1.5 ms, 4 |
| 512 MiB | 316 ms, 131 072 | 94 ms, 256 |

- **THP finishes about 3.4× sooner with 512× fewer faults.**
- **The latency moves into rare long stalls.**
  - Median touch: 1.99 µs with 4 KiB pages vs 0.031 µs with THP (no fault).
  - p99.9: 23 µs vs **345 µs**.
  - 94 ms / 256 faults ≈ 0.37 ms per huge-page fault, i.e. zeroing about 2 MiB at about
    5.7 GB/s.
- **The 4 KiB *maximum* (642 µs) also exceeds the THP maximum (424 µs).** Memory was not tight
  (MemAvailable 14.3–14.5 GiB, recorded per row). This single worst touch is most likely a
  preemption or other kernel work during the loop; the cause is not measured.

**Measured (2c, sparse use of 512 MiB):**

- **Resident memory.** With THP, the full 512 MiB becomes resident at every stride, because every
  2 MiB extent is backed and zeroed. With 4 KiB pages, Rss shrinks in proportion to the stride:
  512 MiB → 1 MiB at a 2 MiB stride, a **512× bloat** for THP.
- **Time.** At a 4 KiB stride THP is faster (94 vs 326 ms). From a 16 KiB stride on, 4 KiB pages
  win (76 vs 90 ms). At a 2 MiB stride the difference is 1.0 vs 90.6 ms.
- *Interpretation:* THP pays off for memory that is used densely and for long enough to amortise
  ~0.37 ms per 2 MiB. It is a bad trade for sparse or short-lived allocations, and for
  latency-sensitive code that cannot absorb sub-millisecond fault stalls.

### Interaction: SMT × huge pages (experiment 3; plots 3a, 3b)

- **Question.** The SMT siblings share the core's TLBs and page-walk hardware. Can a sibling's
  translation pressure alone slow a victim? Does putting the victim on huge pages remove that
  sensitivity?
- **Hypotheses.**
  - A 4 KiB-page victim whose page count fits the shared STLB by itself, but not together with
    a translation-heavy sibling, slows down. The effect peaks where the victim's own working set
    sits near STLB reach.
  - A THP victim, which needs only 1–16 translations, is unaffected.
  - The same aggressor on the other P-core does nothing.
- **Design: the key control.**
  - The victim always touches 8192 lines (512 KiB of data, which fits L2). Its span varies from
    128 to 8192 page slots (512 KiB to 32 MiB), with 4 KiB pages or THP.
  - The aggressor is a *translation thrasher*: 8192 lines, one per 4 KiB slot over 32 MiB.
  - The thrasher comes in two variants that are **identical except for page size**. The 4 KiB
    variant needs 8192 translations; the THP variant needs 16. Both touch the same 512 KiB of
    lines, so the cache footprint is the same.
  - The difference between the two variants therefore isolates translation interference. It is
    computed per trial (plot 3b).
  - An ALU sibling is a no-memory control. Each aggressor runs on the sibling or on the other
    core: 84 configurations × 5 trials, 30 M victim loads each.
- **Confound noted and accepted.** The THP thrasher runs faster (9 vs 25 ns/load), so it issues
  about 2.8× more loads into the shared L1D/L2. Any cache pollution therefore favours the
  *THP* thrasher hurting more, which makes the measured translation effect conservative.

**Measured (3b, victim time with the 4 KiB thrasher minus with the THP thrasher, as % of the
victim's solo time):**

| Victim span | 512 KiB | 2 MiB | 4 MiB | 8 MiB | 16 MiB | 32 MiB |
|---|---|---|---|---|---|---|
| 4 KiB victim, thrasher on sibling | +10 % | 0 % | +18 % | **+32 %** (14.2 → 19.1 ns) | +7 % | −1 % |
| 4 KiB victim, thrasher on other P-core | +2 % | −1 % | −1 % | −3 % | +2 % | +2 % |
| THP victim, thrasher on sibling | +1 % | +3 % | −3 % | −2 % | +1 % | 0 % |
| THP victim, thrasher on other P-core | +1 % | −3 % | −1 % | 0 % | −4 % | −1 % |

The ALU sibling slows the THP victim by about 15 % at every span (8.9 → 10.2–10.5 ns). That is
port and issue sharing, independent of translation, as in experiment 1.

**Interpretation.**

- **Translation interference is real, SMT-specific and largest near STLB reach.** At an 8 MiB
  span (2048 × 4 KiB pages), the victim's own translations fit by themselves. Adding a sibling
  that inserts 8192 more 4 KiB translations into the same structures evicts them, so the victim
  pays page walks it would not pay alone: +4.7 ns/load, +32 %.
- **At 32 MiB the effect vanishes.** The victim already misses the STLB alone (24.4 ns solo), so
  the sibling has nothing left to take away.
- **The 512 KiB point (+10 %) suggests the L1 dTLB is also shared or partitioned between
  siblings.** The 2 MiB point at 0 % does not fit a simple capacity model and remains open.
- **Huge pages remove the sensitivity entirely.** The THP victim stays within ±3 % next to either
  thrasher, at every span.
- **Practical consequence.** On SMT machines, huge pages protect a co-scheduled workload from
  its neighbour's TLB behaviour, not just speed up the workload itself. The protection is
  strongest for footprints of a few MiB to tens of MiB.

### AI-resilience checkpoint: a plausible but flawed SMT benchmark (experiment 4; plots 4a, 4b)

**The flawed design.** This is the design an AI assistant (and a first draft of this project)
readily proposes:

1. Run the victim alone.
2. Start the same victim with a co-runner, leaving the co-runner to the scheduler or pinning
   the whole process with `taskset -c 0,1`.
3. Report the ratio as "SMT interference".

It looks reasonable and produces clean, low-variance numbers. It has two flaws.

**Flaw 1: the co-runner is not where you think (4a, measured).** The run pins the victim to CPU 0
and leaves the aggressor unpinned (10 trials each). In **20 of 20** runs the scheduler put the
aggressor on CPU 13, a low-power E-core, for 100 % of the window (`agg_cpus = 13:1.000`). The
victim results are then indistinguishable from running alone:

| Case | Alone | Pinned to SMT sibling | Pinned to other P-core | Unpinned |
|---|---|---|---|---|
| ALU victim + ALU co-runner (ns/iter) | 3.31 | 5.89 | 3.37 | 3.35 |
| 4 KiB chase (8 MiB span) + 4 KiB thrasher (ns/load) | 14.66 | 19.14 | 14.56 | 14.61 |

The flawed design concludes "SMT costs nothing". The real sibling penalties are 1.78× and 1.31×.

**Flaw 2: "sibling vs solo" mixes in frequency (4b, measured).** SMT siblings share one core
clock. On this machine, a memory-stalled P-core is downclocked hard:

- **DRAM chase:** the solo DRAM chase ran at **550 MHz**. With a busy ALU sibling, the shared
  core stayed at **1878 MHz**, and the victim got *faster* (339 → 316 ns, slowdown 0.93×).
- **256 MiB stream:** 1544 MHz alone vs 1899 MHz with the sibling busy.

A sibling-vs-solo ratio can therefore show *negative* interference that is really a DVFS effect.

**Corrections applied in experiments 1 and 3.**

1. Pin every thread individually (`pthread_setaffinity_np`) and verify placement at run time
   (`sched_getcpu` → `victim_cpu_seen`, `agg_cpus`).
2. Take the sibling from sysfs `thread_siblings_list`, not from CPU numbering. On many systems the
   sibling of CPU *n* is *n + N/2*, not *n + 1*.
3. Always include the same aggressor on another core of the same type. Report sibling ÷
   other-core (plot 1b) as the SMT-specific effect; this removes the shared L3/DRAM and package
   effects.
4. Record the core frequency during the window, so that DVFS-driven results (the green cells in
   1a) are flagged rather than read as "SMT helps".

A related THP pitfall was guarded against in the same way. `MADV_HUGEPAGE` is only advice, so
every row records how many huge-page KiB were actually obtained.

## 4. Anomalies and limitations

1. **No hardware counters.** Every claim about ports, L1D/L2 eviction, TLB misses and page walks
   is inferred from timing with controlled designs. It is not confirmed by event counts.
2. **Battery, EPP `power`, ~1.9 GHz busy clock.** Memory-bound runs downclocked to
   0.5–0.9 GHz. Absolute numbers would differ on AC power; the ratios and same-window comparisons
   are the robust results.
3. **Background load (load average ≈ 6).** Victims saw about 40 involuntary context switches/s
   with a co-runner, which is below 1 % of run time if each lasts tens of µs. The IQRs are narrow
   (typically < 5 %).
4. **Only one P-core pair could be used for victim + sibling.** The other P-core is the control,
   so there was no second, independent SMT pair.
5. **Two of the four tested cases do not fit a simple model:** the 2 MiB point of the 3b sibling
   curve (0 %) and the 2.85× ALU slowdown from a DRAM-streaming sibling.
6. **TLB sizes on plots 2a/3a are published references, not measurements.**
7. **Single machine, single session (2026-12-10).** 5 trials (3 for 2c, 10 for the unpinned
   runs). Whiskers show run-to-run spread, not confidence intervals.

## 5. Reproduction

```bash
cd os-cpu-features/scripts
./run_all.sh                            # build, env record, experiments 1-4 (~11 min), env record
../../.venv/bin/python analyze_all.py   # processed summaries + 10 plots
```

Per experiment: `run_1_smt.sh`, `run_2a_thp_reach.sh`, `run_2b_thp_tradeoff.sh`,
`run_3_interaction.sh`, `run_4_pitfall.sh`; analysis: `analyze_<n>_*.py`. The scripts refuse to
overwrite existing raw CSVs, so move a raw CSV aside before re-running its experiment. Single
runs can be smoke-tested directly, for example:

```bash
../build/smt_pair alu alu 0 1 100 1                       # ALU victim, ALU on the sibling
../build/smt_pair chase:2048:4:0 chase:8192:1:0 0 1 30 1  # translation interference
taskset -c 0 ../build/thp_tradeoff 512 1 4                # THP first-touch cost
```

## 6. AI-use disclosure

Claude (Anthropic, via Claude Code) assisted throughout. It probed the machine's capabilities
(SMT topology, THP mode, counter access, NUMA), chose the two mechanisms and the interaction
within those constraints, and wrote the benchmarks (`smt_pair`, `thp_tradeoff`, `common.hpp`;
`counter_probe` reused from project 2). It also wrote the run, analysis and plotting scripts,
ran the smoke tests and the measurement campaign, and drafted this document.

All numbers come from the raw CSVs in `results/raw/` via the analysis scripts; none were typed
in by hand. The AI-resilience checkpoint documents a design an assistant plausibly proposes. The
flawed variant was actually run (experiment 4) to show its failure, rather than only argued
about. Interpretations are marked as such and should be reviewed by the student before
submission.
