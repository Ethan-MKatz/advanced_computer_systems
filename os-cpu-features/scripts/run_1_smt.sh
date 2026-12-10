#!/usr/bin/env bash
# Experiment 1: SMT interference matrix. Victim pinned to VICTIM_CPU; aggressor on the
# SMT sibling or on another P-core (control), or absent. 5 trials, configs interleaved.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
HDR="victim,aggressor,victim_cpu,aggressor_cpu,victim_units,victim_s,victim_ns_per_unit,agg_units,agg_s,agg_ns_per_unit,victim_huge_KiB,agg_huge_KiB,victim_span_KiB,agg_span_KiB,victim_nivcsw,agg_nivcsw,victim_mhz,agg_mhz,freq_samples,victim_cpu_seen,agg_cpus,checksum,placement,experiment,trial,ac_online,timestamp"
OUT=$(new_raw 1_smt_matrix.csv "$HDR")
# victim spec and units (millions), sized for ~0.4 s each at ~1.9 GHz
VICTIMS=("alu 100" "chase:4:64:1 150" "chase:256:64:1 50" "chase:16384:64:1 1.2" "stream:262144:1 80")
AGGS=(alu stream:16:1 stream:1024:1 stream:262144:1 chase:16384:64:1)
for trial in 1 2 3 4 5; do
    for v in "${VICTIMS[@]}"; do
        set -- $v
        check_power
        row=$("$BUILD/smt_pair" $1 none $VICTIM_CPU -1 $2 $((100 + trial)) $MONITOR_CPU)
        echo "$row,solo,1_smt,$trial,$(ac_online),$(stamp)" >> "$OUT"; echo "t$trial $row"
        for a in "${AGGS[@]}"; do
            for place in sibling other_core; do
                cpu=$SIBLING_CPU; [[ $place == other_core ]] && cpu=$OTHER_CORE_CPU
                check_power
                row=$("$BUILD/smt_pair" $1 $a $VICTIM_CPU $cpu $2 $((100 + trial)) $MONITOR_CPU)
                echo "$row,$place,1_smt,$trial,$(ac_online),$(stamp)" >> "$OUT"; echo "t$trial $row"
            done
        done
    done
done
