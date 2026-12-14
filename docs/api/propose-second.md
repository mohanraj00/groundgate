# groundgate.extract.second.propose_second()

Release: 1.2.0 (spec 1.0).

`propose_second` takes a second reading of the same PDF and gives the table values of that reading as
candidates, with citations into the text of the first reading. This module is experimental.

Use it when your extractor reads tables. Two readers fail in different ways. If a value must agree
with the second reader at the same place, a value of the wrong column goes to review.

## Call

```text
propose_second(first, second, second_layout, schema) -> list[dict]
```

| Argument | What it is |
|---|---|
| `first` | The `Layout` of the text that `admit` gets: `extracted.layout`. |
| `second` | The `Document` of the second reading, for example of [read_docling()](read-docling.md). |
| `second_layout` | The `Layout` of the second reading. |
| `schema` | The `Schema`. A field needs `aliases` for the row label and `keys` for the headings. |

```text
extracted, document = read_document("report.pdf")
other, tables = read_docling("report.pdf", artifacts="models")
more = propose_second(extracted.layout, tables, other.layout, Schema.from_dict(schema))
candidates += [{**c, "id": f"second-{n}"} for n, c in enumerate(more)]
policy = {"proposers": {"my-extractor": "corroborate", "second-reader": "corroborate"}}
receipt = admit(extracted.text, schema, candidates, policy, doubt=document.doubt)
```

Set `"proposer": "my-extractor"` on each candidate of your extractor.

## What it does

1. The structure reader looks for the row label and the heading in the tables of the second reading.
2. Each cited cell moves to the first text by its box: each word of the cell must have a word of
   the first text at its place, and these words must be side by side in the text. If not, there is no
   candidate.
3. The candidate keeps the value of the second reading, and it has the proposer `second-reader`.

The gate does the rest, with the rules of [SPEC §3.3](../../SPEC.md). With `corroborate` for both
proposers, a value goes in when the two candidates have the same field, key and value at the same
place. If they differ, or if the second reader has no candidate, the value goes to review. No rule of
the gate changes.

## Limits

- The second reader proposes only a table value with a row label from `aliases` and a heading from
  `keys`. A field with no `keys` gets no candidate, also not for a line such as `Late fee: 5`. So
  each other value of a `corroborate` proposer goes to review.
- Both readers read the same text layer. If the font of a PDF gives wrong characters, both readers
  give the same wrong value, and the two candidates agree. So the agreement of two readers does not
  find that fault (#879).
- The doubt of the second reading is not used. The gate reads the doubt of the first text, and it
  checks each candidate on the first text.
- One call compares at most 2,000,000 pairs of word boxes, because a prepared PDF can put many words
  at one place. After that, the other table values have no candidate.
- The document of the second reading must come from a read of this process. A document from a saved
  file proposes nothing, because its tables are not checked against the PDF.

## Errors

- `PacketError`: from `Schema.from_dict`, when the schema is not valid.

## See also

- [read_docling()](read-docling.md)
- `bench/readers/RESULTS.md` has the decisions with and without the second reader.
