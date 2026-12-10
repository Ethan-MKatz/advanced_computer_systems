#!/usr/bin/env python3
"""Run every analysis script: processed summaries and all plots."""
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
for name in ["analyze_1_smt.py", "analyze_2_thp.py", "analyze_3_interaction.py",
             "analyze_4_pitfall.py"]:
    print(f"==== {name}")
    runpy.run_path(str(HERE / name), run_name="__main__")
