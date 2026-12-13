#!/usr/bin/env bash
# Experiment 4: working-set sweep (square n x n x n, SIMD, 1 thread) for dense GEMM and
# CSR at 1% and 10%; tiling knobs: dense B-panel size at n=2048 and CSR column-strip width
# at n=4096, 0.5%. 3 trials, interleaved.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 4_working_set_tiling.csv "$HDR,experiment,trial,ac_online,timestamp")
for TRIAL in 1 2 3; do
    for n in 128 256 384 512 768 1024 1536 2048 3072; do
        run "$OUT" working_set simd --kernel dense --M $n --N $n --K $n --threads 1 --seed $TRIAL --max_reps 5
        for d in 0.01 0.1; do
            run "$OUT" working_set simd --kernel csr --M $n --N $n --K $n --density $d --threads 1 --seed $TRIAL
        done
    done
    for tb in 32 64 128 256 512 1024 2048; do
        run "$OUT" dense_tile simd --kernel dense --M 2048 --N 2048 --K 2048 --tile $tb --threads 1 --seed $TRIAL --max_reps 4
    done
    for tw in 16 32 64 128 256 512 1024 4096; do
        run "$OUT" csr_tile simd --kernel csr --M 4096 --N 4096 --K 4096 --density 0.005 --tile $tw --threads 1 --seed $TRIAL
    done
done
