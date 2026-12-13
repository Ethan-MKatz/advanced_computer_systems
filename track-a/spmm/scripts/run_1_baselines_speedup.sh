#!/usr/bin/env bash
# Experiments 1-2: correctness self-tests, then scalar/SIMD x 1/2/4/6 threads for dense GEMM
# and CSR/CSC SpMM at 1% and 10% density (1024 x 1024 x 1024). 3 trials, interleaved.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
for b in scalar simd; do
    f=$(new_raw selftest_$b.csv "")
    "$BUILD/spmm_$b" --kernel selftest > "$f"
done
OUT=$(new_raw 1_2_baselines_speedup.csv "$HDR,experiment,trial,ac_online,timestamp")
for TRIAL in 1 2 3; do
    for b in scalar simd; do
        for t in 1 2 4 6; do
            run "$OUT" speedup $b --kernel dense --threads $t --seed $TRIAL --min_time 0.3 --max_reps 5
            for d in 0.01 0.1; do
                run "$OUT" speedup $b --kernel csr --density $d --threads $t --seed $TRIAL
                run "$OUT" speedup $b --kernel csc --density $d --threads $t --seed $TRIAL
            done
        done
    done
done
