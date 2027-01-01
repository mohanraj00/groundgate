# Changelog

Versions follow [SemVer](https://semver.org). A change to how any candidate is decided is a new
spec version, and receipts name the spec version they were decided under.

## Unreleased

- **A reader change and a source change are two steps now.** A new reader version can give other text
  for the same bytes, and the recheck then reported a lost quote that the source still has. The new
  command `groundgate drift` and the call `drift()` read the stored source of a packet again with the
  installed reader, and report each old admitted fact. **`recheck` refuses a new source that another
  reader read**: each fact is `not_checked` with the new reason `reader`. Run `groundgate drift` on
  the old packet first, and give its new packet to `recheck`. A recheck of the same source bytes works
  as before. The report `recheck@1` gets the member `reader` in `old` and `new`. No receipt changes
  (#882).

## 1.6.0 (2026-12-31)

Spec 1.0 stays, and no receipt changes. Release 1.6.0 corrects two faults of the HTML reader that
let the gate admit a wrong value or decide differently on two machines: the choices of a list
joined into one number (#970), and the text of a page depended on the patch version of Python
(#999). It adds an option that shows the struck and hidden places of an HTML page, and an
experimental check of the numbers in a model answer. **One kind of HTML page that 1.5.0 reads is
refused now** (#993). `docs/stability.md` gives the upgrade steps from 1.5.0.

- **Choices, buttons and ruby texts of an HTML page stay apart.** The reader joined the text of
  elements that a browser shows apart, so the choices `10` and `12` of a list became the one number
  `1012`, and the gate could admit it. Now two spaces divide two digits, and one space divides
  other texts. The rule holds for `option`, `button`, `rt`, `summary` and `details`. The lines of
  the text do not change. The reader gives no such space in an element that can hide its text, such
  as one with a `style`, so these texts still join. The text and the digest of a page with these
  elements can change, so do a recheck of an old packet of it (#970).
- **A page of HTML gives the same text on each Python.** The reader used `html.parser`, and Python
  changed it in many patch releases. So one page could give two texts on two machines, and the gate
  could decide differently. This was also so in 1.5.0. The reader now has its own tokenizer, by the
  rules of the HTML standard. The text of a normal page does not change. It can change in these
  cases, so do a recheck of an old packet of such a page (#999):
  - On an older Python, a page with tags in a `title`, a `textarea` or an `iframe`, or with a
    damaged comment or tag, gives the text that a newer Python gives. `docs/stability.md` has the
    versions.
  - A page with a `<!-->` or a `<!--->` gives more text. A browser ends such a comment at once, and
    most Python versions dropped the text up to the next `-->`. So the gate can now admit a value
    in that text.
  - A script with an inner `<script>` in a comment gives less text, because the script stays open
    up to its own end tag.
  - A character reference with more than 4,300 digits reads as U+FFFD. Before, the reader stopped
    with a `ValueError`.
- A page with many open tags or comments no longer takes minutes on an older Python (#991).
- **A page that browsers read in two ways is refused.** Some browsers do not know the HTML element
  `search` yet. If a page has a `search` and wrong or absent end tags near it, two browsers can
  show two different numbers, for example `10120` in one and `10` and `120` in the other. The
  reader does not know which numbers a person sees. So `read` and `read_document` give a
  `ReadError`: `HTML with a search element that browsers read in different ways is not read`. The
  1.5.0 release read such a page. A valid page with a `search`, for example a search form before a
  list, is read as before (#993).
- **The HTML reader can show what the text does not show.** A page can print an old price with a
  line through it, and the text of the page does not show the line. With `read_document(path,
  signs=True)` or `groundgate read --signs --document FILE`, `document@1` gives each struck place,
  each table cell with no end tag, each hidden element, each image with its `alt` text, and the
  text of each `title` and `summary` attribute in `signs`. A struck place also goes to `doubt`, so
  a value on it goes to review with `READ_DOUBT`. The option is off by default. Without it, no
  document gets these members (#962).
- **A check for the numbers in a model answer, experimental.** `groundgate.answer.check_numbers`
  says if each number of a model answer is printed in a passage that the answer cites (SPEC §4.21,
  format `answer-numbers@1`). It changes no decision and no receipt (#941, #989).

## 1.5.0 (2026-12-29)

Spec 1.0 stays. Release 1.5.0 adds three optional inputs that 1.4.0 refuses, and it corrects packets
that stopped 1.4.0 with an error. So the receipt of each packet that 1.4.0 accepts does not change
(SPEC §5 and §8.1). Two faults of the markup reader let the gate admit a wrong value, and this release
corrects them: a span in capital letters in XML (#966), and HTML cells with no end tag (#967). A new
reading of such a file differs from the old one.
`docs/stability.md` gives the upgrade steps from 1.4.0.

| Input | Where | What it does |
|---|---|---|
| `"unicode": "13.0"` | policy | each supported Python gives the same receipt (#953) |
| `"label_any_dash": true` | field | a hyphen and an en dash match in the label of a passage (#942) |
| `"printed_null_words": true` | field | a printed `None` or `n/a` is a value of a `string` field (#963) |

- **Each Python can give the same receipt.** The rules read Unicode properties, and each Python has
  its own Unicode version. So the gate could admit a value on Python 3.10 and reject it on Python
  3.14, when a letter that Unicode added after version 13.0 is before the number. With
  `"unicode": "13.0"` in the policy, the gate refuses each character that Unicode 13.0 does not
  settle. In the document, the schema, a pack, a reference, a judgment or the policy, such a
  character makes the packet invalid. In one candidate, it gives `CANDIDATE_INVALID`. Without the
  member, nothing changes (#953).
- CI runs the tests on Python 3.14 too. A test compares the properties of each settled character
  with a fixed digest, so a Python whose Unicode version changes an older character fails it (#953).
- **`admit` gives a result or `PacketError`, not another error.** Three kinds of packet stopped it
  with `KeyError`, `ValueError` or `RecursionError`, so they had no receipt. A matched capital form of
  a pack's scale suffix now has the power of that suffix, also when its lowercase is another text, as
  `SS` of `ß`. The integer 2^53 in a pack or a profile is now invalid, as in each other input. An
  input can hold lists and objects to a depth of 500, and a deeper one is invalid. NaN and an
  infinity are invalid too. 1.4.0 stops at depth 498 with the default recursion limit of Python, so
  no packet with a receipt changes. `groundgate admit` reports JSON that is nested too deep in one
  line, with no traceback (#955).
- **The spec says what an integer is.** `1.0` and `1e0` are not JSON integers, so step 1 rejects a
  candidate that has one as its value or as a `start` or `end`. Canonical JSON writes `1.0` as `1`,
  so such a candidate and the candidate with `1` have one digest and two decisions. Their decisions
  are in input order. The rule is not new and no receipt changes: SPEC §2.5 and §6 now state it, and
  vectors 245 and 246 test it (#954).
- **A passage label can match another dash.** One form of a source can print a section label as `N-P`
  with a hyphen, and another form can print it with an en dash. With `"label_any_dash": true` on a
  `passage` field, the dashes of SPEC §4.5 match each other in the label. The minus sign and the em
  dash match only themselves. Without the member, nothing changes. `store check` now compares the
  edition marker of a pin in the same way, so it can report fewer `edition_marker_missing` findings
  (#942).
- **A printed `None` can be a value.** The gate rejects the value `None` on each field, because an
  extractor often writes it for a value that is not there. But a table can print the word as a
  heading. With `"printed_null_words": true` on a `string` field, the value passes when the cited
  text is exactly that word. Without the member, nothing changes (#963).
- **XML table attributes count in each letter case.** The XML reader took `<TD>` as a cell, but it did
  not read `COLSPAN`, `ROWSPAN`, `SCOPE` and `HEADERS` in capital letters. So a value could go to a
  wrong column heading, and the gate admitted it. The text does not change. The cell places in the
  `document@1` object of such a file change, so do a recheck of an old packet of it (#966).
- **HTML cells with no end tag stay apart.** HTML lets a page leave out `</td>` and `</th>`. The reader
  joined the text of two such cells, so `10` and `12` became the one number `1012`, and the gate could
  admit it. Now the next cell of the row ends the open cell. The text and the digest of such a page
  change, so do a recheck of an old packet of it. A page with its end tags does not change (#967).
- **The reader child starts with less.** The child process that reads a document, and the child that
  renders a crop, now start with `python -I -S -B`. They run no `.pth` file of the site folders and
  write no bytecode file. They get the site folders from `sys.path` of the caller, so the optional
  readers import as before. A caller that runs with `-S` must put the folder of these readers in
  `sys.path` itself. `docs/api/read.md` tells how to install with compiled bytecode, so that a read
  of a PDF stays fast (#951).
- `admit` gives the same receipts with less work. It builds one offset table for a document, and it
  makes the canonical JSON and the fold of a pack in fewer steps. No receipt changes (#956).

## 1.4.0 (2026-12-17)

Spec 1.0 stays. Release 1.4.0 adds optional inputs that 1.3.0 refuses, so the receipt of each
packet that 1.3.0 accepts does not change (SPEC §5 and §8.1). Two of them are extra checks: they
only send more values to review. The audit of a PDF text layer is new, and it is off by default.
One fix of the PDF reader changes the text of some tables (#895). `docs/stability.md` gives the
upgrade steps from 1.3.0.

| Input | Where | What it does |
|---|---|---|
| `"extra_checks": ["heading_unit_between"]` | policy | a cell of another unit between a column heading and the value sends the value to review (#935) |
| `"extra_checks": ["rejected_member"]` | policy | a record with a null member and a rejected value for that member goes to review (#906) |
| `"unit_heading_page_start": true` | field | a column heading on the first line of a page can give the unit (#934) |
| `"audited"` | completeness | the pages that the audit of the text layer compared, kept in the receipt (#879) |

- **A column heading on a new page can give the unit.** With `"unit_heading_page_start": true` on
  a field with `unit_heading`, a heading line can start with the page break of the PDF reader. If
  the line before it holds a tab, the heading must repeat the heading of the table on the page
  before, with only rows of numbers between them, and each row down to the value must be a row of
  numbers. A doubt on the earlier heading stops it. Without the member, the page break stops the
  heading, as in 1.3.0 (#934).
- **The gate can stop a column heading at a cell of another unit.** With
  `"extra_checks": ["heading_unit_between"]` in the policy, a `%` cell between a `USD` heading and
  the value sends the value to review with `UNIT_CITATION_INVALID`. Without the check, the gate
  admits it, as in 1.3.0. Spec 2.0 will make the check the default. The check does not count in
  `Receipt.unset_checks` (#935).
- **A record can go to review when a proposed member value was rejected.** With
  `"extra_checks": ["rejected_member"]` in the policy, a rejected candidate of each proposer gives
  `RECORD_MEMBER_REJECTED` to its record when no candidate of that member passed. So an admitted
  record has no null member that hides a rejected value. A member with a candidate that passed
  gets no code. Without the check, only a `corroborate` proposer gives the code, as in 1.3.0. The
  check does not count in `Receipt.unset_checks` (#906).
- **The audit of a PDF text layer.** `groundgate read FILE --audit --document doc.json` and
  `read_document(path, audit=True)` also give each PDF page with a text layer to OCR. Each word of
  the text layer that does not agree with the page image gets a doubt span with the confidence 0,
  so a value that cites it goes to review with `READ_DOUBT`. The completeness of the reading lists
  the compared pages in `audited` (SPEC §4.16), and the receipt keeps it. `groundgate read --audit
  --store` keeps the doubt in the store, and `groundgate admit --store DIR --reading KEY` takes it.
  The audit needs `groundgate[ocr]` and the `tesseract` program. A read without `--audit` does not
  change. `docs/howto/scanned-pdfs.md` gives the limits of the audit (#879).
- **The reader bench measures the audit.** On `faults`, the gate admits no wrong value with the
  audit, and 23 with the PDF reader. The audit flags 12 of 12 hidden numbers. The cost is reviews
  on a clean page: on `reports`, the gate admits 1002 right values with the audit, and 1026 with the
  PDF reader. `bench/readers/RESULTS.md` has each number (#879).
- **A heading row of a PDF table with a blank first cell keeps its columns.** Before, each heading
  moved one column to the left, so a column item could not cite the right heading. Only the tabs
  of such a row change. The text of such a document changes, so do a recheck of an old packet of
  it (#895).
- `review serve` shows the conflicts first, then the failed scale and unit citations, then the
  rest (#915). `--order page` keeps the page order. A blind task keeps its place, and the review
  API keeps its fixed order. The order changes no decision and no receipt.
- `review serve --form` selects how the page shows a task with two or more choices: `today`, the
  page of 1.3.0 and the default, `context`, `place` or `mixed` (#916). A blind task keeps the form
  `today`. The form changes no decision, no receipt and no review answer.

## 1.3.0 (2026-12-15)

Spec 1.0 stays. Release 1.3.0 adds three optional inputs that 1.2.0 refuses, so the receipt of each
packet that 1.2.0 accepts does not change (SPEC §5 and §8.1). Two of them are extra checks: they
only send more values to review. The third one admits more values, so it is off by default.
`docs/stability.md` gives the upgrade steps from 1.2.0.

| Input | Where | What it does |
|---|---|---|
| `"extra_checks": ["signed_currency"]` | policy | a positive value at `-$95` or in a cell with only `($95)` goes to review (#912) |
| `"extra_checks": ["doubt_beside_value"]` | policy | a doubt on a scale word, unit, bracket, qualifier or key that no item cites sends the value to review (#911) |
| `"unit_heading": true` | field | a unit item on a clear column heading, such as `Rate (%)`, passes (#920) |

Spec 2.0 will make the two extra checks the default. Until then, set them for money fields and for
OCR text. `groundgate admit` writes one line to stderr when an extra check that is not set would
send admitted values to review.

- **The gate can send a dropped sign to review for `-$95` and for a cell with only `($95)`.** Set
  `"extra_checks": ["signed_currency"]` in the policy. The check gives `SIGN_DROPPED` to a positive
  amount at such a number. Without the check, the gate admits that amount, as in each 1.x release,
  and each receipt stays the same. Spec 2.0 will make it the default. `groundgate admit` writes one
  line to stderr when the check is not set and would send admitted values to review, and
  `Receipt.unset_checks` gives the same count in Python. It is not in the receipt JSON (#912).
- **A doubt beside the cited number can send the value to review.** With `doubt_beside_value` in
  `extra_checks`, `READ_DOUBT` also applies when a doubt span is on a text that the gate read for
  the value and no item cites: the scale word, the unit, the brackets, the qualifier of the
  comparator or the key. Before, the gate admitted 5000000 for a cited `$5` with a doubt on the
  word "million" after it, and it still does so without the check (#911).
- **A column heading can give the unit of the numbers below it.** With `"unit_heading": true` on a
  field, a unit item also passes at a heading such as `Percent`, `Rate (%)`, `Rate (percent)`,
  `USD` or `Price (USD)`. Before, each such value went to review with `UNIT_CITATION_INVALID`, and
  it still does so without the member. The heading must be the first line of the table, above the
  value, and hold no other text about a unit (#920).
- The XML reader marks the raised and lowered signs of the US Government Publishing Office: `SU`,
  and `E` with `T="51"` or `T="52"`. Before, a note sign became a digit of the number before it, so
  `950<SU>1</SU>` read `9501`, and the gate admitted 9501. It now reads `950^1`. The text of such a
  document changes, so do a recheck of an old packet of it (#919).

## 1.2.0 (2026-12-14)

Spec 1.0 stays. Release 1.2.0 only adds optional inputs and outputs that 1.1.0 refuses or does not
give, so the receipt of each packet that 1.1.0 accepts does not change (SPEC §5 and §8.1). It adds
the recheck of an old packet on a new capture, the cause of a wrong value in a review answer, and
two experimental parts: the Docling adapter and the second reader. `bench/readers` measures each
reader on the same documents. `docs/stability.md` gives the upgrade steps from 1.1.0.

**The gate trusts the text layer of a PDF.** It does not compare the text with the page image. So a
wrong font map or hidden text can give a wrong value that the gate admits. On the planted faults of
the reader bench (`faults`), the gate admits 33 such numbers: 23 wrong ones and 10 hidden ones. This
is not new in 1.2.0. Release 1.2.0 is the first one that measures it. The check of the text layer is
not in this release (#879). `docs/stability.md` says what you can do now.

Two more limits stay from 1.1.0, because a change of a decision needs a new spec version:

- The gate does not see a doubt on a scale word or a currency that no item of the candidate cites,
  such as "million" beside a cited "$5". Cite that word in the value item (#911).
- The gate does not read a minus sign before the currency sign. For `-$95`, it admits 95 and sends
  -95 to review (#912).

- `groundgate recheck` and `groundgate.store.recheck.recheck()` admit the candidates of an old packet
  again on a new capture of the source. The `recheck@1` report gives each old admitted fact one
  outcome: `same`, `moved`, `changed_decision`, `ambiguous`, `lost` or `not_checked`. No receipt and
  no decision changes. `examples/recheck` has two editions of a fee schedule (#874).
- The koodam Agent example and its seam test pin koodam `v0.7.3` (commit 9eb81c8) in place of
  `v0.7.0`, with the chart and controller image digests of that release. The API stays
  `core.koodam.dev/v1beta1`. No code in `src/` changes.
- The review page example pins the UI kit mugham `v1.1.0` (commit b9a2893) in place of
  `v1.0.0` in `examples/review-page/kit.json`. The kit release removes no stable item, and the
  page does not change. No code in `src/` changes.
- A monthly workflow compares the pins of the bench readers (`bench/readers/tracked.json`) with the
  newest releases, and keeps one issue for each month with a new release (#887).
- `docs/use-cases.md` starts from nine tasks and links an example for each one. Six new
  examples (`table-units`, `mixed-formats`, `review-export`, `source-pin`, `measure-family`
  and `audit-receipt`) run with no API key and no network, and `tests/test_docs.py` runs the
  example of each section from a copy of `examples/` (#869). No code in `src/` changes.
- 46 pages in `docs/` gave the release line of 1.0.0. They now give `Release: 1.1.0 (spec 1.0).`,
  and `tests/test_docs.py` fails when a `Release:` line of the README or of a page in `docs/`
  does not give the package version and the spec version (#868).
- `docs/concepts.md` explains the flow from a document to a value that an app can store, with one
  made-up document through each step. `CONTEXT.md` has eight new terms, and `tests/test_docs.py`
  runs the code of the page with no API key and no network (#872). No code in `src/` changes.
- A review answer can name the cause of a wrong value in the optional member `failure`:
  `character`, `table_structure`, `reading_order`, `missing_region`, `hidden_text`, `place` or
  `extractor`. The key `f` gives it on the page of `review serve`, and the review API takes it in
  `POST /v1/answers`. `groundgate report --store` counts the causes of a packet. `answer@1` and
  `answer@2` stay valid without the member, and no decision and no resolution reads it.
  `docs/howto/review.md` says how to make a synthetic twin of a failure (#881).
- `bench/readers` gives the same documents to each reader and scores each reading with the same
  metrics: reach, silent errors, doubt, table cells, completeness, hidden text, stability and
  cost, and the decisions of the gate on it. The first run has the PDF reader and the OCR reader
  on 100 documents, with a new held-out set of made-up reports. CI reads the small set, and a
  nightly job compares the pinned pdfminer.six with its main branch (#875). No code in `src/`
  changes.
- The reader bench has a second held-out set, `forms`: 54 forms of a made-up agency with planted
  values, each at 6 levels of damage from a digital PDF to a mark over a value. The OCR reader
  reaches 91.8% of the values at fax quality and 61.2% on a phone photo, with no silent error and no
  escape (#876). No code in `src/` changes.
- The reader bench has a set of planted reading faults, `faults`: 52 price lists with a wrong font
  map, hidden text, an image page, a blank page or a page with only lines. With a wrong font map, 47
  of 60 values are wrong with no doubt, and the gate admits 23 of them. The gate also admits 10 of 12
  hidden numbers. The bench counts both as escapes (#877). No code in `src/` changes.
- `groundgate.adapters.docling` reads a PDF with Docling behind the extra `groundgate[docling]`, and
  gives the text, the places, the doubt, the completeness and the `document@1` nodes. A word has no
  doubt only when the text layer of the page has the same word at the same place. If Docling leaves
  out a word, its page and the pages beside it are in doubt. If it moves a word away from the word
  beside it, both are in doubt. The reading names the version of Docling and the SHA-256 of each
  weight file. The adapter is experimental, and the core still has no dependency (#878).
- `groundgate.extract.second` takes a second reading of the same PDF and proposes its table values,
  with citations into the text of the first reading. With both proposers as `corroborate`, a value
  goes in only when the two agree at the same place. No decision changes, so there is no new vector
  (#880).

## 1.1.0 (2026-12-02)

Spec 1.0 stays. Release 1.1.0 only adds optional inputs and outputs that 1.0.0 refuses or does not
give, so the receipt of each packet that 1.0.0 accepts does not change (SPEC §5 and §8.1). It adds
the built-in pack `mass`, the headings and the table marks of a tagged PDF, the check
`edition_marker_missing` of `store check`, and changes of the review API and of the review
paths of a store. `docs/stability.md` gives the upgrade steps from 1.0.0. The measure of the
release candidate is in `bench/release1/measure-1.1.0/RESULTS.md` (#843).

- `bench/release1` gets the steps `measure` and `replay`. They measure the frozen set again on a
  later release candidate into their own folder, with the replay of the cached replies of the
  held-out run and no change to the 1.0.0 record. The score gives a bound by document cluster
  for the miss rate and the review share too (#843).
- The built-in pack `mass` 1.0.0 gives the metric ton (`t`) when the schema names it (#806).
- `store check` reports `edition_marker_missing` when the edition marker of a pin is absent from the reading text (#716).
- The passage instruction of `bench/regulatory` asks again for the quote to include the
  heading. #745 dropped these words, and the held-out replies of `bench/regulatory2` and
  `bench/regulatory3` then quoted the section body without its heading line, so the gate
  rejected each one with `PASSAGE_NOT_AT_HEADING`. No published number changes (#804).
- `read_document` gives the headings of a PDF from its bookmarks. A bookmark gives a `heading`
  node only when lines of its page are equal to its title, so a passage at a bookmarked heading
  can be admitted. The text of each reading does not change (#805).
- `read_document` marks a PDF table cell as a header or a data cell from the `TH` and `TD` tags
  of the PDF, so the structure reader can read a tagged PDF table. A cell with doubt and a PDF
  with no tags or a malformed tree keep a null mark. The text does not change. The `document@1`
  object of a tagged PDF with a table changes, and so does its digest. The bookmark and tag
  reads follow at most 32 indirect references for one object, so a reference cycle ends (#827).
- The koodam Agent example and its seam test pin koodam `v0.7.0` (commit bd258d0) in place of
  `v0.4.0`: the Helm chart and the controller image of the release, each with its digest. The
  Agent manifest and the stand-in use the API `core.koodam.dev/v1beta1`. No code in `src/`
  changes (#839).
- A review path that lists the store no longer fails with `AttributeError` on a store with the
  five calls of the `Store` protocol only. `write_tasks`, `write_blind_tasks`, `Review`,
  `labels_view`, the views and `measures` raise `StoreError` before they read, and the message
  names each call that the store does not have. The new `Listing` protocol names the three
  calls (`object_keys`, `object_bytes`, `log_names`), and `docs/design/store.md` §6.1 gives the
  calls of each path. `FolderStore` has them, so a folder store works as before (#837).
- The review API no longer reads each object of the store for each request. The service keeps
  a cache in which a store key names each entry: the task and model text objects that it read,
  and each packet decided again. A request reads only the new objects, and decides only a
  packet whose tasks or model texts changed. The answer logs are read again for each request.
  If an object that a packet needs leaves the store, the next request decides the packet
  again. On a store with 100 packets, a task request after the first request reads no object
  (#697).
- The `entelos` CI job and its two seam tests pin entelos `v1.1.0` (commit 742bd14) in place
  of `v1.0.0`. The decision events and the profile promotion pass with no change in `src/`.
  The texts that groundgate writes use the entelos formats of `v1.0.0`, and `v1.1.0` accepts
  them.
- The document response of the review API (`GET /v1/tasks/{task}/document`) has the new member
  `references`: the id and the text of each reference that a choice of the task cites, in code
  point order of the id. A client reads the evidence span of a `reference` choice in that text.
  A blind task gives an empty list. The change is compatible in `groundgate-review/1`, and the
  example review page now shows the passage of such a choice (#702).
- A label task of the blind audit stays blind to the order of the audit tasks of its packet. In
  the review API, the label task comes before the ordinary audit task of the same field and
  key, so an actor who got the ordinary audit task never gets the label task after it. The
  rebuilt `views/review-queue.json` lists the tasks of the page, so it leaves out a label task
  that the page holds. No decision and no receipt changes (#766).
- The page of `groundgate review serve` and of `groundgate calibrate label --store` gets no
  key of the store. `/api/queue` and `/api/task` name each task by a task ID, `task:` and an
  HMAC of the task key with a random key of the server start, and each request names a task
  by that ID. A store key is a hash over the packet, so a labeler could compare the key of a
  label task of the blind audit with the key for each guess of the proposed value. The queue
  order reads the IDs, a store key in a request gives status 400, and the message of a refused
  answer log has no path. The answer log does not change. `server()` has the new argument
  `id_key` (#768).
- `groundgate review tasks` makes no audit task for a closed set field with one option. The
  gate can admit only that option, and an audit task is only for an admitted value, so the
  option list of the blind task told the value to an actor of the review API. A store that
  has such a task from an earlier release keeps it: `review serve`, `review resolve` and the
  review API still read the task and its answers. A review task and a label task of the blind
  audit for such a field do not change. `make_tasks` has the new argument `stored` (#769).

## 1.0.0 (2026-11-30)

Spec 1.0, the first stable spec version. Its decisions are the decisions of spec 0.13, which was
on main only and has no release, with one change (#820, #822, #824). Spec 0.13 changed one
decision of spec 0.12 (#736). So two rules send a record to review that 0.17.0 admits:
`RECORD_MEMBER_REJECTED` and `RECORD_MEMBER_UNREAD`. Each other decision keeps its outcome, its
codes and its values, and its receipt differs only in the version string `groundgate/1.0`. Each
1.y.z release keeps spec 1.0 and the public API. `docs/stability.md` gives the rules and the
steps to upgrade from 0.17.0. The readers now read a file in a child process with limits, and
the review API gives each actor one group of tasks.

Known limits. I did not run a bench set for 1.0.0, so the numbers of 0.17.0 stand. An open
issue for a later 1.x release is a plan, not a promise. Each request of the review API still
reads each object of the store (#697), and the evidence of a choice that cites a reference has
no text (#702). The places of a repeated value have no memory bound yet (#829).

- The check of a null member (#820) now reads a value that repeats in its evidence item. If
  the quote of a value covers several cells and the value is in two or more of them, the gate
  takes the one in the column of the member. An `integer` member is read at its number token, as
  a `number` member is. Before, the check stopped in both cases and the record stayed admitted.
  If the gate does not know the column, the record does not change (#822, #824).
- Spec 1.0 changes one decision of spec 0.13. A record with a null member whose cell in the row
  of the record has text goes to review with `RECORD_MEMBER_UNREAD`, and the record line gives
  the span of that cell in `unread`. The gate finds the row and the column in the text: the tabs
  or the number tokens of the line, the other rows of the same table, or a header line with the
  aliases of the members. If it cannot find them, the record does not change (#820).
- The DOCX and XLSX reader counts more of its work. A DOCX `basedOn` chain of more than 64
  styles gives a `ReadError`, so a style lookup walks at most 64 styles, and the style cache
  holds at most 4,096 entries. An XLSX file with more than 1,048,576 cells with text, or a
  cell or a row without a reference after the last column or row, gives a `ReadError`, and a
  blank shared string is not scanned for each cell. The zip member count comes before the zip
  directory is parsed (#749).
- The HTML reader refuses more than 65,536 open elements inside a hidden element, and closes a
  hidden element without a scan, so deep hidden nesting reads in linear time. The XML reader
  refuses a DOCTYPE and an element deeper than 512 levels with a `ReadError`, and walks the
  tree without recursion. Before, 5,000 levels gave a `RecursionError` (#749).
- `read` and `read_document` read a PDF, HTML, XML, DOCX or XLSX file in a child process with
  a time limit (900 s of CPU, 1800 s of wall time) and a memory limit (4 GiB). A read above a
  limit gives `ReadLimitError` with a `read-refusal@1` receipt, and `groundgate read --refusal`
  writes it. SPEC §8.5 lists `read-refusal@1`. The constitution is now version 3: a third
  module starts a process (#791).
- Spec 1.0. It is the first stable spec version. Its decisions are the decisions of spec 0.13
  with one change (#820, #822, #824), and each other receipt differs only in the version
  string: `groundgate` is `1.0`, and each digest changes because its prefix is
  `groundgate/1.0:`. A receipt of spec 0.12 verifies with 0.17.0, and
  `verify` names that release. Spec 0.13 has no release, so for a receipt of spec 0.13 `verify`
  names no release. `docs/stability.md` gives the steps to upgrade from 0.17.0. Each docs page
  names the release 1.0.0 (#277).
- A PDF read has a decoded-bytes budget and limits on the file size, the pages, the content
  streams that it runs, the path segments of a page and the layout work. A PDF above a limit
  gives `ReadError`. The limits are in `read/pdf_limits.py`, above the largest values in a
  sample of 97 long reports (#749).
- `docs/stability.md` says what a 1.x release keeps, what it can add, and what waits for 2.0.0:
  the public API, the formats, the reason codes and the receipts. The status lines of
  `docs/design/packs.md` and `docs/design/extensions.md` give what is built (#751).
- The docs have one page for each command (`docs/cli/`) and each public function (`docs/api/`),
  each with an example that runs. The README is shorter and has a quickstart that runs from a
  clean checkout. Each page names the release that it describes (#772).
- The store contract has four new vectors for the reading and packet manifests in SPEC §9.3.
  They check the key from `put` and the bytes from `get` (#727).
- CI pins the shared gates `v2026.11.0`. The `outside-pr-paths` check is gone: the
  `acceptance` check of the shared gates now protects the same paths of a fork PR, and
  `CHANGELOG.md` is a level 1 path (#771).
- The optional CI job `entelos` uses the release tag `v1.0.0` of entelos (commit 90bc414)
  instead of `v0.7.0`. The two tests pass with no code change in the seam program (#784).
- SPEC §4.8 gives the rule that retires a built-in pack version. Only a new spec version
  retires a version, because a schema that names it becomes invalid. `admit` refuses a retired
  version. A receipt of an earlier spec version that names it verifies in the last release of
  that spec version (SPEC §8.6). Spec 1.0 freezes the spec, so the rule is in the text now.
  Spec 0.13 and spec 1.0 retire no version, so no decision and no receipt changes (#373).
- docs/calibrate.md defines the output of `audit pick` (`groundgate_audit_pick`) and the audit
  set digest (`groundgate-audit-set/1`), so 1.0 freezes both from a text. SPEC §8.5 says that
  the reading cache `reading-cache@1` is internal, because `store rebuild` makes it again. No
  decision and no receipt changes (#725).
- The benchmark disables web search, apps, browser use and computer use for `codex`. It gives
  `codex` and `claude` only the `PATH`, `HOME` and `CODEX_HOME` environment variables. This change
  applies to new runs only (#422).
- A requested-field set can name its scoring rule in `score_rule`. Under
  `requested-score/2`, a not-found on a present slot is a wrong absence, and each slice
  gives the wrong absences and the absence error. A set without `score_rule` keeps
  version 1, so no published number changes (#485).
- `bench/requested/proposers.py` gives the admitted error rate for each proposer and for
  agreement, with no mix of the groups. A run projection now keeps the `proposer` of each
  final decision. No published number changes; the measure needs a new run (#511).
- `bench/requested/event_terms.py` adds the approved `term` drafts of the calibration events
  to a terms file for the replay of #547. It makes no model call. Each added alias records its
  event (#547).
- `bench/score.py --requested --check` passes on `bench/requested` without the local
  diagnostics export. It rescores the primary part, keeps the committed diagnostics, and
  says that it did not rescore them. With `--diagnostics`, it checks all of it (#381).
- An optional CI job reads decision events from entelos v0.7.0. The test makes one
  `calibration_event@1` record for each approval, rejection and correction. A replay gives
  the same profile drafts (#677).
- The regulatory bench ends a section passage before its trailing authority, source or
  editorial notes. The passage outline uses the position of the first trailing note in
  the XML. The scorer uses the admitted span after the heading (#735).
- The regulatory bench uses the position of each body row as its record ID. The
  structure reader proposes each cell with text. A missing row, a missing match
  for a cell with ordinary text, or a table that the reader cannot read goes to
  review (#736 cause 1).
- `bench/regulatory2` is the member list of a second held-out split of the regulatory
  family: 14 CFR parts that no bench set has, chosen from eCFR metadata only. The
  regulatory scripts take `--set DIR`. A set with only held-out parts calibrates on the
  calibration parts of `bench/regulatory`, and its freeze stays in its own manifest. No
  document body is downloaded before the owner approves the list (#750).
- The review API gives each actor one group of the tasks of a packet: one blind task, or the
  other tasks. The first answer of an actor fixes its group. The check of a correction of a
  blind task reads no other candidate of the packet. So no response to an actor who answers
  a blind task depends on a hidden candidate. A model text task is a task of the API again, in
  the other group. The new error code `not_assigned` (403) refuses a task outside the group.
  `review tasks` writes the audit tasks first, and adds no audit task to a packet that has
  review tasks. An answer log that the store cannot read gives the actor no group of its
  packet (#703).
- The review API records `agree` at start. If the store has an answer log and no record,
  start with `--first-agree N`. Give the value that the store used before in the option
  and in the policy. An empty answer log also requires this step. After the first record,
  remove the option. Use a new store to raise `agree` when the store has an answer log.
  If a crash leaves `state/review-api.lock`, the next start stops with an error. Delete this
  file only when no review API server runs on this store (#742).
- `admit`, `verify` and `report` take `--doubt FILE`: a doubt list as JSON, or the `document@1`
  model from `read --document`. Batch `admit` reads one `<doc>.json` for each document from a
  folder and keeps it in each stored packet. `report` and `verify` refuse `--doubt` with
  `--store` (#711).
- When the markup tracker stops inside a table, the reader keeps the outermost open table
  through the end of the text. A matching line in that span counts toward ambiguity for its
  field and gives no proposal (#629).
- A host that loads a `document@1` without `source=` now gets no proposal from the
  structure reader for that document, from its tables or from its lines (#628). The nodes
  decide which text the line reader reads, so the line reader trusts them too. To keep the
  proposals, give `source=(path, data)` to `Document.from_dict` or read the source with
  `read_document`. The loader checks that the source reproduces the text, the nodes and the
  doubt. For an OCR reading, the host must also give `ocr=True` to `Document.from_dict` to run
  the check. A plain text input does not change. The spec version and the conformance vectors
  stay the same. The runner and its structure reader are not part of the specification
  ([SPEC §2.4](SPEC.md#24-policy)), and `admit` decides the same candidates as before.
- `calibrate promotion` reads one report of `calibrate measure` and its draft profile. It
  writes the content manifest of a profile promotion of entelos v0.7.0, with the items
  `measure` and `profile`, and the `entelos.measure/1` summary, with each bound in basis
  points, rounded up. It refuses a route that is not measured. The optional CI job `entelos`
  checks one accepted and one refused promotion on the release (#747).
- Spec 0.13. If the gate rejects the value of a `corroborate` proposer for a member, the
  record goes to review with the new code `RECORD_MEMBER_REJECTED`. The record line names
  the codes in `rejected`. A cell with no candidate stays null. A decision that the rule
  does not touch keeps its 0.12 result, and its receipt differs only in the version string:
  `groundgate` is 0.13, and the digests that hold the version string change. A receipt of
  spec 0.12 still verifies and replays under the 0.12 rules with 0.17.0 (#736 cause 2).
- The blind audit pick of SPEC §4.18 now asks its tasks in the review step.
  `calibrate audit tasks` writes one label task to the store for each field and key of a
  picked document. A label task has no decision, so it is the same with and without an
  admitted value. The review API gives it as a blind task.
  `calibrate audit labels` makes a `groundgate_audit_label` of each answer, and
  `calibrate measure --audit` counts it. A label task settles no slot and changes no receipt.
  A blind `correct` with the admitted value keeps the slot `admitted` (#695).
- The review API gives an audit task of a closed set field as a blind task. The response gives
  the options of the field from the schema, and never the proposed option. The answer names one
  option with `correct`: `value` is the option and `span` is the text that gives it. The gate
  checks it as each other correction, so a value that is not an option gets `OPTION_INVALID`.
  The page takes the same answer with the key `n`. The target of a closed set correction is
  now its span and its option, so two options at one span do not agree. This changes no
  decision and no receipt. It applies when an answer log is resolved again: `review resolve`,
  `review measures`, the review page and `export --resolution`. No stored answer of an earlier
  version changes its resolution, because `resolve` refused each closed set `correct` before
  (#696).
- `bench/release1` has its member list from publisher metadata: 30 chapters of the USGS
  Mineral Commodity Summaries 2026, 30 appellate opinions from 11 courts and 30 committee
  reports from 18 committees, with at most one report for each bill. The owner approved the
  list. No document body is downloaded yet (#748).
- `bench/release1/sources.py` downloads and checks the 90 approved PDFs. All 90 pass the
  checks, no source has a notice of the publisher, and `manifest.json` pins each source and
  the calibration split (#748).
- `bench/regulatory2` has its 14 sources. The owner approved the download on 2026-11-27.
  Each part passes the source checks, and no source has a notice of the publisher. The
  slots and the labels are not drawn yet (#750).
- `bench/release1/labels.py` gives each of the 90 members one slot for each field, 360 slots,
  and runs the blind label passes of `bench/regulatory` on the reader text of each PDF. No
  label pass has run yet (#748).
- `bench/regulatory2` has its 65 slots, drawn from the structure of the 14 parts with the
  seed of the split and no model call. `manifest.json` pins them. No label pass has run yet
  (#750).

## 0.17.0 (2026-11-19)

Spec 0.12, with no change to a decision and no change to a receipt. 0.17 is the release for
review as a service. It adds the review API over HTTP, a standalone review and audit page on
that API, a guide for a run under a job runner, and the first held-out claim on the regulatory
text family. The spec version string stays `groundgate/0.12`. §4.20 defines the review API, and
no decision reads it. A packet is decided as in 0.16.0 and gets the same receipt.

Known limits. The held-out run of the regulatory family admitted 6 wrong values: 4 passages
and 2 records, of 34 admitted values. Its miss rate is 28.21% (11 of 39), and the one-sided 95%
upper bound on the admitted error rate is 31.89%. I did not run `bench/requested4` for 0.17, so
its numbers of 0.14 stand: 0 escapes, 2 rejected right values, 69 reviews and a miss rate of
60.66% (74 of 122) on the development split.

The answer to a blind task of the review API is independent only when its actor gets nothing
that depends on the hidden candidates of the packet. Version 1 of the API gives each task of a
packet to each actor, and the check of a correction reads the candidates of the other slots.
So with a relation between two fields, the outcome of a correction can tell a hidden value
(#703). The API gives a model text task only when its packet has no audit task. It gives no
text of a reference (#702), a blind answer is not an audit label of SPEC §4.18 yet (#695), a
closed set task has no blind answer (#696), and each request reads each object of the store
(#697).

The review page does not show the option list of a closed set task (#704), and it does not
answer a model text task. Each test run does the seam test of the job runner guide on a local
stand-in of the job runner. The run on the release of the job runner needs a kind cluster and
`GROUNDGATE_KOODAM=1`, and no required CI job does it.

The review API:

- `groundgate review api --store DIR` serves the review tasks of a store over HTTP, on
  `127.0.0.1` only. The version is `groundgate-review/1`, and a new member or a new operation
  is a compatible change. The four operations list the open tasks of an actor, give one task,
  give the text of its document, and take an answer. The server uses only the standard
  library, and it keeps no state outside the store. SPEC §4.20 defines the operations, 17 error
  codes and the claim check. [docs/howto/review-api.md](docs/howto/review-api.md) has the steps
  for a local run (#649).
- A request needs a signed claim (a JWT with HS256 and a shared secret for each issuer) or the
  static token of a local run. The actor comes from the claim: a body cannot name the reviewer.
  A request with no claim, an expired claim or an unknown issuer is refused.
- An answer through the API and the same answer through the page of `review serve` give the
  same record. The API makes the record with the call of the page, so the checks and the gate
  check of a correction are the same.
- An audit task is blind in the API. The response gives the document, the field and the key,
  and never the proposed value. A blind task takes only `correct`, `not_in_document` and
  `unsure`, and the response of a blind answer has no record.
- No response gives a key of the store or a hash over data of the store. Each task has an
  opaque task ID: an HMAC of its task key with a random key of the service. A task key, a
  packet key or an entry hash is a hash over the hidden value of a blind task, so a person
  could test a guess against it (#698).
- No response gives an index of the receipt. Each choice has its number in the task, from 1,
  and an answer names a choice by that number. Each choice also names the source of its
  evidence, `document` or `reference`, so a client reads a span against the right text.
- A model text task gives the text of each statement and its cited spans. Three kinds of task
  are not in version 1: a calibrate label task, an audit task for a closed set, and a model
  text task of a packet that has an audit task.

The review page:

- `examples/review-page` is a page for the review tasks and the audit tasks of a store. It
  reads and writes only through the review API. `uv run python examples/review-page/run.py`
  starts the API and the page for a made-up invoice. The page is an example: it is not in the
  package, and the core does not import it (#647).
- The page can draw its controls with a UI kit at a pinned tag and commit, or with plain HTML
  controls. `--no-kit` selects the plain controls, and the page uses them too when git cannot
  get the kit. A browser test answers a review task and an audit task in each mode.
- The page shows a passage only for a choice with the source `document`, it shows a long value
  in full, and it sends no second answer while an answer waits for its response.

Job runner:

- [docs/howto/job-runner.md](docs/howto/job-runner.md) shows how to run an extraction under a
  job runner and keep a receipt that verifies after the job ends: put the inputs and the store
  on storage that outlives the job, save the run before the job ends, verify from the store in
  a different process, and keep the run identity, the trace and the spend record outside the
  store. `examples/job-runner` is the job of the page, with one recorded model reply.
  `examples/koodam-agent` runs the same job as an Agent run of one job runner. The change adds
  no code to `src/` (#594).
- Job runner pin: `v0.4.0`. The example and its seam test pin this release and the commit of
  its tag. The seam test starts each run two times, with the same checks: on the local
  stand-in, and on the release in a kind cluster (#708).

Calibration:

- `calibrate events suggest` bounds the work of its term scans by the characters that they
  read: 67,108,864 packet text characters for one run. A pair that the budget stops goes into
  `unscanned_corrections`, as a pair over the limit of 1024 pairs does. The scan of one line is
  now linear in the line length, with the same result (#685).

Bench and CI:

- `bench/regulatory` has the run harness and the one held-out run of the regulatory family.
  The family profile is measured on the 5 calibration parts only, and the code and the profile
  are frozen before the run. The 9 held-out parts have 50 slots, and 39 have a value: 28 right
  admitted values, 6 escapes and 4 reviews. The miss rate is 28.21%, and the one-sided 95%
  upper bound on the admitted error rate is 31.89%
  ([bench/regulatory/RESULTS.md](bench/regulatory/RESULTS.md)). This bound is apart from the
  bound of the requested fields claim (#686).
- The shared gates are pinned to a newer commit. The cross-review check has a cap of 3 review
  requests for each PR, and the schedule of the dependency updates is monthly with one group
  for the action updates (#690).
- The conformance suite has 214 vectors, 218 invalid packets, 24 profile vectors, 14 pin
  vectors, 18 places vectors, 3 export vectors, 37 audit vectors, 44 event vectors and 173
  review API vectors.

## 0.16.0 (2026-11-17)

Spec 0.12, with no change to a decision and no change to a receipt. 0.16 is the release for the
outside approver and the audit. It adds the `facts@2` export with review results, the blind
audit sample with an adaptive rate, calibration events from an outside approver, the source
format in `reading@2`, the status of each built-in kind pack, and a held-out regulatory text
family with sealed labels. The spec version string stays `groundgate/0.12`. §4.18, §4.19 and
§5.2 define formats that no decision reads. `reading@2` is a store format, and it is not in the
spec. A packet that uses none of the new members is decided as in 0.15.0 and gets the same
receipt.

Known limits. I did not run a bench set for 0.16, so the numbers of 0.14 stand: 0 escapes,
2 rejected right values, 69 reviews and a miss rate of 60.66% (74 of 122) on the development
split of `bench/requested4`. The regulatory family has 76 sealed labels, and no model has run
on it. Its claim split is open (#686). An event of an outside approver is a suggestion: it never
counts for an error bound, because the approver saw the value. `calibrate events suggest` scans
at most 1024 pairs of packet and value, and it counts the rest as `unscanned_corrections`. The
bound of the work for many short corrections is open (#685). A reading of 0.15.0 or older has no
`source_format`, so the cache gives it only for a PDF.

Export and review:

- `groundgate export --store DIR PACKET --resolution KEY` writes `facts@2` (SPEC §5.2). It gives
  one fact for each slot with a value, with the status `admitted`, `confirmed`, `chosen` or
  `corrected`. A fact from review names its task, the review policy and each answer that settled
  it. A slot with no value is in the `open` list. Each citation with a span has a text selector
  in Unicode code points: the exact text, a prefix and a suffix. The export decides the packet
  again and resolves it again from the stored review policy and the answer logs. A resolution
  that does not match exits 1. `facts@1` does not change (#675).
- The review page marks a `closed_set` option by its index from the server. Before, it compared
  the option text with the shown value, and an option with a double space was not marked. The
  gate and the review view now use one comparison, `text.option_index` (#671).

Calibration:

- A blind audit sample gives labels that a review did not shape. The pick is a function of
  a seed and the audit log. It picks each document until 30 items are picked for a profile
  digest, and then a document when its hash is below the rate. The rate starts at 0.1, and a
  rate entry in the log sets it to 0.02 or back to 0.1. An audit task has no proposed value, and
  the label format is closed, so a review answer or an approver's decision is not a label.
  `calibrate audit add`, `pick` and `rate` run the steps. `calibrate measure --audit` counts the
  audit labels with the test part of the gold set, counts a document text one time, and gives
  the next rate and an alert for each route whose bound is not below the target. SPEC §4.18
  defines it (#643).
- `calibration_event@1` is one approval, rejection or correction of one fact by an approver
  outside groundgate (SPEC §4.19). The store keeps the events of one profile digest in a log,
  and `forget --all` removes the events of a packet and of its corrections. `calibrate events
  add` appends the events of a file. `calibrate events suggest` proposes drafts from the events
  of one profile version: a review share for each field, a changed-value test for each rejection
  and correction, and a term from a correction. The drafts change nothing (#642).

Store and packs:

- A `reading@2` object has the member `source_format`: `pdf`, `text`, `html`, `xml`, `docx` or
  `xlsx`. The suffix of the file selects it. The same bytes as a `.txt` file and as an `.html`
  file give other text, so the cache needs the format. `read --store` now uses the cache for a
  text, HTML or XML file, and a reading with no text is a cache miss. The store contract has 49
  vectors (#570).
- `groundgate pack list` prints each built-in pack with its status: `measured` if its status
  table has a measured row, else `example`. No pack file changes, so the released digests stay
  the same (#648).

Bench and docs:

- `bench/regulatory` is a held-out family of 14 CFR parts. Each part is pinned by its digest,
  and the split is 5 calibration parts and 9 held-out parts. Two blind label passes and the
  owner's decisions sealed 76 labels: 58 have a value and 18 are absent. `sources.py` stops the
  run when a pinned source changes (#641).
- The README has a goal table that `bench/report.py --goal-table` writes from each set's
  `results.json`, and the Quickstart comes before the Benchmark section (#590).
- A test of the label freeze check no longer depends on a 10 second join, and the check reads
  the partial file first (#674).
- The conformance suite has 214 vectors, 218 invalid packets, 24 profile vectors, 14 pin
  vectors, 18 places vectors, 37 audit vectors, 44 event vectors and 3 export vectors.

## 0.15.0 (2026-11-13)

Spec 0.12, with no change to a reading rule for numbers. 0.15 is the first release after the
core reading rules froze. It adds the document-family profile and its measure, three value
kinds (`date`, `record` and `passage`), closed options, and four packet members that a reader
or an app gives: `pin`, `places`, `completeness` and `outline`. A packet that uses none of them
is decided as in 0.14.0 and gets the same receipt, so the spec version string stays
`groundgate/0.12`.

Known limits. I did not run a bench set for 0.15, so the numbers of 0.14 below stand: 0 escapes,
2 rejected right values, 69 reviews and a miss rate of 60.66% (74 of 122) on the development
split of `bench/requested4`. The profile and `calibrate measure` are the tools to lower the
reviews for one document family, and no profile of a bench family is measured yet (#648).
`groundgate extract` does not propose a passage, does not put the options of a field into its
prompt, and does not give the completeness or the outline of its reading to the gate.

Profiles and their measure:

- A document-family profile holds the kind pack, the packs, the schema terms, the policy with
  the judge thresholds, the route table and the gold set digest of one family. A packet can
  give a profile in place of its schema, policy and packs, and the receipt names the profile
  by id, version and digest. SPEC §4.10 defines the format and the checks P1 to P8 (#639).
- `groundgate calibrate measure` measures a profile on a gold set of your own, outside the
  repository. For each field and route it gives the admitted error rate with its one-sided 95%
  upper bound, the review share and the miss rate. It picks an operating point for the judge
  threshold on the calibration split and writes a draft profile, never in place (#640).

Value kinds and schema members:

- A `date` field has a list of formats and an optional range. SPEC §4.11 defines six formats
  and the normal form `YYYY-MM-DD`. New codes: `DATE_OUT_OF_RANGE`, `DATE_FORMAT_UNDECLARED`
  and the flag `DATE_AMBIGUOUS` (#612).
- A `record` field holds an array of records, and a reference with `set` is a later document
  of a document set. The schema member `checks` has the checks `replace`, `unique` and
  `agree` across the documents of the set. New codes: `RECORD_INVALID`, `RECORD_NOT_ADMITTED`,
  `RECORD_MEMBER_MISSING`, `RECORD_MEMBER_CONFLICT`, `RECORD_SOURCE_MIXED`,
  `SET_REPLACES_NOTHING`, `SET_DUPLICATE` and `SET_CONFLICT` (#613).
- A `passage` field holds a citable section of the document: a heading and the text under it.
  The gate admits it only when the cited span is exactly the section and the heading has the
  label. The reader gives the headings in the packet member `outline`. New codes:
  `PASSAGE_NOT_AT_HEADING`, `PASSAGE_LABEL_MISMATCH`, `PASSAGE_CUT_SHORT` and `PASSAGE_OVERRUN`.
  Each decision of a passage field has `passage_sha256` (#638).
- A passage of a reading that is not `complete` gets the flag `PASSAGE_NOT_READ` when a page
  that gave no text can be in its section, and it goes to review. With `places`, only a
  section that can hold such a page gets the flag. With no `places`, each passage gets it
  (#672).
- A `string` field can give `options`, a closed list of values. A value that is not an option
  is `OPTION_INVALID`. The value must still be in the cited text (#530).

Packet members from a reader or an app:

- `pin` names the source of the document: its URL, the digest of its bytes, the day of
  retrieval and the edition. The receipt holds the pin and its digest, and `store check`
  compares the digest with the source bytes in the store. `groundgate store pin` writes a pin
  (#616).
- `places` gives the page and the box of each word. Each decision then has a `locator`: the
  page and the box of its cited text. Each coordinate is an integer in hundredths of a PDF
  point, so the receipt and the export have no float. `admit --layout` and `admit --locate`
  make the places from a layout (#614).
- `completeness` says if the reading is `complete`, `partial` or `no_text`, and lists each
  page that gave no text with a reason. With `partial` or `no_text`, a quote of the document
  that does not occur gets `SOURCE_NOT_READ` in place of `QUOTE_NOT_FOUND`. `read` gives the
  completeness of each reading, and `admit --store --reading` gives it to the gate (#615).

The export and the review step:

- `facts@1` has four new optional members: `citation.locator`, `citation.passage_sha256`,
  `record` with `replaced` on a fact of a member field (#659), and `completeness` at the top
  level. A fact that has none of them keeps its bytes.
- The review step takes a model text input. A person says for each statement if the source
  supports it. The core never admits model text (#531).
- A field with options gives the review item kind `closed_set`. The page shows the option
  list, and the task takes no correction (#530).

Other changes:

- The store contract is a set of 46 language-agnostic vectors in `conformance/store/` (#653).
- `qualifiers` reads each window of a long table sentence one time. Before, a table with a
  value on each row took time in the square of the rows (#346).
- SPEC §4.3 now states the per-unit rule as the gate reads it: a per-unit is not followed by
  an ASCII letter or by one of the four letters with a fold of their own. No decision changes
  (#363).
- The conformance suite has 214 vectors, 218 invalid packets, 24 profile vectors, 14 pin
  vectors and 18 places vectors.

## 0.14.0 (2026-11-12)

Spec 0.12. The core reading rules freeze at this version: later versions add only value kinds,
and a new layout need goes into a document-family profile or the structure reader. 0.14 adds a
second proposer, the structure reader, and the policy rules that let two proposers agree. It
adds column and marker words, sends a dropped sign and a doubted OCR word to review, and exports
the admitted facts of a verified packet. The extract run record is `groundgate-run/6`, so a
record from 0.13.0 does not replay.

Known limits. On the development split of `bench/requested4`, 0.14 meets two of the four targets
of plan #539 and misses two
([bench/requested4/development-646/RESULTS.md](bench/requested4/development-646/RESULTS.md)):

| Target | Goal | 0.14 | Result |
|---|---|---:|---|
| Escapes | 0 | 0 | met |
| Rejected right values | 4 or fewer | 2 | met |
| Reviews | 35 or fewer | 69 | not met |
| Miss rate | 40% or less | 60.66% (74 of 122) | not met |

The runner admits 48 right values, the most of any development run. Most misses are reviews: 69
of the 122 stated values go to review with the right value, and 5 are silent misses. The 0.15
document-family profiles (#639, #640) are the planned work to lower the reviews and the miss
rate. I did not run the held-out split for 0.14.

Spec 0.12 decisions:

- A candidate can name its `proposer`, and each decision records it. The policy member
  `proposers` maps a proposer id to `admit` or `corroborate`. A `corroborate` candidate gets
  `NOT_CORROBORATED` when no candidate of another proposer agrees with it: the other candidate
  passed with the same field, key and value, and its span shares a byte in the same text (#509).
- The schema members `columns` and `markers` name the column header words and the words next to
  a value for a field. The new roles `column` and `marker` cite them, and the new flags
  `COLUMN_NOT_AT_VALUE` and `MARKER_OTHER_FIELD` catch a wrong column or a marker of another
  field (#540, #542). A schema with neither member decides as in spec 0.11.
- On a field with a currency unit, a positive value at a token with a leading minus goes to
  review with `SIGN_DROPPED` (#569).
- A packet can carry `doubt`, the spans that a reader read with low confidence. With the policy
  member `min_read_confidence`, evidence on a doubted span gets the flag `READ_DOUBT`, so the
  value goes to review. The receipt names the doubt list with `document.doubt_sha256` (#535).
- On a line with a tab, a number can group its digits in threes with one space, as in
  `36 428 426`. A code scale such as `SEKm` or `R'000` is read in a scale item (#427, #568).
- A `-` after a tab and directly before a digit is a minus sign in the next table cell, not a
  range connector (#586).
- A number token must fit wholly inside the span that reads it, with its leading minus sign. A
  span of `100` inside `-100` reads no number (#621).
- A scaled value, a relation factor and a relation tolerance have at most 1,000,000 digits
  before the decimal point. Before, such a value made `admit` raise an error (#580, #582).
- The sign and scale checks keep every digit. Before, a value of 29 digits or more was rounded
  to 28 digits, so an exact value failed and a rounded value passed (#578).

The structure reader and the extraction loop:

- `groundgate.extract` can run the structure reader, a second proposer, when the policy names
  `structure` in `proposers`. It finds a table cell by its row label and column header, or a
  `label: value` line, and proposes nothing when a cell is not clear (#510).
- Breaking: the extract run record is `groundgate-run/6`. The prompt asks for column items and
  marker items when a requested field has `columns` or `markers` (#554).
- On a `document@1` run, a node quote that is not exactly once in its node fails only its
  candidate, with `protocol_failure` and the reason `node_quote`. Before, it made the whole
  reply invalid (#632). The prompt says that a quote must be once in its node, and a failed
  quote gets up to `max_repair_rounds` repair rounds (#645).

Readers, the store and review:

- `groundgate read` reads DOCX and XLSX with the standard library, with no new dependency (#529).
- `groundgate export --store DIR PACKET` verifies a stored receipt and writes its admitted facts
  and their citations as `facts@1`. A mismatch exits 1 with no export (#584).
- `read --store` writes `reading@2`, which keeps the read warnings, so a cache hit gives them
  again (#523).
- A stored packet keeps its doubt, and `extract` sends the doubt of a document to `admit` (#573).
- `store rebuild` writes three views: the review queue (#513), the latest resolution (#514) and
  the measures (#515).
- `store forget` removes the candidates of the correction packets of a packet (#524).
  `forget --all` reports a correction of an earlier spec version as unchecked (#525). `store
  check` reports a prompt, a reply or an admission that no run record names (#499).
- The store refuses a reviewer name or a set name that is not NFC (#418).
- The review page shows the OCR crop of the scan at each place of a task (#537).
- `verify`, `report` and `store` escape each control character in a mismatch line, an error line
  and the report page (#440, #544).

## 0.13.0 (2026-10-24)

Spec 0.11, unchanged: every decision and receipt is the same as in 0.12.0. 0.13 adds the
document model (#285): `read --document` writes `document@1`, and `extract` takes a document,
sends whole nodes and lets a reply cite a table cell by its id. `read --ocr` reads a scanned PDF
page. The store keeps a reading cache, and a run replays from the store. The extract run record
is `groundgate-run/5`, so a record from 0.12.0 does not replay.

The document model and the readers:

- groundgate read --document writes document@1: the text and a list of nodes for headings,
  paragraphs, lists and tables. `groundgate.read.document.Document` looks up a node by id, span,
  kind and exact text (#507).
- `groundgate read --ocr` (`ocr=True` in Python) OCRs a scanned PDF page with the `tesseract`
  program (#7). OCR is off by default: an OCR word can be wrong, and `admit` does not read
  `doubt`. A page with no text layer and an image gets OCR. pypdfium2 renders the page at 300 dpi,
  in English and with one thread, so the same tesseract version gives the same text. The new
  extra `groundgate[ocr]` adds pypdfium2. The `tesseract` program is a system install. If one of
  them is not installed, `read --ocr` stops with an error that names the fix.
- With OCR, a scanned page gives the words and boxes of the engine, and `layout` paragraphs in
  `document@1`. `doubt` lists each OCR word with a confidence below 1. A doubt is information
  only and changes no decision.
- A reading with OCR names the reader `groundgate.read+tesseract` with the tesseract version, for
  example `0.13.0+tesseract.5.5.2`. A new tesseract version thus gives a new reading key.
  `Extracted.ocr` gives the tesseract version. `read --store --ocr` does not use the reading
  cache.
- Without `--ocr`, the warning for a page with no text layer also says "or read it with --ocr". A
  scanned page where OCR finds no words gives "OCR found no text on the scanned page".
- OCR limits: groundgate finds `tesseract` only in the absolute PATH folders, never in the
  current folder. One read sends at most 200 pages to OCR, so read fewer with `--pages`. If
  pdfminer and pypdfium2 count a different number of pages, `read --ocr` stops with an error.

The extraction loop:

- Breaking: the extract run record is `groundgate-run/5` (#494). Replay of a `groundgate-run/4`
  record from 0.12.0 fails with `runner version differs`.
- `extract` and `replay` take a `Document` as an alternative to text. The chunks hold whole
  nodes: a large table splits between rows and sends its header rows again, and each chunk sends
  the headings above it. A targeted cut ends at a row boundary. A reply can cite a node with
  `node`. The `groundgate-run/5` header names the document and its reader (#508).
- `extract`: a prompt of a run on a document puts a ⟦N⟧ marker before the text of each table
  cell, and its output schema names `node`. A reply can cite a marked cell by its id (#526).
- `extract`: a cited node must be an id that the prompt marked. The runner removes the markers
  from a quote, and a region that holds a marker bracket of its own gets no markers (#526).
- The extract search leaves out a common word: a title or description word whose match windows
  cover more than half of the sources (#494). Before, words such as "year" and "report" merged
  each region into the whole document.
- A cut region records `cut_matches`. A cut makes the search `search_truncated` only when it
  loses a match (#494).
- `RunResult.load(store, packet)` replays a run from the store with no model call. The
  `groundgate-run/5` record names each object by its store key too, so the packet key is all
  that a replay needs (#429).

The store:

- `read --store` of a PDF uses the reading cache that `store rebuild` writes. A reading of the
  same source, reader version and options comes from the store, and the reader does not run
  again. A new reader version misses the cache (#483).
- `read --store --document FILE` writes `document@1` to the store, and the reading names it. This
  read does not use the reading cache. `forget` removes the `document@1` object (#407).
- `put_reading` reads the file one time, so the source and the text of a reading always come from
  the same bytes. `read` takes the bytes as `data=` (#424).
- Batch admit takes `--store DIR`: it writes one packet for each document, and `summary.json`
  names the key of each packet in a new `packet` member (#421).
- `store forget --all` also removes each `task@1` and `resolution@1` that names the packet, and
  each correction packet that `review resolve` wrote for it, with its candidates, judgments and
  receipt. A `review-policy@1` object stays (#516).
- `groundgate store forget` keeps a run record whose bytes do not match its key, or whose file the
  store refuses. It prints the record as "unchecked" and exits 1. With `--all`, the packet stays
  too. Before, the record went, and its prompts and replies stayed with no record that named them
  (#486).
- `groundgate store forget` writes `run_keys` into the `logs/deleted.jsonl` entry of a removed
  prompt, reply or admission. A second forget then prints an object that an earlier forget
  removed as "absent". It does not exit 1 because of an unrelated object that it cannot read. An
  entry from 0.12 has no run keys and gives the old result (#442).
- `store forget` also removes the temporary files that a killed `put` of the object left, a store
  root that is a file gives a store error, and a lock with a pid such as `1_0` no longer names
  process 10 (#417).

The review step:

- `review serve` compares a number correction with the scale words above the number and with the
  sign of the number and of each value of the task. If the parts do not agree, the page shows
  them and asks again before it saves. A cited scale part gives the value in full (#496).

The bench and the docs:

- bench/requested4: the runner arm on the development split after #494, with the strict cut rule:
  11 absence hits and 18 unreported absences (the #463 run had 1 and 29), and a miss rate of 72
  of 122 (59.02%) with 2 escapes (#464).
- A design note for the document model: one structure from the reader for every step (#285).
- The README starts with the problem and the solution, and the project has a logo, an icon and a
  social image (#504).

## 0.12.0 (2026-10-23)

Spec 0.11, unchanged: every decision and receipt is the same as in 0.11.0. 0.12 removes English
function words from the search queries of the extraction loop (#466), takes calibration labels
through the review page (#406, #413), and fixes bugs in the store and the CLI. The extract run
record is `groundgate-run/4`, so a record from 0.11.0 does not replay.

The extraction loop:

- Breaking: the extract run record is `groundgate-run/4` (#466). Replay of a `groundgate-run/3`
  record from 0.11.0 fails with the message `runner version differs`. The store keys of #429 come
  with `groundgate-run/5`.
- The extract search leaves English function words such as "the" and "and" out of the word
  queries of a field (#466). Before, their matches merged into one region of the whole document,
  and the runner cut it.

The store:

- `groundgate store forget` keeps a run record that has lines it cannot read, the header too. It
  prints the record as "unchecked" and exits 1. With `--all`, the packet stays too. Before, the
  record went, and its prompts and replies stayed with no record that named them. To finish, put
  back a copy of the original record, or call `FolderStore.forget` on its key and run `forget
  --all` again (#444).
- `write_split` and `groundgate calibrate split` take the lock of the splits log before they read
  it, so a second writer stops before it appends another split for one document.
  `FolderStore.take(log)` takes the lock of a log before the first append (#457).
- `groundgate store rebuild` also writes `views/calibrate-labels.json` (#406).
- `Layout.from_dict` rejects a page size or a word box that is not a finite number, such as
  `nan` or `inf`, with the message `malformed layout` (#446, thanks @rahul05ranjan).

The review step:

- `review serve` reads a selection with a scale word or suffix, such as "4,200 thousand" or
  "$4.2m", as the value in full. The page shows the field description next to the question, and
  help text at each step of a correction (#460).
- The answer format `answer@2`: the verdict `wrong` and the member `field_keys`. `wrong` leaves
  the slot open (#406).

Calibration:

- `groundgate calibrate sample`, `label`, `ask` and `report` take `--store DIR`. `label` and `ask`
  also take `--reviewer NAME`. With a store, each label is an answer on the review page, and `ask`
  and `report` read the labels from the answer logs (#406, #413).
- `calibrate/` and its release workflow are gone (#385). groundgate-calibrate 0.4.0 on PyPI is its
  last release. Use `groundgate calibrate`.

The CLI:

- The CLI messages show a character above U+FFFF that is not printable as `\U` and 8 hex digits,
  so each escape has a clear end (#448).

The bench tools:

- The label servers under `bench/` check the `Host` header and require a token (#400). Each one
  prints a start URL such as `http://127.0.0.1:8781/?token=<token>`. Open that full URL: the plain
  `http://127.0.0.1:<port>/` gives 403 now. `bench/label/app.py` keeps its URL, and its `Host`
  check is exact now.

The measure (#463):

- `bench/requested4`: the three arms on the development split on the code after #466, and a first
  measure of the review page on that split. 88 of 92 scored answers agree with the blind labels,
  and 30 of 30 blind audit answers agree (#463).

## 0.11.0 (2026-10-21)

Spec 0.11. Receipts name `"groundgate": "0.11"` and every digest uses the `groundgate/0.11:`
prefix, so all hashes differ from 0.10.0. 0.11 adds the tools for an app's own documents: a
store, a review step with its own page, and `groundgate calibrate` inside groundgate. The spec
changes read currency headings and currency names (#367, #368, #423) and refuse a bad field name
(#359). I measured 0.11 on a new set with a development split and a held-out split. On the
held-out split, the extraction loop misses 125 of the 204 stated values (61.27%) and the baseline
misses 128 (62.75%), with 1 escape each. So 0.11 does not meet the goal of fewer misses yet.

Spec 0.11:

- On the outside path, a heading conflict at the deciding external item lists `unit` in
  `missing` and gives `PART_MISSING`. The action does not change: an admit by policy goes to
  review with `ADMITTED_BY_POLICY` (#367).
- The base pack is `en` 1.1.0. It adds currency names with no sign for JPY, CNY, CHF, KRW, SEK,
  NOK, DKK, ZAR, BRL and MXN, so a statement such as "presented in Japanese yen" gives a heading
  conflict to a value of another currency, and these codes are currency units (#368). The base
  pack digest is `sha256:15fb3c027b33e5aa83561ef894053a54f7c7e469825960c50266c6d0f03e6f0c`.
- A field name and a template name follow one rule (§2.3, #359): 1 to 64 characters, each a
  lowercase ASCII letter, a digit or `_`, and a letter first. A name that breaks the rule makes
  the packet invalid. In 0.10 it loaded.
- A scale item can hold a currency form of the field's unit with the scale word, as in "(in €
  million)", "(millions of Canadian dollars" or "EUR million". A form after "per" or "/" does
  not count, and form 3 reads the longest currency form (#423).
- A schema unit form that is blank makes the packet invalid (#423).
- A unit item can hold the currency name or the code of a unit that has no form in the unit
  table, such as "Canadian dollars" for CAD (#423).

The extraction loop:

- Breaking: the extract run record is `groundgate-run/3` (#382). Replay of a `groundgate-run/2`
  record from 0.10.0 fails with the message `runner version differs`.
- `groundgate.extract` cuts a search region longer than `RunPolicy.max_region_chars` (default
  6000) to a window around its best match, and does not drop it (#382).
- When no search region fits the prompt, `groundgate.extract` runs a second sweep over the ranked
  regions, in at most `RunPolicy.max_sweep_calls` calls (default 2). The record has `sweep` and
  `sweep_stop` entries (#382).
- The extract prompt asks for the whole scale heading (#428). A scale or unit item quotes the
  heading or caption that states the scale or the currency, such as "(in € million)", not a bare
  "million". The prompt asks for no scale item when the scale word directly follows the number,
  as in "4.2 million". Each prompt digest changes. The record stays `groundgate-run/3`.

The store (design note [docs/design/store.md](docs/design/store.md), #288):

- `groundgate.store`: the store key, the five operations `put`, `get`, `append`, `read` and
  `forget`, and `FolderStore`, a store in a folder with byte limits, file modes and one lock for
  each log (#402).
- `groundgate.store.contract`: checks that an app runs against its own store (#402).
- `read`, `admit`, `verify` and `report` take `--store DIR` (#403). `read --store` writes a
  reading and prints its key. `admit --store` writes the inputs, the receipt and a packet, and
  prints the packet key. `verify --store DIR PACKET` and `report --store DIR PACKET` get each
  input from the store.
- After `forget`, `verify --store` reports "input deleted" with the key, the time and the
  reason. An absent input with no deletion record gives "input missing". Both exit 2 (#403).
- `Layout.from_dict` raises `PacketError` for a layout with no `document_sha256`, or with a value
  that is not a digest. Before, an absent member raised `KeyError` (#403).
- New module `groundgate.store.packets` with `put_reading`, `admit_packet`, `load_packet` and
  `load_reading` (#403).
- `RunResult.save(store)` writes a run into the store: its objects, the `run@3` record and a
  packet. It returns the packet key (#405). Replay from the store comes with the next record
  version (#429).
- `groundgate store check` checks each object, chain and packet of a store. `--repair` cuts a
  torn last line (#404).
- `groundgate store rebuild` builds the reading cache view again (#404).
- `groundgate store forget PACKET` removes the document data of a packet and records each
  deletion. `--all` removes the whole packet (#404).

The review step (design note [docs/design/review.md](docs/design/review.md), #287):

- `groundgate.review` with the JSON Schemas of the review formats `review-policy@1`, `task@1`,
  `answer@1` and `resolution@1`, and `format_schema()` to load them (#408).
- `groundgate review tasks --store DIR PACKET` writes a `task@1` object for each slot that
  review.md §5.2 selects, and prints each task key (#409).
- `groundgate review resolve --store DIR PACKET --reviewer NAME` resolves the answers to the
  review tasks of one packet (review.md §6). It runs `admit` for each correction, keeps each
  correction in the store, and prints one line for each field (#410).
- `groundgate review serve --store DIR --reviewer NAME`: the local review page of review.md §8
  for `number`, `text` and `span` tasks. It binds to 127.0.0.1, checks the `Host` header and a
  token, sends a CSP, and checks each answer against its task before the write (#411).
- `groundgate review measures` prints the measures of the review answers in a store for each
  item kind and field: the median time, the answers given with one key, the agreement with blind
  labels and the escapes that the audit finds (#412).

Calibration:

- `groundgate calibrate` (experimental) is the calibration tool, inside groundgate. It has the
  same steps and options as `groundgate-calibrate`, and needs no other package (#385).
- groundgate-calibrate 0.4.0 is its last release: it requires `groundgate>=0.11` and runs
  `groundgate calibrate` (#385). After it is on PyPI, `calibrate/` and its release workflow go.
- `groundgate calibrate label` refuses a request for another host, an API request without the
  token of its start URL, and a POST that is not JSON or is over 64 KiB. It sends a
  Content-Security-Policy. Open the full start URL that it prints, with the part after `#`
  (#391).
- `groundgate calibrate split --store DIR --set NAME` writes the `splits` log of a set (store.md
  §10). A second split for one document stops the view, and `groundgate store check` reports it
  (#406).

The bench tools:

- `bench/core_time.py` measures the CPU time of the core in a replay with no model call. On
  `bench/requested3` the core uses 2.133% of the live wall time (#384,
  [bench/requested3/CORE_TIME.md](bench/requested3/CORE_TIME.md)).
- A manifest `split_rule` sets the development and held-out split of each source family, and the
  scorer and harness recompute it (#383).
- `bench/requested/loop.py` writes and checks the learning-loop records `loop/NN.json` on the
  development split (#383).
- A held-out run needs the frozen code digest, and a set has one held-out binding (#383).
- Run projections and `results.json` count the fields at `search_limit`;
  `bench/requested3/limits.json` gives the 0.10 count (#383).
- `score.py --runs/--out` and `report.py --compare` (#383).
- `bench/judges/codex` asks a Codex model one choice for each review field, with the candidates
  and none, and records the answer, the confidence, the prompt digest and the model (#67).
- `bench/judges/codex/items.py` and `score.py` make the review items of a `bench/requested4`
  split and score the Codex judge answers by hybrid design §9 (#67).
- `bench/requested4/judge/freeze.json` freezes the Codex judge, and `score.py --freeze` scores
  the held-out answers at its threshold only (#67).
- `bench/requested/review_items.py` writes the review items of the held-out `runner` arm of
  `bench/requested4` to a store, and scores the answers of a reviewer against the sealed labels
  (#234).

The measure (#395, #67, #234):

- `bench/requested4` has 91 documents in the four kinds of `bench/requested3`. A hash of the
  source family puts 32 in the development split and 59 in the held-out split (#383). Two blind
  passes labeled each field before any model output. The learning loop ran only on the
  development split, and the code froze before the first held-out model call.
- With `gpt-6.1-sol` at medium effort, on the 59 held-out documents, the baseline misses 128 of
  the 204 stated values (62.75%), with 76 right values admitted and 1 escape in 77 admits. The
  0.11 extraction loop misses 125 of 204 (61.27%), with 79 right values admitted and 1 escape in
  80 admits. The gap of 3 misses is inside the run noise of the development split, so I do not
  claim a difference between the arms.
- With `drop_rounded` on, a replay of the loop's calls misses 123 of 204 (60.29%), with 81 right
  values admitted and 1 escape.
- No document stopped at a limit or at `search_limit`.
- On requested4 the loop reports no absence: 0 right absences and 76 unreported absences. The
  cause: #382 cuts a region longer than 6,000 characters, a cut marks the search truncated, and
  the bench writes an absence only for a search that is not truncated. The queries of each field
  include words such as "the" and "and", so the regions cover most of the document. So this miss
  rate is not comparable with the 0.10 loop on requested3. Both problems are open for 0.12: #464
  and #466.
- The judge (#67): `gpt-6.1-sol` at medium effort, frozen at threshold 0.9, answered each of the
  104 held-out fields that the loop sent to review with a candidate, two times. It clears 91
  right values in run 1 and 94 in run 2, with 0 escapes in each run. With these clears, the loop
  would miss 34 of 204 (16.67%) and 31 of 204 (15.20%). The judge is a recorded input, not part
  of a decision, and these numbers hold for documents that do not attack the model.
- The review answers (#234): of 147 held-out review and audit items, 132 are scored, 122 agree
  with the blind label and 10 are wrong. The 95% upper bound of the rate of wrong answers is
  0.1251, above the bar of 0.05. So review answers do not count as labels for these kinds.

## 0.10.0 (2026-10-20)

Spec 0.10. Receipts name `"groundgate": "0.10"` and every digest uses the `groundgate/0.10:`
prefix, so all hashes differ from 0.9.0. 0.10 has two parts: fewer reviews of right values, and
the first part of the 1.0 plan, with packs, relations across fields and the changed-value test. I
measured the first part on a new held-out set, labeled blind before any model output. The
extraction loop admits no wrong value, but it misses more right values than the baseline, and
every arm misses more than 60% of the stated values. So 0.10 does not meet the goal of fewer
misses yet.

- `report` takes `--pack-dir DIR`, and `render` takes `pack_dir`, as `verify` does (#372). A
  receipt whose pack is only in the pack folder can now be rendered. The folder rules of `verify`
  stay the same: `report` reads the folder through `verify`. A missing pack, a pack with another
  digest, a link or a file of more than 1 MiB gives the problem of `verify`, and `report` writes
  no page.
- A decision whose unit check does not pass names the units that the evidence shows (#362). A
  decision with `UNIT_NOT_IN_EVIDENCE`, `UNIT_CITATION_INVALID` or `unit` in `missing` gets the
  member `evidence_units`: the token, the unit codes with a form next to it, the currency headers
  and statements that reach it, and its heading currency. "250 mg" on a field in `g` names `mg`,
  and `$m` under "presented in Australian dollars" names `AUD`. It is a report: no outcome and no
  code changes, groundgate converts no value, and other decisions do not have the member.
- A value in a dollar column under a statement of another currency was admitted in the wrong
  currency (#365). The statement "presented in Australian dollars" holds `dollars`, a suffix of
  `USD`, and the unit place rule of #249 read it as the unit of a `USD` value. A `$` next to the
  value, or a `$` at a unit place, did the same. Now a **heading conflict** (SPEC §4.3) sends such
  a value to review: the field's unit is a currency unit, and a heading unit that reaches the
  value does not allow it. Two statements that do not agree also give one. Then no unit form,
  unit place or unit item makes the unit present, so the decision lists `unit` in `missing`, or
  gets `UNIT_CITATION_INVALID` with a unit item. No decision moves to `admitted` or to
  `rejected`. The choice of the evidence and the outside path do not change. Vectors 109 to 115.
  Every bench check gives the same numbers.
- A scale word with a long s (U+017F), a dotted capital I (U+0130) or a dotless i (U+0131), such
  as "5 thouſand", made `admit` raise `KeyError` and give no receipt (#350). The lookup now folds
  the found word by the case rule of #356, so it always finds the listed word, and "5 thouſand"
  is a scale word that goes to review with `SCALE_WORD`.
- One case rule for every rule that matched with `re.I` (#356). SPEC §4 defines the fold of a
  letter: the long s (U+017F) folds to `s`, the dotless i (U+0131) and the dotted capital I (U+0130)
  to `i`, the Kelvin sign (U+212A) to `k`, and each other letter to its Unicode lowercase when that
  is one code point. Two letters match when their folds are the same. The scale words,
  abbreviations, qualifier and change words, sign words, per-unit words, heading names, keys,
  aliases and the L6 checks all use it. It is a strict subset of `re.I`: 45 pairs that `re.I` joined
  no longer match, such as `µ` and `μ`, and none of them is ASCII. The final `s` of a currency
  statement now matches `S` and `ſ` too, so "IN MILLIONS OF CANADIAN DOLLARS" is a statement. Two
  keys, or two aliases, of one field with the same fold, such as "State" and "ſtate", make the
  packet invalid. Every bench check gives the same numbers.
- The word lists of the text rules are data now, in the base vocabulary pack `en` 1.0.0
  (`src/groundgate/packs/en/1.0.0.json`, #333). SPEC §4.7 gives its digest. No decision and no
  receipt changes: a test shows that every moved pattern matches the same text as before, on
  every conformance string and every bench document text. The pack also holds the bare `000`
  currency scale of #313 and the currency names of a currency statement of #315, each name
  written out also in the singular.
- The loss words `loss`, `losses`, `deficit` and `deficits` move from the code to the built-in
  vocabulary pack `finance` 1.0.0 (#336). A schema names it with
  `{"id": "finance", "version": "1.0.0"}`, and the packet does not give it. SPEC §4.8 gives its
  digest. Without `finance`, a sign item that holds only a loss word fails with
  `SIGN_CITATION_INVALID`, and the decision goes to review. Brackets still give a sign. The bench
  schemas of the financial sets name `finance`, and every bench check gives the same numbers. The
  currency names of a currency statement stay in `en`: they can stop an admit, so a schema without
  `finance` must still read them. The `en` digest does not change.
  An app pack with the gain word "loss" is now invalid (L6) only when the packet also reads
  `finance`.
- An app can give its own vocabulary packs (#334). `groundgate.load_pack(path)` reads a pack
  file, `admit(..., packs=[...])` and `verify` take the pack objects, and the CLI takes
  `--pack FILE`. The schema names each pack in a new member `packs`. A pack only adds words to
  the base pack. The loader checks of SPEC §4.8 refuse a pack that changes a base word, adds to
  a list that cancels a flag, or exceeds a limit: 1 MiB as a file, 256 KiB as canonical JSON, a
  nesting depth of 8 and 2,000 entries in a list. The receipt gets a member `packs` after
  `references`, and each decision gets a member `packs` with the ids of the packs that it read.
  Both are `[]` for a packet with no pack, so every receipt digest changes, but no outcome or
  code changes. The base pack digest now reads the pack after defaults:
  `sha256:8ee2f5c367baa29969759e3ed3ec5acf39f412a8b4b6afbda6477c1cde7fdeae`.
- The extract runner and `feedback_message` take packs (#351). `extract`, `replay`,
  `RunResult.read` and `feedback_message` get a `packs` argument, and the runner keeps a
  `Schema` that was built with its packs. Before, a schema that named a pack failed in the runner
  with "is not given". The run record holds the digest of each pack through the schema, so a
  replay needs the same packs. No decision changes.
- An app can give kind packs and take field templates from them (#335). A kind pack gives field
  templates and names the vocabulary packs that it needs (SPEC §4.9). A schema field takes a
  template with `"template": "<pack id>/<field>"`. The template fills the members that the field
  does not give, and a member that the field gives wins. A `type` or `unit` that differs from the
  template's makes the packet invalid. The resolved schema keeps `template`, and its `packs`
  holds the digest of each pack, so a changed template changes `schema_sha256`. The receipt
  names a kind pack with the type `kind`, and a decision names the kind pack of its field's
  template. 4 vectors (88 to 91) and 18 invalid packets cover it. No outcome of a packet without
  a kind pack changes.
- Five built-in kind packs hold the field templates of the bench schemas (#337): `us-10k`,
  `us-government-reports`, `annual-reports`, `component-datasheets` and `benefit-summaries`, all
  1.0.0. The built-in vocabulary pack `electronics` 1.0.0 holds the unit forms of `C`, `V` and
  `mA`, and `component-datasheets` needs it. The three financial kinds need `finance`. A schema
  names a kind pack by id and version, and the packet does not give it. SPEC §4.8 lists each
  digest. Every route is `draft`. The bench sets keep their own schema files, so no bench number
  changes. A test writes each set's schema in template form, and it resolves to the same fields,
  member by member. No decision changes.
- `verify` finds the packs of a receipt by id, version and digest (#338). It looks for a
  built-in pack, then a given pack, then a file in the new folder option: `pack_dir` in Python,
  `--pack-dir DIR` on the command line. A pack that is not found, or a pack with another digest,
  is now one problem that names the id, the version and the digests, and `verify` checks nothing
  more. Before, a missing pack raised `PacketError`, and the CLI exited 2. Now it exits 1.
  `verify` reads the folder as untrusted: only the `.json` files directly in it, at most 256,
  each at most 1 MiB, with no link followed, and a file only when its computed digest is the
  digest in the receipt. A built-in version can now be retired: `admit` refuses it and `verify`
  still reads it. No version is retired. A test fails when a built-in pack file is not in the
  list of released digests or has another digest. The how-to
  [Keep pack files with receipts](docs/howto/keep-packs.md) shows a folder layout. A loader
  check error of `load_pack` now names the file. No decision changes.
- The review page names the packs of a receipt (#339). Its header lists each pack with its type,
  version, digest and status: `draft`, or the number of measured routes. Each admitted value
  whose decision member `packs` names a pack gets the mark "draft pack", because a route with no
  status row is `draft` and the receipt does not say which route admitted the value. The page
  says that a mark means that groundgate read the pack, not that the pack changed the outcome.
  The page escapes each pack string from the receipt. No decision changes.
- A candidate can cite up to 8 field items, such as a row label and a column header (#300).
  The field check passes when one of them passes. Two items of any other role stay
  `CANDIDATE_INVALID`.
- The extract runner's repair round keeps several field items too (#304). Before, a repair reply
  with two field items stopped with `protocol_failure`. A repair that may change `field` can now
  add, remove or replace up to 8 field items. Every other role stays one item.
- The extract runner's prompt says that a field item is the label before the value and must not
  hold the value (#318). When no field item passes because one holds the value or comes after
  it, the repair feedback names the cause, and the run record keeps it in `field_causes`.
- The extract runner can drop a rounded figure beside the exact figure (#319). The rule is
  opt-in: set `RunPolicy(drop_rounded=True)`. The default is off, and the runner then keeps both
  candidates, so admit gives `CONFLICTING_CANDIDATES` (#331). With the setting, it drops a
  candidate in a conflict only when a second candidate for the same field, key and unit rounds to
  it at the precision that the first one states, and the second one is admitted without it.
  "£17.3bn" beside 17,284 in millions keeps 17284000000. The record keeps the dropped candidate
  in a `rounding` line. Two figures that do not round to each other stay a conflict. The rule
  trusts the document: its author can choose the admitted value inside half of the rounded
  figure's precision. A number with more than 1000 digits or an exponent over 1000 is never
  dropped.
- Breaking: the extract run record is `groundgate-run/2` (#318, #319). The prompt changed, so
  every runner digest and prompt differs from 0.9.0. Replay of a `groundgate-run/1` record from
  0.9.0 fails with `runner version differs`, which names both versions.
- Currency scales (#301). `k`, `m` and `bn` count as a scale only directly next to a currency sign
  (`$`, `€`, `£`, `₹`). `€70,471m` is 70471000000. `£m`, `$bn` and `£'000` in a column header are
  a heading scale, and a scale item can cite them. `70 m`, `5m` and `£5 m` stay as written,
  because a bare `m` can be metres.
- `£000` is a currency scale of 10^3, as `£'000` is (#313). The `000` of a currency scale is no
  number token, so `£000` and `£'000` are never an amount of zero. `£000s`, `£0001`, `£000,000`
  and `£ 000` are no scale.
- A heading unit (#315). A unit item can cite a currency header such as `£m` or `US$000`, or a
  statement such as "presented in Australian dollars", when it reaches the value as a heading
  scale does. `$m` under an Australian dollar statement gives `AUD`, and `$m` alone gives only
  `USD`. When the heading units disagree, the unit item fails and the value goes to review. The
  currency names are a core list in §4.3 until the pack format (#320) is approved.
- Dash variants in keys and aliases (#317). A dash matches `-`, `‐`, `‑`, `‒` and `–`, so
  "Out–of–pocket limit" is a mention of "out-of-pocket limit". Between two letters a dash also
  matches across one line break, as in "out-of-\npocket". The minus sign and the em dash match
  only themselves. `groundgate schema check` folds the dashes too.
- Label cells (#316). On a line with a tab, a field item before the first tab, such as "What is
  the overall deductible?", passes for a value in the next cell, with at most 4 words before the
  value and no number, sentence end or alias between. Such an item no longer passes through the
  sentence rule for a value in a later cell or on a later line, so in "What is the overall
  deductible?\tNone\tThis plan pays after a $40 copay" the 40 goes to review.
- The PDF reader writes a ruled table of text cells one row on each line (#332). The rows and
  the cells come from the rules that the page draws, never from the words. The wrapped lines of
  one cell are joined with one space, so "What is the overall deductible?" and its answer are on
  one line with a tab between them. A tall cell keeps its column with an empty slot in the rows
  below it. An irregular grid, a word across a rule, or two cells that look like lists side by
  side keep the text as before. A table with numbers keeps its rows. This changes the reader
  text, and so the text digest, of each PDF with such a table. The recorded texts of the
  published sets do not change.
- The LangExtract adapter reads a list in `field_text` (#324). Each entry that holds text becomes
  one field item, up to 8. Before, the adapter skipped a list. A list for any other role now makes
  the candidate `CANDIDATE_INVALID`.
- Relations across fields (#321, #284). A schema can give `relations`: a total equals the sum of
  its parts, each part times a `factor`. A factor of `-1` subtracts a part, and `0.001` changes
  its unit, as from mg to g. Step 13 adds the values that passed, once for each key. If the sum is
  outside the allowance, each value of the relation gets `RELATION_FAILED`. The allowance is the
  `tolerance` plus half of one unit of the last written digit of each value, times its scale, so
  values in thousands can differ by 500 each. A relation that holds admits nothing. The receipt
  gets a `relations` member with the difference and the allowance of each relation that applied.
  A schema without relations keeps its digest and its receipt.
- The changed-value test (`bench/changed`, #322). It changes the 86 values with a base of the 89
  right values of `bench/afr` in seven ways (next row, next column, wrong scale, sign, digit swap,
  other field, rounded), with no model run, and decides 836 changed values. 15 get through: 9 of
  the 10 values from the next column, 3 of another field and 2 sign changes, and 1 from the next
  row. The relation of the balance sheet checks 252 changed values and stops all 252, because
  each change breaks the sum. It alone stops 11. Its cost: it sends 504 right values to review
  with them, because it cannot name the wrong value. RESULTS.md gives each count by check, with a
  95% bound that allows for clusters by document.

The measure (#323):

- `bench/requested3` is a new held-out set of 111 documents in four kinds: 18 component
  datasheets, 23 health plan SBCs, 20 annual reports and 50 safety data sheets. Safety data
  sheets are a new kind. Two blind passes labeled each field before any model output. No rule of
  0.10 came from this set.
- With `gpt-6.1-sol` at medium effort, the released one-pass extraction with its feedback loop
  (baseline, on the 0.10 core) misses 190 of the 305 stated values (62.30%), with 115 right
  values admitted and 2 escapes in 117 admits. The 0.10 extraction loop misses 208 of 305
  (68.20%), with 97 right values admitted, 118 right absences and 0 escapes. So the loop
  admits no wrong value, but it misses 18 more right values than the baseline. The silent misses
  are the same (48). The loop sends more right values to review (142 to 160).
- With `drop_rounded` on (#319), a replay of the loop's calls admits 99 right values with 0
  escapes and misses 206 of 305 (67.54%).
- The loop did not complete 15 of the 20 annual reports and 4 of the 18 datasheets. Each stopped
  at a harness limit, with no transport error, and its present fields count as misses. Its annual
  miss rate is 97.06%, against 73.53% for the baseline.
- The miss rate is above 60% for every arm, so 0.10 does not meet the goal on this set.

## 0.9.0 (2026-10-18)

Spec 0.9. Receipts name `"groundgate": "0.9"` and every digest uses the `groundgate/0.9:` prefix, so
all hashes differ from 0.8.0. 0.9 is about misses on the fields that an app asks for. I measured it
on a new set of 61 held-out documents, labeled blind before any model output. The miss rate is
still above 90%, so 0.9 does not meet that goal yet.

Breaking: two names change (#286).

- The reader is now `groundgate.read` (#289). `groundgate.extract.extract` is now
  `groundgate.read.read`, `ExtractError` is now `ReadError`, and the command `groundgate extract
  FILE` is now `groundgate read FILE`. The text does not change, so no published number changes.
- `groundgate.extract` is now the extraction loop (#281). `extract` takes a synchronous
  prompt-in, reply-out client. It builds bounded chunks and prompts, admits the candidates,
  repairs permitted evidence, and searches once for fields with no candidate. A repair can not
  change the field, unit, key, source or search region. The run record is a log of canonical JSON
  lines, each with the digest of the line before it, and `RunResult.read` replays a run with no
  client call. Limits on calls, prompt and reply size, candidates and admission history stop a
  run incomplete. The core stays dependency-free and makes no model call.

Spec 0.9 rules for table cells (#280):

- An explicit empty cell keeps its column. In `Cash\t\t$100` the blank first cell stays, so the
  value can not take the first year key.
- An ambiguous tab slot or a plain row can not supply a column key, and two blank lines keep a row
  away from an earlier header. A blank unit cell can not borrow a unit from an earlier column.
- A short table header uses its own row keys. A header with unknown, empty or decorated leading
  slots that would shift the column ordinals is refused.

The PDF reader (#279):

- A row in the top 36 points of the visible page is never a table row, and the walk above a table
  stops at it (#265). A running head with a page number or a year stays in ordinary text (#283).
- A blank cell keeps its column: a short row gets an empty slot for each missing cell (#266).
  Ambiguous geometry gives the plain row with no tabs, so the core sees no cell to cite.
- On the 23 held-out documents with blind layout labels (`bench/requested`), the annual reports
  keep 54 of 75 blank cells in their column and place 8 of 19 running heads right. The
  datasheets keep 25 of 105 blank cells and place 38 of 54 running heads right.

The measure (#269, #282, #294):

- `bench/requested` is a new set of 64 documents in three kinds: 20 component datasheets, 20
  health plan SBCs and 21 annual reports in the held-out part, and 3 development documents. Each
  kind has one fixed field list. `bench/score.py --requested` writes hits, escapes, reviews, silent
  misses, the miss rate and the admitted error rate with its upper bounds.
- With `gpt-6.1-sol` at medium effort, the released one-pass extraction with its feedback loop
  (baseline, on the 0.9 core) misses 187 of the 196 stated values (95.41%), with 9 right values admitted and 1
  escape. The 0.9 extraction loop misses 180 of 196 (91.84%), with 16 right values admitted, 6
  right absences and 0 escapes. It halves the silent misses (118 to 61) and sends more right values
  to review (69 to 119). Most of the gain is in the SBCs.
- The loop did not complete 18 of the 21 annual reports. Each stopped at a harness limit, with no
  transport error, and its present fields count as misses.

## 0.8.0 (2026-10-11)

Spec 0.8. Receipts name `"groundgate": "0.8"` and every digest uses the `groundgate/0.8:` prefix, so
all hashes differ from 0.7.0. 0.8 is about yield: more right values admitted, with no more escapes.
I measured each change on documents that it did not come from.

- The PDF extract writes a table as rows, with a tab between two cells, as the HTML path writes
  table cells (#230). Before, pdfminer gave each column of a table as its own text box, and the
  extract wrote the table column by column. I measured it on the 20 agency financial reports of
  `bench/afr` (`bench/afr/tabs`). With new runs on the new text under 0.8, `claude-haiku-5-5`
  admits 73 right values and 0 escapes (3 and 1 on the 0.7 text under 0.7), and `gpt-6-luna` 74
  and 0 (6 and 0). Two stronger models at high effort admit 82 (`claude-sonnet-5-5`) and 67
  (`gpt-6.1-sol`) right values with 0 escapes. The rules #249 and #250 came from this set, so
  these numbers include their effect on the documents they came from (#263). Two limits stay: a running head far above a table
  can join it as a column heading (#246), and a blank cell gets no empty cell, so the numbers
  after it move one column left (#247).
- A scale item that passes scales the value (#242). With a scale item that holds a scale word, a
  token with no scale word of its own matches only its value times the factor, and its negative.
  The number as written is no longer a derived value. The rule came from the escapes of the Haiku
  replay on the #230 text. Vector 26 pins it. On the new set `bench/acfr` (10 state ACFRs), it
  changes none of the 74 proposals.
- A value quote takes the first occurrence where the field item passes, and a form of the field's
  unit at a unit place of the value counts as the unit when the field item passes (#249). Both
  rules come from the diagnosis of #239. Vector 27 pins them. On the new set `bench/acfr2` (10
  more state ACFRs), `claude-haiku-5-5` goes from 5 to 7 right values admitted and `gpt-6-luna`
  stays at 2, with 0 escapes.
- A key in the title line reaches a table with one number column, across a label line (#250). No
  page break stands between them, and the value's line holds a tab before the value. Vector 28
  pins it. On `bench/acfr2` it changes no decision.
- A string value is at its first occurrence in its evidence span, not at the start of the span
  (#140). With a quote of two sentences, key scope read the first one. Vector 29 pins it. On the
  new set `bench/strings` (10 drug labels), 7 proposals have the case and the rule changes no
  decision: `claude-haiku-5-5` admits 14 right values and `gpt-6-luna` 10, with 0 escapes.
- `gg.extractor_schema` offers the evidence role `key` only on a field that has keys (#256). A key
  item on a field with no keys always fails. No decision changes, and a schema whose fields all
  have keys gives the same output as before. On `bench/acfr`, `claude-haiku-5-5` goes from 20 to
  29 right values admitted and `gpt-6-luna` from 0 to 12. On the documents of `bench/acfr2`,
  which #256 did not come from, they go from 10 to 23 and from 0 to 9. All four runs have 0
  escapes.

Five diagnoses changed no code:

- The cause of each field and key failure on `bench/afr` (`bench/afr/causes`, #239). It led to
  #249 and #250.
- The right values that the document states (#232). A second blind look changed 4 of the 21
  labels to wrong, so 17 values remain. No rule comes from them in 0.8, because they come from the
  v0.1 set and set 2.
- Why most `bench/acfr` proposals are not admitted (`bench/acfr/causes`, #244). The main cause is a
  key item on a field with no keys: 11 Haiku and 35 Luna proposals. It led to #256.
- Which rows the PDF extract puts in a table (`bench/pdfrows`, #246 and #247): 282 rows of 10 more
  state ACFRs, labeled blind. 19 of the 74 short rows have a blank cell before a number. 7 of the
  100 rows above a table are running heads, all in the top 0.027 of the page. A rule from either
  needs a new set.
- Cells with spaces in the column rule (#152). On the #230 text, no row label has only spaces
  before its number cells, so #152 is closed.

## 0.7.0 (2026-10-09)

Spec 0.7. Receipts name `"groundgate": "0.7"` and every digest uses the `groundgate/0.7:` prefix, so
all hashes differ from 0.6.1.

- A unit item must be at a unit place of the value (#164). A unit item that the unit at the number
  does not repeat passed when it came anywhere before the value, also from another row or column.
  Now it passes only on the value's line or before its brackets, in a caption line before the
  table, or in the value's column on an earlier line of the same table. A unit quote takes its
  last occurrence at a unit place. Vectors 25 and 25b pin the places. I measured the rule on a
  held-out set (`bench/afr`, #229): the principal statements of 20 FY2025 agency financial
  reports. Each extractor made 100 proposals, and the rule changes no outcome and no unit part.
  Under spec 0.6 and 0.7 alike, `claude-haiku-5-5` admits 3 right values and 1 escape, and
  `gpt-6-luna` admits 6 right values and 0 escapes.
- `groundgate schema check` prints a line for a field whose unit has no forms (#190).
- A schema integer bound outside ±(2^53-1) makes the schema invalid, with the field and the bound
  in the message (#192). `verify` checks a receipt for such an integer first, and names its path
  (#194).
- `gg.extractor_schema` has no `$schema` member, because the Claude CLI refuses a schema that names
  draft 2020-12 (#197).

Two measures changed no code:

- Outside knowledge (`bench/outside`, #132). Spec 0.6.1 still rejects 45 of the 229 items that were
  fixed before spec 0.5. A person labeled them: 1 is right from outside knowledge, 21 are right from
  the document, and 23 are wrong. A rule for outside evidence (#125) moved out of 0.7, and #232
  looks at the 21 values that the document states.
- Review answers against blind labels (`bench/status/review`, #176). On the 79 key items of the
  status calibration, all 79 answers on the review page match the blind labels. The same person
  gave both, so memory can explain the agreement. `groundgate-calibrate` still takes labels only
  from its blind label page, and #234 repeats the measure on items that the reviewer has not
  labeled.

## 0.6.1 (2026-10-09)

Spec 0.6, unchanged: receipts and digests are the same as in 0.6.0.

- `gg.feedback_message(decision, candidate, schema, text=None, references=None)` (#173) returns the
  text that tells the extractor what to change, or `None` when a new answer cannot change the
  decision. It holds the checks of the feedback how-to, which now calls it, and the five cases that
  the #163 review found.
- One feedback round on the held-out 10-K set (`bench/sec3`, #209). Each decision with a message
  goes back to the same model once, with the first prompt. `claude-haiku-5-5` goes from 15 to 35
  right values and `gpt-6-luna` from 27 to 45, with 0 escapes in both runs. 50 and 49 messages
  went to 12 and 15 documents. 78 and 66 decisions that were not admitted got no message, and 58
  and 51 of them have `KEY_NOT_AT_VALUE`. In most of these, the extractor cited a key item and the
  text puts another key at the value, so a person checks them.

## 0.6.0 (2026-10-08)

Spec 0.6. Receipts name `"groundgate": "0.6"` and every digest uses the `groundgate/0.6:` prefix, so
all hashes differ from 0.5.2. Each rule was measured alone on a held-out set (`bench/sec3`, #170,
#201): 20 10-K filings that no rule came from, and two extractors, `claude-haiku-5-5` and
`gpt-6-luna`, with `gg.extractor_schema(schema)` as their structured output. Under spec 0.5 they
admit 15 and 17 right values with 0 escapes. Every bench set that CI rescores in process gives the
same numbers.

- A unit item that repeats the unit passes (#145). When the field's unit is next to the number, a
  unit item that holds a form of it passes with no field item, even after the number. Alone, it
  admits 15 and 27 right values, with 0 escapes. The other part of #145, a scale quote in any case,
  admitted no more right values on either run, so it did not ship.
- `between` with up to six words before an `and` range (#159). In "between the ages of 18 and 65",
  65 now gets the `range` qualifier too. A word is a run of letters and combining marks. Alone, it
  costs 0 right values. One earlier vector changed: in `20-spec-text`, that 65 now goes to review
  with `QUALIFIED_VALUE`.
- A heading scale over a table (#162). "(in thousands)" on a line with no tab reaches the rows with
  tabs after it. A value there that is the number as written, with no scale item, goes to review
  with `PART_MISSING` and `scale` in `missing`. A field with the unit `%`, a number with its own
  scale word, and a table with spaces between its cells are not reached. Alone, it costs 0 right
  values. The rows are read once for each text, so a long table or a wide row stays linear.
- A field can have a `description` (#171): a non-blank string that changes no decision. It is part
  of the schema digest, and `gg.extractor_schema` puts it in the field's candidate shape.
- `groundgate schema check` now says that a unit item on a field with no `aliases` passes only for
  a unit next to the number.
- `bench/sec3`: the held-out set, the runs script and the measure, which decides each 0.6 rule
  alone. Spec 0.5 is decided on the 0.5.1 wheel.
- The conformance suite has 51 vectors and 38 invalid packets.
- Known gaps, for 0.7: a unit item can still cite a unit from another row (#164). A table with
  spaces between its cells gets no column rule and no heading scale (#152). The Claude CLI refuses
  the `$schema` member of `gg.extractor_schema` (#197). From 0.5.2: #190, #192 and #194.

## 0.5.2 (2026-10-08)

Spec 0.5, unchanged: every decision and receipt is the same as in 0.5.1.

- `groundgate schema check SCHEMA` (#168) prints each setting of a valid schema that makes a check
  fail every time, or pass for the wrong key or field: a `unit` or `keys` with no `aliases`, a key
  in an alias of its field, an alias on two fields or in a longer alias of another field, and a
  `minimum` above the `maximum`. It exits 1 on a finding, 0 on none and 2 on an invalid schema, so
  CI can run it. `admit` does not run it.
- `groundgate admit --docs D --candidates C --schema S --out R` (#169) decides a folder of
  documents. It writes each receipt and `summary.json`, with the outcomes and codes for each
  document and in total, and prints the totals. In Python, a loop over `gg.admit` does the same.
- A JSON integer outside [-(2^53-1), 2^53-1] in the candidates, references, judgments, policy or
  document id is now a `PacketError` that names the path of the value (#143). Before, the digest
  raised `ValueError` and no candidate got a decision.
- Known gaps, for 0.7: such an integer as a schema bound (#192) or in a receipt that `verify` reads
  (#194) still raises `ValueError`, and `schema check` does not yet find a unit code with no forms
  (#190).

## 0.5.1 (2026-10-08)

Spec 0.5, unchanged: every decision and receipt is the same as in 0.5.0.

- `gg.extractor_schema(schema)` and `groundgate schema`: a JSON Schema for a model's structured
  output, built from your schema (#148). Each field has its own candidate shape, with its unit and
  keys as constants, and items are quotes. It uses only the subset of JSON Schema that the strict
  structured-output modes take. Every candidate that it accepts passes steps 1, 2, 6 and 7.
- The guide has the instructions that go with it, and an example from a made-up 10-K table.
- Docs (#156, #161): a guide to writing a schema (`docs/schema.md`), five how-to guides
  (`docs/howto/`: your own model, feedback to the extractor, financial tables, outside sources, and
  review and receipts), and a map of the docs (`docs/README.md`). `tests/test_docs.py` runs every
  example on these pages.
- SPEC text (#158): the SPEC now states what the code and the vectors decide in 9 places, and
  makes 6 rules that could be read two ways exact, with no decision change. Vectors `20-spec-text` and `20b-spec-text-outside` reach each case, so there
  are 47 vectors.
- Known gap, for 0.6 (#162): in a table "(in thousands)", a value given unscaled with no scale
  item is admitted.

## 0.5.0 (2026-10-07)

Spec 0.5. Receipts name `"groundgate": "0.5"` and every digest uses the `groundgate/0.5:` prefix, so
all hashes differ from 0.4.0. One evidence object still works, as a list with one item. Every bench
set that CI rescores in process gives the same numbers. One earlier vector changed: in
`15-combined`, a value with no unit next to its number now goes to review with `PART_MISSING`,
where 0.4 rejected it with `UNIT_NOT_IN_EVIDENCE`.

- The evidence list (#141). `evidence` is a list of items, and each item names its source and its
  role. [docs/adr/0001-admit-by-policy.md](docs/adr/0001-admit-by-policy.md) records the decision,
  and [CONTEXT.md](CONTEXT.md) defines the terms.
  - Sources: `document` (the default), `reference` (text that the app supplies, by `ref`),
    `external` (a URL with the quote from it) and `knowledge` (the extractor's own statement).
  - Roles: `value` (the default), `sign`, `scale`, `unit`, `field` and `key`. Each role has its
    own check and its own reject code, such as `SCALE_CITATION_INVALID`.
  - A quote without offsets is found in its text. `QUOTE_NOT_FOUND` rejects a quote that is not
    there.
  - A cited sign or scale derives the value from the number (`VALUE_DERIVED`): "(1,234)" with a
    sign item is -1234, and "1,234" with "in thousands" is 1234000.
  - A part that the value needs and no item supports adds `PART_MISSING`, and the decision lists
    it in `missing`. The value goes to review, not to rejection.
  - A key item can put the key at the value in a table column (`KEY_CITED`). A field item is
    checked against the field's new `aliases`.
- Outside evidence. When the value has no value item in the document or a reference, the new
  `policy.sources` decides. An external URL on the allow-list, `"*"` or `"document-domain"`
  admits with `ADMITTED_BY_POLICY`. Other external quotes and knowledge go to review
  (`EVIDENCE_QUOTED`, `EVIDENCE_STATED`) or are rejected (`SOURCE_REJECTED`). The defaults are
  review.
- The receipt names the document source and the SHA-256 of each reference. Each decision lists
  its source and its checked parts. `admit`, `verify` and the CLI take `references` and
  `document_source`. The HTML report shows each part.
- The LangExtract adapter maps the attributes `sign_text`, `scale_text`, `unit_text`,
  `field_text` and `key_text` to role items, and `source_url` and `knowledge` to outside items.
- `gg.candidate_schema()` and `candidate.schema.json`: a JSON Schema for one candidate, for an
  extractor's output format (#147). Every candidate in the vectors that step 1 accepts passes it.
- 45 vectors and 35 invalid packets.
- The measure (#144, `bench/evidence/results.json`). On 20 new 10-K filings, spec 0.5 admits 26
  right values with 0 escapes, and spec 0.4 admits 23 with 1 escape. On the IRS filing-status
  set, both admit 28 right values with 0 escapes. Without the unit check, spec 0.5 admits 33 on
  the 10-K set. That rule and the case of scale quotes are open for 0.6 (#145).
- Not in 0.5. Keyed claims (#129) gave way to the key role of the evidence list. The label-line
  rule (#86) let a wrong key reach 2 more amounts on the status set, so it does not ship.

## 0.4.0 (2026-10-06)

Spec 0.4. Receipts name `"groundgate": "0.4"` and every digest uses the `groundgate/0.4:` prefix, so all
hashes differ from 0.3.0. With no `judge` in the policy, every decision is the 0.3 decision: all
earlier vectors and every bench set rescore unchanged.

- Recorded judgments (#116). A packet can carry `judgments`: answers that a judge gave about one
  candidate, recorded before the decision. The policy's new `judge` block names the one judge and
  model version whose answers apply, and their thresholds. groundgate never calls the judge.
  - `key`: on a candidate flagged `KEY_NOT_AT_VALUE`, the candidate's key at or above
    `clear.KEY_NOT_AT_VALUE` removes the flag and records `MODEL_CLEARED`; another key or none at
    that probability adds `MODEL_DOUBT`.
  - `field_match`: a probability below `doubt.field_match` adds `MODEL_DOUBT`.
  - A judgment never overturns a rejection and never admits a candidate with another flag. The
    receipt lists each judgment that applied, and `verify` takes the same judgments.
  - Vectors `18-judgments-key`, `18b-judgments-field`, `18c-judgments-both`, and 8 invalid
    packets.
- The judge block is experimental. Its one measure on real extractor output is the key clear on
  10-K filings (`bench/sec/results.json`, #120): of 51 right `KEY_NOT_AT_VALUE` flags on the test
  part, the built-in judge at 0.5 cleared 34 with 0 escapes, and 0.5 is also the threshold that
  the FDA labels gave (#100). The test part held only 2 wrong flags, so the escape side rests on
  little data. The field doubt caught no wrong value on the same filings. groundgate ships no
  thresholds: a threshold belongs to one model and one kind of document.
- `groundgate-calibrate` (#112, #115, #119) is a separate package in `calibrate/`. It measures a
  judge's thresholds on your own documents, writes the policy's `judge` block, and writes the
  recorded judgments for production. One judge is built in at this time. Other judges come in as
  plug-ins (entry point group `groundgate.judges`, #124). It is not on PyPI yet (#122).

## 0.3.0 (2026-10-05)

Spec 0.3. Receipts name `"groundgate": "0.3"` and every digest uses the `groundgate/0.3:` prefix,
so all hashes differ from 0.2.0. Each rule that changes how real text reads was measured on a new
set of documents that no rule was written from, labeled blind before scoring: the pattern, dots,
caps, India, keys and tables sets in `bench/`. The digit rule (#94) takes values away only, and
every set rescores unchanged under it. Every number below comes from the `results.json` of its
set.

- Set 2 is rescored on the released 0.2.0 wheel, the way the v0.1 set is rescored on 0.1.0, so
  its published numbers stay spec 0.2's.
- Changes (#51): a change word may stand up to six words before `from`, and every form of it
  counts. "reducing the annual fee from $1,200 to $950" and "the limit increases from $70,000 to
  $72,000" are now changes, so the new value is no longer flagged as a range end. The words
  between must start with a determiner and hold no digit, punctuation, preposition or range word,
  so "increased body weight from 20 to 40 kg" stays a range. Vector `07e-change-at-a-distance`.
- Sentence ends (#63): for the qualifier window, the dot of a listed abbreviation such as `Rs.`,
  `approx.`, `p.m.` or `U.S.` no longer ends a sentence when a lowercase letter, a digit or a
  currency sign follows. "up to Rs. 50,000" is now qualified, and in "from 6 p.m. to 8 p.m." 8 is a
  range end. A wider qualifier window can only add a flag. Key scope and the unit search still end
  at every such dot, so a join never lets a key or unit of one sentence reach a value in the next.
  `approx` joins the `approx` qualifiers, so "approx. 5 mg" is flagged. Vector
  `07f-abbreviation-dots`. Measured on 116 abbreviation dots in documents no rule was written from
  (`bench/dots`): of the 107 where the sentence goes on, spec 0.2 cuts all 107 and 0.3, with the
  #77 rule below, cuts 10. 0.3 joins none of the 9 real sentence ends.
- Sentence ends (#77): for the qualifier window, the dot of `U.S.` no longer ends a sentence, and
  the dot of `No.` or `Nos.` no longer ends one before a code such as `DEA-1086`. A blank line
  still ends the sentence. Vector `07g-us-and-number-dots`, and `07f-abbreviation-dots` a5 is now
  qualified. Measured on 105 such dots in documents no rule was written from (`bench/caps`): of
  the 102 where the sentence goes on, 0.3 before this rule cut all 102 and now cuts 3, and 0.3
  joins none of the 3 real sentence ends.
- Blank lines (#63): a blank line may hold a carriage return, so `\r\n\r\n` ends a sentence
  too.
- Keys (#52): when a value's sentence mentions no key, the key of the nearest earlier mention no
  longer reaches it past a label line: a short line of its own between blank lines, such as
  "Treatment of DVT and PE:" or "Adults". The value is at no key, so a keyed candidate goes to
  review. A heading that is a key mention still reaches past its blank line. Vector
  `17c-label-lines`. Measured on 100 doses in 17 FDA labels no rule was written from
  (`bench/keys`), 93 of them labeled: the rule stops a wrong key at as many doses as it sends a
  right key to review. Half of the right keys it loses are a bullet on a line of its own (#86).
  With the table rule below, a wrong key reaches 4 of those doses, down from 28 with spec 0.2, and
  every right key reaches 38, down from 58.
- Keys (#87): a sentence with 3 or more line breaks that mentions 2 or more keys is a table
  sentence. A value in it is at the keys mentioned on its own line, or at no key when the line
  mentions none, so a key swapped within a flattened table goes to review. Before, every value
  in such a table was at every key it mentioned. Vector `17d-table-sentences`, and in
  `17b-keyed-tables` 40 mg on the hypertension row is no longer at heart failure. Measured on all 62
  doses in such tables in the FDA labels of the Part D ranking that no rule was written from
  (`bench/tables`): a wrong key reaches 0 of them, down from 60 with spec 0.2, and every right key
  reaches 3, down from 55. In these tables a value's line rarely names its condition, so the right
  keys go to review with the wrong ones.
- Digits (#94): in the number rules a digit is an ASCII digit, 0 to 9. Python's `\d` matched
  every Unicode digit, so `२०००` was read as 2000, and an implementation in a language whose `\d`
  is ASCII decided the same document differently. A number in other digits now has no token, nor
  do ASCII digits next to it, and a candidate value in them is invalid. Where a digit only stops a
  reading or adds a flag, as in a per-unit, any Unicode digit still counts, so other digits can
  block a value but never make one. Vector `03c-ascii-digits`. The 322 benchmark documents
  hold no other digits, so every set rescores unchanged.
- Numbers (#59): a number grouped the Indian way, the last three digits and then pairs, has its
  value: `2,00,000` is 200000 and `1,00,00,000` is 10000000, in the document and in a candidate's
  `value`. A mix of the two groupings, such as `1,23,456,789`, still has none. Vector
  `03b-indian-grouping`. Measured on the India set (#76): 101 tokens with a comma in 41 SEBI
  circulars, labeled before scoring. Spec 0.2 rejects 14 of the 88 tokens that are one number,
  and spec 0.3 rejects 0. Both specs give a value to 1 of the 13 tokens that are not one
  number, the same token.

## 0.2.0 (2026-10-03)

Spec 0.2. Receipts name `"groundgate": "0.2"` and every digest uses the `groundgate/0.2:`
prefix, so all hashes differ from 0.1.0. The rules came from the v0.1 escapes, so they were
measured on a second set of 101 documents picked before anyone read them (`bench/set2`). Pooled
over 14 runs on the 74 documents checked in full, wrong extractions admitted without review fell
from 30.7% (253/823) under spec 0.1 to 8.8% (72/823), correct extractions rejected from 11.3%
(690/6080) to 0.5% (28/6080), and extractions sent to a person rose from 28.2% (1950/6903) to
39.6% (2730/6903).

- `verify` reports a receipt decided under another spec version as one problem, instead of a
  list of hash mismatches.
- Qualifiers (#5): where two overlap, only the longer applies, so "no more than" is `le` and no
  longer also `gt`. In 0.1 it flagged `le` fields on the spec's own `le` phrase. A negation
  directly before a `gt`, `lt`, `ge` or `le` qualifier inverts it: "must not be more than" and
  "may not exceed" are `le`, "cannot be less than" is `ge`. `exceed` joins `gt`, so an `eq` field
  is now flagged on "do not exceed". Vector `07b-negated-qualifiers`.
- Ranges (#14): one unit or scale word between the first number and `to`, `through`, `thru` or
  `and` no longer hides the upper end. In 0.1, "30 mg to 45 mg" flagged 30 as a range but
  admitted 45. Vector `07c-range-unit-words`.
- Changes (#4): after a change word such as "increased" or "reduced", "from X to Y" is a change.
  Y is the new value and no longer flagged as a range end; X keeps the range flag, so a field
  that takes the old value still goes to review. "run from 7 to 8 hours" is still a range.
  Vector `07d-change-not-range`.
- Scale words (#6): a number followed by a scale word also has its scaled value, so 1000000
  matches "$1 million" and is admitted with no flag. In 0.1 it was rejected. A candidate that
  gives the written value (1) keeps `SCALE_WORD`. Vector `08b-scaled-values`.
- Per-units (#3): the first suffix after a number decides its unit, and a suffix followed by a
  body-size or volume denominator (`/kg`, `/m2`, `per kilogram`, `/5 mL`) is not that unit. In
  0.1, "1.6 mcg/kg/day" passed as 1.6 mcg, and "10 mg/kg (maximum 500 mg)" passed as 10 mg
  through the later "500 mg". "200 mg/day" is still mg. A weight-based dose needs its own unit
  code, such as `mg/kg`. Vector `04b-per-units`.
- First unit (#26): the first suffix of any unit in the table, built-in or the schema's, decides
  a number's unit. In 0.1, "10 mcg (maximum 500 mg)" passed as 10 mg, because the `mg` of 500
  was within 24 code points, and "2 L in 4 hours" passed as 2 hours. "25 or 50 mg" still gives 25
  its mg. Vector `04c-first-unit`.
- Keyed fields (#2): a field can list `keys`, the conditions its values belong to (such as a
  drug's indications), and each candidate names one as `key`. A missing or unknown key rejects
  `KEY_INVALID`, a new step 7, so evidence checks are now steps 8 to 11. A key is at a value when
  the value's sentence mentions it, or, when the sentence mentions none, when it is the nearest
  key mentioned before the value, such as a heading. Otherwise the new flag `KEY_NOT_AT_VALUE`
  applies. `CONFLICTING_CANDIDATES` works per field and key, decisions echo the `key`, and the
  LangExtract adapter passes a `key` attribute through. In 0.1, a dose that differs by
  indication was one field, where the doses conflicted, or one field per indication, where
  nothing checked the indication. Vectors `17-keyed-fields` and `17b-keyed-tables`.
- `extract` (#30): the same PDF always gives the same text. pdfminer broke ties between equally
  distant text boxes by memory address, so a chart on one IRS page came out in two orders. All 90
  PDF texts in both benchmark sets are unchanged.
- A second benchmark set (#1): 101 public-domain FDA labels, NTSB reports, IRS publications and
  Federal Register rules, picked by rules frozen before anyone read them, with person-checked
  gold and the same seven models. `bench/score.py --set bench/set2` decides every candidate under
  spec 0.2 and, through `bench/decide.py`, under the released 0.1.0 wheel, side by side. Tables
  and every escape are in `bench/set2/RESULTS.md`.

## 0.1.0 (2026-09-29)

First release. Implements spec v0.1.

- `admit` and `verify`: deterministic admission with ten rejection codes, five flags, required
  field coverage and re-anchoring, and receipts hashed over RFC 8785 canonical JSON.
- `groundgate extract`: PDF (with `[pdf]`), HTML, XML and text to NFC text, with page and word
  boxes for PDFs. Text a reader can't see is dropped, and superscripts are marked.
- A LangExtract adapter that checks each extraction's value and unit at the place LangExtract
  aligned it.
- `groundgate report`: a self-contained HTML review page that re-derives the receipt before it
  renders.
- 16 conformance vectors and 6 invalid packets, language-neutral, so another implementation can
  prove it agrees.
- A benchmark on 30 public-domain FDA, NTSB and IRS documents with person-checked gold and seven
  models: [bench/RESULTS.md](https://github.com/mohanraj00/groundgate/blob/main/bench/RESULTS.md).
