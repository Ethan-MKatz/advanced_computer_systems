#!/usr/bin/env bash
# Experiment 2b/2c: first-touch (page-fault) cost and memory bloat of THP, CPU VICTIM_CPU.
# 2b: dense first touch (every 4 KiB) of 8..512 MiB, 5 trials.
# 2c: sparse touch of 512 MiB with strides 4 KiB..2 MiB, 3 trials.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
HDR="size_MiB,thp,stride_KiB,touches,total_ms,us_per_MiB,minor_faults,rss_delta_KiB,anon_huge_delta_KiB,p50_ns,p99_ns,p999_ns,max_ns,touches_over_10us,cpu,experiment,trial,mem_available_KiB,ac_online,timestamp"
OUT=$(new_raw 2b_thp_tradeoff.csv "$HDR")
avail() { awk '/MemAvailable/ {print $2}' /proc/meminfo; }
for trial in 1 2 3 4 5; do
    for mib in 8 32 128 512; do
        for thp in 0 1; do
            check_power
            row=$(taskset -c $VICTIM_CPU "$BUILD/thp_tradeoff" $mib $thp 4)
            echo "$row,2b_dense,$trial,$(avail),$(ac_online),$(stamp)" >> "$OUT"; echo "t$trial $row"
        done
    done
done
for trial in 1 2 3; do
    for stride in 4 16 64 256 1024 2048; do
        for thp in 0 1; do
            check_power
            row=$(taskset -c $VICTIM_CPU "$BUILD/thp_tradeoff" 512 $thp $stride)
            echo "$row,2c_sparse,$trial,$(avail),$(ac_online),$(stamp)" >> "$OUT"; echo "t$trial $row"
        done
    done
done
