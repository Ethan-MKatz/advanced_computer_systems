#!/usr/bin/env bash
# Second campaign: experiments 1-4 and 6 with the higher repetition cap (see
# results/raw/superseded_v1/README.md). Experiment 5 and the BLAS context are kept.
set -euo pipefail
cd "$(dirname "$0")"
./build.sh
./collect_env.sh
./run_1_baselines_speedup.sh
./run_3_density.sh
./run_4_working_set.sh
./run_6_pitfall.sh
./collect_env.sh
