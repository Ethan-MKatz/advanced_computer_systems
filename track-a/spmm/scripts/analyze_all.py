#!/usr/bin/env python3
"""Run every analysis script: processed summaries and all plots (order matters: 4/5 reads
summaries written by 1/2 and 3)."""
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
for name in ["analyze_1_2_baselines.py", "analyze_3_density.py", "analyze_4_5_ws_roofline.py",
             "analyze_6_pitfall.py"]:
    print(f"==== {name}")
    runpy.run_path(str(HERE / name), run_name="__main__")
