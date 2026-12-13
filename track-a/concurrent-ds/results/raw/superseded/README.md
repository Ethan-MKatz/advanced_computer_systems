# Superseded raw data

`2_scaling_v1.csv` is the first scaling campaign. In that build, `clear_into` returned every node to
thread 0's pool, so before each insert-only round `Pool::reserve` had to `new` fresh, never-touched
chunks for threads 1..T-1, and those threads took first-touch page faults inside the timed region.
`Pool::reserve` now takes recycled nodes from thread 0's pool first and writes every reserved node
once before timing. Only the insert-only workload ever calls `reserve`, so lookup/update/mixed rows
are unaffected; the whole experiment was re-run anyway so that `2_scaling.csv` comes from a single
build. The analysis uses only `../2_scaling.csv`.
