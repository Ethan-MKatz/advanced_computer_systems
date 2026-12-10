# Project 5 (A2): Dense vs. Sparse Matrix Multiplication: Methodology, Results, Limitations

Numbers are medians of 3 trials (configurations interleaved within each trial) unless stated.
Whiskers on the plots are interquartile ranges. Data comes from the second campaign
(`results/raw/`). The first campaign is kept in `results/raw/superseded_v1/` with a README that
explains why it was replaced.

## 1. Environment (`results/raw/environment_*.txt`)

| Item | Value |
|---|---|
| CPU | Intel Core Ultra 7 255U. CPUs available to this shell: 0–3 (two P-cores × 2 SMT threads; L1D 48 KiB and L2 2 MiB per core, 12 MiB shared L3) and 12–13 (low-power E-cores, no L3). E-cores 4–11 are outside the shell's mask |
| Thread placement | `OMP_PLACES={0},{2},{1},{3},{12},{13}`, `OMP_PROC_BIND=close`: 1 thread = one P-core; 2 = two P-cores; 4 = + their SMT siblings; 6 = + both LP E-cores. Only 2 physical P-cores exist, so "up to physical cores" means 2 |
| OS / compiler | Ubuntu 24.04, Linux 6.17, g++ 13.3, OpenMP (libgomp) |
| Builds (same source) | scalar: `-O3 -march=native -fopenmp -fno-tree-vectorize -fno-tree-slp-vectorize`; SIMD: `-O3 -march=native -fopenmp`. The dense micro-kernel in the SIMD build uses AVX2/FMA intrinsics; all sparse kernels are auto-vectorized along N (`build/vec_report_simd.txt`) |
| Precision / layout | FP32; A M×K, B K×N, C M×N; row-major unless stated |
| Power | **battery** (27 % → 21 %), governor powersave, EPP `power`; `scaling_cur_freq` of CPU 0 ≈ 1.9 GHz under load |
| Background | load average 5.5–6.9 (desktop session) |
| Reference BLAS | NumPy 2 / OpenBLAS 0.3.34, used **only for performance context** (`blas_context.csv`): sgemm 1024³ = 48.3 GFLOP/s with 1 thread, 82.5 GFLOP/s with 4 |
| GPU | Intel iGPU only, no CUDA, so the optional GPU extension was not possible |

## 2. Implementation (`src/spmm.cpp`)

| Kernel | Design |
|---|---|
| `dense` | Tiled GEMM. Threads take 48-row blocks of C (dynamic schedule, no write races). Each block sweeps KB×NB panels of B (default 256×256 = 256 KiB, sized for L2). 6×16 register tile: 12 AVX2 accumulators in the SIMD build; the plain loop in the scalar build |
| `csr` | `C[i,:] += a_ik · B[k,:]` over the row's nonzeros. The inner loop over N is contiguous and vectorizes. Rows are split dynamically (chunks of 16). Optional column-strip width (`--tile`) |
| `csc` | Column k of A scatters `a_ik · B[k,:]` into rows of C. Threads split the N columns into strips, so each thread owns its strip of every C row |
| `csr_static` | `csr` with `schedule(static)` (equal row counts per thread): checkpoint |
| `csr_colB`, `dense_colB` | B stored column-major; each C entry is a dot product (gather for CSR): checkpoint |
| `peak` | 12 independent FMA chains per thread (AVX2 in the SIMD build, scalar FMA in the scalar build) |
| `triad` | `a = b + s·c` over 3 × 256 MiB arrays; 12 B/element (STREAM convention) |

**Sparse matrix generation.** Four structures:
- **uniform:** each entry nonzero with probability d.
- **block:** 8×8 dense blocks present with probability d.
- **powerlaw:** row lengths ∝ 1/(rank+1), heavy rows at random positions.
- **powerlaw_sorted:** the same, with the heaviest rows first.

All four give the same expected nnz at a given density.

**Conversion costs.** Dense→CSR and CSR→CSC conversion are timed in every run. Both are
single-threaded.

**Timing.** Each run does one warm-up product. It then repeats the product until at least 0.3 s
and 3 repetitions have accumulated (cap 2000; dense runs at large n are capped at 4–5
repetitions). It reports the median repetition time.

### Correctness

- **Self-test (`--kernel selftest`).** Every kernel is compared entry by entry against a
  double-precision reference. The cases cover 10 shapes (1×1×1, 5×17×3, 37×61×29, 64³,
  100×33×257, an all-zero matrix, block, power-law, sorted power-law, 300×257×129), threads
  1/2/4, and several tile widths, including tiles that do not divide N. C is pre-filled with
  garbage, so stale data would be caught. **330/330 cases pass in both builds**; the worst
  normalised error is 2.3e-7 against a 1e-5 threshold.
- **Every timed run.** 512 random entries of C are checked against a double reference. The error
  is normalised by Σ_k |a_ik·b_kj|, so cancellation cannot inflate it. The worst error over all
  timed runs is 1.95e-7. A run with error ≥ 1e-4 exits with an error, and the analysis refuses
  such data.

## 3. Experiments, hypotheses, results

### Exp 1: Baselines (plots 1a, 1b)

**Hypothesis.** SIMD helps dense GEMM most, since it is compute-bound with register reuse.
CSR/CSC gain less, since each FMA needs a fresh load of B.

**Measured (1024³, 1 thread):**

| Kernel | Scalar | SIMD | SIMD speedup |
|---|---|---|---|
| dense | 586 ms (3.7 GF/s) | 95.2 ms (22.6 GF/s) | 6.2× |
| CSR 1 % | 8.85 ms (2.5) | 2.67 ms (8.2) | 3.3× |
| CSR 10 % | 86.9 ms (2.5) | 22.9 ms (9.4) | 3.8× |
| CSC 1 % | 8.53 ms (2.5) | 3.03 ms (7.1) | 2.8× |
| CSC 10 % | 85.0 ms (2.5) | 26.4 ms (8.1) | 3.2× |

Dense SIMD reaches 40 % of the measured single-core FMA peak (56.4 GF/s) and 47 % of OpenBLAS
(48.3 GF/s). The remaining gap is expected for an unpacked kernel: no packing of A/B panels, and
strided A loads.

### Exp 2: SIMD vs. threading (plots 2a, 2b)

Speedup vs. scalar on 1 thread:

| | SIMD only | threads only (2 / 4 / 6) | SIMD + threads (2 / 4 / 6) |
|---|---|---|---|
| dense | 6.2× | 2.0 / 1.8 / 2.2× | 12.1 / 12.6 / 8.1× |
| CSR 1 % | 3.3× | 1.7 / 2.0 / 1.3× | 7.2 / 7.4 / 4.4× |
| CSR 10 % | 3.8× | 2.0 / 2.0 / 1.9× | 7.4 / 7.8 / 4.6× |

**Interpretation.**
- **SIMD and threads multiply almost perfectly up to 2 threads** on two physical cores
  (dense: 6.2 × 2.0 ≈ 12.1).
- **The SMT siblings (4 threads) add almost nothing.** The two threads of a core share its FMA
  ports and load ports. The measured FMA peak confirms this: 110 GF/s at 2 threads and 108 at 4.
- **Adding the two LP E-cores (6 threads) makes every SIMD kernel slower**, e.g. dense 46.2 →
  29.8 GF/s.
  - The E-cores are slower and have no L3, so their chunks finish last.
  - The scheduler's tail then waits on them.
  - For some kernels CPU 0's reported clock also dropped when all six were busy (as low as
    1.16 GHz; 1.6–1.9 GHz for most).
  - The *scalar* build barely notices, because there every thread is slow.

### Exp 3: Density break-even and structure (plots 3a, 3b, 3c)

**Hypothesis.**
- CSR time scales with nnz, while dense time is constant.
- They cross where CSR's per-nonzero cost × nnz equals dense time. That point should be well
  below 100 %, because a CSR FMA costs more than a dense FMA.

**Measured break-even density** (log-log interpolation; conversion cost excluded):

| Shape | 1 thread | 4 threads |
|---|---|---|
| 1024 × 1024 × 1024, CSR | **44 %** | **43 %** |
| 1024 × 1024 × 1024, CSC | 36 % | – |
| A 4096×1024 × B 1024×256, CSR | 36 % | 38 % |

**Explanation.**
- CSR's useful rate is flat at 8–10 GF/s from 2 % density upward, against 22.6 GF/s for dense,
  about 2.4× slower per FLOP. So CSR wins until about 1/2.4 ≈ 42 % of the entries are nonzero.
- At very low density, CSR's rate drops (4.4 GF/s at 0.1 %). Rows hold about one nonzero, so
  loop overhead and row-pointer traffic dominate.
- For the narrow-B shape, dense loses less (its rows are shorter) and CSR's inner loop is only
  256 long, so the crossover is lower.

**Structure (4 threads).**
- **8×8 blocks** are faster than uniform at 1 % (20.7 vs 16.7 GF/s) and 5 % (21.1 vs
  18.8 GF/s): neighbouring nonzeros read consecutive B rows, which the prefetcher can follow.
- **Power-law rows** match uniform under the dynamic schedule.
- Above about 10 % density, all structures converge at about 19–20 GF/s.

### Exp 4: Working set and tiling (plots 4a, 4b)

**Working set** (1 thread, footprint = A or CSR arrays + B + C):
- **Dense GEMM:** 26–31 GF/s up to n = 768 (7 MiB). It falls to 22.5 at n = 1024 (12 MiB, the
  size of L3) and 15–16 GF/s at n ≥ 2048 (≥ 48 MiB). Blocking keeps the B panel in L2, but A
  rows are re-streamed from beyond L3 once the footprint exceeds it.
- **CSR:** peaks at n = 384–512 (1–2 MiB, around L2 capacity: 9.8 GF/s at 1 %, 11.2 at 10 %).
  It falls to 3.6–3.8 GF/s at n = 3072, where B alone is 36 MiB. Each nonzero then reads a B
  row from DRAM.
- The transition sits between the nominal L2 and L3 capacities, consistent with where B lives.

**Tiling (4b).**
- **Dense B panel at 2048³:** tile 64 (16 KiB) gives 19.0 GF/s, 128 gives 18.7, and the default
  256 gives 15.4. The default is not the best on this machine. Tile 2048 (a 16 MiB panel, larger
  than L3) collapses to 2.6.
- **CSR strip width at 4096³, 0.5 %:** strips of 128 floats (512 B of each B row) give
  5.1 GF/s, against 3.7 untiled, +38 %. With 4096-wide rows, an untiled pass drags 16 KiB per B
  row through L1. Strips keep a C strip in L1 while the row's nonzeros are walked. Strips of 16
  are too short to amortise re-walking the nonzeros (2.8 GF/s).

### Exp 5: Roofline (plot 5a)

**Measured roofs** (`5_peak_bandwidth.csv`):

| Threads | SIMD FMA peak | Scalar FMA peak | Triad bandwidth |
|---|---|---|---|
| 1 | 56.4 GF/s | 6.5 GF/s | 13.4 GB/s |
| 2 | 110.4 GF/s | – | 28.2 GB/s |
| 4 | 108.5 GF/s | – | 29.6 GB/s |

The single-thread SIMD peak is about 30 FLOP/cycle at 1.9 GHz, close to the theoretical 32
(2 FMA ports × 8 lanes × 2).

**Arithmetic intensity** (compulsory traffic, each matrix crosses DRAM once):
- Dense 1024³: 171 FLOP/B, firmly compute-bound. It reaches 22.6 and 46.2 GF/s (40–43 % of
  peak).
- CSR at 1024³: 0.26 FLOP/B at 0.1 % up to 85 FLOP/B at 50 %. In practice CSR reuses B only
  through caches. If every nonzero re-read its B row from memory, the intensity would be 0.5
  FLOP/B, memory-bound at about 7 GF/s on one core.

**Interpretation.**
- CSR plateaus at 9–10 GF/s on 1 thread and 19–20 on 4. Those figures are well below the
  compute roof and above the 0.5 FLOP/B DRAM line. CSR is bound by load and L2 bandwidth (one
  B-row load per FMA, 2 FLOPs per 4-byte load), not by DRAM or by FLOPs.
- At n = 1024, B and C (4 MiB each) fit in L3. This is why the low-density points can sit above
  the DRAM roof.

### Exp 6: Conversion cost (plot 6a)

- **Dense→CSR** costs 1.9 ms at 0.1 % and 12.7 ms at 50 %. It scans all M·K entries, so the
  cost is nearly density-independent at low density.
- **CSR→CSC** costs 0.03–6.7 ms.
- **Compared to one SpMM, conversion is expensive at low density:** 3.8× the SpMM at 0.1 %,
  0.78× at 1 %, 0.21× at 10 %.
- **Compared to dense GEMM, it is negligible.** Converting once and multiplying sparse beats
  dense within the first product at every density up to 30 % (amortization factor 0.02–0.30
  products).
- **At 50 %, CSR is slower than dense**, so conversion never pays off.
- **Practical rule:** convert when density < ~40 %. If the same A is reused, convert once and
  keep it.

### Exp 7: AI-resilience checkpoint (plots 7a, 7b)

**Case 1: the "cache-friendly" column-major B.**

The flawed design, a plausible suggestion from an AI assistant: "store B column-major so each
C[i,j] is a dot product of A's row with a contiguous B column; this is cache-friendly." For
dense GEMM it at least produces contiguous streams. It is still 2.3× slower than the tiled
row-major kernel (221 vs 97.6 ms on 1 thread).

For CSR it is a trap. The dot product touches only the nnz scattered elements of each B column
(a gather), and the loop over N can no longer be vectorized.

| | 0.1 % | 1 % | 10 % |
|---|---|---|---|
| CSR row-major B, 1 thread (ms) | 0.53 | 2.76 | 23.3 |
| CSR column-major B, 1 thread (ms) | 6.78 | 44.0 | 163 |
| slowdown, 1 thread | 12.8× | 15.9× | 7.0× |
| slowdown, 4 threads | 13.0× | 17.2× | 5.8× |

At 10 % density, column-major CSR (163 ms) is slower than *dense* GEMM (97.6 ms), so the
"optimization" erases the entire benefit of sparsity.

**Correction:** keep B row-major for CSR (`C[i,:] += a·B[k,:]`). If B arrives column-major,
transpose it once; the transpose costs 11–20 ms here.

**Case 2: equal rows per thread.**

The flawed design: parallelise the CSR row loop with a static schedule. With uniform rows, or
power-law rows at random positions, static and dynamic scheduling are within about 10 %. With
degree-sorted rows (heaviest first, common in graph data), the static schedule hands all heavy
rows to thread 0:

| Density | Dynamic | Static | Static slowdown |
|---|---|---|---|
| 1 % | 1.57 ms | 2.35 ms | 1.5× |
| 5 % | 6.12 ms | 9.81 ms | 1.6× |
| 10 % | 11.2 ms | 19.0 ms | 1.7× |

**Correction:** dynamic or guided scheduling, or partitioning by nnz rather than by rows.

**How it was caught:** both cases were benchmarked against a baseline with identical inputs and
FLOPs (same nnz, same verification), rather than accepted because they looked optimized.

## 4. Limitations

1. **Battery power** (EPP `power`, about 1.9 GHz) and a background load average of about 6.
   Absolute numbers would be higher on AC power; ratios and crossovers are the robust results.
2. **Only 2 physical P-cores are available**, so the thread sweep is 1/2/4/6 rather than 1–8, and
   mixes SMT and LP E-cores at the top end.
3. **No hardware counters** (perf blocked; see project 4). Cache and bandwidth explanations come
   from footprints, measured roofs and controlled sweeps, not from miss counts.
4. **The dense kernel is unpacked:** 40–47 % of peak, about half of OpenBLAS. A faster dense
   kernel would lower the break-even densities.
5. **Square break-evens rest on a coarse density grid** (30 % and 50 % measured; 44 % is
   interpolated in log-log space).
6. **Synthetic matrices only.** Real matrices (e.g. SuiteSparse) have other structure.
7. **3 trials per configuration, single session.** Whiskers show run-to-run spread, not
   confidence intervals.
8. **The first campaign was replaced** because its repetition cap made short runs noisy; see
   `results/raw/superseded_v1/README.md`.

## 5. Reproduction

```bash
cd spmm/scripts
./run_all.sh                            # build, self-tests, experiments 1-6, BLAS context (~20 min)
../../.venv/bin/python analyze_all.py   # summaries + 13 plots
```
Single runs, e.g. `OMP_PLACES="{0},{2},{1},{3}" OMP_PROC_BIND=close ../build/spmm_simd --kernel csr
--density 0.01 --threads 4`; `--kernel selftest` runs the correctness suite.

## 6. AI-use disclosure

Claude (Anthropic, via Claude Code) assisted throughout. It wrote the kernels, matrix
generators, verification, self-test, peak and bandwidth probes, the run and analysis scripts,
ran both measurement campaigns, and drafted this document and the report.

Two problems found during development were Claude's own bugs, caught by checking the numbers:
1. The first FMA peak probe let the compiler merge 12 identical chains into one, which inflated
   the peak 12×.
2. The first auto-vectorized dense micro-kernel ran *slower* than the scalar build.

Both were fixed before the final runs. All numbers come from the raw CSVs via the analysis
scripts; none were typed in by hand.
