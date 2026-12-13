#!/usr/bin/env bash
# Build, record the environment, run experiments 1-4 (~11 min), record the environment again.
set -euo pipefail
cd "$(dirname "$0")"
./build.sh
./collect_env.sh
./run_1_smt.sh
./run_2a_thp_reach.sh
./run_2b_thp_tradeoff.sh
./run_3_interaction.sh
./run_4_pitfall.sh
./collect_env.sh
