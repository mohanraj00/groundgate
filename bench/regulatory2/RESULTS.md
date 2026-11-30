# Regulatory held-out results

The run covers 14 held-out parts. This split is the second held-out split of the regulatory family (#750). It measures #735 and #736 cause 1. The profile is calibrated on the 5 calibration parts of bench/regulatory. I did the run on 2026-11-30 at commit 98aa3865, the release candidate, with no change to `src/`. The run record has no commit member, so this text gives the commit. The bound in this report is the plain Clopper-Pearson bound of `score.py` for each value, not a bound by document cluster.

The miss rate counts labels with a value that got no admitted right value. The bound is the one-sided 95% upper bound on the admitted error rate.

| Group | Slots | With value | Admitted right | Escapes | Reviews | Invalid | Miss rate | Bound |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Total | 65 | 51 | 30 | 2 | 2 | 0 | 41.18% | 18.39% |
| Field: definition | 7 | 7 | 6 | 0 | 0 | 0 | 14.29% | 39.30% |
| Field: effective_date | 14 | 2 | 1 | 0 | 0 | 0 | 50.00% | 95.00% |
| Field: section_text | 28 | 28 | 15 | 1 | 0 | 0 | 46.43% | 26.40% |
| Field: table_rows | 4 | 4 | 2 | 0 | 2 | 0 | 50.00% | 77.64% |
| Field: table_value | 12 | 10 | 6 | 1 | 0 | 0 | 40.00% | 52.07% |
| Kind: date | 14 | 2 | 1 | 0 | 0 | 0 | 50.00% | 95.00% |
| Kind: number | 12 | 10 | 6 | 1 | 0 | 0 | 40.00% | 52.07% |
| Kind: passage | 35 | 35 | 21 | 1 | 0 | 0 | 40.00% | 19.81% |
| Kind: record | 4 | 4 | 2 | 0 | 2 | 0 | 50.00% | 77.64% |
