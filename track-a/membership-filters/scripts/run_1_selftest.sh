#!/usr/bin/env bash
# Exp 1: correctness self-test (packed table, no false negatives, FPR vs model, cuckoo
# insert/delete/full/stash, SWAR probe, XOR duplicate rejection).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 1_selftest.csv "test,result,detail")
TRIAL=1
rows=$("$BIN" selftest) || { echo "SELFTEST FAILED" >&2; echo "$rows"; exit 4; }
tail_="$TRIAL,$(ac_online),$(battery),$(stamp)"
while IFS= read -r line; do echo "$line,$tail_" >> "$OUT"; done <<< "$rows"
echo "selftest: $(grep -c ',pass,' "$OUT") pass, $(grep -c ',FAIL,' "$OUT") fail"
