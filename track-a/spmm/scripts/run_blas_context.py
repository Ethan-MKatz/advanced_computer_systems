#!/usr/bin/env python3
"""Reference BLAS (NumPy's OpenBLAS sgemm, FP32) for PERFORMANCE CONTEXT only: times a
1024^3 product with 1 thread (CPU 0) and 4 threads (CPUs 0-3). Correctness of our kernels is
checked separately against a double-precision reference (selftest + per-run sampling).
The script re-executes itself per thread count with OPENBLAS_NUM_THREADS set."""
import os, subprocess, sys, time
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "results" / "raw"
if len(sys.argv) == 1:
    out = RAW / "blas_context.csv"
    if out.exists():
        sys.exit(f"refusing to overwrite {out}")
    rows = ["library,threads,n,trial,seconds,gflops"]
    for trial in (1, 2, 3):
        for t in (1, 4):
            env = dict(os.environ, OPENBLAS_NUM_THREADS=str(t))
            r = subprocess.run(["taskset", "-c", "0" if t == 1 else "0-3", sys.executable, __file__, str(t), str(trial)],
                               env=env, capture_output=True, text=True, check=True)
            rows.append(r.stdout.strip()); print(rows[-1])
    out.write_text("\n".join(rows) + "\n")
else:
    import numpy as np
    t, trial = int(sys.argv[1]), int(sys.argv[2])
    n = 1024
    rng = np.random.default_rng(trial)
    a = rng.uniform(-1, 1, (n, n)).astype(np.float32)
    b = rng.uniform(-1, 1, (n, n)).astype(np.float32)
    a @ b
    ts = []
    for _ in range(10):
        s = time.perf_counter(); a @ b; ts.append(time.perf_counter() - s)
    med = sorted(ts)[len(ts) // 2]
    print(f"openblas,{t},{n},{trial},{med:.6f},{2 * n**3 / med / 1e9:.3f}")
