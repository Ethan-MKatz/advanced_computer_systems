First full campaign (2026-12-10 02:14-02:22). Superseded because runs shorter than ~6 ms were
capped at 50 repetitions (~50 ms of measurement), which made the multi-threaded sparse points
noisy (e.g. CSR 1% at 4 threads: 2.56 ms in the density sweep vs 1.17 ms in the pitfall run).
The re-run raises the cap to 2000 so every configuration gets >= 0.3 s of timed repetitions,
and adds the degree-sorted power-law structure to the scheduling checkpoint. Kernels were not
changed. Experiment 5 (peak/bandwidth) was not affected and was kept; its raw file is in
results/raw/. Kept for transparency; no plot uses these files.
