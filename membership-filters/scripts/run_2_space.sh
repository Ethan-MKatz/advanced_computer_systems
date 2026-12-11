#!/usr/bin/env bash
# Exp 2: space vs accuracy. (a) parameter sweep at n = 1M; (b) each filter sized by its own
# model for target FPR 5% / 1% / 0.1% at n = 1M, 5M, 10M. 10M independent negatives each.
# Trials use seeds 1-3 (different keys, negatives and hash seeds), interleaved.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 2_space.csv "$HDR_SPACE")
for TRIAL in 1 2 3; do
    for b in 4 6 8 10 12 14 16 20 24; do run "$OUT" space --filter bloom --bpk $b --n 1000000 --seed $TRIAL; done
    for f in 4 5 6 7 8 10 12 14 16; do run "$OUT" space --filter xor --fbits $f --n 1000000 --seed $TRIAL; done
    for f in 6 7 8 10 12 14 16; do run "$OUT" space --filter cuckoo --fbits $f --n 1000000 --seed $TRIAL; done
done
OUT=$(new_raw 2_space_targets.csv "$HDR_SPACE")
for TRIAL in 1 2 3; do
    for n in 1000000 5000000 10000000; do
        for t in 0.05 0.01 0.001; do
            for f in bloom xor cuckoo; do run "$OUT" space --filter $f --target_fpr $t --n $n --seed $TRIAL; done
        done
    done
done
