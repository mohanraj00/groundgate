# Core latency (#713)

I measure the wall time of each outermost `admit` and `verify` call, and its CPU time. The
proposed CI target is a p95 of at most 1 second for each operation on text of at most 1,000,000
UTF-8 bytes and at most 50 candidates, in one process. The runner's core CPU share target remains
below 5% of its live wall time. Only the replay of a live runner measures that share.

## Frozen workload

[manifest.json](manifest.json) pins the gold of the reader bench's synthetic price list and the
digest of each generated packet, including its independent expected outcomes. I use its four
prices to make distinct price fields. Each field has one candidate with the printed price and
one with a wrong number citing the same quote. The source fills the rest of the text with
digit-free lines. This measures one layout and one kind of value. It does not measure dense
annual reports or other kinds of candidates.

The three declared sizes are 10,000, 100,000 and 1,000,000 bytes, with 8, 24 and 50 candidates.
Each packet is checked 20 times. The reader, input generation, receipt serialization and checks
of the independently expected values are outside the timed calls. The record includes CPU time,
wall time, candidate count, text size, the outcome counts, verification failures, peak process
memory, the core version, the code and packet digests, and the host. No model is called.

```bash
uv run python bench/core_latency.py PATH/results.json
```

The script refuses to replace an earlier result. It checkpoints after each call, and before
starting one. A stopped process leaves an incomplete record with the last started call and the
calls it did not reach. A failed call is counted even if it gave no receipt. A percentile is
computed from completed and independently checked calls only, with the count of each outcome
beside it. I do not count an incomplete sample as meeting the target.

The CI check runs the frozen sample on Ubuntu with Python 3.12 in a fresh process and gives the
record in its test log (`CORE_LATENCY_RESULTS`). The target is a comparison, so a latency miss
does not stop CI. A wrong decision or verification failure does. The CI job log has the
retention period of the repository's Actions logs. The local command takes `--repeats` for a
smaller development sample and `--other-load` when other work uses the host. Neither a smaller
sample nor a loaded host is the stated CI measure.

[results.json](results.json) is one local run of the frozen workload. The same packet digests
are required for a comparison. The p50 and p95 use nearest rank, as the reader bench does. A
miss on CI in a band needs a separate issue with profile data before any performance change.

## Live runner replay

The existing [core_time.py](../core_time.py) replay also records the wall and CPU time, text
size and candidate count of each outermost `admit` and `verify` call. The per-document JSON has
an `operations` list. The command prints the nearest-rank p50 and p95 by text size band and
whether the call has at most 50 candidates. Its earlier CPU totals and live runner share stay in
the report. The replay reads only the frozen call cache and checks its receipts against the
published arm.
