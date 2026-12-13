#!/usr/bin/env bash
# Build, record the environment, run experiments 1-5, record the environment again.
set -euo pipefail
cd "$(dirname "$0")"
./build.sh
./collect_env.sh
./run_1_correctness.sh
./run_2_scaling.sh
./run_3_stripes_skew.sh
./run_4_false_sharing.sh
./run_5_pitfall.sh
./collect_env.sh
