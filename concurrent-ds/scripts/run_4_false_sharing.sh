#!/usr/bin/env bash
# Exp 4: false sharing. (a) per-thread counters padded vs packed vs one shared counter, with SMT
# siblings (0,1) vs separate cores (0,2) and 4/6 threads; (b) inside the table: padded vs packed
# stripe locks (16 and 256 stripes) and a global atomic size counter (coherence hot spot).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 4_counters.csv "$HDR_FS")
for TRIAL in 1 2 3; do
  for layout in padded packed shared; do
    for cpus in "0" "0,1" "0,2" "0,2,1,3" "0,2,1,3,12,13"; do
      T=$(awk -F, '{print NF}' <<< "$cpus")
      check_power
      row=$("$BIN" falseshare --layout $layout --threads $T --iters 10000000 --cpus "$cpus") || { echo FAILED >&2; exit 4; }
      echo "$row,none,$TRIAL,$(ac_online),$(battery),$(stamp)" >> "$OUT"; echo "t$TRIAL $row"
    done
  done
done
OUT=$(new_raw 4_table_fs.csv "$HDR_BENCH")
for TRIAL in 1 2 3; do
  for w in update mixed; do for T in 1 2 4 6; do
    for lock in spin mutex; do for S in 16 256; do for pad in 1 0; do
      run "$OUT" $lock bench --strategy "${lock}_pad$pad" --stripes $S --padded $pad --workload $w --n 100000 --threads $T --seed $TRIAL
    done; done; done
    run "$OUT" spin bench --strategy spin_globalcount --stripes 256 --padded 1 --global_count 1 --workload $w --n 100000 --threads $T --seed $TRIAL
    run "$OUT" mutex bench --strategy mutex_globalcount --stripes 256 --padded 1 --global_count 1 --workload $w --n 100000 --threads $T --seed $TRIAL
  done; done
done
