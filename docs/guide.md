# Guide

Release: 1.5.0 (spec 1.0).

This page is the reference. For a task, start with the [how-to guides](README.md).

groundgate takes these inputs and returns a receipt:

- a **document**: the text the facts came from;
- a **schema**: the fields you want, with their types and units;
- **candidates**: the facts an extractor proposed, each with its evidence: quotes or spans in the
  document or in a reference, or an outside source;
- a **policy** (optional): a few knobs, with defaults;
- **references**, a **document source** and **judgments** (optional): other source texts that you
  trust, the document's URL, and a judge's recorded answers.

Every candidate gets one decision, with reason codes:

| Outcome | What the app does |
|---|---|
| `admitted` | Store the fact. |
| `needs_verification` | Send it to a person, with its evidence and codes. |
| `rejected` | Do not store it. The codes say why. |

[SPEC.md](../SPEC.md) is the normative version of everything below; this page is the working
summary.

## Documents

The document is a Python `str` in Unicode NFC. Anything else is an invalid packet: `admit`
raises `PacketError` and writes no receipt. If your text came from somewhere else, normalise it
before you run the extractor, so the extractor's offsets and groundgate's agree:

```python
import unicodedata

text = unicodedata.normalize("NFC", text)
```

To get text from a file, use [`groundgate.read.read()`](api/read.md) or
[`groundgate read`](cli/read.md) on the command line. It reads PDF (with `groundgate[pdf]`),
HTML, XML, DOCX, XLSX and plain text, and returns an `Extracted` with `text` (NFC), `layout` (PDFs only) and `warnings`. It
drops text a reader can't see, and for PDFs records the page and box of every word so the report
can show page numbers.

A PDF page with no text layer and an image is a scan. OCR is opt-in: use `ocr=True` in Python,
or `groundgate read --ocr` on the command line. OCR is off by default, because an OCR word can be
wrong. `admit` takes the `doubt` spans of a document as `doubt=` and sends evidence on them to
review (`READ_DOUBT`). `extract` gives them to `admit`, and the packet in a store keeps them,
so `verify` from the store decides again with them (#573). With OCR off, a
page with no text layer gives a warning and no text. With OCR on, `read` OCRs a scanned page with the `tesseract` program, and pypdfium2
renders the page at 300 dpi. Install both:

```bash
pip install 'groundgate[ocr]'
brew install tesseract          # or: apt install tesseract-ocr
```

If one of them is not installed, `read` stops with an error that names the fix. groundgate runs
the program itself, with no shell and a timeout of 120 seconds for each page, in English
(`-l eng`) and with one thread, so the same tesseract version gives the same text. A scanned page
gives the words and boxes of the engine, one line of words on each line and a blank line between
two paragraphs. It gives no tables. `Extracted.ocr` is the tesseract version. The reader of the
reading is `groundgate.read+tesseract`, and its version holds both versions, for example
`1.5.0+tesseract.5.5.2`, so a new tesseract version gives a new reading key. A page with no text
layer and no image keeps the warning to OCR the PDF first. `read --store --ocr` does not use the
reading cache.

A text layer can also be wrong, or can have hidden text. `read_document(..., audit=True)` and
`groundgate read --audit --document FILE` compare it with OCR of the page image, and each word
that does not agree goes into `doubt` (#879).
[Read scanned PDFs](howto/scanned-pdfs.md#6-audit-a-text-layer) gives the rules and the limits.

These limits apply to OCR and to the audit together. groundgate finds `tesseract` only in the absolute folders of `PATH`,
never in the current folder. One read sends at most 200 pages to OCR. For a longer scan, read
fewer pages with `pages` (`--pages`). If pdfminer and pypdfium2 count a different number of pages
in the PDF, OCR cannot match a page to its number, and `read` stops with an error.

[`groundgate.read.document.read_document()`](api/read-document.md) gives the same `Extracted` and also a
`Document`: the `document@1` model of docs/design/document-model.md. It is the same text plus a flat
list of nodes, each a UTF-8 byte span into the text: `heading`, `paragraph`, `list`, `item`,
`table`, `row` and `cell`. Each node has a `basis`: `markup` for HTML, XML, DOCX and XLSX, `layout` for PDF
blocks, PDF tables, OCR paragraphs and the paragraphs of a text file, and `rules` for a PDF table
with drawn rules. `doubt` lists the byte span of each OCR word with a confidence below 1, and the
confidence from 0 to 1. A doubt is information only, as a node is.
The lookups are `node`, `at`, `of_kind`, `find`, `children`, `section` and `cell`. A node is
information only: `admit` never reads one. `groundgate read FILE --document doc.json` writes the
object as canonical JSON, and `Document.from_dict(obj, text)` checks one that you load again.
With `--store DIR`, `read --document` also writes the object to the store as `document@1`, and
the reading names it. This read does not use the reading cache, as with `--ocr`. `forget` removes
the `document@1` object with the text.

`read` writes a table one row on each line, with a tab between two cells. For HTML, the cells are
the table's `td` and `th` elements. A PDF has no cells, so `read` finds them: a row is the text at
the same height, and it is a table row when it has two or more separate parts side by side, and one
part holds only numbers, such as `$ 1,234` or `(56)`. A table has two or more table rows. Between
them, short headings, numbers and headings in the label column join the table. Column headings above
join it too, with a heading in the label column under them. Other PDF text keeps its lines: a line
of prose that crosses the number columns ends the table, and two columns of prose next to a table
stay two columns. A short running head far above a table can still join it as a column heading
(#246). A blank cell in a PDF table gets an empty cell when the other rows give the columns, so
`Cash` with no first number reads `Cash\t\t100`. When the rows do not agree on the columns, the row
keeps its words on one line with no tabs, so no number moves to a wrong column.

A choice of a list, a button, a ruby text and a `details` element stay on their line of the text. If
nothing else divides two of them, `read` puts a space between them, or two spaces between two digits. So
the choices `10` and `12` read `10  12`, not `1012` (#970). `read` gives no such space in an element that
can hide its text: one with a `style`, a `dialog`, a `popover` or an element that it does not know. It
does not read stylesheets, so it does not see that a stylesheet hides a text.

Two texts of an SVG drawing in an HTML page, and two texts with an image between them, get no such space.
A text can be outside the drawing, and an image can fail to load, so `read` does not know that a person
sees them apart (#971).

An exponent, an index and a fraction of MathML get a sign: `10^9`, `x_1` and `1/2`. A fraction with a
longer part gets two spaces and no sign, because `1+2/3` is a different number. A formula gets no sign
and no space if a browser can hide it or a part of it, or show it in a different form. Examples are a
`style` on it, around it or in it, and an exponent with three parts. Then its parts join.

In an XML file, `read` puts such a space at the edge of each element that it does not know. So
`<min>10</min><max>12</max>` reads `10  12`. It gives the space only between two values, so `10` and `%`
stay `10%`. A name for a format, such as `content` or `emph`, gives no space, so it does not divide a
word. Some names of one letter, such as `b`, are a format only beside a text. A drawing (`svg`) and an
XHTML page in an XML file get no such space, because a browser can hide a part of them.

A table of text cells, such as a question beside its answer, has no number to find its rows. If
the PDF draws the rules of the table, `read` takes the cells from those rules (#332). Each row of
cells is one line, with a tab between two cells, and the wrapped lines of one cell are joined with
one space. A tall cell is in the row where it starts, and the rows below it get an empty slot in
its column. If the rules are irregular, a word crosses a rule, or two cells look like lists side
by side with no rule between their rows, the text stays as it was. A table with numbers keeps the
rows above.

### The Unicode version

Each Python has its own Unicode version: 13.0 in Python 3.10, and 16.0 in Python 3.14. A number does
not start after a letter. So `7` after a letter that Unicode added in 2022 is a number for Python
3.10, and not for Python 3.14, and the two receipts are different. No text of `bench/` has such a
character.

Set `"unicode": "13.0"` in the policy when two machines with different Python versions must give the
same receipt, for example a device and a server. The gate then refuses each character that
Unicode 13.0 does not assign, and the four characters U+10FC, U+1734, U+AB69 and U+1171E, which a
later version changed. In the document, the schema or a reference, such a character raises `PacketError` with the
code point. In one candidate, it gives `CANDIDATE_INVALID` to that candidate only. If you must read
such a document, replace the character before you run the extractor, or leave the member out.

## Schema

[schema.md](schema.md) explains how to write a schema, with examples. This section is the
reference.

```json
{"fields": {
   "max_daily_dose": {"type": "number", "unit": "mg", "comparator": "le", "required": true},
   "tablet_strengths": {"type": "number", "unit": "mg", "multiple": true},
   "pediatric_min_age": {"type": "integer", "unit": "years", "minimum": "0"}
 },
 "units": {"inHg": {"suffix": ["inches Hg", "inHg"]}}}
```

| Key | Default | Meaning |
|---|---|---|
| `type` | `"number"` | `number`, `integer` or `string`. |
| `unit` | `null` | The unit code the value must carry: in the candidate, and next to the value in the text or in a `unit` item. |
| `comparator` | `"eq"` | What the field means relative to the number: `eq`, `gt`, `ge`, `lt`, `le`, `approx`, `range`. A qualifier in the text that implies a different comparator flags `QUALIFIED_VALUE`. |
| `minimum`, `maximum` | `null` | Bounds, as decimal strings or integers. Outside them is `RANGE_INVALID`. |
| `required` | `false` | A required field with nothing admitted or flagged is listed in the receipt's `coverage`. |
| `multiple` | `false` | The field holds a list, so different values don't conflict. |
| `keys` | `null` | The conditions a value can belong to, in the document's words. Each candidate names one as `key`. |
| `aliases` | `null` | The field's names in the document's words, such as "loss from operations". A field item is checked against them (spec 0.5). |

A field name has 1 to 64 characters: lowercase ASCII letters, digits and `_`, with a letter
first, such as `net_sales_2024` (spec 0.11). Any other name makes the packet invalid.

The comparator is how a field says "up to" is fine. `max_daily_dose` above is `le`, so "up to
4,000 mg" admits; an `eq` field citing the same text is flagged.

**Units.** The built-in table covers `USD`, `EUR`, `GBP`, `INR`, `%`, `mg`, `mcg`, `g`, `kg`,
`mL`, `L`, and `minutes` through `years`. A unit is found when a prefix (`$`) ends at the number,
or a suffix (`mg`, `dollars`) starts within `unit_window` code points after it, in the same
sentence. The whole suffix must be in that sentence, so a suffix that holds `. ` (such as
`in. Hg`) never matches. Only the first suffix of any known unit counts, so in "10 mcg (maximum
500 mg)" the 10 is mcg, never mg. `units` in the schema adds codes or replaces built-in ones. A code with no surfaces
matches everywhere, so the unit check becomes a no-op for it.

**Relations.** `relations` says that a total equals the sum of its parts, each part times its
`factor` (spec 0.10). After the other checks, groundgate adds the values that passed, once for
each key. If the sum is outside the allowance for rounding, each value of the relation gets
`RELATION_FAILED`. A relation that holds admits nothing. [schema.md](schema.md#relations) has
an example.

```json
{"relations": [{"id": "balance", "total": "assets",
                "parts": [{"field": "liabilities"}, {"field": "equity", "factor": "1"}],
                "tolerance": "0"}]}
```

**Keys.** A label gives a different starting dose per indication. Declare them on the field and
send one candidate per indication:

```json
{"fields": {"starting_dose": {"unit": "mg", "keys": ["hypertension", "heart failure"]}}}
```

A candidate for `starting_dose` without a `key`, or with one not in the list, is rejected
`KEY_INVALID`. groundgate then reads which key the text puts at the value: the keys its sentence
mentions, or else the nearest one mentioned before it, such as the heading "2.2 Heart Failure".
When that is not the candidate's key, the fact is flagged `KEY_NOT_AT_VALUE`. Two candidates only
conflict when they share a key. The receipt echoes the key. A short label line such as "Notes:"
between the heading and the value stops the heading's key, and in a table sentence only the
value's own line counts. So a right key under a label line, or in a table with one cell on each
line, goes to review. A table with one number column under a title such as "As of September 30,
2025" keeps the title's key across a label line, on the same page (spec 0.8).

## Candidates

```json
{"id": "c1", "field": "max_daily_dose", "value": "4000", "unit": "mg",
 "evidence": [{"start": 120, "end": 128, "text": "4,000 mg"}],
 "confidence": 0.93, "proposer": "gemini-3.6-flash"}
```

- `value` is a string, or a JSON integer. Write decimals as strings (`"0.5"`), never as floats.
- `evidence` is a list of evidence items (below). One item object also works, as in spec 0.4.
- `search_region` limits where groundgate looks for a quote and where re-anchoring may look. It
  defaults to the whole document.
- `key` names the condition on a keyed field. On other fields it is ignored.
- `start` and `end` in an evidence item are UTF-8 byte offsets, end exclusive. For a Python
  index `i`, the offset is `len(text[:i].encode())`.
- `proposer` names who proposed the candidate, as a non-blank string. The decision records it.
  The policy's [`proposers`](#policy) can make it need a second proposer.
- Any other key (a model's score, a chunk id) is kept, ignored by the checks, and covered by the
  candidate's hash.

`gg.candidate_schema()` returns a JSON Schema for one candidate, the file
[`candidate.schema.json`](../src/groundgate/candidate.schema.json) in the package. It describes
every candidate that step 1 accepts. For a model's structured output, use
[`gg.extractor_schema`](#the-extractors-output) instead. groundgate does not validate with
either schema: step 1 is the definition. The schema does not check five things: a
`ref` that names no reference, two document or reference items with the same role other than
`field`, more than 8 field items, a character that the policy member
[`unicode`](#the-unicode-version) refuses, and an integer written with a fraction (`2.0`).

### Evidence items

Spec 0.5. A right value often needs more than one place in the text. In a 10-K table,
`-105198000` for operating income in 2024 needs the bracketed `(105,198)`, the header "(in
thousands", the `$` at the top of the column, the row "Loss from operations" and the "2024" column.
The extractor cites each part as one item:

```json
{"evidence": [{"text": "(105,198\n)"},
              {"role": "scale", "text": "(in thousands"},
              {"role": "unit", "text": "$"},
              {"role": "field", "text": "Loss from operations"},
              {"role": "key", "text": "2024"}]}
```

An item from the document has a `role` and either a byte span (`start`, `end`, optional `text`)
or only `text`. With only `text`, the item is a quote, and groundgate finds it. For the value item,
groundgate takes the first occurrence that holds the value with its unit, else the first
occurrence. With a field item, only the occurrences where the field item passes count, if there
is one, so a number that a table repeats is read on the field's own row (spec 0.8). For a role item, it takes the occurrence that holds the value, else the last one
before it, else the first one after it. A unit item first takes the last one before the value
at a unit place, such as the `$` of the value's column (spec 0.7). A value quote that does not occur rejects the fact with
`QUOTE_NOT_FOUND`. A role quote that does not occur fails its check and flags the fact, such as
`SCALE_CITATION_INVALID`.

| Role | What it supports | What groundgate checks |
|---|---|---|
| `value` (default) | The number as written. | The value is there, as in spec 0.4. |
| `sign` | A negative value. | Brackets around the number, or, when the schema names the pack `finance`, a loss word ("loss", "deficit") at most 4 words before it in the same sentence, with no "no", "not" or "without" directly before it, and no number, line break, tab or gain word ("income", "profit") between it and the number. |
| `scale` | A value in thousands or millions. | "in thousands" or "in millions" before the value, with no other scale word between. A currency scale such as `£m`, `$bn` or `£'000` in a column header also counts, when no currency scale of another size is between (spec 0.10). A form of the field's currency can stand with the scale word: "(in € million)", "(millions of Canadian dollars" and "EUR million" count for a value in that currency. "EUR million" after "per" or "/" does not count, as in a carbon intensity (spec 0.11). With a scale item whose text holds a scale word, the value of a number with no scale word of its own must be the number times that scale: the number as written does not match (spec 0.8). A number such as "$2.2 million" keeps its own scale. |
| `unit` | A unit that is not next to the number, such as the `$` at the top of a column. | The item holds a form of the field's unit. Either that unit is next to the number, so the item repeats it, or the field item passes, the item is before the value, no unit form is next to the number, and the item is on the value's line, in a caption line before the table, or in the value's column of the same table (spec 0.7). When the field item passes, a unit form at such a place also means that the unit is not missing, with no unit item (spec 0.8). A unit with no form in the unit table, such as `CAD`, is next to every number, so an item that holds its currency name ("Canadian dollars") or its code repeats it (spec 0.11). |
| `field` | The field's own words. | The item holds one of the field's `aliases`, on the value's row or in its sentence. A question in the first cell of a table row also passes for the value in the next cell, with at most 4 words before the value. A fact can cite up to 8 field items, such as a row label and a column header. One passing field item is enough, and the fact gets `FIELD_CITATION_INVALID` only when none passes (spec 0.10). |
| `key` | The key, such as a column header. | The item holds a mention of the key. In a table, the key is at the value when it is the n-th key of its header and the value is the n-th cell after the field item (the column rule). A dash or a `$` with no number counts as a cell. A number after the field item on its line, such as a footnote marker, stops the rule. When only spaces stand between the row label and its first number, the rule stops after the first column. A tab after the label, as `groundgate read` writes HTML tables, keeps it. |

groundgate computes the value from the parts. The extractor does not state the steps. On a field
with a unit, brackets that enclose the number make it negative with no item. When the value needs a sign, a scale or a
unit that no item supports, the fact goes to review with `PART_MISSING`, and the decision lists
the part in `missing`. An item that fails its check flags the fact (`SIGN_CITATION_INVALID` and so
on). groundgate never swaps in a part that it found itself.

### Evidence from outside the document

Some right values are not in the document. An item can come from three other sources:

| `source` | Who supplies the text | Members | groundgate can check it |
|---|---|---|---|
| `reference` | the app | `ref` (the id of a reference in the packet), then as a document item | yes, like the document |
| `external` | the extractor | `url`, `retrieved` (a date), `text` (the quoted passage) | only that the quote holds the value |
| `knowledge` | the extractor | `text` (its statement) | no |

A reference is a source text that you pass to `admit` as `references`, such as a tax table. It can
hold only the part that matters. Each reference has a unique non-blank `id`, a non-empty NFC
`text` and an optional `source` (its URL), and no other members. `search_region` does not apply
to a reference.

A candidate with no value item takes the outside path: the policy's `sources` decide what happens
to it (below). A candidate with a value item takes the checked path, and its outside items change
nothing and are not in the receipt. The receipt says which source a decision rests on.

### The extractor's output

`gg.extractor_schema(schema)` returns a JSON Schema for a model's structured output: an object
with a `candidates` list. Give it to the model as its output format, then pass the list to
`admit`. `groundgate schema schema.json` writes the same schema.

```python
output_format = gg.extractor_schema(schema)
out = your_model(instructions, text, output_format)
candidates = [{"id": f"c{i}", **c} for i, c in enumerate(out["candidates"])]
receipt = gg.admit(text, schema, candidates)
```

The schema has no `id`, because the model does not need one. Give each candidate an id before
`admit`, so that each decision names its candidate. Decisions come back sorted by candidate hash,
not in the order of the list.

A field with no keys gets no evidence role `key`, because a key item on that field always fails.

With references, give their ids to the schema and the same references to `admit`:

```python
references = [{"id": "tax-table", "text": table_text, "source": "https://www.irs.gov/..."}]
output_format = gg.extractor_schema(schema, [r["id"] for r in references])
out = your_model(instructions, text, references, output_format)
candidates = [{"id": f"c{i}", **c} for i, c in enumerate(out["candidates"])]
receipt = gg.admit(text, schema, candidates, references=references)
```

- Each field of your schema has its own candidate shape. `field` is the field's name, `unit` its
  unit code or `null`, and `key` one of its keys on a keyed field, else `null`. So the model
  cannot send a field, a unit or a key that the schema does not have.
- An item has no offsets. A model cannot count UTF-8 bytes, so it quotes, and groundgate finds the
  quote.
- A reference item is in the schema only when you give the reference ids.
- The schema uses only `type`, `properties`, `required`, `additionalProperties`, `items`, `const`,
  `enum`, `anyOf`, `$defs`, `$ref` and `description`. Every member is required, and no object
  takes other members. This is the subset that the strict structured-output modes take.
- The schema has no `$schema` member, because the Claude CLI refuses a schema that names draft
  2020-12. Each `$ref` is a JSON pointer into the schema, so a client that loads an older draft
  reads it the same way.
- Four step 1 rules stay outside the schema: two items with the same role other than `field`,
  more than 8 field items, a character that the policy member `unicode` refuses, and a blank
  `text`, `url` or `retrieved`. Step 1 rejects such a candidate with `CANDIDATE_INVALID`.

The schema gives the shape. These instructions tell the model what to put in it:

```text
Extract the fields from the text. Give "value" as the fact is, as a plain number without $,
commas or a unit, with its sign and scale: a number in brackets, or a loss, is negative, and a
table "in thousands" multiplies its numbers by 1000.

Give the evidence as quotes, each copied verbatim from the text:
- role "value": the number as written, such as "(12,040)";
- role "sign": the brackets or the loss word that make the value negative, when the value quote
  does not hold them;
- role "scale": the words that scale the number, such as "(in thousands)";
- role "unit": the unit or $ sign when it is not next to the number, such as the $ at the top of
  a table column;
- role "field": the words that name the field, such as a table row label;
- role "key": the words that name the key, such as a table column heading.
Leave out each role that the value does not need.

If no text states a value, but you know it, give a "knowledge" item that states the value and
its basis, or an "external" item with the URL of a page that states it, the date that you read
the page, and a quote from it.
```

For example, for a field `operating_income` [USD] with keys `2025` and `2024` and the alias "Loss
from operations", this table (with tabs between cells, as `groundgate read` writes HTML tables):

```text
CONSOLIDATED STATEMENTS OF OPERATIONS
(in thousands)

	2025	2024
Revenue	$ 412,300	$ 388,950
Loss from operations	(12,040)	(9,775)
```

gives this candidate for 2025, and one like it for 2024. Both are admitted, with `VALUE_DERIVED`
and `KEY_CITED`:

```json
{"field": "operating_income", "value": "-12040000", "unit": "USD", "key": "2025",
 "evidence": [{"source": "document", "role": "value", "text": "(12,040)"},
              {"source": "document", "role": "scale", "text": "(in thousands)"},
              {"source": "document", "role": "unit", "text": "$"},
              {"source": "document", "role": "field", "text": "Loss from operations"},
              {"source": "document", "role": "key", "text": "2025"}]}
```

## Policy

| Key | Default | Meaning |
|---|---|---|
| `min_confidence` | `null` | Below this, a candidate is flagged `LOW_CONFIDENCE`. |
| `unit_window` | `24` | How far after a number a unit suffix may start, in code points. |
| `extra_checks` | no check | The names of extra checks, each of which only sends more values to review. `signed_currency` (1.3.0) sends a positive amount to review at `-$95`, and in a table cell that holds only `($95)`. Set it for each field that can be a negative amount. `doubt_beside_value` (1.3.0) also gives `READ_DOUBT` when a reader doubts a text that the gate reads for the value and no item cites: its scale word, its unit, its brackets, its qualifier or its key. Set it with the `doubt` list of OCR text. `heading_unit_between` (1.4.0) stops a column heading of `unit_heading` at a cell of another unit between the heading and the value, as `%` under `USD`. `rejected_member` (1.4.0) sends a record to review when a candidate of a member was rejected and no candidate of that member passed, for each proposer. |
| `unicode` | no check | The value `"13.0"` (1.5.0) refuses each character that Unicode 13.0 does not settle, so each Python gives the same receipt. See [The Unicode version](#the-unicode-version). |
| `reanchor` | `true` | When the value item's span misses the value, and exactly one other occurrence of its `text` holds the value with its unit, move the evidence there (`EVIDENCE_REANCHORED`). Only an item with offsets and `text` re-anchors. |
| `judge` | `null` | The one judge whose recorded judgments apply, and its thresholds. See [Recorded judgments](#recorded-judgments). |
| `sources` | review | What happens to a value that only external or knowledge evidence supports. See below. |
| `proposers` | `{}` | Maps a proposer id to `admit` or `corroborate`. A `corroborate` proposer needs another proposer that agrees. See [Decisions](#decisions). |

```json
{"sources": {"external": {"allow": ["document-domain", "https://www.law.cornell.edu/"],
                          "other": "review"},
             "knowledge": "review"}}
```

groundgate cannot check evidence from outside the pinned texts, so you decide. An external item
whose URL matches an `allow` entry is admitted with `ADMITTED_BY_POLICY`. `"*"` matches every URL,
`"document-domain"` matches the host of the document source (`document_source=` in `admit`), and
any other entry is a URL prefix, so end it with `/`. Other external items get `other`: `review`
(`EVIDENCE_QUOTED`) or `reject` (`SOURCE_REJECTED`). Knowledge items get `knowledge`: `admit`,
`review` (`EVIDENCE_STATED`) or `reject`. The defaults send both to review, so nothing from outside
the document is admitted unless you say so (ADR
[0001](adr/0001-admit-by-policy.md)).

### Recorded judgments

Spec 0.4, experimental. The decision never calls a model. A judge, such as a small typed-decision model,
answers questions about candidates before the decision, and you pass its answers as `judgments`:

```python
policy = {
    "judge": {
        "id": "jev",
        "digest": "jev-1.13.0",
        "clear": {"KEY_NOT_AT_VALUE": 0.9},
        "doubt": {"field_match": 0.2},
    }
}
judgments = [
    {
        "candidate_id": "c7",
        "question": "key",
        "judge": {"id": "jev", "digest": "jev-1.13.0"},
        "answer": "heart failure",
        "p": 0.97,
    },
    {
        "candidate_id": "c9",
        "question": "field_match",
        "judge": {"id": "jev", "digest": "jev-1.13.0"},
        "p": 0.04,
    },
]
receipt = gg.admit(text, schema, candidates, policy, judgments=judgments)
```

- A `key` judgment on a candidate flagged `KEY_NOT_AT_VALUE` clears the flag when it chooses the
  candidate's key with `p` at or above `clear.KEY_NOT_AT_VALUE` (`MODEL_CLEARED`). Another key
  or none at that `p` adds `MODEL_DOUBT`, also to a decision with `KEY_CITED`.
- A `field_match` judgment with `p` below `doubt.field_match` adds `MODEL_DOUBT`, so the value
  goes to review.
- Only judgments of the policy's judge and model version apply. A judgment never overturns a
  rejection, and never admits a candidate that has another flag.

The thresholds belong to one model and one kind of document. groundgate ships none: measure
yours with `groundgate calibrate` ([#112](https://github.com/mohanraj00/groundgate/issues/112)),
which is experimental. [Measure a judge's thresholds](howto/calibrate.md) runs it from start to
end, and [the calibrate reference](calibrate.md) gives each command and each rule.

## Decisions

Checks run in a fixed order and the first failure rejects:

`CANDIDATE_INVALID`, `FIELD_UNKNOWN`, `NULL_STRING_LITERAL`, `TYPE_INVALID`, `RANGE_INVALID`,
`UNIT_INVALID`, `KEY_INVALID`, `NO_EVIDENCE`, `SPAN_INVALID`, `SOURCE_NOT_READ`,
`QUOTE_NOT_FOUND`,
`VALUE_NOT_IN_EVIDENCE`, `UNIT_NOT_IN_EVIDENCE`, and on the outside path `SOURCE_REJECTED`.
A `string` field with `options` adds `OPTION_INVALID` (SPEC §2.3).
A `passage` field has four codes of its own: `PASSAGE_NOT_AT_HEADING`,
`PASSAGE_LABEL_MISMATCH`, `PASSAGE_CUT_SHORT` and `PASSAGE_OVERRUN` (SPEC §4.17).

A fact that passes them all is checked for flags. Any flag makes it `needs_verification`:

`NON_VERBATIM_EVIDENCE`, `QUALIFIED_VALUE`, `SCALE_WORD`, `PART_MISSING`, `SIGN_DROPPED`, `SIGN_CITATION_INVALID`,
`SCALE_CITATION_INVALID`, `UNIT_CITATION_INVALID`, `FIELD_CITATION_INVALID`, `KEY_NOT_AT_VALUE`,
`KEY_CITATION_INVALID`, `COLUMN_NOT_AT_VALUE`, `MARKER_OTHER_FIELD`, `READ_DOUBT`, `PASSAGE_NOT_READ`,
`EVIDENCE_QUOTED`, `EVIDENCE_STATED`, `LOW_CONFIDENCE`, `CONFLICTING_CANDIDATES`, `NOT_CORROBORATED`, `OTHER_SPAN`, `RELATION_FAILED`, and `MODEL_DOUBT` from a recorded judgment.
`EVIDENCE_REANCHORED`, `VALUE_DERIVED`, `KEY_CITED`, `ADMITTED_BY_POLICY` and `MODEL_CLEARED`
only inform.

`CONFLICTING_CANDIDATES` is set on every candidate for a single-valued field (and key) when two
of them passed the checks with different values. groundgate never picks between them. That is also why
it helps to send several proposers' candidates through one `admit` call: disagreement becomes a
flag. It only helps when they disagree.

Use `"proposers": {"structure": "corroborate"}` for a proposer whose error rate is not measured.
Its candidate goes to review with `NOT_CORROBORATED` until a candidate of another proposer agrees:
that candidate passed with the same field, key and value, and its span shares a byte in the same
text. A candidate with no `proposer` counts as one more proposer. A proposer never agrees with
itself. `OTHER_SPAN` goes on both candidates when another proposer gives the same value at a span
that does not overlap, on a field that is not `multiple`, and one of the two proposers is
`corroborate`. With no `corroborate` proposer in the policy, neither flag applies. Neither flag
applies on the outside path, and a recorded judgment removes neither.

`extract` starts its structure reader only when the policy names `structure` in `proposers`. The
reader uses no model. It finds a table cell by a row label from the field's `aliases` and a column
header from its `keys`, or a `label: value` line for a field with no `keys`. If two cells match, the
path crosses a spanned cell, or the header is null, it proposes nothing. Its candidates have
`"proposer": "structure"`, and the member `basis` gives the basis of each cited cell. A model reply
with a `proposer` is invalid, so a model cannot claim to be this reader.

A decision carries `candidate_id`, `candidate_sha256`, `field`, `key`, `proposer`, `outcome`, `codes`, the
canonical `value`, the candidate's `unit`, the `source` it rests on (with `ref` or `url`), the
value's `evidence` span (the re-anchored one, if it moved, or null on the outside path), the
`parts` (each role item's span and whether it passed), and the `missing` parts. These are two
decisions from the [table example](#the-key-span) below. The first cites its scale, row and
column, and the second cites nothing but the value:

```json
[{"candidate_id": 1, "field": "sales", "key": "south", "outcome": "admitted",
  "codes": ["VALUE_DERIVED", "KEY_CITED"], "value": "35000", "unit": "USD",
  "source": "document", "ref": null, "url": null, "evidence": {"start": 65, "end": 67},
  "parts": [{"role": "scale", "start": 16, "end": 29, "passed": true},
            {"role": "field", "start": 46, "end": 53, "passed": true},
            {"role": "key", "start": 39, "end": 44, "passed": true}],
  "missing": [], "candidate_sha256": "sha256:4e8d5970..."},
 {"candidate_id": 2, "field": "sales", "key": "south", "outcome": "needs_verification",
  "codes": ["PART_MISSING", "KEY_NOT_AT_VALUE"], "value": "35000", "unit": "USD",
  "source": "document", "ref": null, "url": null, "evidence": {"start": 65, "end": 67},
  "parts": [], "missing": ["scale", "key"], "candidate_sha256": "sha256:9dd86267..."}]
```

`missing` lists the parts in the order `sign`, `scale`, `unit`, `key`. It lists `key` when the
fact has `KEY_NOT_AT_VALUE` and no key item, which adds no `PART_MISSING`. A judgment that clears
the key flag leaves `key` in `missing`.

**Feedback to the extractor.** `groundgate.codes.DESCRIPTIONS` maps each code to one sentence. An
app can send a fact's codes, their sentences and `missing` back to its extractor, ask for the
missing parts or better evidence, and decide again. Whether to do this is the app's choice.

## How values are read

SPEC §4 has the exact rules. This is what they mean for your documents.

**Numbers.** groundgate reads numbers written with the ASCII digits 0 to 9 (spec 0.3):

| Written | Read as |
|---|---|
| `7000`, `-5`, `−5` | digits with no groups, and an optional minus sign |
| `7,000`, `1,234.5` | groups of three with a comma, and a dot before the decimals |
| `2,00,000`, `1,00,00,000` | Indian grouping: the last three digits, then pairs (spec 0.3) |

These have no value, so a candidate that cites only them is rejected `VALUE_NOT_IN_EVIDENCE`:

| Written | Why |
|---|---|
| `1.234,56`, `0,5` | a comma is the decimal mark |
| `1 234`, `1'234` | a space or an apostrophe separates the groups, so `1 234` is two numbers |
| `five`, `1/2`, `1.5e3` | a number word, a fraction or an exponent |
| `252,0000`, `1,23,456,789` | the groups are malformed, or they mix the two groupings |
| `२०००`, `٢٠٠٠` | the digits are not ASCII digits. A candidate `value` written in them is rejected `TYPE_INVALID`. |

These rules are for English text. Other number formats need locale packs, which are a design and
not yet code ([design/locale-packs.md](design/locale-packs.md)).

A span never reads part of a longer number. A span on `500 mg` inside `1,500 mg` does not hold 500,
and a span that stops at `29.` inside `29.97` does not hold 29.

**Scale words.** `thousand`, `million`, `billion`, `trillion`, `lakh` and `crore` after a number
multiply it. Send the scaled value. For "$1.25 billion", `"1250000000"` admits and `"1.25"` is
flagged `SCALE_WORD`. Since spec 0.10, `k`, `m` and `bn` directly after a number also multiply
it, but only when a currency sign (`$`, `€`, `£` or `₹`) stands directly before the number:
`€70,471m` is 70471000000. `70 m`, `5m` and `£5 m` stay as written, because a bare `m` can be
metres.

**Qualifiers.** groundgate looks for a qualifier in the same sentence, up to 40 code points before
and after the value, and not past the next number. Each qualifier implies a comparator. When that
comparator is not the field's, the fact is flagged `QUALIFIED_VALUE`. Some of the words:

| Comparator | For example |
|---|---|
| `approx` | about, approximately, around, nearly |
| `gt`, `lt` | more than, above, exceeds; less than, below, under |
| `ge`, `le` | at least, or more; up to, at most, or less |
| `range` | between; a second number after `to`, `through` or `-` |

A negation directly before the word inverts it, so "may not exceed $19,000" is `le`. A change is
not a range: in "increased from $70,000 to $72,000", $72,000 is the new value and has no
qualifier. A tab and then a `-` directly before a digit is not a range either: `-` is the sign of
the number in the next table cell (spec 0.12). The full lists are in SPEC §4.2.

**Sentence ends.** A sentence ends at `.` or `;` before whitespace, at `•`, and at a blank line.
The qualifier window, the unit search and the key scope stop there. In spec 0.3, the dot of a
listed abbreviation such as `approx.`, `Rs.`, `p.m.` or `U.S.` does not end the sentence for the
qualifier window when a lowercase letter, a digit or a currency sign comes next. So "up to Rs.
50,000" is qualified. The unit search and the key scope still stop at that dot.

**Strings.** A `string` field matches when its value is in the span text. Whitespace runs count
as one space on both sides. Case counts. The value is where it first occurs in the span, so a key
is read there, not at the start of the span: a quote of two sentences puts the value in the
sentence that holds it (spec 0.8).

## When a fact is rejected or flagged

Rejections, in the order of the checks:

| Code | Usual cause | What to do |
|---|---|---|
| `CANDIDATE_INVALID` | A decimal is sent as a JSON float, such as `0.5`, or an evidence item is malformed. | Send the value as a string: `"0.5"`. Use `gg.extractor_schema` as the model's output format. |
| `FIELD_UNKNOWN` | The field name is not in the schema. | Send the name as the schema writes it. |
| `NULL_STRING_LITERAL` | The extractor sent `"null"`, `"none"`, `"nil"` or `"n/a"` for a value that is not there. | Leave the field out instead. If the document prints the word as a value, for example as a table heading, set `"printed_null_words": true` on the `string` field (1.5.0, SPEC §3.1). |
| `TYPE_INVALID` | The value does not parse as the field's type, such as `"7,000 USD"`, `"seven"`, or `"7.5"` for an integer. | Send the number alone, with no unit or words. Commas are accepted. |
| `RANGE_INVALID` | The value is outside the field's `minimum` or `maximum`. | Check the value, or the bounds. |
| `UNIT_INVALID` | The candidate's `unit` is not the field's unit code. | Send the field's unit code. |
| `KEY_INVALID` | The candidate's `key` is not written exactly as one of the field's `keys`. | Send the key as the schema writes it. |
| `NO_EVIDENCE` | No value item and no outside item, such as a LangExtract extraction that did not align. | Ask for a quote of the value. |
| `SPAN_INVALID` or `VALUE_NOT_IN_EVIDENCE` | Character offsets are sent as byte offsets, and the text has a character outside ASCII before the span. | Convert the offsets (see [Candidates](#candidates)), or send only the value item's `text`, and groundgate finds the quote. |
| `OPTION_INVALID` | The value is not one of the options of the field. Letter case counts. | Give the option as the schema has it, and cite the text that has it. If the document uses another word, add that word as an option. |
| `PASSAGE_NOT_AT_HEADING` | The span of the passage does not start at a heading, or the packet has no outline. | Give the outline of the reading (`admit --outline`), and start the span at the first character of the heading. |
| `PASSAGE_LABEL_MISMATCH` | The heading at the start of the span has another label. | Give the label as the heading has it, such as `4.2`. If the heading has another dash than your label, set `"label_any_dash": true` on the field (1.5.0, SPEC §4.17). |
| `PASSAGE_CUT_SHORT` | The span ends before the end of the section. | End the span at the last character before the next heading of the same level or a higher level. |
| `PASSAGE_OVERRUN` | The span ends after the end of the section. | End the span at the last character of the section, without the white space after it. |
| `SOURCE_NOT_READ` | The quote is not in the text, and the reading of the source is partial or has no text. The value can be on a page that gave no text. | Read the source again with OCR (`read --ocr`), or send the document to a person. |
| `QUOTE_NOT_FOUND` | The extractor changed the quote of the value, or cited the wrong reference. | Ask for the text copied exactly, from the text that it cites. |
| `VALUE_NOT_IN_EVIDENCE` | The value is not in the cited text, or the text writes the number in a form that groundgate does not read (see above). | A person checks the fact. |
| `UNIT_NOT_IN_EVIDENCE` | Another unit is next to the number, such as mcg for an mg field, or a per-unit such as mg/kg. | Check the field's unit. For a per-unit, give the field its own code, such as `mg/kg`. |
| `SOURCE_REJECTED` | Only outside evidence supports the value, and the policy rejects it. | Ask for a quote from the document or a reference. |

Flags send the fact to a person:

| Code | Usual cause | What to do |
|---|---|---|
| `NON_VERBATIM_EVIDENCE` | The extractor changed the quote. | A person compares the quote with the text at the span. |
| `QUALIFIED_VALUE` | The text says "up to" and the field is `eq`. | If the field is a limit, set its `comparator`. If not, a person checks the fact. |
| `SCALE_WORD` | The value is sent as written, without its scale word. | Send the scaled value. |
| `PART_MISSING` | The value needs a sign, a scale or a unit that no item supports. A unit is missing when no unit form is next to the number: the text writes a surface that is not in the table, or the suffix is past `unit_window` or a sentence end. A scale is also missing when a heading such as "(in thousands)" is over the value's table and the value is the number as written. `missing` names the part. | Ask the extractor for those items, or add the unit's surfaces in the schema's `units`. |
| `SIGN_DROPPED` | The field's unit is a currency, the value is positive and has no sign item, and the only number that matches it is printed with a leading `-` or `−`, as 3266 at "-3,266". The value never passes as a gain at a loss. | A person checks the sign. If the number is a cost that the field gives as positive, admit it. With the extra check `signed_currency`, also at `-$95` and in a table cell that holds only `($95)`. |
| `SIGN_CITATION_INVALID`, `SCALE_CITATION_INVALID`, `UNIT_CITATION_INVALID` | The item does not hold its part at the value (see [Evidence items](#evidence-items)). A unit item for a unit that is not next to the number also fails when no field item passes, or when it is not on the value's line, in a caption before the table or in the value's column. | A person checks the fact. |
| `FIELD_CITATION_INVALID` | The item holds none of the field's `aliases`, or it is not on the value's row or in its sentence. | Give the field `aliases` in the document's words. |
| `KEY_NOT_AT_VALUE` | The value is under a different condition in the text, or a label line or a table cell stands between the key and the value. | In a table, ask the extractor for a `field` item and a `key` item, and give the field `aliases`. Otherwise a person checks the fact. |
| `KEY_CITATION_INVALID` | The key item does not hold a mention of the key, or is not in the value's text. | A person checks the fact. |
| `COLUMN_NOT_AT_VALUE` | The field has `columns`, and no column item puts the value under a header cell of the field. A passing field item with a column word, as "Typical supply current", also puts it there. On a line with no tab, no column item passes. | In a table, ask the extractor for a `column` item. Otherwise a person checks the fact. |
| `MARKER_OTHER_FIELD` | The field has `markers`, a marker word of another field is next to the value, as "family" in "$800 family", and no marker word of this field is. | A person checks the fact. Usually the value is of the other field. |
| `READ_DOUBT` | The value item or a passing role item shares a byte with a span of the packet's `doubt` list whose `confidence` is below `min_read_confidence` (default 1). OCR gives such spans. | A person checks the fact on the page image. A lower `min_read_confidence` is your choice: groundgate has not measured one. With the extra check `doubt_beside_value`, also on the texts beside the value that the gate reads and no item cites. |
| `PASSAGE_NOT_READ` | On a `passage` field, the reading is `partial`, and a page that gave no text can be in the section. With `places`, only a section that has such a page between its words, or after its last word at the end of the document, gets the flag. With no `places`, each passage gets it. | A person compares the section with the source. Read the document with OCR on to get a complete reading. |
| `EVIDENCE_QUOTED`, `EVIDENCE_STATED` | Only outside evidence supports the value. | Check the source. If you trust it, add the URL prefix to `sources.external.allow`, or set `sources.knowledge` to `admit`. |
| `LOW_CONFIDENCE` | The extractor's `confidence` is below `min_confidence`. | A person checks the fact. |
| `CONFLICTING_CANDIDATES` | Two proposers read different values. | A person picks one. groundgate never picks. |
| `NOT_CORROBORATED` | The policy names the candidate's proposer as `corroborate`, and no candidate of another proposer gives the value at a span that shares a byte in the same text. | Send a second proposer's candidates in the same `admit` call. Otherwise a person checks the fact. |
| `OTHER_SPAN` | Two proposers give the same value at spans that do not overlap, and one of them is `corroborate`. The two readings can be of different things. | A person checks both spans. |
| `RELATION_FAILED` | The values of a relation, such as a total and its parts, do not add up. One of them can be a number of another field. | A person checks each value of the relation. The receipt's `relations` gives the difference and the allowance, or null for both past 1,000,000 digits. |
| `MODEL_DOUBT` | A recorded judgment of the policy's judge doubts the value or its key. | A person checks the fact. |

`REQUIRED_FIELD_MISSING` is a coverage finding, not a decision: no candidate of a required field
was admitted or flagged.

## Python API

Each function has its own page with its full signature, an example and its errors:
[gg.admit()](api/admit.md), [gg.verify()](api/verify.md),
[gg.extractor_schema()](api/extractor-schema.md), [gg.candidate_schema()](api/candidate-schema.md),
[gg.feedback_message()](api/feedback-message.md), [gg.load_pack()](api/load-pack.md),
[gg.digest()](api/digest.md) and [gg.jcs()](api/jcs.md). [docs/README.md](README.md#functions)
lists the functions of the other modules.

`schema` and `policy` can be dicts or `gg.Schema` and `gg.Policy`. Invalid inputs raise
`gg.PacketError`. In Python, `Decision.evidence` and `Part.span` are `(start, end)` tuples, and
`to_dict()` writes them as `{"start", "end"}`.

`packs` are your own vocabulary packs (SPEC §4.8): words that the text rules read in addition to
the base pack, such as a scale word "lac". `gg.load_pack(path)` reads a pack file and runs the
loader checks. The schema names each pack in its member `packs`, and you give each one to
`admit` and to `verify`:

```python
lac = gg.load_pack("lac-x-myapp.json")
schema = {"packs": [{"id": "lac-x-myapp", "version": "1.0.0"}], "fields": {...}}
receipt = gg.admit(text, schema, candidates, packs=[lac])
```

The receipt names each pack with its digest, and each decision names the packs that it read. The
review page lists each pack with its status, and marks each admitted value that read a `draft`
pack ([Review receipts](howto/review.md#2-render-the-review-page)). A pack only adds words, and
a pack that fails a check makes the packet invalid. If you build a `gg.Schema` yourself, give the
packs to `gg.Schema.from_dict(schema, packs)`.

The pack `finance` 1.0.0 is built in. It gives the loss words of a role `sign` item. Name it in
the schema, and do not give it:

```python
schema = {"packs": [{"id": "finance", "version": "1.0.0"}], "fields": {...}}
receipt = gg.admit(text, schema, candidates)
```

Without it, a sign item that holds only "loss" or "deficit" fails, and the decision goes to
review. Brackets around the number need no pack.

The built-in pack `mass` 1.0.0 gives the unit `t` for the metric ton. It reads the suffixes `t`,
`metric ton`, `metric tons`, `tonne` and `tonnes` exactly as listed. The base scale word
`thousand` gives a factor of 1,000, so `5 thousand metric tons` gives `5000` in `t`.
The schema below names the pack and sets `t` as the field's unit.

```python
schema = {
    "packs": [{"id": "mass", "version": "1.0.0"}],
    "fields": {"mass": {"type": "number", "unit": "t"}},
}
```

A kind pack (SPEC §4.9) holds field templates for one kind of document, and names the vocabulary
packs that the kind needs. A field takes a template with `"template": "<pack id>/<field>"`:

```python
schema = {
    "packs": [{"id": "filings-x-myapp", "version": "1.0.0"}],
    "fields": {"revenue": {"template": "filings-x-myapp/revenue", "multiple": True}},
}
receipt = gg.admit(text, schema, candidates, packs=[filings, words])
```

The template fills each member that the field does not give. A member that the field gives
wins, also `aliases`. If the field gives a `type` or a `unit` that differs from the template's,
the packet is invalid. Give each vocabulary pack in the kind pack's `needs` too. The schema does
not have to name it.

The five built-in kind packs are examples. Each has version 1.0.0 and an empty status table.
No route is measured. The pack descriptions say "Draft: no route is measured". The packs stay
in the wheel. `groundgate pack list` marks each pack as `example` when it has no measured row.
A pack with at least one measured row has the status `measured`. The command shows each
measured row with its kind, field, code, document count, bound and results path. The base pack
`en` is part of the core and is not in this list.

Use `--json` for a JSON list. Each entry has `id`, `version`, `type`, `status` and `measured`.
The `measured` member holds the measured rows. The entries are sorted by id, then version.

```sh
groundgate pack list
groundgate pack list --json
```

The templates come from the bench schemas. Name a pack in the schema, and do not give it.
The packs that it needs load with it. See [Profiles](#profiles) for example profiles.

| Kind pack | Documents | Needs |
|---|---|---|
| `us-10k` | annual reports on Form 10-K, in USD | `finance` |
| `us-government-reports` | agency financial reports and annual comprehensive financial reports, in USD | `finance` |
| `annual-reports` | consolidated statements of annual reports, with no unit: give the reporting currency | `finance` |
| `component-datasheets` | operating conditions of electronic components, in `C`, `V` and `mA` | `electronics` |
| `benefit-summaries` | summaries of benefits and coverage of health plans, in USD | |

```python
schema = {
    "packs": [{"id": "us-10k", "version": "1.0.0"}],
    "fields": {
        "revenue": {"template": "us-10k/revenue", "keys": ["2025", "2024"], "multiple": True}
    },
}
receipt = gg.admit(text, schema, candidates)
```

**Verify a receipt with packs.** The receipt names each pack by its id, version and digest.
`verify` finds each one in this order: a built-in pack, a pack in `packs`, then a pack file in
the folder `pack_dir`. It takes a file from the folder only when the digest of its pack is the
digest in the receipt, so the file name does not matter. If no pack matches, `verify` gives one
problem that names the id, the version and the digest, and checks nothing more. If a pack has
the id and version but another digest, the problem names both digests. Give the schema as a dict
when you give `pack_dir`. `render` takes `pack_dir` too, and gives it to `verify`.

`verify` reads the folder as untrusted input. It reads only the `.json` files directly in it, at
most 256, each at most 1 MiB. It does not follow a link, and it runs the loader checks on each
file. A file that fails is not used. A built-in version can be retired: then `admit` refuses it,
and `verify` still reads it, so an old receipt still verifies. No version is retired in 0.10.
[Keep pack files with receipts](howto/keep-packs.md) shows a folder layout.

### Profiles

A profile (SPEC §4.10) holds everything that you calibrate for one document family: the kind
pack, the vocabulary packs, the schema terms, the policy with the judge thresholds, the status
of each route and the digest of the gold set. It is one JSON file with a version. A profile adds
no reading rule. Give it to `admit` in place of the schema, the policy and the packs:

```python
from groundgate.profile import load_profile

profile = load_profile("examples/profiles/invoice-v1/profile.json")
receipt = gg.admit(text, None, candidates, profile=profile)
receipt.profile  # {"id": "invoice", "version": "1.0.0", "sha256": "sha256:..."}
gg.verify(receipt.to_dict(), text, None, candidates, profile=profile).ok
```

The receipt names the profile digest, so each admitted fact shows which profile version admitted
it. The digest reads the schema digest, the policy digest, the kind, the route rows and the gold
set digest. If you change an alias, a threshold, a pack or a route row, the digest changes. Give
the profile a new version for each change. If you give a profile and also a schema, a policy or
packs, the packet is invalid.

A route is `checked` (the checks admit the value) or `cleared` (a judge clears
`KEY_NOT_AT_VALUE`), for one field. A route with no row is `draft`. A `measured` row gives the
day, the count of gold documents and the 95% upper bound of the admitted error rate, and the
profile then gives `gold_sha256`. The status has no effect on a decision: it records what a
measure found.

[`examples/profiles/`](../examples/profiles/) has two profiles that run through the same gate
with different terms and thresholds. `invoice-v1` reads synthetic invoices and has one measured
route. `fee-schedule-v1` reads a public fee table and has no measured route.

The five built-in kind packs are examples. `groundgate.profile.built_in_profile("us-10k")` gives
one as a profile with one field for each template and no route row, so each route is `draft`.
Copy it, measure it on your own documents, and give your copy a new id.

### LangExtract

```python
from groundgate.adapters.langextract import admit_document, to_candidates

receipt = admit_document(
    result,
    schema,
    policy=None,
    document_id=None,
    judgments=None,
    references=None,
    document_source=None,
)
```

Every argument after `policy` is keyword-only. Other keyword arguments (`fields=`,
`value_attribute=` and the others below) go to `to_candidates`. `document_id` defaults to the
id that you gave LangExtract, and each candidate's id is the index of its extraction.

`result` is an `lx.data.AnnotatedDocument`, or a dict from the JSONL LangExtract writes.
LangExtract is never imported. Per extraction:

- `field` is the `extraction_class`, renamed through `fields={"class": "field"}` if you pass it;
- `value` is the `value` attribute (`value_attribute=` to change it), or the `extraction_text`;
- `unit` is the `unit` attribute (`unit_attribute=`);
- `key` is the `key` attribute (`key_attribute=`);
- `evidence` is a list. The first item is the value item: the `char_interval`, converted to
  bytes, with the `extraction_text` as its text.

These attributes add evidence items:

| Attribute | Evidence item |
|---|---|
| `sign_text`, `scale_text`, `unit_text`, `key_text`, `field_text` | A quote with the role `sign`, `scale`, `unit`, `key` or `field`. |
| `source_url`, `source_retrieved`, `source_quote` | One `external` item. All three must hold text. |
| `knowledge` | One `knowledge` item. |

A quote has no offsets. groundgate finds it near the value and writes the span to the receipt.
The adapter skips an attribute that is blank or not a string.

`field_text` can also be a list, such as a row label and a column header:
`"field_text": ["Widgets", "Sales"]`. Each entry that holds text becomes one field item, and the
field check passes when one of them passes. The adapter skips an entry that is blank or not a
string, so an empty list adds no item. A candidate can cite up to 8 field items, so a list with 9
or more entries that hold text makes it `CANDIDATE_INVALID`. A list for any other role, such as
`unit_text`, also makes it `CANDIDATE_INVALID`, because each other role holds one item. This is
also true when LangExtract could not align the extraction. If your prompt uses other names,
map them: `attributes={"key_text": "row_label"}`.

If LangExtract could not align an extraction, it has no value item. With outside items, the
evidence is those items, and your policy decides. Without them, the extraction is rejected
`NO_EVIDENCE`. `to_candidates` returns the candidates without admitting them, so you can merge
several models' output into one call.

#### The key span

A model cannot count characters, so ask it for the words, and groundgate finds them. Add this to
the prompt for keyed fields, and give `key_text` in the examples:

```text
When words before the value name its key, such as a heading, a table row or column label, or a
bullet, also give "key_text" in the attributes: those words copied verbatim from the text, the
nearest ones before the value. Leave "key_text" out when no words before the value name its key.
```

A cited key puts the key at a table value only by the column rule. That rule also needs the row
label, so ask for `field_text` too, and give the field its `aliases`. In this made-up table, the
first two extractions cite the scale, the row and the column. The third cites nothing:

```python
from groundgate.adapters.langextract import admit_document

text = "Sales by region (in thousands)\n\nNorth\n\nSouth\n\nWidgets\n\n$\n\n40\n\n$\n\n35"
schema = {
    "fields": {
        "sales": {
            "type": "integer",
            "unit": "USD",
            "keys": ["north", "south"],
            "aliases": ["widgets"],
            "multiple": True,
        }
    }
}


def extraction(quote, value, key, **texts):  # what LangExtract returns for one value
    start = text.index(quote)
    return {
        "extraction_class": "sales",
        "extraction_text": quote,
        "char_interval": {"start_pos": start, "end_pos": start + len(quote)},
        "attributes": {"value": value, "unit": "USD", "key": key, **texts},
    }


cited = {"scale_text": "(in thousands", "field_text": "Widgets"}
result = {
    "text": text,
    "extractions": [
        extraction("40", "40000", "north", key_text="North", **cited),
        extraction("35", "35000", "south", key_text="South", **cited),
        extraction("35", "35000", "south"),
    ],
}
for d in sorted(admit_document(result, schema).decisions, key=lambda d: d.candidate_id):
    print(f"{d.outcome:<19} {d.key:<6} {d.value:<6} {' '.join(d.codes)}".rstrip())
```

```text
admitted            north  40000  VALUE_DERIVED KEY_CITED
admitted            south  35000  VALUE_DERIVED KEY_CITED
needs_verification  south  35000  PART_MISSING KEY_NOT_AT_VALUE
```

The third value misses its scale and its key, so a person checks it.

### Report

```python
from groundgate.report import render

html = render(receipt_dict, text, candidates, schema=schema, policy=policy, judgments=judgments)
```

With `schema` and each other input that you gave `admit`, such as `policy`, `judgments`,
`references`, `document_source`, `packs`, `doubt`, `pin`, `places`, `completeness` and `outline`,
the page re-derives the receipt first and says whether it matched. `layout=` and `title=` are
optional. [render()](api/render.md) has the full signature. The page is one self-contained HTML file with no scripts.

## Command line

Each command has its own page with its options, an example, the output and the exit codes.
[docs/README.md](README.md#commands) lists them. The exit codes of each command except
`calibrate`: 0 success, 1 the receipt does not match its inputs or a check has a finding, 2
invalid input or an input that is not in the store. `groundgate calibrate` is experimental, and
[calibrate.md](calibrate.md) gives each step.

## Receipts

A receipt holds the spec version, the document's id, SHA-256 and source, each reference's id,
SHA-256 and source, the SHA-256 of the schema and policy, one decision per candidate, the coverage
findings, the judgments that applied, the results of the schema's relations when it has any, a
summary and its own hash. Hashes are over RFC 8785
canonical JSON with a `groundgate/<spec version>:<kind>` prefix, so a receipt made in one language
verifies in another. `verify` recomputes everything from the inputs. Any change to the document,
its source, a reference, the schema, the policy, a judgment that applied, a candidate or a
decision shows up as a problem. A judgment that did not apply is not in the receipt, so a change
to it changes nothing.

**Versions.** A receipt names the spec version it was decided under, and `verify` accepts only the
version it implements. A later release with the same spec version verifies the receipt: 0.17.0
verifies a receipt of 0.14.0, because both implement spec 0.12. A groundgate that implements spec
1.0 reports a 0.12 receipt as one problem and checks nothing more. The problem names the last
release that implements spec 0.12, which is 0.17.0. To verify that receipt, run that release in a
separate environment, with the receipt and its inputs:

```bash
uvx --from 'groundgate==0.17.0' groundgate verify receipt.json doc.txt schema.json candidates.json
```

Keep the candidates as you gave them. A program that writes `1.0` as `1`, as JavaScript does, makes
another input, and then `verify` can fail ([SPEC §6](../SPEC.md#6-canonical-json-and-digests)).

So keep the inputs of each packet with its receipt. [SPEC §8.6](../SPEC.md#86-a-receipt-of-another-spec-version)
has the rule and the release of each spec version. From 1.0, each 1.x release verifies each
receipt of spec 1.0. An older release gets no corrections, so use it only for this check.

## Store

A store keeps the objects and the logs of groundgate: documents, packets, receipts, review
answers and deletions. `groundgate.store.FolderStore` keeps them in a folder. An app with other
storage can write its own backend with the five operations of the `Store` protocol: `put`,
`get`, `append`, `read` and `forget`. [SPEC §9](../SPEC.md#9-the-store-contract) is the contract of a store, and
[docs/design/store.md](design/store.md) gives the design.

A backend proves that it meets the store contract with the vectors in
[conformance/store/vectors.json](../conformance/store/vectors.json). Each vector is a sequence of
operations on a new, empty store, with the expected result or error of each one.

- In Python, run `groundgate.store.contract.CHECKS` against the backend, as the docstring of
  `groundgate.store.contract` shows. The checks run the vectors, plus two cases that only
  Python has.
- In another language, write a small runner that reads the file and runs each vector.
  [conformance/store/README.md](../conformance/store/README.md) gives the format, the steps of
  the runner and the report that it writes. It also gives the formulas of the keys and the
  log chain. `python -m groundgate.store.contract` writes the file of the installed version.

`groundgate.store.contract.report(make, backend)` gives the same report in Python. A backend
passes when the report has `"failed": 0` for the current file.

### Export

`groundgate export` writes the facts of one stored packet as JSON, for an app that does not read
the store. It decides the packet again first, and it exits 1 with no output if the receipt does
not match.

```bash
groundgate export --store DIR PACKET > facts.json
groundgate export --store DIR PACKET --resolution KEY > facts.json
```

Without `--resolution` the export is `facts@1`: each admitted fact with its citation
([SPEC §5.1](../SPEC.md#51-admitted-facts-export)). It leaves out each value that a person gave
in review.

With `--resolution` the export is `facts@2`, for a packet that went through review
([SPEC §5.2](../SPEC.md#52-reviewed-facts-export)). `KEY` is the key that
`groundgate review resolve` printed. Use it when an approver outside the store decides on an
update that cites the facts:

- `facts` has one fact for each slot with a value. `status` says where the value came from:
  `admitted` by the gate, or `confirmed`, `chosen` or `corrected` by a person. A fact from
  review names its task, the review policy and each answer that settled it, with the reviewer
  and the verdict.
- `open` has each slot with no value: `open`, `disputed`, `not_in_document` or `rejected`. An
  approver can refuse an update while this list is not empty.
- Each citation has a `selector` beside the byte span: the start and the end in Unicode code
  points, the exact cited text, and up to 32 code points before and after it. A reader in any
  language can show the cited words without decoding UTF-8 bytes.

The export also resolves the packet again from the answer logs, and it exits 1 if the result is
not the stored resolution. The JSON schema is `groundgate.store.export.facts_schema()`.
