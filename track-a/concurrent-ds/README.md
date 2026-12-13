# Project 7 (A4): Concurrent Data Structures and Memory Coherence

A concurrent hash table (separate chaining, `find` / `insert` / `erase` on uint64 keys and values)
with a coarse-grained baseline (one global `std::mutex`, or one global `std::shared_mutex`) and lock
striping (256 padded `std::mutex`, spinlock or `std::shared_mutex` stripes), on an Intel Core Ultra 7
255U (Linux 6.17, g++ 13.3, glibc pthreads). Everything is in `src/cht.cpp`; the invariants, lock
ordering and memory-safety argument are documented at the top of that file.

| Exp | Topic | Plots |
|---|---|---|
| 1 | Randomized stress tests against sequential references; ThreadSanitizer on correct and buggy variants | (tables) |
| 2 | Throughput, speedup + Amdahl, dataset size (10^4-10^6), p50/p99 latency: 5 strategies x 4 workloads x 1/2/4/6 threads | 2a-2d |
| 3 | Stripe-count sweep (1-4096) per lock type; Zipf(0.99) key skew | 3a, 3b |
| 4 | False sharing: padded vs packed counters (SMT siblings vs cores); packed stripe locks and a global size counter inside the table | 4a, 4b |
| 5 | AI-resilience checkpoint: check-then-act insert-if-absent (a race TSan cannot see) | 5a |

Hardware counters (LLC misses, cycles, coherence events) are unavailable: `perf_event_paranoid = 4`
and no root. Coherence costs are measured directly instead (4a), and analysed through controlled
layout and placement changes. ThreadSanitizer runs under `setarch -R` (this kernel's mmap
randomization otherwise breaks its shadow-memory layout); Valgrind/Helgrind is not installed.

```
src/        cht.cpp (table, locks, benchmark, stress tests, false-sharing microbenchmark)
scripts/    build.sh (bench + TSan builds), lib.sh, collect_env.sh, run_*.sh, run_all.sh, analyze_*.py, cd_style.py
results/raw/        raw CSVs (one row per run; trial, AC state, battery, timestamp), TSan logs, environment, run log
results/processed/  summaries used in the report
results/plots/      plots + MANIFEST.md
report/     methodology_and_results.md, ACS Report 7 (PDF + DOCX), source/ (report text + build script)
```

`results/raw/superseded/` holds the first scaling campaign, replaced after a benchmark fix (see the
README there and the report's "A Benchmark Bug" section); the analysis does not read it.

Reproduce (about 25 minutes; refuses to overwrite existing raw files):

```bash
cd scripts && ./run_all.sh && ../../../.venv/bin/python analyze_all.py
```
