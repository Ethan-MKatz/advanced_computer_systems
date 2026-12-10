#!/usr/bin/env bash
# Experiment 5: measured compute peak (independent FMA chains) and memory bandwidth
# (triad over 3 x 256 MiB arrays) for 1/2/4/6 threads. 3 trials.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 5_peak_bandwidth.csv "kernel,build,threads,value,cpus,mhz_cpu0,experiment,trial,ac_online,timestamp")
for TRIAL in 1 2 3; do
    for t in 1 2 4 6; do
        for b in scalar simd; do run "$OUT" roofline $b --kernel peak --threads $t --min_time 0.5; done
        run "$OUT" roofline simd --kernel triad --M 256 --threads $t
    done
done
