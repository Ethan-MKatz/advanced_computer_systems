#!/usr/bin/env bash
# Experiment 4 (AI-resilience checkpoint): the flawed "just start a co-runner" design.
# Victim pinned, aggressor NOT pinned (inherits this shell's mask), 10 trials, for the
# two pairs with the largest sibling effect in experiments 1 and 3. The pinned
# sibling / other-core results for the same pairs come from experiments 1 and 3.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
HDR="victim,aggressor,victim_cpu,aggressor_cpu,victim_units,victim_s,victim_ns_per_unit,agg_units,agg_s,agg_ns_per_unit,victim_huge_KiB,agg_huge_KiB,victim_span_KiB,agg_span_KiB,victim_nivcsw,agg_nivcsw,victim_mhz,agg_mhz,freq_samples,victim_cpu_seen,agg_cpus,checksum,placement,experiment,trial,ac_online,timestamp"
OUT=$(new_raw 4_unpinned_pitfall.csv "$HDR")
for trial in $(seq 1 10); do
    check_power
    row=$("$BUILD/smt_pair" alu alu $VICTIM_CPU -1 100 $((400 + trial)) $MONITOR_CPU)
    echo "$row,unpinned,4_pitfall,$trial,$(ac_online),$(stamp)" >> "$OUT"; echo "t$trial $row"
    check_power
    row=$("$BUILD/smt_pair" chase:2048:4:0 chase:8192:1:0 $VICTIM_CPU -1 30 $((400 + trial)) $MONITOR_CPU)
    echo "$row,unpinned,4_pitfall,$trial,$(ac_online),$(stamp)" >> "$OUT"; echo "t$trial $row"
done
