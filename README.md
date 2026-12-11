# Advanced Computer Systems Lab

Projects and experimental results for ECSE 4320/6320 Advanced Computer Systems.
All measurements were taken on one machine: a ThinkPad X1 Carbon Gen 13 with an Intel Core
Ultra 7 255U (hybrid P / E / low-power E cores; P-core L1D 48 KiB, L2 2 MiB, shared L3 12 MiB),
a Samsung PM9C1a 1 TB NVMe SSD (PCIe 4.0 x4), Ubuntu 24.04 (Linux 6.17) and g++ 13.3.

Each project keeps source, scripts, raw data, processed data, plots and a methodology document
together, so every plot can be traced back to the measurements that produced it.

## Projects

### 1. SIMD Advantage Profiling: [`simd/`](simd/)
Scalar vs. auto-vectorized (`-O3 -march=native`) performance for elementwise multiply, SAXPY,
dot product and triad: working-set locality, alignment, tail handling, stride, FP32 vs. FP64,
vectorization verification and a roofline analysis.
- Methodology: [simd/report/methodology.md](simd/report/methodology.md)
- Report: `simd/report/ACS Report.pdf`

### 2. Cache and Memory Performance Profiling: [`cache-memory/`](cache-memory/)
Pointer-chasing latency, stride and access-pattern sweeps, read/write mixes, a concurrency
(memory-level parallelism) sweep with Little's Law, working-set latency and bandwidth, timing-based
cache-miss and TLB studies (4 KiB vs. huge pages), and two benchmark pitfalls (cache reuse,
pinning on a hybrid CPU). 16 plots. Hardware counters were unavailable, which is documented.
- Methodology, results and limitations: [cache-memory/report/methodology_and_results.md](cache-memory/report/methodology_and_results.md)
- Plot manifest: [cache-memory/results/plots/MANIFEST.md](cache-memory/results/plots/MANIFEST.md)

### 3. SSD Performance Profiling: [`ssd/`](ssd/)
fio-based QD=1 baselines, block-size and pattern sweeps, read/write mixes, queue-depth and
parallelism sweep with Little's Law, tail latency, working-set and burst-vs-later behaviour, and
a buffered-vs-direct I/O pitfall. 14 plots. All I/O targets a disposable 4 GiB file with direct
I/O; no raw device or partition is ever benchmarked.
- Methodology: [ssd/report/methodology.md](ssd/report/methodology.md)
- Plot manifest: [ssd/results/plots/MANIFEST.md](ssd/results/plots/MANIFEST.md)

### 4. Advanced OS and CPU Feature Exploration (A1): [`os-cpu-features/`](os-cpu-features/)
Two mechanisms plus their interaction: SMT (hyperthread) interference measured against an
other-core control, transparent huge pages (translation reach, fault cost and tail latency,
memory bloat), and SMT × huge pages: a sibling's TLB pressure slows a 4 KiB-page victim by up to
32 %, while a huge-page victim is immune. Includes an AI-resilience checkpoint (unpinned
co-runner, frequency confound). 10 plots; OS statistics replace the unavailable counters.
- Methodology, results and limitations: [os-cpu-features/report/methodology_and_results.md](os-cpu-features/report/methodology_and_results.md)
- Plot manifest: [os-cpu-features/results/plots/MANIFEST.md](os-cpu-features/results/plots/MANIFEST.md)
- Report: `os-cpu-features/report/ACS Report 4_ Advanced OS and CPU Feature Exploration.pdf`

### 5. Dense vs. Sparse Matrix Multiplication (A2): [`spmm/`](spmm/)
Our own dense GEMM (AVX2 6x16 micro-kernel) and CSR/CSC SpMM kernels, each in scalar, SIMD,
multithreaded and SIMD+MT builds, all checked against a double-precision reference. Measures
break-even density (~36-44 %), working-set transitions and tiling, a roofline against measured
FMA peak and triad bandwidth, conversion-cost amortization, and an AI-resilience checkpoint
(column-major B makes "optimized" SpMM 6-17x slower; a static schedule loses 1.5-1.7x on skewed rows).
OpenBLAS is used for performance context only. The optional GPU part was skipped (no discrete GPU).
- Methodology, results and limitations: [spmm/report/methodology_and_results.md](spmm/report/methodology_and_results.md)
- Plot manifest: [spmm/results/plots/MANIFEST.md](spmm/results/plots/MANIFEST.md)
- Report: `spmm/report/ACS Report 5_ Dense vs. Sparse Matrix Multiplication.pdf`

### 6. Approximate Membership Filters (A3): [`membership-filters/`](membership-filters/)
A blocked Bloom filter (baseline), an XOR filter (static) and a cuckoo filter (dynamic, with delete),
all implemented from scratch with bit-packed 1-16-bit fingerprints. Measures bits per entry vs.
achieved FPR (XOR 8.6 bits/key for 0.78%), lookup throughput and p50-p99.9 latency vs. negative
share, cache and huge-page effects (16K-32M keys), cuckoo insert/delete cost and evictions vs. load
factor, read-only thread scaling, and an AI-resilience checkpoint (lost fingerprints on failed
inserts, deleting non-members, double-hashed Bloom bits, 32-bit key universes).
- Methodology, results and limitations: [membership-filters/report/methodology_and_results.md](membership-filters/report/methodology_and_results.md)
- Plot manifest: [membership-filters/results/plots/MANIFEST.md](membership-filters/results/plots/MANIFEST.md)
- Report: `membership-filters/report/ACS Report 6_ Approximate Membership Filters.pdf`

### 7. Concurrent Data Structures and Memory Coherence (A4): [`concurrent-ds/`](concurrent-ds/)
A separate-chaining hash table (find/insert/erase on uint64 keys) with a coarse-grained baseline
(one global mutex or rwlock) and lock striping (256 padded mutex, spinlock or rwlock stripes).
Randomized stress tests against sequential references and ThreadSanitizer; throughput, speedup,
Amdahl and p50/p99 latency for lookup/insert/update/mixed workloads at 10^4-10^6 keys and 1-6
threads; stripe-count and Zipf-skew sweeps; false sharing (padded vs packed counters and stripe
locks, a global size counter); and an AI-resilience checkpoint (check-then-act duplicates that TSan
misses, an unlocked reader that stress tests miss).
- Methodology, results and limitations: [concurrent-ds/report/methodology_and_results.md](concurrent-ds/report/methodology_and_results.md)
- Plot manifest: [concurrent-ds/results/plots/MANIFEST.md](concurrent-ds/results/plots/MANIFEST.md)
- Report: `concurrent-ds/report/ACS Report 7_ Concurrent Data Structures and Memory Coherence.pdf`

## Repository layout

```
<project>/
  src/ or configs/     benchmark source (C++) or fio job files
  scripts/             build, run, parse and plot scripts
  results/raw/         raw measurements (never overwritten by the run scripts of projects 2-3)
  results/processed/   summaries derived from raw data
  results/plots/       figures
  report/              methodology and report material
```

## Reproducing

Python analysis uses the virtual environment in `.venv/` (pandas, NumPy, Matplotlib).

```bash
# Project 1 (SIMD): build scalar and SIMD variants, run, then plot (see simd/report/methodology.md)
# Project 2 (cache-memory): ~25 min of pinned benchmarks
cd cache-memory/scripts && ./build.sh && ./run_all_new.sh && ../../.venv/bin/python analyze_all.py
# Project 3 (SSD): ~80 min of fio runs against ssd/testfile/fio_testfile.bin
cd ssd/scripts && ./run_all.sh
# Project 4 (os-cpu-features): ~11 min of pinned pair benchmarks
cd os-cpu-features/scripts && ./run_all.sh && ../../.venv/bin/python analyze_all.py
# Project 5 (spmm): builds scalar and SIMD binaries, self-tests, then runs all experiments
cd spmm/scripts && ./run_all.sh && ../../.venv/bin/python analyze_all.py
# Project 6 (membership-filters): ~45 min; self-test, then experiments 2-7
cd membership-filters/scripts && ./run_all.sh && ../../.venv/bin/python analyze_all.py
# Project 7 (concurrent-ds): ~25 min; stress tests + TSan, then experiments 2-5
cd concurrent-ds/scripts && ./run_all.sh && ../../.venv/bin/python analyze_all.py
```

## Notes

- Results depend on CPU core type, frequency, power state and background load. Projects 2-7
  record these per run; project 1 did not pin CPUs or record power state (see its methodology).
- Compiled binaries, the Python virtual environment and the SSD test file are git-ignored.
