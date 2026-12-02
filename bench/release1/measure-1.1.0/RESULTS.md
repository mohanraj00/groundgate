# Release set measure on the 1.1.0 release candidate

The run covers 75 held-out members of three kinds, with one model call for each member. The release candidate commit is 21f24365bb97b2c94b07675ce72494441cc2d044, and the run ran on 21f24365bb97b2c94b07675ce72494441cc2d044. The run uses the frozen profile of the 1.0.0 run. No rule, pack or profile was tuned on this set.

The set is not held out any more. The 1.0.0 run published its numbers, and two 1.1.0 changes name this set as their reason. Thus these numbers are a measure of a known set, not a held-out claim.

The 1.0.0 column is the published held-out run. The replay column gives the cached replies of that run to the code of the release candidate, with no model call, so it shows the effect of the code change since the run commit of that run alone. The 1.1.0 column has a new model call for each member.

Each bound is the one-sided 95% upper bound by document cluster: the maximum of the value bound with the design effect of the largest cluster and the document bound. The miss rate and the review share divide by the labels with a value.

Members that the replay cannot use: none.

## Miss rate

| Group | 1.0.0 | Replay | Replay bound | 1.1.0 | 1.1.0 bound |
|---|---:|---:|---:|---:|---:|
| Total | 71.16% | 71.16% | 100.00% | 69.77% | 100.00% |
| Kind: minerals | 96.05% | 96.05% | 100.00% | 92.11% | 100.00% |
| Kind: opinions | 59.74% | 59.74% | 100.00% | 59.74% | 100.00% |
| Kind: reports | 54.84% | 54.84% | 100.00% | 54.84% | 100.00% |
| Field: award_amount | 0.00% | 0.00% | 63.16% | 0.00% | 63.16% |
| Field: cbo_table | 33.33% | 33.33% | 72.87% | 33.33% | 72.87% |
| Field: cbo_total | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |
| Field: decision_date | 4.00% | 4.00% | 17.61% | 4.00% | 17.61% |
| Field: disposition | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |
| Field: events_trends | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |
| Field: panel | 83.33% | 83.33% | 94.10% | 83.33% | 94.10% |
| Field: purpose | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |
| Field: report_date | 4.00% | 4.00% | 17.61% | 4.00% | 17.61% |
| Field: salient_statistics | 88.00% | 88.00% | 96.65% | 76.00% | 88.99% |
| Field: us_production | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |
| Field: world_reserves | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |
| Value kind: date | 4.00% | 4.00% | 12.06% | 4.00% | 12.06% |
| Value kind: number | 91.43% | 91.43% | 99.70% | 91.43% | 99.70% |
| Value kind: passage | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |
| Value kind: record | 80.00% | 80.00% | 88.36% | 74.55% | 83.91% |

## Share of right values sent to review

| Group | 1.0.0 | Replay | Replay bound | 1.1.0 | 1.1.0 bound |
|---|---:|---:|---:|---:|---:|
| Total | 0.47% | 0.47% | 8.64% | 0.47% | 8.64% |
| Kind: minerals | 0.00% | 0.00% | 14.59% | 0.00% | 14.59% |
| Kind: opinions | 1.30% | 1.30% | 22.64% | 1.30% | 22.64% |
| Kind: reports | 0.00% | 0.00% | 18.10% | 0.00% | 18.10% |
| Field: award_amount | 0.00% | 0.00% | 63.16% | 0.00% | 63.16% |
| Field: cbo_table | 0.00% | 0.00% | 39.30% | 0.00% | 39.30% |
| Field: cbo_total | 0.00% | 0.00% | 39.30% | 0.00% | 39.30% |
| Field: decision_date | 4.00% | 4.00% | 17.61% | 4.00% | 17.61% |
| Field: disposition | 0.00% | 0.00% | 11.29% | 0.00% | 11.29% |
| Field: events_trends | 0.00% | 0.00% | 11.29% | 0.00% | 11.29% |
| Field: panel | 0.00% | 0.00% | 11.73% | 0.00% | 11.73% |
| Field: purpose | 0.00% | 0.00% | 11.29% | 0.00% | 11.29% |
| Field: report_date | 0.00% | 0.00% | 11.29% | 0.00% | 11.29% |
| Field: salient_statistics | 0.00% | 0.00% | 11.29% | 0.00% | 11.29% |
| Field: us_production | 0.00% | 0.00% | 13.91% | 0.00% | 13.91% |
| Field: world_reserves | 0.00% | 0.00% | 39.30% | 0.00% | 39.30% |
| Value kind: date | 2.00% | 2.00% | 9.14% | 2.00% | 9.14% |
| Value kind: number | 0.00% | 0.00% | 16.16% | 0.00% | 16.16% |
| Value kind: passage | 0.00% | 0.00% | 3.92% | 0.00% | 3.92% |
| Value kind: record | 0.00% | 0.00% | 5.30% | 0.00% | 5.30% |

## Admitted error rate

| Group | 1.0.0 | Replay | Replay bound | 1.1.0 | 1.1.0 bound |
|---|---:|---:|---:|---:|---:|
| Total | 42.06% | 40.38% | 68.18% | 36.89% | 62.92% |
| Kind: minerals | 88.00% | 86.36% | 96.18% | 72.73% | 87.40% |
| Kind: opinions | 39.22% | 39.22% | 91.77% | 39.22% | 91.77% |
| Kind: reports | 9.68% | 9.68% | 36.34% | 6.67% | 27.94% |
| Field: award_amount | 0.00% | 0.00% | 63.16% | 0.00% | 63.16% |
| Field: cbo_table | 42.86% | 42.86% | 77.47% | 33.33% | 72.87% |
| Field: cbo_total | - | - | - | - | - |
| Field: decision_date | 0.00% | 0.00% | 11.73% | 0.00% | 11.73% |
| Field: disposition | - | - | - | - | - |
| Field: events_trends | - | - | - | - | - |
| Field: panel | 83.33% | 83.33% | 94.10% | 83.33% | 94.10% |
| Field: purpose | - | - | - | - | - |
| Field: report_date | 0.00% | 0.00% | 11.73% | 0.00% | 11.73% |
| Field: salient_statistics | 88.00% | 86.36% | 96.18% | 72.73% | 87.40% |
| Field: us_production | - | - | - | - | - |
| Field: world_reserves | - | - | - | - | - |
| Value kind: date | 0.00% | 0.00% | 6.05% | 0.00% | 6.05% |
| Value kind: number | 0.00% | 0.00% | 63.16% | 0.00% | 63.16% |
| Value kind: passage | - | - | - | - | - |
| Value kind: record | 80.36% | 79.25% | 87.90% | 73.08% | 82.93% |
