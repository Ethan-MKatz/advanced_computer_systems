# Project 5 (A2): Dense vs. Sparse Matrix Multiplication

Dense GEMM vs. sparse-times-dense (CSR and CSC SpMM), FP32, on an Intel Core Ultra 7 255U
(ThinkPad X1 Carbon Gen 13, Linux 6.17, g++ 13.3, OpenMP).

| Exp | Topic | Plots |
|---|---|---|
| 1 | Correctness (full-matrix self-test + sampled check in every timed run) and scalar vs. SIMD single-thread baselines | 1a, 1b |
| 2 | SIMD-only, threads-only and combined speedup (1/2/4/6 threads) | 2a, 2b |
| 3 | Density break-even (0.1%–50%), square and rectangular; sparsity structure | 3a, 3b, 3c |
| 4 | Working-set transitions (n = 128–3072); dense tile and SpMM strip-width knobs | 4a, 4b |
| 5 | Roofline with measured FMA peak and triad bandwidth | 5a |
| 6 | Dense→CSR / CSR→CSC conversion cost and amortization | 6a |
| 7 | AI-resilience checkpoint: column-major B for CSR, static row scheduling | 7a, 7b |

The scalar and SIMD variants are the **same source** (`src/spmm.cpp`), compiled with vectorization
disabled or enabled (`scripts/build.sh`). The SIMD dense micro-kernel uses AVX2/FMA intrinsics;
the sparse kernels are auto-vectorized (`build/vec_report_simd.txt` lists the vectorized loops).
Reference BLAS (NumPy/OpenBLAS) is used only for performance context (`results/raw/blas_context.csv`).
The optional GPU extension was not possible: the machine has only an Intel iGPU, with no CUDA.

```
src/        spmm.cpp (all kernels, generators, verification, peak/triad probes, self-test)
scripts/    build.sh, lib.sh, collect_env.sh, run_*.sh, run_blas_context.py, run_all.sh,
            analyze_*.py, analyze_all.py, sp_style.py
results/raw/        raw CSVs (one row per run), self-test results, environment records, run log
results/processed/  summaries, break-even densities, roofline points, amortization table
results/plots/      plots + MANIFEST.md
report/     methodology_and_results.md, ACS Report 5 (PDF + DOCX), source/ (report text + build script)
```

Reproduce (refuses to overwrite existing raw files):

```bash
cd scripts && ./run_all.sh && ../../../.venv/bin/python analyze_all.py
```
