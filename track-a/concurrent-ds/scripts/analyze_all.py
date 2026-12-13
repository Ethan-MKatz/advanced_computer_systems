"""Run every analysis script; output goes to results/processed and results/plots."""
import analyze_1_correctness
import analyze_2_scaling
import analyze_3_4_5

for m in (analyze_1_correctness, analyze_2_scaling, analyze_3_4_5):
    print(f"==== {m.__name__}")
    m.main()
