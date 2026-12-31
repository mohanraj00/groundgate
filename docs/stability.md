# Stability from 1.0

Release: 1.6.0 (spec 1.0).

This page says what a 1.x release keeps, what it can add, and what waits for 2.0.0. It covers
the public API, the record formats, the reason codes and the receipts. [SPEC §8](../SPEC.md#8-versions)
is the contract for versions. This page applies it, and it adds the rule for the public API.

## The versions of 1.0

The 1.0.0, 1.1.0, 1.2.0, 1.3.0, 1.4.0, 1.5.0 and 1.6.0 releases implement spec 1.0. Each release
1.y.z implements spec 1.0, and it verifies each receipt of spec 1.0 (SPEC §8.6, rule 2). Spec 1.0
has the decisions of spec 0.13, which was on main only and has no release, with one change (#820,
#822, #824).

This page is the promise of 1.x. An open issue for a later 1.x release, such as #829, is a plan,
not a promise. Such an issue can change a decision only with a new spec version and new vectors,
and it can change the public API only as the table below allows.

| Version | Form | What changes it |
|---|---|---|
| Spec version | `MAJOR.MINOR` | Another receipt for a packet that the spec version accepts (SPEC §8.1). |
| Package version | `MAJOR.MINOR.PATCH` | From 1.0, its major number is the major number of the spec version (SPEC §8.2). |
| Format version | a positive integer | A change to a format that is not only an addition (SPEC §8.3). |

## The public API

The public API is these names:

- the names in `groundgate.__all__`, except `Judgment`;
- the name that each page in [docs/api/](api/) documents, except the experimental names below.

Each page in `docs/api/` gives the parameters, the result and the errors of its name. These are
also part of the public API. Each other module and each other name is internal. A release can
change an internal name with no notice.

| Change to a public name | Release |
|---|---|
| A new public name | next minor |
| A new optional parameter, with a default that keeps the earlier result | next minor |
| A corrected fault that changes no receipt and no format | next patch |
| A removed or renamed name | 2.0.0 |
| A changed signature: a removed or renamed parameter, a new required parameter, or another type of result | 2.0.0 |

## The formats

[SPEC §8.5](../SPEC.md#85-the-formats) lists each format and the text that defines it.
`tests/test_versions.py` fails when the code and that list do not agree. The rules of SPEC §8.3
apply to each format:

- A 1.x release can add to a format. It can add a member that a writer can leave out, or a value
  that an earlier release refuses. Each object that was valid stays valid, with the same meaning
  and the same digest.
- Each other change gives the format its next version, such as `facts@2` after `facts@1`. The
  earlier version keeps its name. The changelog says when a release stops reading or writing it.
- `reading-cache@1` is internal. A release can change it (SPEC §8.5).

## The reason codes

The reason codes are in SPEC §3, and `src/groundgate/codes.py` has one line for each code. A
receipt holds the code of each decision. So a code follows the rule of receipts (SPEC §8.4):

- A 1.x release can add a code that only a packet with a new optional input can get.
- A new code that a packet with no new input can get changes a receipt. It waits for spec 2.0.
- A removed or renamed code, or another meaning of a code, changes a receipt. It waits for spec
  2.0.

## Receipts

- A 1.x release gives the same receipt to each packet that an earlier 1.x release accepts. So
  each 1.y.z release verifies each receipt of spec 1.0.
- A change of the receipt of an accepted packet waits for spec 2.0, in package 2.0.0.
- A receipt of spec 0.13 or earlier does not verify in a 1.x release. The last release of its
  spec version verifies it (SPEC §8.6, rules 3 and 4). `verify` names that release. Spec 0.13 has
  no release, so for a receipt of spec 0.13 `verify` names no release.

Keep, with each receipt, the inputs of its packet. The receipt holds its spec version.

## Experimental parts

These parts are outside the rule for the public API. A 1.x release can change or remove them:

- the judgments: the `judgments` input of `admit` and `verify`, and `gg.Judgment`
  ([guide](guide.md#recorded-judgments));
- `groundgate calibrate` and its 7 formats in SPEC §8.5 ([calibrate.md](calibrate.md));
- the extract runner: `groundgate.extract` and its record `groundgate-run/6`, with the second reader
  ([propose-second.md](api/propose-second.md));
- the Docling adapter: `groundgate.adapters.docling` ([read-docling.md](api/read-docling.md));
- the readers: `groundgate.read`, `groundgate.read.document` and the layout format
  `groundgate_layout` ([extensions.md §11](design/extensions.md#11-stability-for-10));
- the number report: `groundgate.answer` ([check-numbers.md](api/check-numbers.md)).

SPEC §8 still applies to the receipts and the formats of these parts. A release that changes the
receipt of an accepted packet takes a new spec version, also when the packet has judgments.

## Upgrade from 0.17.0

The 0.17.0 release implements spec 0.12. The 1.0.0 release implements spec 1.0. These are the
changes for a caller of 0.17.0, and what the caller does.

### Decisions

Two rules send a record to review that 0.17.0 admits. Each other decision keeps its outcome, its
codes and its values.

- **A rejected member (spec 0.13, #736).** A candidate of a `corroborate` proposer at a member
  of a record is rejected. The record gets `RECORD_MEMBER_REJECTED`, the record line names the
  codes in `rejected`, and the record outcome is `needs_verification`.
- **An unread member (spec 1.0, #820, #822, #824).** A record has a null member, and the cell
  of that member in the row of the record has text. The record gets `RECORD_MEMBER_UNREAD`, the
  record line gives the span of the cell in `unread`, and the record outcome is
  `needs_verification`. The gate finds the row and the column in the text. A value that is in
  two or more cells of its row takes the cell in the column of its member. If the gate does not
  know the column, the record does not change.

In both cases, each value of the record that passed gets `RECORD_NOT_ADMITTED`. If your code
reads the record outcome, expect these records in review. If your code lists the reason codes,
add the two codes. A caller that does not read the record line can ignore `rejected` and
`unread`.

### Receipts and records

- **The digests.** The prefix of each digest is `groundgate/1.0:`, not `groundgate/0.12:`
  (SPEC §6). So each digest in a receipt of 1.0.0 differs from the digest that 0.17.0 gives to the
  same object. The order of the decisions in a receipt can also change, because the receipt sorts
  them by candidate digest. Do not compare a digest of 1.0.0 with a digest of 0.17.0.
- **Receipts.** `verify` in 1.0.0 does not verify a receipt of spec 0.12. It gives this problem:
  `receipt was decided under spec 0.12; this groundgate implements 1.0. groundgate 0.17.0
  implements spec 0.12: verify the receipt with that release (SPEC 8.6)`. Use the steps below.
- **Run records.** The extract runner of 1.0.0 does not replay a record from 0.17.0. The record
  names the core spec 0.12. Run the extraction again with 1.0.0.
- **Calibration.** A `calibrate` work directory that `sample` made with 0.17.0 has spec 0.12. The
  later steps refuse it. Sample again in a new work directory.

### Readers

- **Limits.** `read` and `read_document` read a PDF, HTML, XML, DOCX or XLSX file in a child
  process, with a time limit and a memory limit (#791). Above a limit, they raise
  `ReadLimitError`, a subclass of `ReadError`. `groundgate read --refusal FILE` writes the
  `read-refusal@1` receipt of the refusal. A file above a limit of the PDF, DOCX, XLSX, HTML or
  XML reader raises `ReadError` (#749). If your code catches `ReadError`, it also catches the
  new error. Send such a file to review.
- **A loaded document model (#628).** `Document.from_dict` without `source=` gives no proposal
  from the structure reader. To keep the proposals, give `source=(path, data)`, or read the
  source with `read_document`. For an OCR reading, also give `ocr=True`. `admit` decides the
  same candidates as before.

### The review API and the CLI

- **Task groups (#703).** The review API gives each actor one group of the tasks of a packet:
  one blind task, or the other tasks. A task outside the group gets the error `not_assigned`
  (403). If a client sends one actor to each task of a packet, give a blind task to its own
  actor.
- **`agree` at start (#742).** If the store has an answer log and no `agree` record, start the
  server with `--first-agree N`, with the value that the store used before. After the first
  record, remove the option.
- **Closed set answers (#696).** An audit task of a closed set field is a blind task. The
  answer names one option with `correct`. A correction with a value that is not an option gets
  `OPTION_INVALID`.
- **New options.** `admit`, `verify` and `report` take `--doubt FILE` (#711). `read` takes
  `--refusal FILE` (#791), and `review api` takes `--first-agree N` (#742). Each is optional,
  and no option of 0.17.0 is removed.

### The public API

No public name of 0.17.0 is removed or renamed, and no signature of a public name loses a
parameter. The one new name is `ReadLimitError` in `groundgate.read`, which is experimental
(see above).

To verify a receipt of spec 0.12:

1. Keep the receipt with the inputs of its packet.
2. Install groundgate 0.17.0 in a separate environment, for example a new virtual environment.
   Do not install it in the environment of 1.0.0, because one environment holds one release.
3. Run `groundgate verify` of 0.17.0 in that environment, with the receipt and each input that
   `admit` got.

To get a receipt of spec 1.0 for the same packet, run `admit` of 1.0.0 again with the same
inputs. Keep the receipt of spec 0.12 if you must prove the earlier decision.

## Upgrade from 1.0.0

The 1.1.0 release keeps spec 1.0. It adds optional inputs and outputs that 1.0.0 refuses or does
not give. So the receipt of each packet that 1.0.0 accepts does not change (SPEC §5 and §8.1).
Each receipt of 1.0.0 verifies with 1.1.0. A caller of the public API and the packs does not
need to do anything. A user of the review commands, of `store check` or of the experimental
readers can need a change. Each item below says what to do.

These parts are new, and each is optional:

- **The `mass` pack (#806).** The built-in pack `mass` 1.0.0 gives the unit `t` for the metric
  ton. A schema that does not name the pack does not change. Run `groundgate pack list` to see
  the new pack.
- **The PDF outline (#805).** `read_document` gives a `heading` node for a PDF page line that
  equals the title of a bookmark. The text of the reading does not change. The `document@1`
  object of a PDF with bookmarks changes, and so does its digest. A passage field can now
  admit a value at such a heading. If your code compares `document@1` digests of a PDF with
  bookmarks, read the document again.
- **The PDF table marks (#827).** `read_document` marks a table cell of a tagged PDF as a
  header or a data cell from the `TH` and `TD` tags. A PDF with no tags, a malformed tag tree
  and a cell with doubt keep a null mark. The text does not change, and the `document@1` object
  of a tagged PDF with a table changes.
- **`store check` (#716).** A store check now reports `edition_marker_missing` when a non-null
  `edition` marker of a pin is not in the text of its reading. A script that treats each finding
  as a failure can now fail on a store that 1.0.0 accepts. Fix the pin or the edition marker.
  This check changes no receipt.
- **The review API and the review paths.** The review API keeps a cache, so a request reads
  only the new objects of the store (#697). The document response of a task has the new member
  `references` (#702). The page of `review serve` and of `calibrate label --store` names a task by a task ID,
  not by a store key, and a store key in a request gives status 400 (#768). `review tasks` makes no
  audit task for a closed set field with one option (#769), and the blind audit keeps the order
  of the label tasks from its packet (#766). A review path that lists the store raises
  `StoreError` for a store that lacks the three calls of the new `Listing` protocol (#837). A
  custom store must give the three calls of `Listing` before it can serve a review path.
  A script that sends a store key to the page of `review serve` must send the task ID instead.

The result of the measure of the release candidate is in
`bench/release1/measure-1.1.0/RESULTS.md` (#843).

## Upgrade from 1.5.0

The 1.6.0 release keeps spec 1.0, and each receipt of 1.5.0 verifies with 1.6.0. If your program
reads no HTML, you do not need to do anything.

Three changes of the HTML reader are not optional:

- **HTML with a list of choices, a button, a ruby text or a `details` element (#970).** Two such
  elements no longer join, as `10` and `12` did in `1012`. The text and its digest change. The
  earlier reading can give a wrong value, so do a recheck of an old packet of such a file. A stored
  receipt still verifies, because it verifies against its stored text.
- **HTML with a `search` element that browsers read in different ways (#993).** `read` and
  `read_document` give a `ReadError` for such a page, and 1.5.0 read it. It has wrong or absent end
  tags near the `search`. Correct these tags in the source, or send the page to a person. A valid
  page with a `search` is read as before.
- **The text no longer depends on the Python version (#999).** The reader used `html.parser` of
  Python, which changed in many patch releases. Do a recheck of an old packet of an HTML file if a
  release in this table, or an older one, read it. A Linux package can have a newer parser with an
  older version number.

  | Page with | 3.10 | 3.11 | 3.12 | 3.13 | 3.14 |
  |---|---|---|---|---|---|
  | tags in a `title` or a `textarea`, or a comment that ends with `--!>` | 3.10.18 | 3.11.13 | 3.12.11 | 3.13.5 | none |
  | tags in an `iframe`, a `noembed`, a `noframes` or an `xmp` | 3.10.19 | 3.11.14 | 3.12.12 | 3.13.9 | 3.14.0 |
  | a `<!-->` or a `<!--->` | each | each | each | 3.13.14 | 3.14.6 |

  To find a difference, read the file again and compare the text digests. Then
  [`groundgate recheck`](cli/recheck.md) checks the old facts on the new reading.

Two parts are new, and they change nothing if you do not use them:

- **The signs of an HTML page (#962).** Use `read_document(path, signs=True)` to get the struck and
  hidden places of a page. A value on a struck place then goes to review.
- **The numbers of a model answer (#941).** [`check_numbers`](api/check-numbers.md) is experimental.

## Upgrade from 1.4.0

The 1.5.0 release keeps spec 1.0. It adds three optional inputs that 1.4.0 refuses, so each receipt
of 1.4.0 verifies with 1.5.0. Most callers do not need to do anything. If your program runs Python
with `-S`, read the last paragraph of this section.

- **One Unicode version for each Python (#953).** Set `"unicode": "13.0"` in the policy if two
  machines with different Python versions must give the same receipt. The gate then refuses a
  character that Unicode 13.0 does not settle.
- **Another dash in a passage label (#942).** Set `"label_any_dash": true` on a `passage` field if
  one form of a source prints a label with a hyphen and another form prints it with an en dash.
- **A printed `None` (#963).** Set `"printed_null_words": true` on a `string` field that holds printed
  words, such as the headings of a table.

Two corrections of the readers are not optional. In each case the earlier reading can give a wrong
value, so do a recheck of an old packet of such a file. A stored receipt still verifies, because it
verifies against its stored text.

- **XML with table attributes in capital letters (#966).** `COLSPAN` and `ROWSPAN` now count, so the
  cell places in `document@1` change. The text does not change.
- **HTML with no `</td>` or `</th>` (#967).** Two such cells no longer join, as `10` and `12` did in
  `1012`. The text and its digest change.

Three kinds of packet that stopped 1.4.0 with another error now give a receipt or `PacketError`
(#955). `store check` compares the edition marker of a pin with the same dash rule, so a finding
`edition_marker_missing` can go away (#942).

The child process that reads a document runs no `.pth` file and writes no bytecode file (#951). It
gets the site folders from `sys.path` of your program. If your program runs with `-S`, put the
folder of the optional readers in `sys.path`. If a read of a PDF is slower than before, install with
compiled bytecode (`docs/api/read.md`).

## Upgrade from 1.3.0

The 1.4.0 release keeps spec 1.0. It adds optional inputs that 1.3.0 refuses, so each receipt of
1.3.0 verifies with 1.4.0. You do not need to do anything.

To close two more of the limits below, add the new extra checks to your policy:

```json
{"extra_checks": ["doubt_beside_value", "heading_unit_between", "rejected_member", "signed_currency"]}
```

Each one only sends more values to review. A receipt with them is new, so 1.3.0 refuses the packet.
If a table repeats its column heading on a new page, set `"unit_heading_page_start": true` on a
field with `unit_heading`.

These parts are new, and each is optional:

- **The audit of a PDF text layer (#879).** `groundgate read --audit` compares the text layer of
  each PDF page with OCR of the page image. Each word that does not agree is in doubt. Give the
  doubt and the completeness of the reading to the gate. `docs/howto/scanned-pdfs.md` has the steps
  and the limits.
- **The forms of a review task (#916).** `review serve --form` selects how the page shows a task
  with two or more choices. The default is the page of 1.3.0.

One change is not optional. The PDF reader gives a heading row with a blank first cell its right
columns (#895). The text of such a table changes, so do a recheck of an old packet of it.

## Upgrade from 1.2.0

The 1.3.0 release keeps spec 1.0. It adds optional inputs that 1.2.0 refuses, so each receipt of
1.2.0 verifies with 1.3.0. You do not need to do anything.

To close two of the limits below, add the extra checks to your policy:

```json
{"extra_checks": ["doubt_beside_value", "signed_currency"]}
```

Each one only sends more values to review. A receipt with them is new, so 1.2.0 refuses the packet.
If a table writes the unit only in the column heading, set `"unit_heading": true` on the field.

## Upgrade from 1.1.0

The 1.2.0 release keeps spec 1.0. It adds optional inputs and outputs that 1.1.0 refuses or does
not give. So the receipt of each packet that 1.1.0 accepts does not change (SPEC §5 and §8.1), and
each receipt of 1.1.0 verifies with 1.2.0. You do not need to do anything.

These parts are new, and each is optional:

- **The recheck (#874).** `groundgate recheck` admits the candidates of an old packet again on a
  new capture of the source, and the `recheck@1` report gives each old admitted fact one outcome.
- **The cause of a wrong value (#881).** A review answer can have the member `failure`. Version
  1.1.0 refuses such an answer. If one of your programs stays on 1.1.0, do not send it this member.
- **The Docling adapter (#878), experimental.** The extra `groundgate[docling]` reads a PDF with
  Docling. It installs torch. You download the two models one time, and a read never downloads one.
  Version 1.1.0 refuses a `document@1` object of the adapter, because it has the new option
  `docling`.
- **The second reader (#880), experimental.** `groundgate.extract.second` proposes the table
  values of a second reading. On the bench it admits fewer right values and removes no escape.

### The gate trusts the text layer of a PDF

This limit is also in 1.0.0 and 1.1.0. The gate checks a value against the text that the PDF
gives, and not against the page image. Two faults can then give a wrong admitted value:

- A wrong font map gives other characters than the page shows.
- Hidden text gives characters that a person cannot see.

The bench has a set with these faults, `faults`. With the PDF reader, the gate admits 33 such
numbers: 23 wrong numbers from a font map, and 10 hidden numbers. The Docling adapter has the same
limit, and the second reader does not find the fault, because both readers read the same text layer.
The check of the text layer is not in 1.2.0 (#879).

If a PDF comes from a source that you do not control, do one of these:

- **Compare each admitted value with the page** before you use it. A receipt shows the cited text of
  the PDF, and not the image of the page.
- **Read the page images with OCR. Almost each value then goes to a review.** Make a PDF that has
  only the images of the pages, and read it with `--ocr`. The text then comes from what the page
  shows. Give the `doubt` of the document to `admit`, because the engine can read a digit wrong.
  With the default policy, each word below the confidence 1 is in doubt. On the bench, the gate
  admits no value of a scan, and a person confirms each one.

`--ocr` alone does not help here. It reads only a page that has no text layer.

### Five more limits

- The gate does not see a doubt on a scale word or a currency that no item cites, such as "million"
  beside a cited "$5". Cite that word in the value item (#911). From 1.3.0, the policy member
  `"extra_checks": ["doubt_beside_value"]` sends that value to review too.
- The gate does not read a minus sign before the currency sign. For `-$95`, it admits 95 and sends
  -95 to review (#912). Use a review for each value that can be negative in that form. From 1.3.0,
  the policy member `"extra_checks": ["signed_currency"]` sends 95 to review too.
- With `unit_heading`, a cell with no letter between the heading and the value does not stop the
  heading cell, also when it is a form of another unit, as `%` under a `USD` heading (#935). From
  1.4.0, the policy member `"extra_checks": ["heading_unit_between"]` sends that value to review.
  The check is optional in 1.x, because it changes the receipt of a packet that 1.3.0 accepts.
- A rejected value of a member gives no code when the proposer is not `corroborate`. If no
  other value of that member passes, the gate admits the record with a null member (#906). From
  1.4.0, the policy member `"extra_checks": ["rejected_member"]` sends that record to review.
- Two Python versions can give two receipts for one packet, when a text has a character that Unicode
  added after version 13.0 (#953). From 1.5.0, the policy member `"unicode": "13.0"` refuses such a
  character, so each supported Python gives the same receipt.

## See also

- [SPEC §8](../SPEC.md#8-versions): the spec version, the package version and the format
  versions.
- [CHANGELOG.md](../CHANGELOG.md): the spec version of each release, and each format that a
  release stops reading or writing.
- [SECURITY.md](../SECURITY.md): the release that gets security fixes. A release of an earlier
  spec version gets no corrections (SPEC §8.6).
