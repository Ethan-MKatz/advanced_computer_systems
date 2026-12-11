#!/usr/bin/env bash
# Exp 1: randomized stress tests against sequential references (normal build), then the same
# tests and the two pitfall variants under ThreadSanitizer.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 1_stress.csv "$HDR_STRESS")
for TRIAL in 1 2 3; do
  for lock in mutex spin rw; do for S in 1 4 64; do for mode in disjoint shared; do for T in 2 4 6; do
    run "$OUT" $lock stress --strategy "${lock}_S$S" --mode $mode --stripes $S --threads $T --keys 512 --buckets 64 --ops 200000 --seed $TRIAL
  done; done; done; done
done
# ThreadSanitizer: correct variants must be silent; racy_insert is a logic race TSan cannot see;
# unlocked_find is a data race TSan should report. Logs kept verbatim.
TLOG="$RAW/1_tsan_logs"; mkdir -p "$TLOG"
OUT=$(new_raw 1_tsan.csv "strategy,mode,threads,stripes,tsan_exit,tsan_warnings,validation_ok")
TRIAL=1
for lock in mutex spin rw; do for S in 1 4; do for mode in disjoint shared racy_insert unlocked_find; do
  log="$TLOG/${lock}_S${S}_${mode}.log"
  rc=0; setarch -R "$TSAN" stress --lock $lock --strategy "${lock}_S$S" --mode $mode --stripes $S --threads 4 --keys 512 --buckets 64 --ops 20000 --cpus "$CPUS" > "$log.out" 2> "$log" || rc=$?
  w=$(grep -c "WARNING: ThreadSanitizer" "$log" || true)
  okcol=$(tail -1 "$log.out" | awk -F, '{print $NF}')
  echo "${lock}_S$S,$mode,4,$S,$rc,$w,${okcol:-NA},$lock,$TRIAL,$(ac_online),$(battery),$(stamp)" >> "$OUT"
  echo "tsan $lock S=$S $mode rc=$rc warnings=$w ok=${okcol:-NA}"
done; done; done
