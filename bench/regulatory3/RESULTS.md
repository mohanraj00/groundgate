# Regulatory held-out results

The run covers 30 held-out parts. This split is the third held-out split of the regulatory family (#511). It measures the admitted error rate of each proposer and of agreement. The profile is calibrated on the 5 calibration parts of bench/regulatory. I did the run on 2026-11-30 at commit e5399db6, with no change to `src/`. The run record has no commit member, so this text gives the commit. The bound in this report is the plain Clopper-Pearson bound of `score.py` for each value, not a bound by document cluster. Two arms come from the same replies: (a) the frozen profile with `structure` as corroborate, and (b) the same profile with `structure` as admit, from `proposers.py --policy structure=admit`. In both arms, `agreement` admits 44 `table_rows` values with 0 escapes, and `unnamed` admits 27 values with 1 escape. Arm (b) gives no `proposer:structure` group. Limit 1: this setup cannot measure the structure proposer alone. `extract.record_candidates` makes a structure candidate only after the model rows match the source rows, so arms (a) and (b) are equal. Limit 2: under admit, a structure value is the whole XML table, so an arm (b) error can only be a full table that differs from its label. Limit 3, a design input: the blind label passes of bench/regulatory2 marked 13 of 14 `effective_date` slots absent in pass a and 12 in pass b. These labels are published in bench/regulatory2/labels.json. I used only this count, to set `effective_date` to 0 for the label budget. Limit 4: the first table rule, `min_tables` 2, gave 18 parts. I changed it to `min_tables` 1 before the slot draw, because 18 parts cannot give the 30 parts of the split.

The miss rate counts labels with a value that got no admitted right value. The bound is the one-sided 95% upper bound on the admitted error rate.

| Group | Slots | With value | Admitted right | Escapes | Reviews | Invalid | Miss rate | Bound |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Total | 136 | 128 | 70 | 1 | 7 | 0 | 45.31% | 6.51% |
| Field: section_text | 60 | 59 | 16 | 0 | 0 | 0 | 72.88% | 17.07% |
| Field: table_rows | 47 | 47 | 44 | 0 | 3 | 0 | 6.38% | 6.58% |
| Field: table_value | 29 | 22 | 10 | 1 | 4 | 0 | 54.55% | 36.44% |
| Kind: number | 29 | 22 | 10 | 1 | 4 | 0 | 54.55% | 36.44% |
| Kind: passage | 60 | 59 | 16 | 0 | 0 | 0 | 72.88% | 17.07% |
| Kind: record | 47 | 47 | 44 | 0 | 3 | 0 | 6.38% | 6.58% |
