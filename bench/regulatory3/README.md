# Regulatory texts: a third held-out split for each proposer

Status: the 30 sources pass their checks, the 136 slots are drawn and pinned, and the labels
are sealed: 130 where the two passes agree, 6 from an owner decision. No benchmark model call
was made on this set before the seal. The profile was frozen before the held-out run. The
result and its limits are in `RESULTS.md`.

#511 asks for the admitted error rate of each proposer (`unnamed`, `proposer:structure`) and of
`agreement`, on documents that no rule was written from. `bench/regulatory/extract.py` gives a
`structure` candidate for each non-empty cell of an XML table, with no model input. So this
split weights the slots to `table_rows`, and every member has at least one table that a
`table_rows` slot can ask for.

## Members

All 30 members are held-out. The profile comes from the 5 calibration parts of
`bench/regulatory`, as in `bench/regulatory2`. Record tables are tables with 2 to 30 body rows and no two columns of
the same name.

| Part | Heading | Sections | Record tables | Slots |
|---|---|---:|---:|---:|
| 12 CFR 32 | Lending Limits | 9 | 1 | 4 |
| 33 CFR 242 | Flood Plain Management Services Program Establishment of Fees for Cost Recovery | 6 | 1 | 4 |
| 26 CFR 51 | Branded Prescription Drug Fee | 12 | 3 | 5 |
| 30 CFR 870 | Abandoned Mine Reclamation Fund, Fee Collection and Coal Production Reporting | 16 | 1 | 4 |
| 30 CFR 203 | Relief or Reduction in Royalty Rates | 62 | 25 | 5 |
| 46 CFR 382 | Determination of Fair and Reasonable Rates for the Carriage of Bulk and Packaged Preference Cargoes on U.S.-Flag Commercial Vessels | 4 | 1 | 4 |
| 1 CFR 17 | Filing for Public Inspection and Publication Schedules | 7 | 1 | 3 |
| 36 CFR 1227 | General Records Schedules | 6 | 1 | 4 |
| 43 CFR 11 | Natural Resource Damage Assessments | 48 | 1 | 4 |
| 13 CFR 301 | Eligibility, Investment Rate and Application Requirements | 11 | 2 | 5 |
| 43 CFR 3835 | Waivers from Annual Maintenance Fees | 18 | 3 | 5 |
| 8 CFR 1103 | Appeals, Records, and Fees | 3 | 3 | 5 |
| 20 CFR 640 | Standard for Benefit Payment Promptness, Unemployment Compensation | 9 | 1 | 4 |
| 26 CFR 57 | Health Insurance Providers Fee | 11 | 2 | 5 |
| 42 CFR 447 | Payments for Services | 72 | 2 | 5 |
| 40 CFR 113 | Liability Limits for Small Onshore Storage Facilities | 6 | 2 | 5 |
| 7 CFR 1400 | Payment Limitation and Payment Eligibility | 42 | 2 | 5 |
| 45 CFR 158 | Issuer Use of Premium Revenue: Reporting and Rebate Requirements | 66 | 2 | 5 |
| 20 CFR 225 | Primary Insurance Amount Determinations | 39 | 3 | 5 |
| 37 CFR 384 | Rates and Terms for the Making of Ephemeral Recordings by Business Establishment Services | 8 | 1 | 4 |
| 24 CFR 985 | Section 8 Management Assessment Program (SEMAP) and Small Rural PHA Assessments | 18 | 1 | 4 |
| 42 CFR 402 | Civil Money Penalties, Assessments, and Exclusions | 29 | 2 | 5 |
| 40 CFR 73 | Sulfur Dioxide Allowance System | 41 | 3 | 5 |
| 12 CFR 607 | Assessment and Apportionment of Administrative Expenses | 11 | 1 | 4 |
| 5 CFR 591 | Allowances and Differentials | 65 | 4 | 5 |
| 37 CFR 385 | Rates and Terms for Use of Nondramatic Musical Works in the Making and Distributing of Physical and Digital Phonorecords | 10 | 1 | 4 |
| 44 CFR 61 | Insurance Coverage and Rates | 16 | 2 | 5 |
| 20 CFR 234 | Lump-Sum Payments | 39 | 3 | 5 |
| 47 CFR 61 | Tariffs | 57 | 1 | 4 |
| 33 CFR 138 | Evidence of Financial Responsibility for Water Pollution (Vessels) and OPA 90 Limits of Liability (Vessels, Deepwater Ports and Onshore Facilities) | 22 | 2 | 5 |

## Selection

I selected the candidates on 2026-11-30 from publisher metadata only, and I read no document
body before the download:

- the eCFR title list, up to date as of 2026-11-27 for every title;
- the eCFR structure API of 2026-11-27, for the part headings, the section headings, the
  section counts and the sizes;
- the Federal Register API, for the `cfr_references` of the 119 Federal Register document
  numbers in files under `bench/`.

The rule: a part that is not reserved, with a part heading that names fees, rates, schedules,
charges, tariffs, tables, payments, amounts, limits, allowances, premiums or assessments, at
least one section heading with one of these words, 2 to 150 sections that are not reserved,
and a structure size from 4,000 to 400,000. No member is a part of `bench/regulatory` or
`bench/regulatory2`, no file under `bench/` names a member, and none of the 119 Federal
Register documents names a member in its `cfr_references`. This gave 183 candidates in 85
chapters.

The order is the SHA-256 of a fixed seed text, the title and the part. The first part of each
chapter comes first, then the others in the same order. [`members.json`](members.json) holds
the candidates in this order, the metadata URLs, the rule and the seed text.

The table rule of `sources.py` keeps the first 30 candidates that pass the checks and have
enough record tables. It reads the table structure only.

- The first rule was `min_tables` 2. I downloaded all 183 candidates, and 18 passed.
- Reason for the change: 18 parts cannot give 30. The owner asked for 30 parts.
- The change: `min_tables` 1, with the same order and the same files and no new download. The
  first 30 passing parts are the members. 17 of them have 2 or more record tables.
- I made this change before any label or model output on this set.
- The review of the first draw found a table with two `Pay` and two `Hours worked` columns in
  29 CFR 548. A label row and an admitted row hold one value for each column name, so the
  score cannot see a wrong value in the column of the same name. A set with a table rule now
  leaves out such a table, in the table count and in the draw. 29 CFR 548 had no other record
  table, so it left the members, and 33 CFR 138, the next part in the order, took its place.
  The published draws of `bench/regulatory` and `bench/regulatory2` do not change.

The check put one candidate on hold: 37 CFR 386 fails the language check (the word "and" is
not in its text). The rule does not keep a part on hold, so the next part takes its place.

## Sources

Each member is the XML of one part at 2026-11-27 from the eCFR versioner API. The parts are US
government works (17 U.S.C. 105). The XML and the reader text stay in local work storage.
`manifest.json` gives the URL and the digest of each member. `source_checks.json` gives the
URL, the digests and the checks of each of the 170 candidates that the rule read.

```bash
WORK=/path/outside/the/repo/regulatory3
uv run python bench/regulatory/sources.py --set bench/regulatory3 --out "$WORK/sources" --fetch
```

24 members have no notice match. I read each of the 96 matches of the other 6 members. All of
them are regulation text, for example copyright royalty rates in 37 CFR 384 and 37 CFR 385.
No source has a notice of the publisher. The review is in `notice_review` of `members.json`.

## Slots

```bash
uv run python bench/regulatory/slots.py --set bench/regulatory3 --sources "$WORK/sources"
```

`slots_per_part` in `members.json` sets the counts for each part: 2 `table_rows`, 1
`table_value`, 2 `section_text`, and no `definition` or `effective_date`. A part with one
record table gets one `table_rows` slot. The draw gave 136 slots: 60 `section_text`, 47
`table_rows` and 29 `table_value`.

Design input: in the blind label passes of `bench/regulatory2`, pass a marked 13 of 14
`effective_date` slots absent, and pass b marked 12. These labels are published in
`bench/regulatory2/labels.json`. I read only the absent status by field. Each absent answer
costs one more label call, so I set `effective_date` to 0 to keep the label calls at 80 or
fewer. This count sets the label budget only. It changes no rule, pack or profile.

## Labels

The labels use the method of `bench/regulatory` with `--set bench/regulatory3` on each
command of `passes.py` and `bench/label/decide.py`. `passes.py seal` writes `labels.json` and
its digest into the manifest before any benchmark model output on this set.

I sealed the labels on 2026-11-30. Pass a and pass b gave 136 answers each. Pass a marked 8
slots absent and pass b marked 6, so the absence checks took 14 calls. The label calls were
74 in all, with no failed job. The passes agreed on 130 slots, and the owner decided the other
6 (5 `table_value` and 1 `table_rows`).

## Freeze

I froze the profile on 2026-11-30, after the 5 calibration calls and before any model call
on a held-out part. The `freeze` key of `manifest.json` holds the record. No rule, pack or
profile changes after this point.

- Arm (a), the frozen profile, `{"structure": "corroborate"}`:
  `sha256:9a950744d9e53555da40ba1443e1c167ccf1a37834131ca96229c9affb624022`.
- Arm (b), the frozen profile with `{"structure": "admit"}`:
  `sha256:52b2a3255e2edf1b96fcc0d95c227d985bc1733ee599bb93c4a82185b5c9e00f`.
- Model: `gpt-6.2-sol`, effort medium, `codex-cli 0.169.0`.

Two inputs came before the freeze, and the result names both:

- The table rule. The first rule, `min_tables` 2, gave 18 parts of the 30 that the split
  needs. I changed it to `min_tables` 1, because 18 parts cannot give 30. The Selection
  section has the counts.
- The design input. The `bench/regulatory2` label passes marked 13 of 14 `effective_date`
  slots absent in pass a and 12 in pass b. I used this count only to set `effective_date` to 0
  for the label budget. The Slots section has the source.

## The planned run

The run is the same as for `bench/regulatory2`: calibrate on the 5 calibration parts of
`bench/regulatory`, freeze, then the held-out parts, with one model call for each part. Two
arms come from the same cached replies:

- (a) the published policy, `{"structure": "corroborate"}`: `results.json` from `score.py`,
  and the groups from `proposers.py --split heldout`;
- (b) a measure arm, `{"structure": "admit"}`: `proposers.py --split heldout --policy
  structure=admit`. Its profile is the frozen profile with this one change.

A limit of arm (b): for records, `admit_table` admits a table only when every row is
admitted. With `structure: admit`, each cell of the XML table is admitted, so the `structure`
value is the whole source table. Its error rate measures how often the full XML table differs
from the label, for example a label that leaves out a total row or a note row. It does not
measure the generic structure reader on other layouts.
