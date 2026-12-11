#!/usr/bin/env bash
# Build the single benchmark binary (all filters, all modes).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build
CXX="${CXX:-g++}"
FLAGS="-std=c++17 -O3 -march=native -fopenmp -Wall -Wextra"
"$CXX" $FLAGS -o build/amf src/amf.cpp
"$CXX" --version | head -1
echo "flags: $FLAGS"
