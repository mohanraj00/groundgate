# Reader bench

The other sets of this folder measure the gate on the text of one reader. This bench gives the
same documents to each reader, and scores each reading with the same metrics (#875). So I can
compare two readers, and I can see if an escape comes from the reading or from the extractor.

The numbers are in [RESULTS.md](RESULTS.md).

```bash
uv run python bench/readers/reader_bench.py run
uv run python bench/report.py --readers bench/readers/results.json --out bench/readers/RESULTS.md
```

The OCR reader needs the `tesseract` program.

## Readers

| Reader | What it is |
|---|---|
| `pdf` | `read_document` of this checkout, with OCR off |
| `ocr` | `read_document` with OCR on: a page with an image and no text layer goes to `tesseract` |
| `audit` | `read_document` with the audit of the text layer, and OCR off: each word that does not agree with OCR of the page image is in doubt (#879). It needs the `tesseract` program, and it is not in the default run or the nightly job |
| `docling-ocr` | [read_docling()](../../docs/api/read-docling.md) with OCR on: Docling finds the layout and the tables, and starts `tesseract` for a part with no text layer (#878) |

A reader is one function in [reading.py](reading.py). It gives the `Extracted` and the `Document`
of `groundgate.read.document`, so an adapter of an outside reader needs no change to a metric.

## Sets

| Set | Documents | Where the gold comes from |
|---|---:|---|
| `reports` | 56 | **The held-out set.** [reports.py](reports.py) draws made-up library reports in 14 table layouts. Each one is a digital PDF, and also a scan at 200 dpi. I froze the digest of the gold before a reader read a page. |
| `forms` | 324 | **The second held-out set.** [forms.py](forms.py) draws 54 forms of a made-up agency with planted values, each at 6 levels: digital (D0), a clean scan (D1), fax quality (D2), a phone photo (D3), a turned page (D4) and a mark over a value (D5). [damage.py](damage.py) has the transforms. I froze the digest of the gold and of the files before a reader read a page. |
| `fields` | 30 | The checked labels of the development split of `bench/requested4`: requested fields of public datasheets, benefit summaries, annual reports and safety data sheets |
| `statements` | 9 | The values that a person found right in `bench/acfr` and `bench/acfr2`: totals in the statement tables of state annual reports |
| `faults` | 52 | [faults.py](faults.py) plants a defect in a price list: a wrong font map, hidden text, an image page, a blank page, or a page with only lines and shapes. I wrote the expected result of each document by hand (#877). |
| `smoke` | 5 | [smoke.py](smoke.py) draws one price list in five forms. CI runs this set on each change. |

No gold value comes from a run of a reader of this bench. A drawn page gives the box of each
value from the drawing call. The labels of `fields` and `statements` have a page and no box, so
[from_sets.py](from_sets.py) finds the box with the text search of pdfium, which is not one of
the readers. When a page prints the same text two times, each place is a gold box. [goldset.py](goldset.py)
gives the format of a set.

I used `fields` and `statements` for rules of groundgate before this bench. They show a
regression, and they do not show how a reader does on new documents. `reports` is for that. A
rule that comes from a failure in `reports` needs a new set for its measure.

## Metrics

| ID | Metric |
|---|---|
| R1 | Reach: the share of gold values whose exact text is at the gold place, with the gold sign of a number. The boxes of the cited words cover half of the gold box or more. |
| R2 | Silent errors: the share of gold values with another text at the gold place, where no word of it is in doubt |
| R3 | Doubt precision: the share of the doubt spans at gold values that hold a wrong value |
| R4 | Table cells: the share of values in a cell that holds only the value, and the share that also has its row label in the same row and its headings above it in the same column |
| R5 | Completeness: a page with content and no text is in the `missing` list with the right reason, and a blank page is not |
| R6 | Hidden text: text that a person cannot see is in doubt, or the reading does not have it |
| R7 | Stability: 3 reads of the same bytes give the same text digest |
| R8 | Cost: seconds for each page, peak memory, and the reads that a limit stopped. A run with `--other-load` has no seconds in the report, because the host did other work. |

The gold of a number has its digits and its sign. The bench does not compare a currency sign or a
percent sign next to the number.

Read R2 together with the share of values in doubt. A reader that doubts each word has no silent
errors, and it sends each value to a person.

The gate metrics come from three extractors with no model, so a new reader version needs no model
call. `structure` is the structure reader of groundgate. It finds a value by its labels and its
headings, and it reads a table only when the reader marks the heading cells. `place` cites the
number at the gold place. It knows the place, so a wrong value that the gate admits comes from
the reading. It measures the gate on a reading, and it does not measure extraction. `hidden`
cites each number that a person cannot see, so each value that the gate admits from it is an
escape. The candidates of each reading stay in `.cache/candidates`, with the digest of the text.

## What the runs show

The runs measure the two readers of groundgate, the audit of the text layer, and Docling as the
first outside reader. [RESULTS.md](RESULTS.md) has each number. A point below is about the readers
of groundgate if it does not name Docling or the audit.

- **No silent error and no escape on a page with no planted fault.** Both readers give the exact text at the place of each value
  of a digital page. The OCR reader also does so on each scan of `reports`. These scans are clean
  renders with no noise or skew, so `forms` gives the damaged ones.
- **A wrong font map gives silent errors.** On `faults`, 47 of the 60 values of a page with a wrong
  font map are wrong with no doubt, and the gate admits 23 of them. The text layer has other
  characters than the page shows. Both readers trust a text layer, and neither one looks at the page.
- **The gate admits hidden text.** 10 of the 12 hidden numbers are in the text with no doubt, and the
  gate admits each one. Only the text outside the page is not in the text.
- **The audit stops these text layer faults.** On `faults`, the reader `audit` puts each of the 47
  wrong values of a wrong font map in doubt, and each doubt span at a value holds a wrong value (59
  of 59). The gate admits no wrong value, and 23 with the PDF reader. These 23 go to review. The
  audit also flags 12 of 12 hidden numbers, so the gate admits none of them, and 10 go to review.
  The gate admits the same 355 right values as with the PDF reader (#879).
- **The audit costs reviews on a clean page.** OCR of the page does not always agree with a right
  text layer. On `fields`, `forms`, `reports` and `statements`, each doubt span at a value holds a
  right value. So the gate admits fewer right values than with the PDF reader: 93 and 106 of 122 on
  `fields`, 694 and 720 on the digital forms, 1002 and 1026 on `reports`, and 10 and 12 of 13 on
  `statements`. On `smoke` the audit changes no admitted value.
- **The audit reads no page with no text.** OCR is off, so its reach is the reach of the PDF
  reader: 1026 of 5238 values on `forms`. I did not measure its seconds, because the machine did
  other work during the run.
- **Each page with no text is told.** The PDF reader gives 25 of 25 such pages with the right reason,
  and the OCR reader gives 12 of 12. No blank page is told as missing.
- **Damage costs reach, and not safety.** On `forms`, the OCR reader reaches 82.8% of the values of a
  clean scan (D1), 91.8% at fax quality (D2), 61.2% of a phone photo (D3) and 53.6% of a turned page
  (D4). It reads no value of a page on its head. Each wrong value has a word in doubt, so
  there is still no silent error and no escape.
- **The low doubt precision is the cost.** On `forms`, 30.6% of the doubt spans at a value hold a
  wrong value. A person reads the others for nothing.
- **The OCR reader sends each value to a person.** The engine gave each value a confidence below
  1, and the default policy counts each one as doubt. So the gate admits no value of a scan, and
  the doubt precision is 0.
- **Most tables in `reports` now have the right headings.** A heading row with no text above the
  row labels now gets an empty label cell, so each heading stays above its numbers (#895). On
  `reports`, the PDF reader puts 946 of the 1022 values of a digital page in a cell with the right
  row label and the right heading.
- **The structure reader proposes nothing.** It needs a heading mark on the cells, and an untagged
  PDF gives none (#823).
- **Docling gives the tables that the structure reader needs.** On `reports`, 1253 of 2044 values are
  in a cell with the right row label and the right heading, and 946 with the PDF reader. The
  structure reader then proposes 958 of 1948 facts with no model. The gate admits 350 of them, each
  one right, and 608 go to review. 578 of these are on a scan, where each OCR word is in doubt.
- **Docling has the same text layer faults.** On `faults`, the gate admits 23 wrong values, as
  with the PDF reader, and 8 hidden numbers. Docling trusts the text layer too.
- **Docling sends each total to review.** On `statements`, the gate admits 0 of 13 right values, and
  12 with the PDF reader. For ten of them the first cause is the scale: the table of Docling has a tab
  between its cells, so "(in thousands)" above the table reaches the value (SPEC §4.1), and the
  candidate of `place` does not cite it. The other three are in doubt. Docling left out a word of the
  page, or it put the `$` after its number.
- **Docling needs more time.** On `reports`, the median is 4.5 seconds for each page with Docling, and
  0.16 with the OCR reader and 0.13 with the PDF reader. I measured the seconds on one quiet machine,
  and only for `smoke`, `statements` and `reports`.
- **A word that Docling leaves out or moves costs reviews.** Such a word can be a sign or a scale, so
  the adapter puts the words around it in doubt. On `fields`, the gate then admits 86 of 122 right
  values, and 106 with the PDF reader. Each of these 20 values is right, so here the rule only costs
  reviews. On the other four sets the rule changes no
  admitted value.
- **One lost sign on a clean scan.** On `reports`, the OCR engine lost one minus sign in the run of
  Docling, so 2079 of 2080 values are right. The value is in doubt, and the gate does not admit it.
- **Docling reads a damaged form better, and the gate admits the same values.** On `forms`, Docling
  reaches 87.4% of the values, and the OCR reader 76.3%. The largest difference is the phone photo
  (D3), with 94.1% and 61.2%. At fax quality (D2) the OCR reader is better, with 91.8% and 87.9%. The
  gate admits the same 720 values of the digital forms for both. Each value of a scan goes to
  review, as with the OCR reader.
- **The adapter refuses four forms.** At fax quality, Docling gives two table cells at one place in
  four of 54 documents. The adapter does not select one of them, so each value counts as not read.
- **Docling gives the structure reader nothing on `forms`.** The scored fields are boxes with the
  label above the number, and not table cells.
- **A second reader gives no gain here.** I used the OCR reader as the first reader and Docling as
  the second one, with a rule that both must agree (#880). On `reports`, the gate admits 248 right
  values with the rule and 674 without it. The second reader has no candidate for 601 of the 974
  facts of the digital documents: Docling finds no table there, or the structure reader does not
  take the table because of its empty cells. The gate stops each value of a wrong column also
  without the second reader, so there is no escape to remove.

## The change pairs

The other parts of this bench read one file. The recheck ([design](../../docs/design/recheck.md))
compares two editions, so it has its own set: 101 pairs of an old and a new edition (#883).

```bash
uv run python bench/readers/change_pairs.py
uv run python bench/report.py --readers bench/readers/results.json --out bench/readers/RESULTS.md
```

| Kind | Pairs | The new edition | Expected result |
|---|---:|---|---|
| recapture | 30 | the same content with another text size, page length or font | no lost quote |
| recapture: scan | 10 | the same pages as images | no lost quote |
| amendment | 31 | one value, one table row or one sentence changes or goes away | only these facts lose their quote |
| move | 30 | one section is at another place, with the same text | no lost quote |

**Who wrote the expected results.** A coding agent wrote the 10 documents, the 90 facts, each change
and each expected result in [change_pairs.json](change_pairs.json). It wrote them from the change
itself and before the first run of the recheck on the set. No expected result comes from an output
of groundgate. After the first run, no expected result changed. One pair, `year-4`, came after that
run, because the gate does not admit the fact that `year-1` changes. A test compares each expected
result with the two texts, and it runs no part of groundgate. The owner then checked the expected
result of each of the 31 amendments, and found all of them correct. The documents are short and made
up, so the set does not show how the recheck does on long real documents.

**How a fact counts.** A false lost quote is a kept fact with the outcome `lost`. A missed change
is a changed fact with the outcome `same` or `moved`. Each other outcome goes to a person, and the
report counts it alone. A fact that the gate does not admit from the old edition does not count.

**What the run shows** for the readers `pdf`, `ocr` and `audit`:

- **No false lost quote and no missed change.** Each of the three readers has 0 of the 846 kept
  facts as `lost`, and 0 of the 32 changed facts as `same` or `moved`.
- **12 of the 32 changed facts are `changed_decision`, and not `lost`.** The old value is still in
  the new text: in another row or sentence, or as a part of the new number, as `12` in `120`. The
  quote has a match, and the gate then does not admit it. So 20 facts have the
  exact result that #883 expects, and the other 12 go to a person with another outcome.
- **A scan of a digital page rechecks nothing.** With OCR off, the reading is not complete, so each
  fact is `not_checked`. With OCR on, each fact is `changed_decision`, because each word of OCR is in
  doubt.
- **One new font costs 4 reviews.** In one of the 10 documents with a serif font, the reader puts an
  empty cell before each table row. The gate then gives `KEY_NOT_AT_VALUE` for the 4 table facts.

I did not measure the Docling readers on this set. They need the models of Docling:
`change_pairs.py --readers docling-ocr`.

## Runs

- **CI** reads `smoke` with both readers on each change (`tests/test_reader_bench.py`).
- **Docling** is one run of the six sets by hand, on one machine. The limit of the run was 4 GB of
  memory, and 5 GB for the document `annual-c02` of `fields`, which I read alone. It used 3.5 GB.
- **The audit** is one run of the six sets by hand, with the PDF reader and the OCR reader, on one
  machine that did other work. So the run has no seconds.
- **Each night** [readers.yml](../../.github/workflows/readers.yml) reads all sets two times:
  with the pinned packages, and with the PDF reader on the main branch of pdfminer.six.
  `reader_bench.py compare` lists each count that is not the same. The job blocks nothing. It fails
  when a count changes, so I see a regression of a package before I upgrade it. It also compares
  the [stage records](stage_diagnostics.md) of the two runs, and it fails if one is missing.

The job keeps its `results.json` files as an artifact. A number goes into RESULTS.md only from a
run that I choose, with its `results.json`.

## Docling host observation

[RESULTS.md](RESULTS.md#docling-on-a-second-host) puts the published Darwin counts beside the
Linux CI run. I retained its results digest, both reader environments, and the gold and file
pins in `results.json`. An unavailable source or a refused read is explicit. The run is an
observation across environments. The exact bytes of each generated scan can depend on the
renderer, and the two runs used different versions of pypdfium2.

The `reports` digital subset has the same source pins and no unavailable sources. Its right
cells fell from 516 of 1,022 to 288 of 1,022, while the text reach stayed at 1,040 of 1,040.
So altered generated scan bytes cannot account for the full difference. The two commits have
the same `docling.py`, `reading.py` and `reader_metrics.py` code, although the package version
changed. The run also changed the processor, Tesseract, the Torch build and the PDF renderer.
The `fields` source pins match and the six missing values come from a single read that the CPU
limit stopped.

### The cause on four documents

A second test on 31 December 2026 isolated the cause for four of the digital `reports` documents:
two small tables and two turned pages, with 304 cells. The published Darwin run gives 152 of these
cells. Linux gives 0.

[RESULTS.md](RESULTS.md#the-part-of-the-host-that-changes-the-cells) has the count of each read. No
change of the processor paths of OpenCV and Torch, and no change of the thread count, gives a cell.
The page images that docling-parse draws on Darwin give the Darwin count on the same Linux host.

So the page image is the complete cause in these documents, and the processor is not a cause. The
files name standard fonts, for example `Helvetica`, and do not contain them. docling-parse then draws
the page with a font of the host. The layout model reads that image. With the Darwin images it finds
two of the four tables, with a confidence of 0.50 and 0.56. With the Linux images it finds none, and
Docling gives no cells without a table.

The result has two limits. I did not test a PDF that contains its fonts. I also did not repeat the
full `reports` and `faults` sets, which come from the same generator. The
[plan, the result and the evidence hashes](https://github.com/mohanraj00/groundgate/issues/932#issuecomment-8261883325)
are in the issue. No count, reader or admission policy changed.

## Release watch

Each month [reader-releases.yml](../../.github/workflows/reader-releases.yml) compares the pins in
[tracked.json](tracked.json) with the newest releases (`watch.py`). If a reader has a newer
release, the workflow opens one issue for the month, or updates it. The issue gives the two
versions, the release date and the licence, and it says if the licence text changed.
