#!/usr/bin/env bash
# Exp 7: correctness / validation pitfalls (AI-resilience checkpoint).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 7_pitfalls.csv "$HDR_PIT")
for TRIAL in 1 2 3 4 5; do
    run "$OUT" pitfall --which victim --n 1000000 --seed $TRIAL
    run "$OUT" pitfall --which delete_nonmember --n 1000000 --fbits 8 --seed $TRIAL
    run "$OUT" pitfall --which delete_nonmember --n 1000000 --fbits 12 --seed $TRIAL
done
for TRIAL in 1 2 3; do
    for b in 10 16 20; do run "$OUT" pitfall --which bloom_double_hash --n 1000000 --bpk $b --seed $TRIAL; done
    run "$OUT" pitfall --which key32 --n 10000000 --fbits 10 --seed $TRIAL
done
