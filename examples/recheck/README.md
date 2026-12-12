# Check the admitted facts again on a new edition

Use case 5 of [docs/use-cases.md](../../docs/use-cases.md). The made-up fee schedule of a library
has 12 fees on 4 pages. The 2027 edition has one higher fee, one fee on another page, and one line
that is gone.

```bash
uv run python examples/recheck/run.py
```

The script makes the two editions as small PDF files, and it prints each command and its output:

1. `store pin`, `read --store` and `admit --pin` keep a packet with the 12 admitted fees of the 2026
   edition.
2. The same two commands pin and read the 2027 edition.
3. `recheck` admits the same candidates on the new reading, and gives each old fee one outcome: 9
   `same`, 1 `moved` and 2 `lost`. The script prints the page of the old quote of each lost fee.
   `recheck` exits 1, because two fees are lost. `verify` accepts the new packet.

The higher fee is `lost`, not `changed`: the old quote `$2.00` is not in the new edition. The report
does not have the new amount, because no candidate proposes it. Run the extractor on the new edition
for that.

It needs `groundgate[pdf]`. The URL is a record. groundgate does not fetch it, and the script uses
no network.
