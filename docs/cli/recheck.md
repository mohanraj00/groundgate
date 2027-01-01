# groundgate recheck

Release: 1.6.0 (spec 1.0).

`groundgate recheck` checks the admitted facts of an old packet on a new capture of the same source.
It admits the old candidates again on the new reading, and it gives each old fact one outcome. It
changes no old receipt.

## Command

```text
groundgate recheck --store DIR PACKET READING --pin FILE [--judgments FILE] [-o FILE]
```

| Option | Default | Effect |
|---|---|---|
| `--store DIR` | required | The store folder, with the old packet and the new reading. |
| `PACKET` | required | The key of the old packet, from `admit --store`. |
| `READING` | required | The key of the reading of the new capture, from `read --store`. |
| `--pin FILE` | required | The source pin of the new capture, from `store pin`. |
| `--judgments FILE` | none | New judgments for the new text. [The design](../design/recheck.md#4-judgments) gives the form. |
| `-o`, `--output FILE` | stdout | Write the report to this file. |

## What the fetch tool gives

groundgate does not fetch the source. Your fetch tool or your job gives these:

1. The bytes of the new capture, in a file.
2. The URL, the retrieval day and, if the source has one, the edition marker. Give them to
   `groundgate store pin`.
3. The reading of the same file, from `groundgate read --store`, of all the pages. Give `--document`
   too: it keeps the headings, the doubt of OCR words and the outline of a passage field in the
   store.

If the source of the reading has other bytes than the pin names, each fact is `not_checked`.

The old reading and the new one must come from the same reader. After an upgrade of groundgate, run
[groundgate drift](drift.md) on the old packet first, and give its new packet to `recheck`. If you do
not, each fact is `not_checked` with the reason `reader`, because a lost quote could come from the
reader. This rule does not apply when the two readings have the same source bytes.

## Example

```bash
packet=$(uv run groundgate admit --store store docs/quickstart/doc.txt docs/quickstart/schema.json docs/quickstart/candidates.json)
(echo "A new first line."; echo; cat docs/quickstart/doc.txt) > new.txt
uv run groundgate store pin --store store new.txt --origin supplied --retrieved 2026-12-01 > pin.json
reading=$(uv run groundgate read --store store new.txt --document new.json -o new-text.txt)
uv run groundgate recheck --store store "$packet" "$reading" --pin pin.json -o recheck.json
python3 -c 'import json; r = json.load(open("recheck.json")); print(r["counts"])'
```

```text
{'not_checked': 0, 'lost': 0, 'ambiguous': 0, 'changed_decision': 0, 'moved': 0, 'same': 1}
```

[examples/recheck](../../examples/recheck) has an example with two PDF editions and a lost fact.

## Result

The report is `recheck@1`, and [docs/design/recheck.md](../design/recheck.md) defines it. It names the
two captures by their digests, and the new packet, which `verify`, `export` and `report` read. The
first rule that applies gives the outcome of a fact:

| Outcome | Meaning |
|---|---|
| `not_checked` | The check was not possible. `reason` gives the cause, for example `capture`, `reader`, `reading_not_complete` or `judgment`. |
| `lost` | The old quote is not in the new reading. |
| `ambiguous` | The old quote is at two or more places, and the gate would admit more than one of them. |
| `changed_decision` | The quote is there, and the new decision is not `admitted`. |
| `moved` | The same value is admitted at another place. |
| `same` | The same value is admitted at the same place. |

The report has only the old facts. New text of the source, such as a new table row, is not in it.
The outcomes are a report, not a decision: your app decides what a lost fact means.

Exit codes: 0 when each fact is `same` or `moved`, 1 when a fact has another outcome, and 2 for
invalid input.

## See also

- [recheck()](../api/recheck.md): the same call in Python
- [groundgate drift](drift.md)
- [groundgate store pin](store-pin.md)
- [Use case 5](../use-cases.md#5-pin-a-source-document-and-find-an-edition-change)
