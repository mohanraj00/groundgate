# Use cases

Release: 1.6.0 (spec 1.0).

Each section starts from a task, and ends with an example that you can run. Each example runs
from a clean checkout after `uv sync`, with no API key and no network. Where a step needs a
model or OCR, the example uses the recorded output of that step. `tests/test_docs.py` runs
each example of this page. [Concepts](concepts.md) explains the terms, such as receipt, pin and
profile.

| Use case | Example |
|---|---|
| [1. Check the values that an LLM extracts from one document](#1-check-the-values-that-an-llm-extracts-from-one-document) | [examples/irs-590a](../examples/irs-590a) |
| [2. Check values in a table with units, a scale and keyed rows](#2-check-values-in-a-table-with-units-a-scale-and-keyed-rows) | [examples/table-units](../examples/table-units) |
| [3. Read PDF, HTML, DOCX, XLSX and a scanned page](#3-read-pdf-html-docx-xlsx-and-a-scanned-page) | [examples/mixed-formats](../examples/mixed-formats) |
| [4. Send the doubtful values to a person, and export the facts](#4-send-the-doubtful-values-to-a-person-and-export-the-facts) | [examples/review-export](../examples/review-export) |
| [5. Pin a source document, and find an edition change](#5-pin-a-source-document-and-find-an-edition-change) | [examples/source-pin](../examples/source-pin) |
| [6. Run the extraction as a batch job](#6-run-the-extraction-as-a-batch-job) | [examples/job-runner](../examples/job-runner) |
| [7. Send the reasons back to the extractor, and decide again](#7-send-the-reasons-back-to-the-extractor-and-decide-again) | [howto/feedback.md](howto/feedback.md) |
| [8. Measure an extractor on one document family](#8-measure-an-extractor-on-one-document-family) | [examples/measure-family](../examples/measure-family) |
| [9. Audit a past decision](#9-audit-a-past-decision) | [examples/audit-receipt](../examples/audit-receipt) |

## 1. Check the values that an LLM extracts from one document

**The problem.** An LLM extracts most values from a document correctly, but not all. A wrong
value often cites a real place in the document, so a check of the quote does not find it. You
must know which values you can store, and which values a person must check.

**The inputs.**

- The document: pages 1 and 2 of IRS Publication 590-A, a US government work, as the text of
  `groundgate read` (`document.txt`).
- The schema: 25 fields, each with its comparator, for example `gt` for "more than"
  (`schema.json`).
- The proposed values: the recorded LangExtract output of two models (`runs/*.json`).

**The steps.**

1. `groundgate read p590a.pdf --pages 1-2` gives the text. The example keeps the result.
2. `propose.py` runs LangExtract with a model. This is the only step that calls a model, and
   the example keeps its output in `runs/`.
3. `build.py` turns the recorded runs into `candidates.json`, calls `gg.admit`, and writes
   `receipt.json` and the review page `report.html`.
4. `groundgate verify` decides again from the inputs and compares the result with the receipt.

**The output.** 44 values are admitted, 3 need verification and 1 is rejected with
`VALUE_NOT_IN_EVIDENCE`: a model read the misprint `$252,0000` as 2,520,000. One required field
has no value, and the coverage of the receipt names it. `report.html` shows each decision
next to its source text. `verify` prints `receipt verified`.

**The limits.** The gate does not judge meaning. One admitted value cites the rule of another
field, because the number in that rule is the same. Model output changes from run to run, also
at temperature 0. [The example README](../examples/irs-590a/README.md) tells each decision.

**Run it.** `build.py` writes the same bytes again:

```bash
uv run python examples/irs-590a/build.py
uv run groundgate verify examples/irs-590a/receipt.json examples/irs-590a/document.txt \
  examples/irs-590a/schema.json examples/irs-590a/candidates.json
```

## 2. Check values in a table with units, a scale and keyed rows

**The problem.** A table puts many similar numbers close together. A right value needs its
row, its column, its scale ("in thousands") and its unit, and each part is at a different place
in the table. A value from the next column, or a value with no scale, looks right at a glance.

**The inputs.**

- The document: a made-up HTML table, "Road spending by county", with the line
  "(in thousands)" above it and a `$` in the first row.
- The schema: one field for each row, with `unit` `USD`, the column headings `2025` and `2024`
  as `keys`, and the row label as an alias.
- The proposed values: five candidates. Each cites the value, the scale, the unit, the row
  label and the column heading as separate evidence items.

**The steps.**

1. `groundgate.read.read(path).text` gives the text, with a tab between two cells.
2. `gg.admit(text, schema, candidates)` decides each candidate.
3. `gg.verify(receipt.to_dict(), text, schema, candidates)` checks the receipt.

**The output.**

| Candidate | Value | Outcome | Codes |
|---|---:|---|---|
| `alder-2025` | 1250000 | admitted | `VALUE_DERIVED KEY_CITED` |
| `birch-2024` | 3295000 | admitted | `VALUE_DERIVED KEY_CITED` |
| `cedar-2025` | 905000 | needs_verification | `KEY_NOT_AT_VALUE VALUE_DERIVED`: the number is in the 2024 column |
| `birch-2025` | 3410 | needs_verification | `PART_MISSING KEY_CITED`, missing `scale` |
| `alder-2024` | 1180000 | needs_verification | `PART_MISSING KEY_CITED`, missing `scale` |

**The limits.** The column rule needs a tab between two cells, so read HTML and PDF tables with
`groundgate read`. If the cells have spaces between them, or a footnote marker stands after
the row label, the values go to review. The gate does not check that the values of an admitted
`record` come from one row. [Check values in financial tables](howto/tables.md) gives each case.

**Run it.**

```bash
uv run python examples/table-units/run.py
```

## 3. Read PDF, HTML, DOCX, XLSX and a scanned page

**The problem.** Your documents come in more than one format. Each format must give the same
text to the extractor and to the gate, or the quotes do not match. A scanned page has no text
layer, and an OCR word can be wrong.

**The inputs.**

- The documents: one made-up fee notice as an HTML file, a DOCX file, an XLSX file and a PDF
  with a text layer. The script writes them, so the repository holds no binary file.
- A recorded OCR reading of a scan of the same notice: the text and the confidence of each
  word. The word `$500` has the confidence 0.41.
- The schema: one field, `annual_fee`, with `unit` `USD`.
- The proposed values: one candidate for each format.

**The steps.**

1. `groundgate.read.read(path).text` reads each file. On the command line, use
   `groundgate read FILE -o doc.txt`.
2. For a scan, `groundgate read scan.pdf --ocr -o doc.txt --document doc.json` gives the text
   and the confidence of each word. It needs the `ocr` extra and the `tesseract` program.
3. `gg.admit` decides each candidate. For the scan, `admit` gets the word confidences as
   `doubt=`, and the policy
   `{"min_read_confidence": 0.9, "extra_checks": ["doubt_beside_value"]}`.

**The output.** The value of the HTML, DOCX, XLSX and PDF files is admitted. The value of the
scan needs verification with `READ_DOUBT`, because it cites a word below 0.9. Without
`min_read_confidence`, each value on OCR text gets `READ_DOUBT`.

**The limits.**

- An XLSX cell reads as the sheet stores it: `500`, not `$500`. So the unit must be at a unit
  place, for example in the sheet name, which the reader writes as a heading line.
- OCR reads English only, gives no table structure and reads at most 200 pages in one run.
  The `admit` command takes no doubt, so use Python or `extract` for scanned documents.
- PDF text needs the `pdf` extra. In the checkout, `uv sync` installs `pdfminer.six`.
- The readers refuse large or malformed files. [read()](api/read.md#limits) gives the limits.

[Read documents](howto/documents.md) and [Read scanned PDFs](howto/scanned-pdfs.md) give the
details.

**Run it.**

```bash
uv run python examples/mixed-formats/run.py
```

## 4. Send the doubtful values to a person, and export the facts

**The problem.** The gate admits the values that pass each check, and flags the others. A
person must check each flagged value, and your app needs the final values with the place that
each one cites.

**The inputs.**

- The document: a made-up service agreement summary.
- The schema: three fields, `monthly_fee`, `setup_fee` and `late_charge`.
- The proposed values: the monthly fee, a setup fee that the text gives as "about $300", a late
  charge with two digits in the wrong order, and the right late charge from a web page.

**The steps.**

1. `admit_packet(store, text, schema, candidates)` decides and keeps the inputs in a store.
2. `write_tasks(store, packet)` writes a task for each flagged value. On the command line,
   this is `groundgate review tasks`.
3. A person answers each task. The example uses `Review(store, "ana")`, which has the calls of
   the review page. In a browser, use `groundgate review serve` or
   [examples/review-page](../examples/review-page).
4. `write_resolution(store, packet, reviewers=["ana"])` resolves the answers. On the command
   line, this is `groundgate review resolve`.
5. `groundgate export --store DIR PACKET --resolution KEY` writes the facts as `facts@2`.

**The output.** The monthly fee is admitted. The setup fee needs verification with
`QUALIFIED_VALUE`. The late charge of 54 is rejected with `VALUE_NOT_IN_EVIDENCE`, and the web
value of 45 needs verification with `EVIDENCE_QUOTED`. The reviewer confirms the setup fee and
corrects the late charge with the span of `$45` in the document. The export gives
`late_charge` 45 `corrected`, `monthly_fee` 1200 `admitted` and `setup_fee` 300 `confirmed`,
each with the span that it cites.

**The limits.** A review answer is a suggestion. It does not set an error bound, because the
person saw the proposed value (use case 8). The gate checks each correction again, and a
correction always needs a span in the text. [Review flagged facts](howto/review.md) and
[Read tasks and send answers over HTTP](howto/review-api.md) give the details.

**Run it.**

```bash
uv run python examples/review-export/run.py
```

## 5. Pin a source document, and find an edition change

**The problem.** You extract values from a source that its publisher changes, for example a
fee schedule at a fixed URL. Later you must know which edition each value came from, and
you must see when the source at the URL is not the edition that you pinned.

**The inputs.**

- The document: a made-up fee schedule, edition "Revised October 2026", then "Revised March
  2027" at the same URL.
- The pin: the URL, the SHA-256 digest of the bytes, the retrieval day and the edition marker.
- The schema and the proposed values: two fees, with their quotes.

**The steps.**

1. `groundgate store pin --store store fees.txt --origin fetched --url URL --retrieved DAY
   --edition "Revised October 2026"` writes the source and prints the pin.
2. `groundgate read --store store fees.txt -o doc.txt` writes a reading and prints its key.
3. `groundgate admit doc.txt schema.json candidates.json --store store --reading KEY --pin
   pin.json` writes the packet with the pin.
4. `groundgate store check --store store` checks each pinned packet against its reading.
5. After the source changes, pin the new edition and admit again.
6. To know which old facts still have their quote, run
   [groundgate recheck](cli/recheck.md) with the old packet and the new reading. A second example has
   12 admitted fees: 9 are the same in the new edition, 1 is on another page, and 2 are lost. If you upgraded groundgate after the old packet, run
   [groundgate drift](cli/drift.md) first.

**The output.** Before the change, `store check` gives 0 findings. The job then reads the new
edition and admits it with the old pin. `store check` gives 2 findings for that packet and
exits 1: the source of the reading has other bytes than the pin names, and
`edition_marker_missing`. After a new pin and a new `admit`, `verify` prints
`receipt verified` for the new packet.

**The limits.** The pin records the URL. groundgate does not fetch it, so your job fetches the
source. A pin changes no decision. The edition check skips a packet with no reading, a pin with
no edition, and text that `store forget` removed. [groundgate store pin](cli/store-pin.md)
gives the comparison rule.

**Run it.**

```bash
uv run python examples/source-pin/run.py
uv run python examples/recheck/run.py
```

## 6. Run the extraction as a batch job

**The problem.** You run the extraction as a job in a container, a batch queue or a cluster.
The job ends, and its file system goes away. The receipt must still verify after the job ends.

**The inputs.**

- The document: a made-up invoice (`input/document.txt`).
- The schema: two fields, `total_due` and `sales_tax` (`input/schema.json`).
- The model replies: recorded, in call order (`replies.json`). The job calls no model.

**The steps.**

1. `job.py` runs `groundgate.extract` with a client that gives the recorded replies.
2. The job saves the run in a store on storage that outlives the job, and writes the packet
   key to `packet.txt`.
3. After the job ends, `groundgate verify --store DIR PACKET` decides again from the store.

**The output.** The job admits `total_due` and `sales_tax`, and prints the packet key.
`verify` prints `receipt verified`. A run in a container with no network gives the same store,
byte for byte.

**The limits.** The run identity, the trace and the spend record of the job runner are not in
the store. Keep them beside it. [Run groundgate under a job runner](howto/job-runner.md) gives
the steps, and [examples/koodam-agent](../examples/koodam-agent) runs the same job on a
cluster.

**Run it.**

```bash
uv run python examples/job-runner/job.py --input examples/job-runner/input \
  --store work/store --replies examples/job-runner/replies.json
uv run groundgate verify --store work/store "$(cat work/packet.txt)"
```

## 7. Send the reasons back to the extractor, and decide again

**The problem.** A value goes to review because its evidence is not complete, for example the
extractor scales the value but cites no scale words. The extractor can often fix the evidence,
if it gets the reason.

**The inputs.**

- The document: "Amounts (in thousands)" and "Amount 5.".
- The schema: one field, `amount`.
- A client function: it takes a prompt and returns the JSON reply of your model. The page uses
  a fixed reply.

**The steps.**

1. `extract(text, schema, client=client, model_id=..., run_policy=RunPolicy(max_repair_rounds=2))`
   asks the client for values and admits them.
2. For each code that a new answer can fix, the runner sends the reason to the client
   (`gg.feedback_message`) and admits the repaired candidate.
3. `result.save(store)` keeps the run, and `replay` runs it again with no model call.

**The output.** The first answer cites only `5`, so the value 5000 misses its scale. The repair
answer adds the `in thousands` item, and the value is admitted after 2 calls.

**The limits.** The runner fixes only citation codes, and it keeps the field, the unit, the key
and the source. A terminal code such as `VALUE_NOT_IN_EVIDENCE` gets no repair. The default is
2 extra calls for each value and 128 calls in total.

**Run it.** The python blocks of [Run extraction and evidence repairs](howto/feedback.md)
are the example. `tests/test_docs.py` runs them and compares each printed output with the page.

## 8. Measure an extractor on one document family

**The problem.** Before you trust the admitted values of one document family, you must know
two numbers: the miss rate (the labels with a value that get no admitted right value) and the
error rate of the admitted values. After you use the profile, a blind audit keeps the measure
current.

**The inputs.**

- A document-family profile: the schema and the policy of made-up invoices, with one field,
  `total_due`.
- A gold set: 20 invoices, the recorded candidates of a simulated extractor, and a label for
  each invoice. The extractor cites the subtotal as the total on 3 invoices, changes a digit on
  2 and misses 1.
- A split file: 4 invoices for calibration and 16 for the test.
- An audit set: 12 more invoices as production documents, and the labels of a person who did
  not see the proposed values.

**The steps.**

1. `groundgate calibrate measure --profile P --gold G --split S --out DIR` decides the gold set
   with the profile, and writes `report.json`, `REPORT.md` and a draft profile.
2. For each production document, `gg.admit(text, None, candidates, profile=profile)` gives a
   receipt, and `groundgate calibrate audit add --audit A --name DOC --receipt FILE` adds it to
   the audit log.
3. `groundgate calibrate audit pick --audit A --profile P` picks the audit documents and gives
   one task for each field. A task has no proposed value.
4. The person writes one label for each task in `A/labels.jsonl`.
5. `groundgate calibrate measure ... --audit A` measures again, with the audit labels.

**The output.** On the 16 test invoices, the miss rate is 0.25: 4 of 16. 12 values are
admitted with 0 errors, and the one-sided 95% upper bound of the error rate is 0.2209. With
the 12 audit invoices, the miss rate is 0.1786 (5 of 28), 23 values are admitted with 0 errors,
and the bound goes down to 0.1221. The route stays `draft`, because the bound is not below the
default target of 0.05. The next audit rate stays at 10%.

**The limits.** These numbers are about made-up invoices and a simulated extractor only.
Measure your own family on documents that you did not use to write its terms. With no error, a
bound below 0.05 needs 59 admitted values on one route. A review answer never counts for a
bound. [groundgate calibrate](calibrate.md) gives each format and each rule.

**Run it.**

```bash
uv run python examples/measure-family/run.py
```

## 9. Audit a past decision

**The problem.** A year after a decision, an auditor asks why a value was admitted, or a copy
of the receipt says something else. You must show the inputs and derive the same receipt again,
byte for byte.

**The inputs.**

- A store with the packet of the decision: the text, the schema, the candidates, the policy
  and the receipt, each by its digest.
- The packet key, which the app kept.

**The steps.**

1. `load_packet(store, packet)` reads each input back.
2. `gg.admit(found.text, found.schema, found.candidates, document_id=..., **found.inputs())`
   decides again.
3. `gg.jcs(receipt.to_dict())` gives the canonical bytes. Compare them with the stored receipt.
4. `groundgate verify --store DIR PACKET` does the same check on the command line.
5. `gg.verify(receipt, text, schema, candidates, **found.inputs())` checks a copy of a receipt.

**The output.** The receipt that the audit derives has the same SHA-256 digest as the stored
receipt, and `verify` prints `receipt verified`. A copy of the receipt that says that the
first payment was admitted fails `verify` with two problems: the receipt digest does not match
the body, and the decision of that candidate differs.

**The limits.** Only a release with the spec version of the receipt can derive it again, so
keep the groundgate version with the store. After `store forget`, the text is gone, and
`verify` says that the input was deleted. [Review flagged facts and keep receipts](howto/review.md)
gives the store steps.

**Run it.**

```bash
uv run python examples/audit-receipt/run.py
```
