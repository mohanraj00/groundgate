# Pin a source document, and find an edition change

Use case 5 of [docs/use-cases.md](../../docs/use-cases.md). A made-up fee schedule has the
edition "Revised October 2026". Later, the publisher puts "Revised March 2027" at the same URL.

```bash
uv run python examples/source-pin/run.py
```

The script prints each command and its output:

1. `store pin` records the URL, the digest, the retrieval day and the edition. `read --store`
   and `admit --pin` keep the packet with the pin. `store check` gives 0 findings.
2. The job reads the new edition and admits it with the old pin. `store check` exits 1 with 2
   findings for that packet: the source has other bytes, and `edition_marker_missing`.
3. A new pin and a new `admit` give a packet that `verify` accepts.

The URL is a record. groundgate does not fetch it, and the script uses no network.
