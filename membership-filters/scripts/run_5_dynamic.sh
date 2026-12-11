#!/usr/bin/env bash
# Exp 5: dynamic behaviour. Cuckoo: insert in 1%-of-capacity windows until full, then delete
# everything (f = 8/12/16, 1M and 10M slots); fill-only sweep of the load at first failure
# (f = 4..16, 64K/1M/10M slots, 5 seeds). Bloom: insert up to 2x its design size (1% target).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 5_dynamic.csv "$HDR_DYN")
for TRIAL in 1 2 3; do
    for n in 1000000 10000000; do
        for fb in 8 12 16; do run "$OUT" dynamic --filter cuckoo --fbits $fb --n $n --seed $TRIAL; done
        run "$OUT" dynamic --filter bloom --target_fpr 0.01 --n $n --seed $TRIAL
    done
done
OUT=$(new_raw 5_max_load.csv "$HDR_DYN")
for TRIAL in 1 2 3 4 5; do
    for n in 65536 1000000 10000000; do
        for fb in 4 6 8 10 12 16; do run "$OUT" dynamic --filter cuckoo --fbits $fb --n $n --seed $TRIAL --probe 0 --delete 0; done
    done
done
