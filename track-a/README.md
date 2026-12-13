# Advanced Computer Systems: Track A Projects (A1-A4)

Track A projects for ECSE 4320/6320 Advanced Computer Systems (projects 4-7 of this repository;
projects 1-3 are in the [repository root](../README.md)). All measurements were taken on the same
machine: a ThinkPad X1 Carbon Gen 13 with an Intel Core Ultra 7 255U (two P-cores with SMT and two
low-power E-cores available; P-core L1D 48 KiB, L2 2 MiB, shared L3 12 MiB), Ubuntu 24.04
(Linux 6.17) and g++ 13.3.

Each project keeps source, scripts, raw data, processed data, plots, a methodology document and the
report PDF together, so every plot can be traced back to the measurements that produced it.

## Projects

### A1 (project 4). Advanced OS and CPU Feature Exploration: [`os-cpu-features/`](os-cpu-features/)
Two mechanisms plus their interaction: SMT (hyperthread) interference measured against an
other-core control, transparent huge pages (translation reach, fault cost and tail latency,
memory bloat), and SMT × huge pages: a sibling's TLB pressure slows a 4 KiB-page victim by up to
32 %, while a huge-page victim is immune. Includes an AI-resilience checkpoint (unpinned
co-runner, frequency confound). 10 plots; OS statistics replace the unavailable counters.
- Methodology, results and limitations: [os-cpu-features/report/methodology_and_results.md](os-cpu-features/report/methodology_and_results.md)
- Plot manifest: [os-cpu-features/results/plots/MANIFEST.md](os-cpu-features/results/plots/MANIFEST.md)
- Report: [ACS Report 4_ Advanced OS and CPU Feature Exploration.pdf](os-cpu-features/report/ACS%20Report%204_%20Advanced%20OS%20and%20CPU%20Feature%20Exploration.pdf)

### A2 (project 5). Dense vs. Sparse Matrix Multiplication: [`spmm/`](spmm/)
Our own dense GEMM (AVX2 6x16 micro-kernel) and CSR/CSC SpMM kernels, each in scalar, SIMD,
multithreaded and SIMD+MT builds, all checked against a double-precision reference. Measures
break-even density (~36-44 %), working-set transitions and tiling, a roofline against measured
FMA peak and triad bandwidth, conversion-cost amortization, and an AI-resilience checkpoint
(column-major B makes "optimized" SpMM 6-17x slower; a static schedule loses 1.5-1.7x on skewed rows).
OpenBLAS is used for performance context only. The optional GPU part was skipped (no discrete GPU).
- Methodology, results and limitations: [spmm/report/methodology_and_results.md](spmm/report/methodology_and_results.md)
- Plot manifest: [spmm/results/plots/MANIFEST.md](spmm/results/plots/MANIFEST.md)
- Report: [ACS Report 5_ Dense vs. Sparse Matrix Multiplication.pdf](spmm/report/ACS%20Report%205_%20Dense%20vs.%20Sparse%20Matrix%20Multiplication.pdf)

### A3 (project 6). Approximate Membership Filters: [`membership-filters/`](membership-filters/)
A blocked Bloom filter (baseline), an XOR filter (static) and a cuckoo filter (dynamic, with delete),
all implemented from scratch with bit-packed 1-16-bit fingerprints. Measures bits per entry vs.
achieved FPR (XOR 8.6 bits/key for 0.78%), lookup throughput and p50-p99.9 latency vs. negative
share, cache and huge-page effects (16K-32M keys), cuckoo insert/delete cost and evictions vs. load
factor, read-only thread scaling, and an AI-resilience checkpoint (lost fingerprints on failed
inserts, deleting non-members, double-hashed Bloom bits, 32-bit key universes).
- Methodology, results and limitations: [membership-filters/report/methodology_and_results.md](membership-filters/report/methodology_and_results.md)
- Plot manifest: [membership-filters/results/plots/MANIFEST.md](membership-filters/results/plots/MANIFEST.md)
- Report: [ACS Report 6_ Approximate Membership Filters.pdf](membership-filters/report/ACS%20Report%206_%20Approximate%20Membership%20Filters.pdf)

### A4 (project 7). Concurrent Data Structures and Memory Coherence: [`concurrent-ds/`](concurrent-ds/)
A separate-chaining hash table (find/insert/erase on uint64 keys) with a coarse-grained baseline
(one global mutex or rwlock) and lock striping (256 padded mutex, spinlock or rwlock stripes).
Randomized stress tests against sequential references and ThreadSanitizer; throughput, speedup,
Amdahl and p50/p99 latency for lookup/insert/update/mixed workloads at 10^4-10^6 keys and 1-6
threads; stripe-count and Zipf-skew sweeps; false sharing (padded vs packed counters and stripe
locks, a global size counter); and an AI-resilience checkpoint (check-then-act duplicates that TSan
misses, an unlocked reader that stress tests miss).
- Methodology, results and limitations: [concurrent-ds/report/methodology_and_results.md](concurrent-ds/report/methodology_and_results.md)
- Plot manifest: [concurrent-ds/results/plots/MANIFEST.md](concurrent-ds/results/plots/MANIFEST.md)
- Report: [ACS Report 7_ Concurrent Data Structures and Memory Coherence.pdf](concurrent-ds/report/ACS%20Report%207_%20Concurrent%20Data%20Structures%20and%20Memory%20Coherence.pdf)

## Project layout

```
<project>/
  src/                 benchmark source (C++)
  scripts/             build, run and analysis scripts
  results/raw/         raw measurements (the run scripts refuse to overwrite them)
  results/processed/   summaries derived from raw data
  results/plots/       figures + MANIFEST.md
  report/              report PDF, methodology_and_results.md, report source
```

## Reproducing

Python analysis uses the virtual environment in the repository root's `.venv/` (pandas, NumPy,
Matplotlib). From this folder:

```bash
# A1 (os-cpu-features): ~11 min of pinned pair benchmarks
cd os-cpu-features/scripts && ./run_all.sh && ../../../.venv/bin/python analyze_all.py
# A2 (spmm): builds scalar and SIMD binaries, self-tests, then runs all experiments
cd spmm/scripts && ./run_all.sh && ../../../.venv/bin/python analyze_all.py
# A3 (membership-filters): ~45 min; self-test, then experiments 2-7
cd membership-filters/scripts && ./run_all.sh && ../../../.venv/bin/python analyze_all.py
# A4 (concurrent-ds): ~25 min; stress tests + TSan, then experiments 2-5
cd concurrent-ds/scripts && ./run_all.sh && ../../../.venv/bin/python analyze_all.py
```

## Notes

- Results depend on CPU core type, frequency, power state and background load. Every raw row
  records the CPU set, frequency and power state (AC or battery) where relevant.
- Hardware performance counters were unavailable on this machine (`perf_event_paranoid = 4`, no
  root); each methodology document says what replaces them.
- Compiled binaries (`build/`) and the Python virtual environment are git-ignored.
