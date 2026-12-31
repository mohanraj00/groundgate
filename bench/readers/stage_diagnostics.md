# Stage diagnostics (#980)

The case manifest reuses the released reader-bench gold of a valid price list, a wrong font
mapping and a missing image page. The fourth case uses the digital price list with a forced
0.001 second outer worker budget to prove the stopped-read path. The gold and the expected
number of printed values are keyed before the reader runs. The full input-byte hashes are
recorded before starting any read, since rendered scan bytes can vary with package version.

The stages are read, extraction (the place proposer), admission, verification, and routing a
review. The last stage measures routing, rather than the time a person spends on a review.
The decision functions receive their normal inputs. An optional callback receives only a
frozen stage, reason, terminal result and elapsed-time bucket. A callback exception increments
a bounded failure count and the ordinary decision remains available to the caller.

The record includes the gold denominator, numbers reached in the reading, silent wrong
readings, values in doubt, missing values, candidates proposed, right and wrong admissions,
right values missed, reviews, rejections, verified receipts, and peak memory. An incomplete
read can still reach admission on the values it read. A refusal or stopped read leaves the
later stages missing. Each event has a numeric elapsed duration, and the report gives the
sample count and the nearest-rank p50 and p95, including the durations of stopped work.
The small sample is descriptive and the p95 is the largest measured duration at this size.
No candidate value, document text, position, source path or error message is exported.

```bash
uv run python bench/readers/stage_diagnostics.py run PATH/baseline.json --reader pdf
uv run python bench/readers/stage_diagnostics.py run PATH/candidate.json --reader pdf --fail-observer
uv run python bench/readers/stage_diagnostics.py compare PATH/baseline.json PATH/candidate.json
```

Each run uses a new file, checkpoints incomplete work, and retains the failure count of a
failed observer. The comparison checks the independent manifest, input-byte digests, reader
identity, Groundgate and diagnostic code versions, and host and package versions. Missing or
failed evidence has an explicit nonpassing result. The expected short-budget stop is reported
as `observed_stops`, and later stages remain missing for that case. The packaged reader does
not take an observer argument; this is a bench caller seam around the existing read and gate
APIs.

## The nightly run

`reader_bench.py run` with the `pdf` reader and its own `--out` folder writes this record to
`stages.json`, next to `results.json`. The [nightly job](../../.github/workflows/readers.yml)
does this with the pinned packages and again with the main branch of pdfminer.six.
`reader_bench.py compare` then compares the two records. The version of pdfminer.six is the one
permitted difference, and the output gives both versions. The command fails if a record is
missing, cut or incomplete (`missing`, `failed_or_incomplete`), if the two runs are not alike in
another way (`incompatible`), or if a count of one case changed (`quality_changed`, with the
names of the cases). The job keeps both records for 30 days, also after a failure. The published
`results.json` has no stage record, so a comparison with it leaves the stages out.
