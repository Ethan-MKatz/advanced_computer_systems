"""Exp 1: stress-test and ThreadSanitizer summaries (tables for the report; no plot)."""

import pandas as pd

from cd_style import PROC, RAW


def main():
    PROC.mkdir(parents=True, exist_ok=True)
    st = pd.read_csv(RAW / "1_stress.csv")
    g = st.groupby(["lock", "mode"]).agg(runs=("ok", "size"), passed=("ok", "sum"),
                                         ops=("ops", "sum"), return_mismatches=("return_mismatches", "sum"),
                                         state_mismatches=("state_mismatches", "sum"),
                                         duplicates=("duplicates", "sum")).reset_index()
    g.to_csv(PROC / "1_stress_summary.csv", index=False)
    print(g.to_string(index=False))
    print(f"stress: {int(st['ok'].sum())}/{len(st)} runs passed, {st['ops'].sum() / 1e6:.0f}M operations checked")
    if (st["ok"] != 1).any():
        raise SystemExit("stress-test failures recorded")
    ts = pd.read_csv(RAW / "1_tsan.csv")
    t = ts.groupby("mode").agg(runs=("tsan_exit", "size"), runs_with_warnings=("tsan_warnings", lambda s: int((s > 0).sum())),
                               warnings_total=("tsan_warnings", "sum"),
                               validation_failed=("validation_ok", lambda s: int((s.astype(str) != "1").sum()))).reset_index()
    t.to_csv(PROC / "1_tsan_summary.csv", index=False)
    print(t.to_string(index=False))
    exp = {"disjoint": 0, "shared": 0}
    for m, want in exp.items():
        if t.set_index("mode").loc[m, "runs_with_warnings"] != want:
            raise SystemExit(f"TSan reported races in correct variant '{m}'")


if __name__ == "__main__":
    main()
