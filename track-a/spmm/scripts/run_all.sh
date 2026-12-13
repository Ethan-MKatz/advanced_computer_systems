#!/usr/bin/env bash
# Build, record the environment, run experiments 1-6, record the environment again.
set -euo pipefail
cd "$(dirname "$0")"
./build.sh
./collect_env.sh
./run_1_baselines_speedup.sh
./run_3_density.sh
./run_4_working_set.sh
./run_5_roofline.sh
./run_6_pitfall.sh
../../../.venv/bin/python run_blas_context.py
./collect_env.sh
