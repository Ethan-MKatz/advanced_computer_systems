#!/usr/bin/env bash
# Experiment 3: SMT x huge pages. Victim: 8192 lines (512 KiB) over 128..8192 page slots,
# 4 KiB vs THP. Aggressor: translation thrasher (8192 lines, one per page, 32 MiB span)
# with 4 KiB pages or THP (same cache footprint, different TLB footprint), an ALU
# co-runner, or none; on the SMT sibling or another P-core. 5 trials.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
HDR="victim,aggressor,victim_cpu,aggressor_cpu,victim_units,victim_s,victim_ns_per_unit,agg_units,agg_s,agg_ns_per_unit,victim_huge_KiB,agg_huge_KiB,victim_span_KiB,agg_span_KiB,victim_nivcsw,agg_nivcsw,victim_mhz,agg_mhz,freq_samples,victim_cpu_seen,agg_cpus,checksum,placement,experiment,trial,ac_online,timestamp"
OUT=$(new_raw 3_smt_x_thp.csv "$HDR")
AGGS=(alu chase:8192:1:0 chase:8192:1:1)
for trial in 1 2 3 4 5; do
    for vp in 128 512 1024 2048 4096 8192; do
        for vthp in 0 1; do
            v=chase:$vp:$((8192 / vp)):$vthp
            check_power
            row=$("$BUILD/smt_pair" $v none $VICTIM_CPU -1 30 $((300 + trial)) $MONITOR_CPU)
            echo "$row,solo,3_interaction,$trial,$(ac_online),$(stamp)" >> "$OUT"; echo "t$trial $row"
            for a in "${AGGS[@]}"; do
                for place in sibling other_core; do
                    cpu=$SIBLING_CPU; [[ $place == other_core ]] && cpu=$OTHER_CORE_CPU
                    check_power
                    row=$("$BUILD/smt_pair" $v $a $VICTIM_CPU $cpu 30 $((300 + trial)) $MONITOR_CPU)
                    echo "$row,$place,3_interaction,$trial,$(ac_online),$(stamp)" >> "$OUT"; echo "t$trial $row"
                done
            done
        done
    done
done
