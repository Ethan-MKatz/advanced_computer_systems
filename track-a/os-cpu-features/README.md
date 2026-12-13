# Project 4 (A1): Advanced OS and CPU Feature Exploration

Two mechanisms and one interaction, measured on an Intel Core Ultra 7 255U (ThinkPad X1 Carbon
Gen 13, Linux 6.17):

| Part | Mechanism | Question |
|---|---|---|
| 1 | **SMT (Hyper-Threading) interference** | What does sharing one physical core with another thread cost, which resource causes it, and how much extra throughput does the second thread deliver? |
| 2 | **Transparent huge pages (THP)** | How much address-translation time do 2 MiB pages save, and what do they cost (fault latency, memory bloat)? |
| 3 | **Interaction: SMT × huge pages** | Does a sibling thread's TLB pressure slow a victim, and do huge pages protect it? |
| 4 | **AI-resilience checkpoint** | A plausible but flawed SMT benchmark (unpinned co-runner, sibling-vs-solo) and its correction |

Hardware performance counters are not available to unprivileged users here
(`perf_event_paranoid = 4`, no `perf` build for this kernel, `perf_event_open` returns EACCES:
`results/raw/counter_probe.csv`). The study therefore uses OS statistics instead: page faults and
context switches (`getrusage`), `AnonHugePages`/`Rss` (`/proc/self/smaps_rollup`), CPU placement
(`sched_getcpu`), and frequency (`scaling_cur_freq`). Its designs separate effects by holding
everything else constant. The main example is the aggressor whose page size changes but whose
cache footprint does not.

```
src/        smt_pair.cpp (victim/aggressor pair benchmark), thp_tradeoff.cpp (fault cost, bloat),
            counter_probe.cpp, common.hpp
scripts/    build.sh, collect_env.sh, lib.sh, run_*.sh (one per experiment), run_all.sh,
            analyze_*.py, analyze_all.py, oc_style.py (shared plot style)
build/      compiled benchmarks (git-ignored)
results/raw/        raw CSVs, environment records, run log, counter probe
results/processed/  per-experiment summaries
results/plots/      plots + MANIFEST.md
report/     methodology_and_results.md, ACS Report 4 (PDF + DOCX), source/ (report text + build script)
```

Reproduce (about 11 min of measurements; refuses to overwrite existing raw files):

```bash
cd scripts && ./run_all.sh && ../../../.venv/bin/python analyze_all.py
```

Details, results and limitations: [report/methodology_and_results.md](report/methodology_and_results.md).
Plot-to-data mapping: [results/plots/MANIFEST.md](results/plots/MANIFEST.md).
