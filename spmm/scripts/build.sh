#!/usr/bin/env bash
# Build the scalar and SIMD variants of the same source, and save the compiler's
# vectorization report for the SIMD build (evidence of which loops were vectorized).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build results/raw
CXX="${CXX:-g++}"
COMMON="-std=c++17 -O3 -march=native -fopenmp -Wall -Wextra"
"$CXX" $COMMON -fno-tree-vectorize -fno-tree-slp-vectorize -DBUILD_NAME='"scalar"' -o build/spmm_scalar src/spmm.cpp
"$CXX" $COMMON -DSIMD_BUILD -DBUILD_NAME='"simd"' -fopt-info-vec-optimized=build/vec_report_simd.txt -o build/spmm_simd src/spmm.cpp
"$CXX" --version | head -1
echo "scalar: $COMMON -fno-tree-vectorize -fno-tree-slp-vectorize"
echo "simd:   $COMMON (auto-vectorized; peak kernel uses AVX2 FMA intrinsics)"
