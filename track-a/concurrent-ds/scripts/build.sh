#!/usr/bin/env bash
# Build the benchmark (optimized) and a ThreadSanitizer build of the same source.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build
CXX="${CXX:-g++}"
FLAGS="-std=c++17 -O3 -march=native -pthread -Wall -Wextra"
"$CXX" $FLAGS -o build/cht src/cht.cpp
"$CXX" -std=c++17 -O1 -g -march=native -pthread -fsanitize=thread -o build/cht_tsan src/cht.cpp
"$CXX" --version | head -1
echo "bench: $FLAGS"
echo "tsan:  -std=c++17 -O1 -g -fsanitize=thread (run under 'setarch -R': this kernel's mmap randomization breaks TSan's shadow layout)"
