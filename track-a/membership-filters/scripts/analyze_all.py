"""Run every analysis script; output goes to results/processed and results/plots."""
import analyze_1_2_space
import analyze_3_lookup
import analyze_4_cache
import analyze_5_dynamic
import analyze_6_7_threads_pitfalls

for m in (analyze_1_2_space, analyze_3_lookup, analyze_4_cache, analyze_5_dynamic, analyze_6_7_threads_pitfalls):
    print(f"==== {m.__name__}")
    m.main()
