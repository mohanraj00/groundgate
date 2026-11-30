# Release set held-out results

The run covers 75 held-out members of three kinds, with one model call for each member. The release candidate commit is 98aa386500e7ffec68cab30de0d4ac7dc6d18fd7, and the run ran on 267b2d6d860a9c5031021b41826a1cfa4abdcf43.

The miss rate counts labels with a value that got no admitted right value. The review share is the right values that went to review, divided by all labels with a value. The bound is the one-sided 95% upper bound on the admitted error rate by document cluster: the maximum of the value bound with the design effect of the largest admitted cluster and the document bound.

## Targets

| Measure | Result | Target | Met |
|---|---:|---:|---|
| Miss rate | 71.16% | at most 40% | no |
| Share of right values sent to review | 0.47% | at most 35% | yes |

## Each group

| Group | Slots | With value | Admitted right | Escapes | Reviews | Right in review | Invalid | Error rate | Bound | Miss rate | Review share |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Total | 300 | 215 | 62 | 45 | 3 | 1 | 1 | 42.06% | 69.54% | 71.16% | 0.47% |
| Kind: minerals | 100 | 76 | 3 | 22 | 0 | 0 | 0 | 88.00% | 96.65% | 96.05% | 0.00% |
| Kind: opinions | 100 | 77 | 31 | 20 | 1 | 1 | 1 | 39.22% | 91.77% | 59.74% | 1.30% |
| Kind: reports | 100 | 62 | 28 | 3 | 2 | 0 | 0 | 9.68% | 36.34% | 54.84% | 0.00% |
| Field: award_amount | 25 | 3 | 3 | 0 | 0 | 0 | 0 | 0.00% | 63.16% | 0.00% | 0.00% |
| Field: cbo_table | 25 | 6 | 4 | 3 | 0 | 0 | 0 | 42.86% | 77.47% | 33.33% | 0.00% |
| Field: cbo_total | 25 | 6 | 0 | 0 | 2 | 0 | 0 | - | - | 100.00% | 0.00% |
| Field: decision_date | 25 | 25 | 24 | 0 | 1 | 1 | 0 | 0.00% | 11.73% | 4.00% | 4.00% |
| Field: disposition | 25 | 25 | 0 | 0 | 0 | 0 | 1 | - | - | 100.00% | 0.00% |
| Field: events_trends | 25 | 25 | 0 | 0 | 0 | 0 | 0 | - | - | 100.00% | 0.00% |
| Field: panel | 25 | 24 | 4 | 20 | 0 | 0 | 0 | 83.33% | 94.10% | 83.33% | 0.00% |
| Field: purpose | 25 | 25 | 0 | 0 | 0 | 0 | 0 | - | - | 100.00% | 0.00% |
| Field: report_date | 25 | 25 | 24 | 0 | 0 | 0 | 0 | 0.00% | 11.73% | 4.00% | 0.00% |
| Field: salient_statistics | 25 | 25 | 3 | 22 | 0 | 0 | 0 | 88.00% | 96.65% | 88.00% | 0.00% |
| Field: us_production | 25 | 20 | 0 | 0 | 0 | 0 | 0 | - | - | 100.00% | 0.00% |
| Field: world_reserves | 25 | 6 | 0 | 0 | 0 | 0 | 0 | - | - | 100.00% | 0.00% |
| Value kind: date | 50 | 50 | 48 | 0 | 1 | 1 | 0 | 0.00% | 6.05% | 4.00% | 2.00% |
| Value kind: number | 100 | 35 | 3 | 0 | 2 | 0 | 0 | 0.00% | 63.16% | 91.43% | 0.00% |
| Value kind: passage | 75 | 75 | 0 | 0 | 0 | 0 | 1 | - | - | 100.00% | 0.00% |
| Value kind: record | 75 | 55 | 11 | 45 | 0 | 0 | 0 | 80.36% | 88.58% | 80.00% | 0.00% |

The PDF reader gives no heading, so the packet has no outline, and the gate rejects each passage candidate (`PASSAGE_NOT_AT_HEADING`, SPEC 4.17).
