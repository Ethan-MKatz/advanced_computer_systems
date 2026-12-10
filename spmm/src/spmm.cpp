// Dense GEMM vs sparse (CSR / CSC) x dense SpMM, FP32, C = A * B.
//
// One source, two builds (scripts/build.sh):
//   build/spmm_scalar  -O3 -march=native -fno-tree-vectorize -fno-slp-vectorize
//   build/spmm_simd    -O3 -march=native          (auto-vectorized, AVX2 + FMA)
// Threads: OpenMP, count chosen at run time (placement via OMP_PLACES/OMP_PROC_BIND set by
// the run scripts). So scalar/SIMD x 1/N threads gives SIMD-only, threads-only and combined.
//
// Kernels (A is M x K, B is K x N, C is M x N; C row-major):
//   dense       tiled GEMM, 4x16 register block, B row-major
//   dense_colB  dot-product GEMM with B column-major (layout comparison)
//   csr         CSR(A) x B row-major: C[i,:] += a_ik * B[k,:]; optional column tile width
//   csc         CSC(A) x B row-major; threads split the columns of B/C (no write races)
//   csr_colB    CSR(A) x B column-major: C[i,j] = sum_p a_p * B[col_p, j] (gathers)
//   peak        independent FMA chains (measured compute peak; SIMD build uses AVX2)
//   triad       a = b + s*c over large arrays (measured memory bandwidth)
//   selftest    full-matrix correctness tests against a double-precision reference
//
// Every timed GEMM/SpMM run also verifies 512 sampled entries of C against a double
// reference computed from the original dense A and B (max error normalised by
// sum_k |a_ik * b_kj|), and reports it.
#include <immintrin.h>
#include <omp.h>
#include <sched.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <numeric>
#include <random>
#include <string>
#include <vector>

#ifndef BUILD_NAME
#define BUILD_NAME "unknown"
#endif

namespace {

using Clock = std::chrono::steady_clock;
double now() { return std::chrono::duration<double>(Clock::now().time_since_epoch()).count(); }

template <class T>
struct Buf {  // 64-byte aligned array
    T* p = nullptr;
    std::size_t n = 0;
    Buf() = default;
    explicit Buf(std::size_t count) { reset(count); }
    void reset(std::size_t count) {
        std::free(p);
        n = count;
        std::size_t bytes = std::max<std::size_t>(64, (count * sizeof(T) + 63) / 64 * 64);
        p = static_cast<T*>(std::aligned_alloc(64, bytes));
        if (!p) { std::cerr << "allocation failed\n"; std::exit(1); }
    }
    ~Buf() { std::free(p); }
    Buf(const Buf&) = delete;
    Buf& operator=(const Buf&) = delete;
    T& operator[](std::size_t i) { return p[i]; }
    const T& operator[](std::size_t i) const { return p[i]; }
};

struct CSR {
    int rows = 0, cols = 0;
    std::vector<int> ptr, idx;
    std::vector<float> val;
};

// ---------------------------------------------------------------- matrix generation
// A: M x K dense array with the requested sparsity structure.
//   uniform  : each entry nonzero independently with probability d
//   block    : 8x8 dense blocks, each block present with probability d
//   powerlaw : same expected nnz as uniform, but row lengths ~ 1/(rank+1) (skewed rows)
void make_A(std::vector<float>& A, int M, int K, double d, const std::string& st, unsigned seed) {
    A.assign(static_cast<std::size_t>(M) * K, 0.0f);
    std::mt19937_64 rng(seed);
    std::uniform_real_distribution<float> val(-1.0f, 1.0f);
    std::uniform_real_distribution<double> u(0.0, 1.0);
    auto nz = [&] { float v = val(rng); return v == 0.0f ? 0.5f : v; };
    if (st == "uniform") {
        for (auto& a : A) if (u(rng) < d) a = nz();
    } else if (st == "block") {
        for (int bi = 0; bi < M; bi += 8)
            for (int bk = 0; bk < K; bk += 8)
                if (u(rng) < d)
                    for (int i = bi; i < std::min(M, bi + 8); ++i)
                        for (int k = bk; k < std::min(K, bk + 8); ++k) A[(std::size_t)i * K + k] = nz();
    } else if (st == "powerlaw" || st == "powerlaw_sorted") {
        // weights 1/(r+1), scaled to d*M*K expected nnz. "powerlaw": heavy rows at random
        // positions; "powerlaw_sorted": heaviest rows first (e.g. a degree-sorted graph).
        std::vector<int> perm(M);
        std::iota(perm.begin(), perm.end(), 0);
        if (st == "powerlaw") std::shuffle(perm.begin(), perm.end(), rng);
        double hsum = 0;
        for (int r = 0; r < M; ++r) hsum += 1.0 / (r + 1);
        double target = d * M * K, overflow = 0;
        for (int r = 0; r < M; ++r) {
            double want = target / hsum / (r + 1) + overflow;
            int cnt = static_cast<int>(std::min<double>(K, want));
            overflow = want - cnt;  // rows that would exceed K pass the excess down
            int i = perm[r];
            std::vector<int> cols(K);
            std::iota(cols.begin(), cols.end(), 0);
            for (int c = 0; c < cnt; ++c) {  // partial Fisher-Yates
                std::uniform_int_distribution<int> pick(c, K - 1);
                std::swap(cols[c], cols[pick(rng)]);
                A[(std::size_t)i * K + cols[c]] = nz();
            }
        }
    } else {
        std::cerr << "unknown structure " << st << "\n";
        std::exit(1);
    }
}

CSR dense_to_csr(const std::vector<float>& A, int M, int K) {
    CSR s;
    s.rows = M; s.cols = K;
    s.ptr.assign(M + 1, 0);
    for (int i = 0; i < M; ++i) {
        int c = 0;
        const float* a = &A[(std::size_t)i * K];
        for (int k = 0; k < K; ++k) c += a[k] != 0.0f;
        s.ptr[i + 1] = s.ptr[i] + c;
    }
    s.idx.resize(s.ptr[M]);
    s.val.resize(s.ptr[M]);
    for (int i = 0; i < M; ++i) {
        int p = s.ptr[i];
        const float* a = &A[(std::size_t)i * K];
        for (int k = 0; k < K; ++k)
            if (a[k] != 0.0f) { s.idx[p] = k; s.val[p] = a[k]; ++p; }
    }
    return s;
}

// CSC of an M x K matrix = CSR of its transpose (ptr over K columns, idx = row).
CSR csr_to_csc(const CSR& a) {
    CSR t;
    t.rows = a.cols; t.cols = a.rows;
    t.ptr.assign(a.cols + 1, 0);
    for (int k : a.idx) ++t.ptr[k + 1];
    for (int k = 0; k < a.cols; ++k) t.ptr[k + 1] += t.ptr[k];
    t.idx.resize(a.idx.size());
    t.val.resize(a.val.size());
    std::vector<int> pos(t.ptr.begin(), t.ptr.end() - 1);
    for (int i = 0; i < a.rows; ++i)
        for (int p = a.ptr[i]; p < a.ptr[i + 1]; ++p) {
            int q = pos[a.idx[p]]++;
            t.idx[q] = i;
            t.val[q] = a.val[p];
        }
    return t;
}

// ---------------------------------------------------------------- kernels
constexpr int MR = 6, NR = 16;

// 6 x 16 block of C += A[i..i+5, kk..kend) * B[kk..kend, j..j+15].
// SIMD build: explicit AVX2/FMA register tile (12 accumulators, 2 B loads + 6 broadcasts
// per k). GCC did not keep the generic version's tile in registers (it ran slower than the
// scalar build), so the SIMD build uses intrinsics here; the scalar build uses the plain
// loop, compiled without vectorization.
inline void micro_6x16(const float* A, const float* B, float* C, int N, int K, int i, int j, int kk,
                       int kend) {
#if defined(SIMD_BUILD)
    __m256 c[MR][2];
    for (int r = 0; r < MR; ++r) {
        c[r][0] = _mm256_loadu_ps(C + (std::size_t)(i + r) * N + j);
        c[r][1] = _mm256_loadu_ps(C + (std::size_t)(i + r) * N + j + 8);
    }
    for (int k = kk; k < kend; ++k) {
        const float* b = B + (std::size_t)k * N + j;
        const __m256 b0 = _mm256_loadu_ps(b), b1 = _mm256_loadu_ps(b + 8);
        for (int r = 0; r < MR; ++r) {
            const __m256 a = _mm256_broadcast_ss(A + (std::size_t)(i + r) * K + k);
            c[r][0] = _mm256_fmadd_ps(a, b0, c[r][0]);
            c[r][1] = _mm256_fmadd_ps(a, b1, c[r][1]);
        }
    }
    for (int r = 0; r < MR; ++r) {
        _mm256_storeu_ps(C + (std::size_t)(i + r) * N + j, c[r][0]);
        _mm256_storeu_ps(C + (std::size_t)(i + r) * N + j + 8, c[r][1]);
    }
#else
    float c[MR][NR];
    for (int r = 0; r < MR; ++r)
        for (int x = 0; x < NR; ++x) c[r][x] = C[(std::size_t)(i + r) * N + j + x];
    for (int k = kk; k < kend; ++k) {
        const float* b = B + (std::size_t)k * N + j;
        for (int r = 0; r < MR; ++r) {
            const float a = A[(std::size_t)(i + r) * K + k];
            for (int x = 0; x < NR; ++x) c[r][x] += a * b[x];
        }
    }
    for (int r = 0; r < MR; ++r)
        for (int x = 0; x < NR; ++x) C[(std::size_t)(i + r) * N + j + x] = c[r][x];
#endif
}

// Dense GEMM, B row-major. Threads own blocks of 48 rows of C (no races). Inside: a
// KB x NB panel of B (256 x 256 floats = 256 KiB, L2-resident) is reused by every row
// block; 6x16 register tile.
void gemm_dense(const float* A, const float* B, float* C, int M, int N, int K, int tb = 256) {
    // tb = KB = NB: B panel is tb x tb floats (256 -> 256 KiB, sized for the 2 MiB L2)
    constexpr int MB = 48;
    const int KB = tb > 0 ? tb : 256, NB = KB;
    std::memset(C, 0, sizeof(float) * (std::size_t)M * N);
#pragma omp parallel for schedule(dynamic, 1)
    for (int ii = 0; ii < M; ii += MB) {
        const int iend = std::min(M, ii + MB);
        for (int jj = 0; jj < N; jj += NB) {
            const int jend = std::min(N, jj + NB);
            for (int kk = 0; kk < K; kk += KB) {
                const int kend = std::min(K, kk + KB);
                int i = ii;
                for (; i + MR <= iend; i += MR) {
                    int j = jj;
                    for (; j + NR <= jend; j += NR) micro_6x16(A, B, C, N, K, i, j, kk, kend);
                    for (int r = 0; r < MR; ++r)  // column remainder
                        for (int k = kk; k < kend; ++k) {
                            const float a = A[(std::size_t)(i + r) * K + k];
                            for (int x = j; x < jend; ++x) C[(std::size_t)(i + r) * N + x] += a * B[(std::size_t)k * N + x];
                        }
                }
                for (; i < iend; ++i)  // row remainder
                    for (int k = kk; k < kend; ++k) {
                        const float a = A[(std::size_t)i * K + k];
                        for (int x = jj; x < jend; ++x) C[(std::size_t)i * N + x] += a * B[(std::size_t)k * N + x];
                    }
            }
        }
    }
}

// Dense GEMM with B column-major (Bc[j*K + k]): every C entry is a dot product of a
// contiguous A row and a contiguous B column; 8 partial sums so the SIMD build can use
// one vector accumulator without -ffast-math.
void gemm_dense_colB(const float* A, const float* Bc, float* C, int M, int N, int K) {
#pragma omp parallel for schedule(dynamic, 4)
    for (int i = 0; i < M; ++i) {
        const float* a = A + (std::size_t)i * K;
        for (int j = 0; j < N; ++j) {
            const float* b = Bc + (std::size_t)j * K;
            float s[8] = {0, 0, 0, 0, 0, 0, 0, 0};
            int k = 0;
            for (; k + 8 <= K; k += 8)
                for (int x = 0; x < 8; ++x) s[x] += a[k + x] * b[k + x];
            float t = 0;
            for (; k < K; ++k) t += a[k] * b[k];
            C[(std::size_t)i * N + j] = ((s[0] + s[4]) + (s[1] + s[5])) + ((s[2] + s[6]) + (s[3] + s[7])) + t;
        }
    }
}

// CSR x dense (B row-major). Rows of C are independent; dynamic schedule absorbs uneven
// row lengths. `tile` = width of the C/B column strip processed per pass (0 = all of N).
void spmm_csr(const CSR& A, const float* B, float* C, int N, int tile) {
    const int M = A.rows;
    const int tw = tile > 0 ? tile : N;
#pragma omp parallel for schedule(dynamic, 16)
    for (int i = 0; i < M; ++i) {
        float* c = C + (std::size_t)i * N;
        std::memset(c, 0, sizeof(float) * N);
        for (int j0 = 0; j0 < N; j0 += tw) {
            const int j1 = std::min(N, j0 + tw);
            for (int p = A.ptr[i]; p < A.ptr[i + 1]; ++p) {
                const float v = A.val[p];
                const float* b = B + (std::size_t)A.idx[p] * N;
                for (int j = j0; j < j1; ++j) c[j] += v * b[j];
            }
        }
    }
}

// Same as spmm_csr but with a static schedule (equal row counts per thread): the
// "obvious" parallelisation, used to show load imbalance on skewed rows.
void spmm_csr_static(const CSR& A, const float* B, float* C, int N) {
    const int M = A.rows;
#pragma omp parallel for schedule(static)
    for (int i = 0; i < M; ++i) {
        float* c = C + (std::size_t)i * N;
        std::memset(c, 0, sizeof(float) * N);
        for (int p = A.ptr[i]; p < A.ptr[i + 1]; ++p) {
            const float v = A.val[p];
            const float* b = B + (std::size_t)A.idx[p] * N;
            for (int j = 0; j < N; ++j) c[j] += v * b[j];
        }
    }
}

// CSC x dense (B row-major). Columns of A scatter into rows of C, so threads split the
// N columns of B/C into strips (each thread owns its strip of every C row).
void spmm_csc(const CSR& At /* CSC: ptr over K */, const float* B, float* C, int M, int N, int tile) {
    std::memset(C, 0, sizeof(float) * (std::size_t)M * N);
    const int K = At.rows;
    const int nt = omp_get_max_threads();
    const int tw = tile > 0 ? tile : std::max(16, (N + nt - 1) / nt);
    const int strips = (N + tw - 1) / tw;
#pragma omp parallel for schedule(dynamic, 1)
    for (int s = 0; s < strips; ++s) {
        const int j0 = s * tw, j1 = std::min(N, j0 + tw);
        for (int k = 0; k < K; ++k) {
            const float* b = B + (std::size_t)k * N;
            for (int p = At.ptr[k]; p < At.ptr[k + 1]; ++p) {
                const float v = At.val[p];
                float* c = C + (std::size_t)At.idx[p] * N;
                for (int j = j0; j < j1; ++j) c[j] += v * b[j];
            }
        }
    }
}

// CSR x dense with B column-major: "each output is a sparse dot product with a contiguous
// B column". Looks cache-friendly, but the nonzero column indices turn every B access
// into a gather and the inner loop cannot be vectorized along N.
void spmm_csr_colB(const CSR& A, const float* Bc, float* C, int N) {
    const int M = A.rows, K = A.cols;
#pragma omp parallel for schedule(dynamic, 16)
    for (int i = 0; i < M; ++i)
        for (int j = 0; j < N; ++j) {
            const float* b = Bc + (std::size_t)j * K;
            float s = 0;
            for (int p = A.ptr[i]; p < A.ptr[i + 1]; ++p) s += A.val[p] * b[A.idx[p]];
            C[(std::size_t)i * N + j] = s;
        }
}

// ---------------------------------------------------------------- verification
double ref_entry(const std::vector<float>& A, const std::vector<float>& B, int N, int K, int i, int j,
                 double* mag) {
    double s = 0, m = 0;
    for (int k = 0; k < K; ++k) {
        double t = (double)A[(std::size_t)i * K + k] * B[(std::size_t)k * N + j];
        s += t;
        m += std::fabs(t);
    }
    *mag = m;
    return s;
}

double check(const std::vector<float>& A, const std::vector<float>& B, const float* C, int M, int N,
             int K, int samples, unsigned seed) {
    std::mt19937 rng(seed ^ 0xC0FFEE);
    double worst = 0;
    const bool all = (long long)M * N <= samples;
    const long long total = all ? (long long)M * N : samples;
    for (long long s = 0; s < total; ++s) {
        int i = all ? (int)(s / N) : (int)(rng() % M);
        int j = all ? (int)(s % N) : (int)(rng() % N);
        double mag;
        double r = ref_entry(A, B, N, K, i, j, &mag);
        double e = std::fabs(C[(std::size_t)i * N + j] - r) / (mag + 1e-30);
        if (mag == 0) e = std::fabs(C[(std::size_t)i * N + j]);
        worst = std::max(worst, e);
    }
    return worst;
}

// ---------------------------------------------------------------- peak / bandwidth
double fma_peak(double seconds) {
    double flops = 0;
#pragma omp parallel reduction(+ : flops)
    {
#if defined(SIMD_BUILD)
        // distinct start values + an asm barrier: identical chains were merged into one by GCC
        __m256 a0 = _mm256_set1_ps(1.00f), a1 = _mm256_set1_ps(1.01f), a2 = _mm256_set1_ps(1.02f),
               a3 = _mm256_set1_ps(1.03f), a4 = _mm256_set1_ps(1.04f), a5 = _mm256_set1_ps(1.05f),
               a6 = _mm256_set1_ps(1.06f), a7 = _mm256_set1_ps(1.07f), a8 = _mm256_set1_ps(1.08f),
               a9 = _mm256_set1_ps(1.09f), a10 = _mm256_set1_ps(1.10f), a11 = _mm256_set1_ps(1.11f);
        const __m256 m = _mm256_set1_ps(0.999999f), c = _mm256_set1_ps(1e-7f);
        long iters = 0;
        const double end = now() + seconds;
        while (now() < end) {
            for (int r = 0; r < 4096; ++r) {
                a0 = _mm256_fmadd_ps(a0, m, c); a1 = _mm256_fmadd_ps(a1, m, c); a2 = _mm256_fmadd_ps(a2, m, c);
                a3 = _mm256_fmadd_ps(a3, m, c); a4 = _mm256_fmadd_ps(a4, m, c); a5 = _mm256_fmadd_ps(a5, m, c);
                a6 = _mm256_fmadd_ps(a6, m, c); a7 = _mm256_fmadd_ps(a7, m, c); a8 = _mm256_fmadd_ps(a8, m, c);
                a9 = _mm256_fmadd_ps(a9, m, c); a10 = _mm256_fmadd_ps(a10, m, c); a11 = _mm256_fmadd_ps(a11, m, c);
                asm volatile("" : "+x"(a0), "+x"(a1), "+x"(a2), "+x"(a3), "+x"(a4), "+x"(a5), "+x"(a6),
                             "+x"(a7), "+x"(a8), "+x"(a9), "+x"(a10), "+x"(a11));
            }
            iters += 4096;
        }
        __m256 s = _mm256_add_ps(_mm256_add_ps(_mm256_add_ps(a0, a1), _mm256_add_ps(a2, a3)),
                                 _mm256_add_ps(_mm256_add_ps(a4, a5), _mm256_add_ps(a6, a7)));
        s = _mm256_add_ps(s, _mm256_add_ps(_mm256_add_ps(a8, a9), _mm256_add_ps(a10, a11)));
        float out[8];
        _mm256_storeu_ps(out, s);
        if (out[0] == 12345.0f) std::cout << "";
        flops += (double)iters * 12 * 8 * 2;
#else
        float a0 = 1.00f, a1 = 1.01f, a2 = 1.02f, a3 = 1.03f, a4 = 1.04f, a5 = 1.05f, a6 = 1.06f,
              a7 = 1.07f, a8 = 1.08f, a9 = 1.09f, a10 = 1.10f, a11 = 1.11f;
        const float m = 0.999999f, c = 1e-7f;
        long iters = 0;
        const double end = now() + seconds;
        while (now() < end) {
            for (int r = 0; r < 4096; ++r) {  // each line contracts to one scalar FMA
                a0 = a0 * m + c; a1 = a1 * m + c; a2 = a2 * m + c; a3 = a3 * m + c;
                a4 = a4 * m + c; a5 = a5 * m + c; a6 = a6 * m + c; a7 = a7 * m + c;
                a8 = a8 * m + c; a9 = a9 * m + c; a10 = a10 * m + c; a11 = a11 * m + c;
                asm volatile("" : "+x"(a0), "+x"(a1), "+x"(a2), "+x"(a3), "+x"(a4), "+x"(a5), "+x"(a6),
                             "+x"(a7), "+x"(a8), "+x"(a9), "+x"(a10), "+x"(a11));
            }
            iters += 4096;
        }
        if (a0 + a1 + a2 + a3 + a4 + a5 + a6 + a7 + a8 + a9 + a10 + a11 == 12345.0f) std::cout << "";
        flops += (double)iters * 12 * 2;
#endif
    }
    return flops / seconds / 1e9;
}

double triad_bw(std::size_t n, int reps) {
    Buf<float> a(n), b(n), c(n);
#pragma omp parallel for schedule(static)
    for (std::size_t i = 0; i < n; ++i) { a[i] = 0; b[i] = 1; c[i] = 2; }
    double best = 1e30;
    for (int r = 0; r < reps; ++r) {
        const double t0 = now();
#pragma omp parallel for schedule(static)
        for (std::size_t i = 0; i < n; ++i) a[i] = b[i] + 0.5f * c[i];
        best = std::min(best, now() - t0);
    }
    if (a[n / 2] != 2.0f) std::cerr << "triad check failed\n";
    return 12.0 * n / best / 1e9;  // STREAM convention: 3 x 4 bytes per element
}

long cur_mhz(int cpu) {
    std::ifstream f("/sys/devices/system/cpu/cpu" + std::to_string(cpu) + "/cpufreq/scaling_cur_freq");
    long v = -1;
    f >> v;
    return v > 0 ? v / 1000 : -1;
}

// ---------------------------------------------------------------- self test
int selftest() {
    struct Case { int M, N, K; double d; const char* st; };
    const Case cases[] = {{1, 1, 1, 1.0, "uniform"},      {5, 17, 3, 0.5, "uniform"},
                          {37, 61, 29, 0.1, "uniform"},   {64, 64, 64, 1.0, "uniform"},
                          {100, 33, 257, 0.02, "uniform"}, {67, 130, 300, 0.0, "uniform"},
                          {96, 80, 120, 0.1, "block"},     {200, 50, 150, 0.05, "powerlaw"}, {150, 40, 90, 0.1, "powerlaw_sorted"},
                          {300, 257, 129, 0.3, "uniform"}};
    int fails = 0;
    std::cout << "M,N,K,density,structure,threads,kernel,tile,nnz,max_err,pass\n";
    for (const Case& c : cases)
        for (int t : {1, 2, 4}) {
            omp_set_num_threads(t);
            std::vector<float> A, B((std::size_t)c.K * c.N), Bc((std::size_t)c.K * c.N);
            make_A(A, c.M, c.K, c.d, c.st, 7);
            std::mt19937 rng(11);
            std::uniform_real_distribution<float> u(-1, 1);
            for (auto& b : B) b = u(rng);
            for (int k = 0; k < c.K; ++k)
                for (int j = 0; j < c.N; ++j) Bc[(std::size_t)j * c.K + k] = B[(std::size_t)k * c.N + j];
            CSR s = dense_to_csr(A, c.M, c.K);
            CSR cc = csr_to_csc(s);
            std::vector<float> C((std::size_t)c.M * c.N);
            auto run = [&](const char* name, int tile, auto fn) {
                std::fill(C.begin(), C.end(), 777.0f);  // stale data must be overwritten
                fn();
                double e = check(A, B, C.data(), c.M, c.N, c.K, 1 << 30, 1);
                bool ok = e < 1e-5;
                fails += !ok;
                std::printf("%d,%d,%d,%g,%s,%d,%s,%d,%zu,%.3g,%d\n", c.M, c.N, c.K, c.d, c.st, t, name, tile,
                            s.val.size(), e, ok);
            };
            for (int tb : {0, 32, 40})
                run("dense", tb, [&] { gemm_dense(A.data(), B.data(), C.data(), c.M, c.N, c.K, tb); });
            run("dense_colB", 0, [&] { gemm_dense_colB(A.data(), Bc.data(), C.data(), c.M, c.N, c.K); });
            for (int tile : {0, 16, 7})
                run("csr", tile, [&] { spmm_csr(s, B.data(), C.data(), c.N, tile); });
            run("csr_static", 0, [&] { spmm_csr_static(s, B.data(), C.data(), c.N); });
            for (int tile : {0, 16})
                run("csc", tile, [&] { spmm_csc(cc, B.data(), C.data(), c.M, c.N, tile); });
            run("csr_colB", 0, [&] { spmm_csr_colB(s, Bc.data(), C.data(), c.N); });
        }
    std::cerr << (fails ? "SELFTEST FAILED: " : "selftest passed, failures: ") << fails << "\n";
    return fails ? 1 : 0;
}

}  // namespace

int main(int argc, char** argv) {
    std::map<std::string, std::string> o = {{"kernel", "dense"}, {"M", "1024"}, {"N", "1024"},
                                            {"K", "1024"},       {"density", "0.01"}, {"structure", "uniform"},
                                            {"threads", "1"},    {"tile", "0"},  {"seed", "1"},
                                            {"min_time", "0.3"}, {"max_reps", "2000"}, {"samples", "512"}};
    for (int i = 1; i + 1 < argc; i += 2) {
        std::string k = argv[i];
        if (k.rfind("--", 0) != 0 || !o.count(k.substr(2))) { std::cerr << "unknown option " << k << "\n"; return 2; }
        o[k.substr(2)] = argv[i + 1];
    }
    if (argc % 2 == 0) { std::cerr << "options come in --name value pairs\n"; return 2; }
    const std::string kernel = o["kernel"];
    const int threads = std::stoi(o["threads"]);
    omp_set_num_threads(threads);
    if (kernel == "selftest") return selftest();

    const int M = std::stoi(o["M"]), N = std::stoi(o["N"]), K = std::stoi(o["K"]);
    const double d = std::stod(o["density"]), min_time = std::stod(o["min_time"]);
    const int tile = std::stoi(o["tile"]), max_reps = std::stoi(o["max_reps"]);
    const unsigned seed = std::stoul(o["seed"]);

    // header-less CSV row; scripts add the header
    auto cpus = [&] {
        std::vector<int> v(threads);
#pragma omp parallel
        v[omp_get_thread_num()] = sched_getcpu();
        std::string s;
        for (int c : v) s += (s.empty() ? "" : "|") + std::to_string(c);
        return s;
    };

    if (kernel == "peak" || kernel == "triad") {
        double r = kernel == "peak" ? fma_peak(min_time) : triad_bw((std::size_t)M * 1024 * 1024 / 4, 10);
        std::printf("%s,%s,%d,%.3f,%s,%ld\n", kernel.c_str(), BUILD_NAME, threads, r, cpus().c_str(), cur_mhz(0));
        return 0;
    }

    std::vector<float> A, B((std::size_t)K * N);
    make_A(A, M, K, d, o["structure"], seed);
    {
        std::mt19937 rng(seed + 1);
        std::uniform_real_distribution<float> u(-1, 1);
        for (auto& b : B) b = u(rng);
    }
    // Conversion costs are measured for every run (single-threaded, as written above).
    double t0 = now();
    CSR s = dense_to_csr(A, M, K);
    const double conv_csr = now() - t0;
    CSR cc;
    double conv_csc = 0;
    if (kernel == "csc") { t0 = now(); cc = csr_to_csc(s); conv_csc = now() - t0; }
    std::vector<float> Bc;
    double conv_layout = 0;
    if (kernel == "dense_colB" || kernel == "csr_colB") {
        t0 = now();
        Bc.resize(B.size());
        for (int k = 0; k < K; ++k)
            for (int j = 0; j < N; ++j) Bc[(std::size_t)j * K + k] = B[(std::size_t)k * N + j];
        conv_layout = now() - t0;
    }
    Buf<float> C((std::size_t)M * N);
    std::memset(C.p, 0, sizeof(float) * C.n);

    std::function<void()> fn;
    if (kernel == "dense") fn = [&] { gemm_dense(A.data(), B.data(), C.p, M, N, K, tile); };
    else if (kernel == "dense_colB") fn = [&] { gemm_dense_colB(A.data(), Bc.data(), C.p, M, N, K); };
    else if (kernel == "csr") fn = [&] { spmm_csr(s, B.data(), C.p, N, tile); };
    else if (kernel == "csr_static") fn = [&] { spmm_csr_static(s, B.data(), C.p, N); };
    else if (kernel == "csc") fn = [&] { spmm_csc(cc, B.data(), C.p, M, N, tile); };
    else if (kernel == "csr_colB") fn = [&] { spmm_csr_colB(s, Bc.data(), C.p, N); };
    else { std::cerr << "unknown kernel " << kernel << "\n"; return 2; }

    fn();  // warm-up (also first touch of C)
    std::vector<double> times;
    double spent = 0;
    while ((spent < min_time || times.size() < 3) && (int)times.size() < max_reps) {
        const double a = now();
        fn();
        const double t = now() - a;
        times.push_back(t);
        spent += t;
    }
    const long mhz = cur_mhz(0);
    std::vector<double> st(times);
    std::sort(st.begin(), st.end());
    const double med = st[st.size() / 2];
    const double err = check(A, B, C.p, M, N, K, std::stoi(o["samples"]), seed);
    const double nnz = (double)s.val.size();
    const bool dense_k = kernel.rfind("dense", 0) == 0;
    const double useful = dense_k ? 2.0 * M * N * K : 2.0 * nnz * N;
    std::printf("%s,%s,%d,%d,%d,%g,%s,%.0f,%.6f,%d,%d,%.6f,%.6f,%zu,%.4f,%.4f,%.3g,%.6f,%.6f,%.6f,%s,%ld\n",
                kernel.c_str(), BUILD_NAME, M, N, K, d, o["structure"].c_str(), nnz, nnz / ((double)M * K),
                threads, tile, med, st.front(), times.size(), useful / med / 1e9,
                2.0 * M * N * K / med / 1e9, err, conv_csr, conv_csc, conv_layout, cpus().c_str(), mhz);
    return err < 1e-4 ? 0 : 3;
}
