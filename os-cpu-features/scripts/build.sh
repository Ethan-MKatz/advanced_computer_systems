#!/usr/bin/env bash
# Build every os-cpu-features benchmark into os-cpu-features/build/ with explicit flags.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build
CXX="${CXX:-g++}"
FLAGS="-std=c++17 -O2 -march=native -Wall -Wextra"
"$CXX" $FLAGS -pthread -o build/smt_pair     src/smt_pair.cpp
"$CXX" $FLAGS          -o build/thp_tradeoff src/thp_tradeoff.cpp
"$CXX" $FLAGS          -o build/counter_probe src/counter_probe.cpp
"$CXX" --version | head -1
echo "flags: $FLAGS"
