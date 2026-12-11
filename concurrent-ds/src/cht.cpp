// Concurrent hash table: coarse-grained locking vs. lock striping, plus false-sharing and
// race-detection experiments.
//
// Data structure: separate chaining, fixed power-of-two bucket count (no resizing), uint64 keys and
// uint64 values. API: find(k, &v), insert(k, v) (no-op if present), erase(k).
//
// Synchronization: bucket b is protected by stripe lock (b mod S). S = 1 is the coarse-grained
// baseline (one global lock). The lock type is a template parameter:
//   MutexL  std::mutex (futex based)      SpinL  test-and-test-and-set spinlock (4 bytes)
//   RwL     std::shared_mutex (find takes it shared)
// Stripe locks are either padded to one 64-byte line each, or packed back to back.
//
// INVARIANTS (checked by validate()):
//   I1  every node reachable from bucket b has bucket(key) == b
//   I2  a key appears at most once in the table
//   I3  stripe_count[s] == number of nodes in the buckets of stripe s
//   I4  (with a workload log) prefill + successful inserts - successful erases == size
// LOCK ORDERING / DEADLOCK: every operation holds exactly one stripe lock and acquires no other lock
//   while holding it (node allocation happens before locking, node recycling after unlocking), so a
//   cycle in the waits-for graph is impossible.
// MEMORY SAFETY: nodes are never returned to the OS while the table exists. An erased node is
//   unlinked under its stripe lock and recycled only after that lock is released; every reader of
//   that chain holds the same lock, so no reader can still be traversing it. That argument requires
//   ALL readers to lock: find_unlocked() (pitfall only) breaks it.
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <mutex>
#include <new>
#include <shared_mutex>
#include <sstream>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

#include <pthread.h>
#include <sched.h>
#include <x86intrin.h>

using u64 = uint64_t;
using i64 = int64_t;
using Clock = std::chrono::steady_clock;
static double now_s() { return std::chrono::duration<double>(Clock::now().time_since_epoch()).count(); }
[[noreturn]] static void die(const char* m) { fprintf(stderr, "error: %s\n", m); exit(2); }

static inline u64 fmix64(u64 k) {
    k ^= k >> 33; k *= 0xff51afd7ed558ccdULL; k ^= k >> 33; k *= 0xc4ceb9fe1a85ec53ULL; k ^= k >> 33; return k;
}
static inline u64 splitmix(u64 x) {
    x += 0x9E3779B97F4A7C15ULL; x ^= x >> 30; x *= 0xbf58476d1ce4e5b9ULL; x ^= x >> 27; x *= 0x94d049bb133111ebULL; return x ^ (x >> 31);
}
struct Rng {
    u64 s;
    explicit Rng(u64 seed) : s(splitmix(seed) | 1) {}
    inline u64 next() { s ^= s >> 12; s ^= s << 25; s ^= s >> 27; return s * 2685821657736338717ULL; }
    inline double unif() { return (double)(next() >> 11) * (1.0 / 9007199254740992.0); }
};

// ---------------------------------------------------------------- locks
struct MutexL {
    std::mutex m;
    void lock() { m.lock(); } void unlock() { m.unlock(); }
    void rlock() { m.lock(); } void runlock() { m.unlock(); }
};
struct SpinL {
    std::atomic<int> f{0};
    void lock() {
        for (;;) {
            if (!f.exchange(1, std::memory_order_acquire)) return;
            while (f.load(std::memory_order_relaxed)) _mm_pause();
        }
    }
    void unlock() { f.store(0, std::memory_order_release); }
    void rlock() { lock(); } void runlock() { unlock(); }
};
struct RwL {
    std::shared_mutex m;
    void lock() { m.lock(); } void unlock() { m.unlock(); }
    void rlock() { m.lock_shared(); } void runlock() { m.unlock_shared(); }
};

// ---------------------------------------------------------------- nodes
struct Node { u64 key, val; Node* next; };
// Per-thread node pool. Nodes migrate between pools (inserted by one thread, erased by another);
// the free list itself is only touched by its owner, so it needs no synchronization.
struct Pool {
    std::vector<Node*> chunks, free_;
    ~Pool() { for (Node* c : chunks) delete[] c; }
    Node* get() {
        if (free_.empty()) { Node* c = new Node[4096]; chunks.push_back(c); for (int i = 4095; i >= 0; i--) free_.push_back(c + i); }
        Node* n = free_.back(); free_.pop_back(); return n;
    }
    void put(Node* n) { free_.push_back(n); }
    // Top up to m free nodes, taking recycled nodes from `donor` first, then fresh chunks; every
    // node is written once here so first-touch page faults never land inside a timed phase.
    void reserve(size_t m, Pool* donor = nullptr) {
        while (donor && donor != this && free_.size() < m && !donor->free_.empty()) { free_.push_back(donor->free_.back()); donor->free_.pop_back(); }
        while (free_.size() < m) { Node* c = new Node[4096]; chunks.push_back(c); for (int i = 4095; i >= 0; i--) free_.push_back(c + i); }
        for (Node* n : free_) n->next = nullptr;
    }
};

// ---------------------------------------------------------------- table
struct alignas(64) PaddedCount { i64 c = 0; };

template <class L>
struct Table {
    u64 nb, bmask, ns, smask;
    Node** buckets;
    uint8_t* lockmem; size_t stride;
    std::vector<PaddedCount> scount;
    bool use_global = false;
    alignas(64) std::atomic<i64> gcount{0};
    char pad_[64];

    Table(u64 nbuckets, u64 nstripes, bool padded, bool global_count) {
        nb = nbuckets; bmask = nb - 1; ns = nstripes; smask = ns - 1;
        if ((nb & bmask) || (ns & smask)) die("bucket and stripe counts must be powers of two");
        buckets = (Node**)aligned_alloc(64, std::max<size_t>(64, nb * sizeof(Node*)));
        memset(buckets, 0, nb * sizeof(Node*));
        stride = padded ? 64 : sizeof(L);
        lockmem = (uint8_t*)aligned_alloc(64, ((ns * stride + 63) / 64) * 64 + 64);
        for (u64 s = 0; s < ns; s++) new (lockmem + s * stride) L();
        scount.resize(ns);
        use_global = global_count;
    }
    ~Table() {
        for (u64 s = 0; s < ns; s++) lk(s).~L();
        free(lockmem); free(buckets);
    }
    inline L& lk(u64 s) { return *reinterpret_cast<L*>(lockmem + s * stride); }
    inline u64 bucket(u64 k) const { return fmix64(k) & bmask; }

    bool find(u64 k, u64* v) {
        u64 b = bucket(k); L& l = lk(b & smask);
        l.rlock();
        for (Node* p = buckets[b]; p; p = p->next)
            if (p->key == k) { *v = p->val; l.runlock(); return true; }
        l.runlock();
        return false;
    }
    // Inserts `fresh` (already holding k, v) unless k is present. Returns true if it was linked.
    bool insert(Node* fresh) {
        u64 b = bucket(fresh->key), s = b & smask; L& l = lk(s);
        l.lock();
        for (Node* p = buckets[b]; p; p = p->next)
            if (p->key == fresh->key) { l.unlock(); return false; }
        fresh->next = buckets[b]; buckets[b] = fresh; scount[s].c++;
        if (use_global) gcount.fetch_add(1, std::memory_order_relaxed);
        l.unlock();
        return true;
    }
    // Unlinks k; returns the node (caller recycles it after this returns) or nullptr.
    Node* erase(u64 k) {
        u64 b = bucket(k), s = b & smask; L& l = lk(s);
        l.lock();
        for (Node** pp = &buckets[b]; *pp; pp = &(*pp)->next)
            if ((*pp)->key == k) {
                Node* n = *pp; *pp = n->next; scount[s].c--;
                if (use_global) gcount.fetch_sub(1, std::memory_order_relaxed);
                l.unlock(); return n;
            }
        l.unlock();
        return nullptr;
    }
    // --- pitfall variants (only used by the pitfall/TSan experiments) ---
    // "Insert without the duplicate scan, the caller already checked with find()".
    void insert_nocheck(Node* fresh) {
        u64 b = bucket(fresh->key), s = b & smask; L& l = lk(s);
        l.lock();
        fresh->next = buckets[b]; buckets[b] = fresh; scount[s].c++;
        l.unlock();
    }
    // "Lookups don't modify anything, so they don't need the lock".
    bool find_unlocked(u64 k, u64* v) {
        for (Node* p = buckets[bucket(k)]; p; p = p->next)
            if (p->key == k) { *v = p->val; return true; }
        return false;
    }

    struct Check { bool ok; u64 size, duplicates, misplaced; i64 count_sum; };
    Check validate() {
        std::vector<u64> keys; u64 mis = 0; std::vector<i64> per(ns, 0);
        for (u64 b = 0; b < nb; b++)
            for (Node* p = buckets[b]; p; p = p->next) { keys.push_back(p->key); mis += bucket(p->key) != b; per[b & smask]++; }
        std::sort(keys.begin(), keys.end());
        u64 dup = 0; for (size_t i = 1; i < keys.size(); i++) dup += keys[i] == keys[i - 1];
        i64 sum = 0; bool counts_ok = true;
        for (u64 s = 0; s < ns; s++) { sum += scount[s].c; counts_ok &= scount[s].c == per[s]; }
        if (use_global) counts_ok &= gcount.load() == (i64)keys.size();
        return {mis == 0 && dup == 0 && counts_ok && sum == (i64)keys.size(), keys.size(), dup, mis, sum};
    }
    void clear_into(Pool& p) {  // single-threaded
        for (u64 b = 0; b < nb; b++) { for (Node* q = buckets[b]; q;) { Node* nx = q->next; p.put(q); q = nx; } buckets[b] = nullptr; }
        for (auto& c : scount) c.c = 0;
        gcount = 0;
    }
};

// ---------------------------------------------------------------- options, pinning, timing
struct Opts {
    std::map<std::string, std::string> kv;
    std::string s(const char* k, const char* d) const { auto it = kv.find(k); return it == kv.end() ? d : it->second; }
    double d(const char* k, double v) const { auto it = kv.find(k); return it == kv.end() ? v : atof(it->second.c_str()); }
    long l(const char* k, long v) const { auto it = kv.find(k); return it == kv.end() ? v : atol(it->second.c_str()); }
};
static std::vector<int> parse_cpus(const std::string& s) {
    std::vector<int> v; std::stringstream ss(s); std::string x;
    while (std::getline(ss, x, ',')) v.push_back(atoi(x.c_str()));
    return v;
}
static void pin(int cpu) {
    cpu_set_t set; CPU_ZERO(&set); CPU_SET(cpu, &set);
    pthread_setaffinity_np(pthread_self(), sizeof set, &set);
}
static long cur_mhz(int cpu) {
    char path[128]; snprintf(path, sizeof path, "/sys/devices/system/cpu/cpu%d/cpufreq/scaling_cur_freq", cpu);
    std::ifstream f(path); long k = 0; f >> k; return k / 1000;
}
static double tsc_per_ns() {
    double t0 = now_s(); u64 c0 = __rdtsc(); while (now_s() - t0 < 0.1) {}
    return (double)(__rdtsc() - c0) / ((now_s() - t0) * 1e9);
}
static u64 next_pow2(u64 x) { u64 p = 1; while (p < x) p <<= 1; return p; }

// YCSB-style Zipfian generator over [0, n).
struct Zipf {
    u64 n; double theta, zetan, alpha, eta;
    Zipf(u64 n_, double th) : n(n_), theta(th) {
        zetan = 0; for (u64 i = 1; i <= n; i++) zetan += 1.0 / std::pow((double)i, theta);
        double zeta2 = 1.0 + 1.0 / std::pow(2.0, theta);
        alpha = 1.0 / (1.0 - theta);
        eta = (1.0 - std::pow(2.0 / (double)n, 1.0 - theta)) / (1.0 - zeta2 / zetan);
    }
    u64 sample(Rng& r) const {
        double u = r.unif(), uz = u * zetan;
        if (uz < 1.0) return 0;
        if (uz < 1.0 + std::pow(0.5, theta)) return 1;
        u64 v = (u64)((double)n * std::pow(eta * u - eta + 1.0, alpha));
        return v < n ? v : n - 1;
    }
};

// ---------------------------------------------------------------- benchmark
enum Op : u64 { FIND = 0, INS = 1, ERA = 2 };
static const int OPBITS = 62;

struct alignas(64) ThreadStats {
    u64 ops = 0, ins_ok = 0, era_ok = 0, hits = 0;
    std::vector<u64> lat;  // cycles of sampled operations
};

template <class L>
static int bench(const Opts& o) {
    std::string workload = o.s("workload", "mixed");
    u64 n = (u64)o.l("n", 100000);
    int T = (int)o.l("threads", 1);
    u64 S = (u64)o.l("stripes", 1);
    bool padded = o.l("padded", 1), gcount = o.l("global_count", 0);
    double theta = o.d("zipf", 0.0), dur = o.d("duration", 0.4);
    u64 seed = (u64)o.l("seed", 1);
    auto cpus = parse_cpus(o.s("cpus", "0,2,1,3,12,13"));
    if ((int)cpus.size() < T) die("not enough cpus listed");
    const u64 K = 2 * n;                  // key space
    Table<L> t(next_pow2(2 * n), S, padded, gcount);
    std::vector<Pool> pools(T);
    pin(cpus[0]);

    // Prefill: keys k in [0, K) with a hash bit set -> about n keys (not for insert-only).
    u64 prefill = 0;
    auto do_prefill = [&]() {
        prefill = 0;
        for (u64 k = 0; k < K; k++)
            if (splitmix(k ^ (seed << 40)) & 1) { Node* nd = pools[0].get(); nd->key = k; nd->val = k * 3; nd->next = nullptr; t.insert(nd); prefill++; }
    };

    // Per-thread operation streams (pregenerated so RNG cost doesn't differ between workloads).
    const size_t L_OPS = 1 << 18;
    std::vector<std::vector<u64>> streams(T);
    {
        Zipf* z = theta > 0 ? new Zipf(K, theta) : nullptr;
        for (int i = 0; i < T; i++) {
            Rng r(seed * 1000 + (u64)i + 1);
            auto& s = streams[i]; s.resize(L_OPS);
            for (size_t j = 0; j < L_OPS; j++) {
                u64 k = z ? z->sample(r) : r.next() % K;
                if (z) k = (k * 0x9E3779B97F4A7C15ULL) % K;  // scatter hot ranks over the key space
                u64 p = r.next() % 100, op;
                if (workload == "lookup") op = FIND;
                else if (workload == "update") op = p < 50 ? INS : ERA;
                else if (workload == "mixed") op = p < 70 ? FIND : (p < 85 ? INS : ERA);
                else if (workload == "insert") op = INS;
                else die("unknown workload (lookup|insert|update|mixed)");
                s[j] = k | (op << OPBITS);
            }
        }
        delete z;
    }

    std::vector<ThreadStats> st(T);
    std::atomic<int> ready{0}; std::atomic<bool> go{false}, stop{false};
    const u64 KMASK = (1ULL << OPBITS) - 1;

    auto worker_timed = [&](int id) {
        pin(cpus[id]);
        ThreadStats& my = st[id]; my.lat.reserve(1 << 20);
        Pool& pool = pools[id];
        const auto& s = streams[id];
        size_t j = (size_t)(splitmix(id + seed) % L_OPS);
        ready.fetch_add(1);
        while (!go.load(std::memory_order_acquire)) _mm_pause();
        u64 ops = 0, ins_ok = 0, era_ok = 0, hits = 0, v = 0;
        while (true) {
            for (int b = 0; b < 64; b++) {
                u64 e = s[j]; j = (j + 1) & (L_OPS - 1);
                u64 k = e & KMASK, op = e >> OPBITS;
                bool sample = (ops & 15) == 0;
                u64 c0 = sample ? __rdtsc() : 0;
                if (op == FIND) hits += t.find(k, &v);
                else if (op == INS) {
                    Node* nd = pool.get(); nd->key = k; nd->val = k * 3;
                    if (t.insert(nd)) ins_ok++; else pool.put(nd);
                } else {
                    Node* nd = t.erase(k);
                    if (nd) { era_ok++; pool.put(nd); }
                }
                if (sample && my.lat.size() < (1u << 20)) my.lat.push_back(__rdtsc() - c0);
                ops++;
            }
            if (stop.load(std::memory_order_relaxed)) break;
        }
        my.ops = ops; my.ins_ok = ins_ok; my.era_ok = era_ok; my.hits = hits;
    };

    double elapsed = 0; u64 total_ops = 0;
    double tpn = tsc_per_ns();
    if (workload != "insert") {
        do_prefill();
        std::vector<std::thread> th;
        for (int i = 0; i < T; i++) th.emplace_back(worker_timed, i);
        while (ready.load() < T) std::this_thread::yield();
        double t0 = now_s(); go.store(true, std::memory_order_release);
        std::this_thread::sleep_for(std::chrono::duration<double>(dur));
        stop.store(true);
        for (auto& x : th) x.join();
        elapsed = now_s() - t0;
        for (auto& x : st) total_ops += x.ops;
    } else {
        // Insert-only: rounds of (clear, then T threads insert n distinct keys), timed per round.
        std::vector<std::vector<u64>> keys(T);
        for (int i = 0; i < T; i++) for (u64 k = (u64)i; k < n; k += (u64)T) keys[i].push_back(splitmix(k + (seed << 32)) % (1ULL << 60));
        for (int i = 0; i < T; i++) { Rng r(seed + i); for (size_t a = keys[i].size(); a > 1; a--) std::swap(keys[i][a - 1], keys[i][r.next() % a]); }
        while (elapsed < dur) {
            t.clear_into(pools[0]);
            ready = 0; go = false;
            std::vector<double> t_end(T);
            auto w = [&](int id) {
                pin(cpus[id]);
                ThreadStats& my = st[id]; if (my.lat.capacity() == 0) my.lat.reserve(1 << 20);
                Pool& pool = pools[id];
                // move enough nodes into this thread's pool before timing
                ready.fetch_add(1);
                while (!go.load(std::memory_order_acquire)) _mm_pause();
                u64 ins_ok = 0, c = 0;
                for (u64 k : keys[id]) {
                    bool sample = (c++ & 15) == 0; u64 c0 = sample ? __rdtsc() : 0;
                    Node* nd = pool.get(); nd->key = k; nd->val = k;
                    if (t.insert(nd)) ins_ok++; else pool.put(nd);
                    if (sample && my.lat.size() < (1u << 20)) my.lat.push_back(__rdtsc() - c0);
                }
                my.ops += keys[id].size(); my.ins_ok += ins_ok;
            };
            // pre-distribute free nodes so allocation inside the timed phase is a pop, not new[]
            // clear_into returned every node to pools[0]; hand them back out (reserve pools[0] last)
            for (int i = T - 1; i >= 0; i--) pools[i].reserve(keys[i].size() + 16, &pools[0]);
            std::vector<std::thread> th;
            for (int i = 0; i < T; i++) th.emplace_back(w, i);
            while (ready.load() < T) std::this_thread::yield();
            double t0 = now_s(); go.store(true, std::memory_order_release);
            for (auto& x : th) x.join();
            elapsed += now_s() - t0;
            auto c = t.validate();
            if (!c.ok || c.size != n) die("insert-only round produced an invalid table");
        }
        for (auto& x : st) total_ops += x.ops;
    }

    // Validate invariants; for time-based workloads also conservation (I4).
    auto c = t.validate();
    u64 ins = 0, era = 0, hits = 0; for (auto& x : st) { ins += x.ins_ok; era += x.era_ok; hits += x.hits; }
    bool conserved = workload == "insert" ? true : (i64)(prefill + ins - era) == (i64)c.size;
    bool valid = c.ok && conserved;
    std::vector<double> lat;
    for (auto& x : st) for (u64 cyc : x.lat) lat.push_back((double)cyc / tpn);
    auto pct = [&](double p) -> double {
        if (lat.empty()) return NAN;
        size_t i = std::min(lat.size() - 1, (size_t)(p * (double)(lat.size() - 1)));
        std::nth_element(lat.begin(), lat.begin() + (long)i, lat.end()); return lat[i];
    };
    std::string cl; for (int i = 0; i < T; i++) cl += (i ? " " : "") + std::to_string(cpus[i]);
    double mops = (double)total_ops / elapsed / 1e6;
    printf("%s,%llu,%d,%d,%s,%g,%llu,%d,%s,%.4f,%llu,%.4f,%.2f,%.1f,%.1f,%.1f,%.1f,%llu,%llu,%llu,%llu,%d,%ld\n",
           o.s("strategy", "?").c_str(), (unsigned long long)S, (int)padded, (int)gcount, workload.c_str(), theta,
           (unsigned long long)n, T, cl.c_str(), elapsed, (unsigned long long)total_ops, mops, 1e3 * T / mops,
           pct(0.50), pct(0.95), pct(0.99), pct(0.999), (unsigned long long)prefill, (unsigned long long)ins,
           (unsigned long long)era, (unsigned long long)c.size, (int)valid, cur_mhz(cpus[0]));
    if (!valid) { fprintf(stderr, "INVALID: dup=%llu misplaced=%llu conserved=%d\n", (unsigned long long)c.duplicates, (unsigned long long)c.misplaced, (int)conserved); return 3; }
    return 0;
}

// ---------------------------------------------------------------- stress tests
// disjoint: each thread owns keys k with k % T == id and checks every return value against its
//   own sequential reference (std::unordered_map) immediately; final table == union of references.
// shared: all threads hammer the same small key space; per key, (#successful inserts - #successful
//   erases) summed over threads must be 0 or 1 and must equal whether the key is in the final table.
// racy_insert / unlocked_find: the two pitfall variants (see Table).
template <class L>
static int stress(const Opts& o) {
    std::string mode = o.s("mode", "disjoint");
    int T = (int)o.l("threads", 4); u64 S = (u64)o.l("stripes", 4);
    u64 keyspace = (u64)o.l("keys", 512), nb = (u64)o.l("buckets", 64), ops = (u64)o.l("ops", 200000);
    u64 seed = (u64)o.l("seed", 1);
    auto cpus = parse_cpus(o.s("cpus", "0,2,1,3,12,13"));
    Table<L> t(nb, S, o.l("padded", 1), o.l("global_count", 0));
    std::vector<Pool> pools(T);
    std::vector<std::vector<i64>> net(T, std::vector<i64>(keyspace, 0));
    std::atomic<u64> mismatches{0}, ops_done{0};
    std::vector<std::unordered_map<u64, u64>> ref(T);
    std::atomic<int> ready{0}; std::atomic<bool> go{false}, stop_readers{false};
    auto worker = [&](int id) {
        pin(cpus[id % cpus.size()]);
        Rng r(seed * 7919 + (u64)id);
        Pool& pool = pools[id];
        ready.fetch_add(1); while (!go.load()) _mm_pause();
        u64 bad = 0, v;
        for (u64 i = 0; i < ops; i++) {
            u64 p = r.next() % 100;
            if (mode == "disjoint") {
                u64 k = (r.next() % (keyspace / T)) * T + id;
                auto& m = ref[id];
                if (p < 40) {
                    u64 val = r.next(); Node* nd = pool.get(); nd->key = k; nd->val = val;
                    bool ok = t.insert(nd); if (!ok) pool.put(nd);
                    bool exp = !m.count(k); if (exp) m[k] = val;
                    bad += ok != exp;
                } else if (p < 75) {
                    Node* nd = t.erase(k); bool exp = m.erase(k) > 0;
                    bad += (nd != nullptr) != exp; if (nd) pool.put(nd);
                } else {
                    bool f = t.find(k, &v); auto it = m.find(k);
                    bad += f != (it != m.end()); if (f && it != m.end()) bad += v != it->second;
                }
            } else if (mode == "shared") {
                u64 k = r.next() % keyspace;
                if (p < 40) { Node* nd = pool.get(); nd->key = k; nd->val = k; if (t.insert(nd)) net[id][k]++; else pool.put(nd); }
                else if (p < 80) { Node* nd = t.erase(k); if (nd) { net[id][k]--; pool.put(nd); } }
                else { if (t.find(k, &v)) bad += v != k; }
            } else if (mode == "racy_insert") {
                // insert-if-absent built from two individually locked calls (check-then-act)
                u64 k = r.next() % keyspace;
                if (!t.find(k, &v)) { Node* nd = pool.get(); nd->key = k; nd->val = k; t.insert_nocheck(nd); }
            } else if (mode == "unlocked_find") {
                u64 k = r.next() % keyspace;
                if (id == 0) {  // one writer
                    if (p < 50) { Node* nd = pool.get(); nd->key = k; nd->val = k; if (!t.insert(nd)) pool.put(nd); }
                    else { Node* nd = t.erase(k); if (nd) pool.put(nd); }
                } else { if (t.find_unlocked(k, &v)) bad += v != k; }
            } else die("unknown --mode");
        }
        mismatches += bad; ops_done += ops;
    };
    std::vector<std::thread> th;
    for (int i = 0; i < T; i++) th.emplace_back(worker, i);
    while (ready.load() < T) std::this_thread::yield();
    double t0 = now_s(); go = true;
    for (auto& x : th) x.join();
    double el = now_s() - t0;
    auto c = t.validate();
    u64 state_bad = 0;
    if (mode == "disjoint") {
        u64 v; size_t total = 0;
        for (int i = 0; i < T; i++) { total += ref[i].size(); for (auto& kv : ref[i]) { if (!t.find(kv.first, &v) || v != kv.second) state_bad++; } }
        state_bad += total != c.size;
    } else if (mode == "shared") {
        u64 v;
        for (u64 k = 0; k < keyspace; k++) {
            i64 s = 0; for (int i = 0; i < T; i++) s += net[i][k];
            bool in = t.find(k, &v);
            state_bad += (s != 0 && s != 1) || (s == 1) != in;
        }
    }
    bool ok = c.ok && mismatches == 0 && state_bad == 0;
    printf("%s,%s,%d,%llu,%llu,%llu,%llu,%llu,%.3f,%llu,%llu,%llu,%llu,%d\n", o.s("strategy", "?").c_str(), mode.c_str(), T,
           (unsigned long long)S, (unsigned long long)nb, (unsigned long long)keyspace, (unsigned long long)ops_done.load(),
           (unsigned long long)seed, el, (unsigned long long)mismatches.load(), (unsigned long long)state_bad,
           (unsigned long long)c.duplicates, (unsigned long long)c.size, (int)ok);
    return ok ? 0 : 3;
}

// ---------------------------------------------------------------- false-sharing microbenchmark
// T threads each do `iters` relaxed fetch_add on their own counter. layout: padded (one counter per
// 64-byte line), packed (8-byte counters side by side, one line for up to 8 threads) or shared (all
// threads increment the same counter: true sharing, for contrast).
static int falseshare(const Opts& o) {
    int T = (int)o.l("threads", 2); u64 iters = (u64)o.l("iters", 20000000);
    std::string layout = o.s("layout", "padded");
    auto cpus = parse_cpus(o.s("cpus", "0,2,1,3,12,13"));
    size_t stride = layout == "padded" ? 64 : 8;
    uint8_t* mem = (uint8_t*)aligned_alloc(64, 64 * 16);
    memset(mem, 0, 64 * 16);
    auto ctr = [&](int i) { return reinterpret_cast<std::atomic<u64>*>(mem + (layout == "shared" ? 0 : i * stride)); };
    std::atomic<int> ready{0}; std::atomic<bool> go{false};
    std::vector<double> secs(T);
    std::vector<std::thread> th;
    for (int i = 0; i < T; i++) th.emplace_back([&, i]() {
        pin(cpus[i]);
        std::atomic<u64>* c = ctr(i);
        ready.fetch_add(1); while (!go.load()) _mm_pause();
        double t0 = now_s();
        for (u64 k = 0; k < iters; k++) c->fetch_add(1, std::memory_order_relaxed);
        secs[i] = now_s() - t0;
    });
    while (ready.load() < T) std::this_thread::yield();
    go = true;
    for (auto& x : th) x.join();
    u64 sum = 0; for (int i = 0; i < T; i++) sum += ctr(i)->load();
    if (layout == "shared") sum = ctr(0)->load();
    bool ok = sum == iters * (u64)T;
    double mx = *std::max_element(secs.begin(), secs.end()), avg = 0; for (double s : secs) avg += s; avg /= T;
    std::string cl; for (int i = 0; i < T; i++) cl += (i ? " " : "") + std::to_string(cpus[i]);
    printf("%s,%d,%s,%llu,%.4f,%.3f,%.3f,%d,%ld\n", layout.c_str(), T, cl.c_str(), (unsigned long long)iters, mx,
           avg / (double)iters * 1e9, (double)iters * T / mx / 1e6, (int)ok, cur_mhz(cpus[0]));
    free(mem);
    return ok ? 0 : 3;
}

template <template <class> class F>
static int dispatch(const Opts& o) {
    std::string lock = o.s("lock", "mutex");
    if (lock == "mutex") return F<MutexL>::run(o);
    if (lock == "spin") return F<SpinL>::run(o);
    if (lock == "rw") return F<RwL>::run(o);
    die("unknown --lock (mutex|spin|rw)");
}
template <class L> struct BenchF { static int run(const Opts& o) { return bench<L>(o); } };
template <class L> struct StressF { static int run(const Opts& o) { return stress<L>(o); } };

int main(int argc, char** argv) {
    if (argc < 2) { fprintf(stderr, "usage: cht bench|stress|falseshare [--key value ...]\n"); return 2; }
    std::string mode = argv[1]; Opts o;
    for (int i = 2; i + 1 < argc; i += 2) { if (strncmp(argv[i], "--", 2)) die("bad option"); o.kv[argv[i] + 2] = argv[i + 1]; }
    if (mode == "bench") return dispatch<BenchF>(o);
    if (mode == "stress") return dispatch<StressF>(o);
    if (mode == "falseshare") return falseshare(o);
    die("unknown mode");
}
