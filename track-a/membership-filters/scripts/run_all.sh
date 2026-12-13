#!/usr/bin/env bash
# Build, record the environment, run experiments 1-7, record the environment again.
set -euo pipefail
cd "$(dirname "$0")"
./build.sh
./collect_env.sh
./run_1_selftest.sh
./run_2_space.sh
./run_3_lookup.sh
./run_4_working_set.sh
./run_5_dynamic.sh
./run_6_threads.sh
./run_7_pitfalls.sh
./collect_env.sh
