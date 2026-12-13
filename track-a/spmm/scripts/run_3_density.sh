#!/usr/bin/env bash
# Experiment 3: density break-even, SIMD build. Square 1024^3 and rectangular
# (M=4096, K=1024, N=256); 1 and 4 threads; uniform random sparsity. Structure study:
# block (8x8) and power-law rows at 4 threads. Dense is density-independent, so it is
# run at three densities as a check. 3 trials, interleaved.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 3_density_sweep.csv "$HDR,experiment,trial,ac_online,timestamp")
DENS="0.001 0.002 0.005 0.01 0.02 0.05 0.1 0.2 0.3 0.5"
for TRIAL in 1 2 3; do
    for shape in "1024 1024 1024" "4096 256 1024"; do
        set -- $shape; M=$1; N=$2; K=$3
        for t in 1 4; do
            for d in 0.001 0.1 0.5; do
                run "$OUT" density simd --kernel dense --M $M --N $N --K $K --density $d --threads $t --seed $TRIAL
            done
            for d in $DENS; do
                run "$OUT" density simd --kernel csr --M $M --N $N --K $K --density $d --threads $t --seed $TRIAL
            done
        done
    done
    for d in $DENS; do
        run "$OUT" density simd --kernel csc --density $d --threads 1 --seed $TRIAL
        for st in block powerlaw; do
            run "$OUT" structure simd --kernel csr --density $d --structure $st --threads 4 --seed $TRIAL
        done
    done
done
