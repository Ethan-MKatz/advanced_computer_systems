#!/usr/bin/env bash
# Experiment 6 (AI-resilience checkpoint): "optimized-looking" variants that lose.
# (a) layout: CSR and dense with B column-major vs row-major; (b) static vs dynamic row
# scheduling for skewed (power-law) rows, at random positions or sorted heaviest-first. 1024^3, SIMD. 3 trials, interleaved.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 6_pitfall.csv "$HDR,experiment,trial,ac_online,timestamp")
for TRIAL in 1 2 3; do
    for t in 1 4; do
        for d in 0.001 0.01 0.1; do
            run "$OUT" layout simd --kernel csr --density $d --threads $t --seed $TRIAL
            run "$OUT" layout simd --kernel csr_colB --density $d --threads $t --seed $TRIAL --max_reps 5
        done
        run "$OUT" layout simd --kernel dense --threads $t --seed $TRIAL --max_reps 5
        run "$OUT" layout simd --kernel dense_colB --threads $t --seed $TRIAL --max_reps 5
    done
    for d in 0.01 0.05 0.1; do
        for k in csr csr_static; do
            run "$OUT" schedule simd --kernel $k --density $d --structure powerlaw --threads 4 --seed $TRIAL
            run "$OUT" schedule simd --kernel $k --density $d --structure uniform --threads 4 --seed $TRIAL
            run "$OUT" schedule simd --kernel $k --density $d --structure powerlaw_sorted --threads 4 --seed $TRIAL
        done
    done
done
