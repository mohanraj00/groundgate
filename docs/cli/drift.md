# groundgate drift

Release: 1.6.0 (spec 1.0).

`groundgate drift` reads the source of a stored packet again with the installed reader, and gives
each old admitted fact one outcome. The source is the same, so a lost quote comes from the reader and
not from the source. Run it one time for each packet after an upgrade, before
[groundgate recheck](recheck.md).

## Command

```text
groundgate drift --store DIR PACKET [--judgments FILE] [-o FILE]
```

| Option | Default | Effect |
|---|---|---|
| `--store DIR` | required | The store folder, with the packet, its reading and its source. |
| `PACKET` | required | The key of the packet, from `admit --store`. |
| `--judgments FILE` | none | New judgments for a changed text, as for `recheck`. |
| `-o`, `--output FILE` | stdout | Write the report to this file. |

The bytes, the pages and the options come from the stored reading of the packet. So the packet must
name one: give `--reading` to `admit`.

## Example

```bash
reading=$(uv run groundgate read --store store docs/quickstart/doc.txt -o text.txt)
packet=$(uv run groundgate admit --store store --reading "$reading" text.txt docs/quickstart/schema.json docs/quickstart/candidates.json)
uv run groundgate drift --store store "$packet" -o drift.json
python3 -c 'import json; r = json.load(open("drift.json")); print(r["counts"])'
```

```text
{'not_checked': 0, 'lost': 0, 'ambiguous': 0, 'changed_decision': 0, 'moved': 0, 'same': 1}
```

## Result

The report is `recheck@1`, with the outcomes of [groundgate recheck](recheck.md#result). `old.reader`
and `new.reader` name the two readers. `new.packet` is the key of the new packet. Give that key to
`recheck` when the source gets a new edition.

If the text does not change and you give no judgments, the judgments of the old packet go into the new
packet. If the text changes, a fact that needs a judgment is `not_checked` with the reason `judgment`.

Exit codes: 0 when each fact is `same` or `moved`, 1 when a fact has another outcome, and 2 for
invalid input.

## Errors

Each of these exits 2:

- The packet names no reading, or its reading or source is not in the store.
- An adapter made the reading, for example the Docling adapter. Read the source again with that
  adapter, and give the new reading to `groundgate recheck`.
- The reading names no source format. Release 0.15 or older made it. Read the file again, and give
  the new reading to `groundgate recheck`.
- The installed reader refuses the source.

## See also

- [drift()](../api/drift.md): the same call in Python
- [The design](../design/recheck.md#9-another-reader)
