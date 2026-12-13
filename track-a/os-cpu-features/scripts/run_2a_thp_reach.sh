#!/usr/bin/env bash
# Experiment 2a: translation reach. One line per 4 KiB page slot, 16..65536 slots,
# 4 KiB pages vs THP, victim alone on VICTIM_CPU. 5 trials.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
HDR="victim,aggressor,victim_cpu,aggressor_cpu,victim_units,victim_s,victim_ns_per_unit,agg_units,agg_s,agg_ns_per_unit,victim_huge_KiB,agg_huge_KiB,victim_span_KiB,agg_span_KiB,victim_nivcsw,agg_nivcsw,victim_mhz,agg_mhz,freq_samples,victim_cpu_seen,agg_cpus,checksum,placement,experiment,trial,ac_online,timestamp"
OUT=$(new_raw 2a_thp_reach.csv "$HDR")
for trial in 1 2 3 4 5; do
    for pages in 16 32 64 128 256 512 1024 2048 4096 8192 16384 32768 65536; do
        for thp in 0 1; do
            check_power
            row=$("$BUILD/smt_pair" chase:$pages:1:$thp none $VICTIM_CPU -1 10 $((200 + trial)) $MONITOR_CPU)
            echo "$row,solo,2a_reach,$trial,$(ac_online),$(stamp)" >> "$OUT"; echo "t$trial $row"
        done
    done
done
