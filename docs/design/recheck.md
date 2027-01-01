# The recheck: admitted facts on a new capture

Status: written before the code (#874). The format is `recheck@1`. The recheck changes no
decision and no receipt, so the spec version stays 1.0.

## 1. The answers in short

| Question | My answer | Section |
|---|---|---|
| What it is | A report on each admitted fact of an old packet, from a normal admission of the same candidates on a new reading | 2 |
| What it needs | The old packet in the store, the pin of the new capture, the reading of the new capture, and new judgments if a decision needs one | 2 |
| Where an old quote goes | To its one place in the new text, by the context rule. An old offset never goes into the new packet. | 3 |
| The old judgments | They stay with the old text. Each new judgment names the new text and the new candidate. | 4 |
| The outcomes | `not_checked`, `lost`, `ambiguous`, `changed_decision`, `moved`, `same`. The first one that applies. | 5 |
| The same place | The same page, the same headings, and the same place in the sentence or in the table row | 6 |
| A new reader version | `drift` checks it on the old source first. The recheck refuses a new source with another reader. | 9 |

## 2. The call

`groundgate.store.recheck.recheck(store, packet, reading, pin, judgments=())` and
`groundgate recheck --store DIR PACKET READING --pin FILE` do the same steps:

1. Load the old packet, and verify its receipt.
2. Compare the new reading with the new capture.
3. Make a new candidate from each old candidate (section 3).
4. Run `admit_packet` on the new text, with the old schema, policy, references and packs.
5. Give each old admitted fact one outcome (section 5).

The new packet gets these inputs from the new capture: the text, the pin, the URL of the pin as
the document source, the places of the layout, the completeness, and the doubt and the outline of
the document model. The new packet is a normal packet. `verify`, `export` and `report` read it.

groundgate does not fetch the source. A fetch tool gives the bytes, and the pin says where they
came from (SPEC §4.14).

Steps 1 and 2 can stop the call before the admission. Then each fact is `not_checked`, the new
packet is null, and `reason` gives the cause:

| `reason` | Cause |
|---|---|
| `spec_version` | The old receipt is of another spec version. |
| `profile` | The old receipt names a profile. A packet in a store holds the schema, the policy and the packs, and not the profile, so the recheck cannot derive that receipt. |
| `old_packet` | An input of the old packet is not in the store, or the receipt does not match its inputs. |
| `capture` | The source of the new reading is not in the store, or its digest is not the `source_sha256` of the pin. |
| `reader` | The source of the new reading has other bytes than the source of the old one, and another reader read it (section 9). |
| `reading_not_complete` | The reading has a completeness other than `complete`, or none, or it is of a selection of pages. |
| `no_document_model` | The reading has no document model, and the admission needs it: the old packet has an outline, or OCR read words of the new text, so the doubt is not known. |

An error in the old receipt object, in the reading object or in the form of the pin or of a
judgment is an error of the call, and there is no report.

## 3. The place of an old quote

The **old place** of the value item is the evidence span of the old decision, so it is also known
for a quote with no offsets and after a re-anchored span. The old place of a role item is its
offsets. The **quote** is the `text` of the item, or the old text at its offsets. A match is a
match of SPEC §4.6: each whitespace run matches any whitespace run. The `text` can join a word that
the old text breaks at a line end. If such a quote has no match, the old text at its place is the
quote.

**The search region** goes first. The whole document stays the whole document. For another
region, the start is at the first lines of the region, and the end is at the last lines. I take
the smallest number of lines, from 1 to 8, that the old text holds one time. If the new text holds
them one time too, that is the new start or the new end. If one of the two has no new place, or
the end is not after the start, the region has no place. The fact is then `not_checked` with the
reason `search_region`. Its candidate still goes into the new packet, with no region, because
another candidate can be in conflict with it.

**The context rule** then gives the new place of a quote in the region:

1. No match: the quote has no place.
2. One match: that match.
3. Two or more matches: I look for a window of old lines that holds the quote. The windows are, in
   order, the line of the quote; the line with the 1, 2 and 3 lines before it; the line with the
   1, 2 and 3 lines after it. The first window that the old text and the new region each hold
   exactly one time gives the place: the same match of the quote in the window.
4. If no window does that, the gate decides. I decide the candidate at each match, up to 200, as a
   probe. A match passes when the probe is not rejected and gets no flag of its own. Flags of a
   group of candidates (`CONFLICTING_CANDIDATES`, `NOT_CORROBORATED`, `OTHER_SPAN`,
   `RELATION_FAILED` and `RECORD_NOT_ADMITTED`) do not count. If one match passes, that is the
   place. Otherwise, the quote has no one place.

Rule 4 is for a value item only. An item with a place gets its new offsets. An item with no one
place goes into the new packet as a quote with no offsets, and the admission finds it by its own
rule (SPEC §4.6). An item of a reference does not change, because the new packet has the same
references. A role item that had no offsets stays a quote.

## 4. Judgments

A recorded judgment is an answer about one candidate in one text. So the recheck does not use
the judgments of the old packet. A new judgment has the form

```json
{"document_sha256": "sha256:...", "candidate_sha256": "sha256:...",
 "judgment": {"candidate_id": "c1", "question": "key", "judge": {"id": "...", "digest": "..."},
              "answer": "2025", "p": 0.97}}
```

`document_sha256` is the digest of the new text, and `candidate_sha256` is the digest of the new
candidate. The report gives both, so the first call says which judgments are missing, and a second
call gives them. `candidate_id` and `candidate_sha256` must name the same candidate. A judgment with
another digest, or with the digest of another candidate, does not go into the new packet. The
report counts it in `judgments.unused`.

A fact **needs** a judgment when the policy has a judge, the new decision is not rejected, and one
of these is true:

- the old receipt lists a judgment that applied to its candidate, for each question that it lists;
- the new decision has `KEY_NOT_AT_VALUE`, and the policy has a threshold that can clear it.

If the new receipt lists no such judgment for the new candidate, the fact is `not_checked` with
the reason `judgment`.

## 5. The outcomes

The first rule that applies gives the outcome of a fact:

| Order | Outcome | Rule |
|---:|---|---|
| 1 | `not_checked` | One of the reasons of section 2 applies to the call, or `search_region` or `judgment` applies to the fact. |
| 2 | `lost` | The quote of the value item has no match in the new region. |
| 3 | `ambiguous` | The quote has two or more matches, and by rule 4 of section 3 two or more of them pass. |
| 4 | `changed_decision` | The new decision is not `admitted`, or it has another value. |
| 5 | `moved` | The same value is admitted at another place. |
| 6 | `same` | The same value is admitted at the same place. |

A quote with more than 200 matches and no window is `ambiguous` too.

A fact from a reference or from an outside source has no quote in the document. Rules 1, 4 and 6
give its outcome.

These outcomes are a report. They are not admission rules, and what a lost fact means is a
decision of the app. The report has only the old facts. A new sentence or a new table row of the
source is not in it, and the member `covers` says so: its value is `old_facts`.

## 6. The same place

The offsets of two texts are not comparable: one new word moves each offset after it. So a place
is an object with these members:

| Member | Value |
|---|---|
| `page` | The page of the first word of the value, from the layout of the reading. Null with no layout. |
| `headings` | The texts of the headings above the value, from the document model. Null with no model. |
| `row` | If the line of the value has a tab, the text of its first cell. Otherwise null. |
| `column` | If the line of the value has a tab, the number of tabs before the value. Otherwise null. |
| `line` | The text before the value in its line, or in its cell |
| `sentence` | The text before the value in its sentence (SPEC §4.2), at most the last 200 characters. Null in a table row. |

Each text is the text after whitespace normalisation. Two places are the same when all of these
are true:

- `row` and `column` are equal;
- `line` is equal, or `sentence` is equal and not null;
- `page` and `headings` are equal, or null in one of the two places.

`sentence` is there for a paragraph: another line break does not move its value. `line` is there
for a list with no sentence end, where the sentence of a value can start many lines before it.

So a paragraph that goes away moves no other fact, and a new first page moves each fact.

## 7. The report

```json
{"format": "recheck@1", "spec": "1.0", "covers": "old_facts",
 "old": {"packet": "sha256:...", "receipt_sha256": "sha256:...", "document_sha256": "sha256:...",
         "source_sha256": "sha256:...", "pin_sha256": null,
         "reader": {"name": "groundgate.read", "version": "1.6.0", "options": {"pages": null}}},
 "new": {"packet": "sha256:...", "receipt_sha256": "sha256:...", "document_sha256": "sha256:...",
         "source_sha256": "sha256:...", "pin_sha256": "sha256:...", "reading": "sha256:...",
         "reader": {"name": "groundgate.read", "version": "1.6.0", "options": {"pages": null}}},
 "judgments": {"used": 0, "unused": 0},
 "counts": {"not_checked": 0, "lost": 1, "ambiguous": 0, "changed_decision": 0, "moved": 0,
            "same": 0},
 "facts": [{"outcome": "lost", "reason": null, "candidate_id": "c1", "field": "late_fee",
            "key": null, "value": "2", "unit": "USD", "quote": "$2.00",
            "old": {"candidate_sha256": "sha256:...", "span": {"start": 10, "end": 15},
                    "locator": {"page": 3, "box": [7200, 41020, 11850, 42200]},
                    "place": {"page": 3, "headings": ["Late items"], "row": "Book",
                              "column": 1, "line": "", "sentence": null}},
            "new": {"candidate_sha256": "sha256:...", "outcome": "rejected",
                    "codes": ["QUOTE_NOT_FOUND"], "span": null, "locator": null,
                    "place": null}}]}
```

- `source_sha256` is the plain SHA-256 of the bytes of the capture. For the old capture it is the
  `source_sha256` of the old pin, or the digest of the stored source of the old reading, or null.
- `reader` is the reader of the reading, with its options. `old.reader` is null if the old packet
  names no reading, or if that reading is not in the store. A report of 1.6.0 or older has no
  `reader`.
- `facts` is in the order of the old receipt. `record` is a member of a fact of a member field,
  after `unit`, as in `facts@1`.
- `quote` is the old text at the old evidence span. `quote`, `old.span`, `old.locator` and
  `old.place` are null for a fact with no span in the document.
- `new` is null when there is no new packet. `new.document_sha256` is in the report also then, if
  the text of the reading is in the store.
- The same inputs give the same bytes. The report has no time and no path.

The command exits with 0 when each fact is `same` or `moved`, with 1 when a fact has another
outcome, and with 2 for an error of the call.

## 8. The differences from the issue

- "The profile is different" has no case of its own. The call takes no profile, and the new packet
  gets the schema, the policy and the packs of the old packet. An old receipt that names a profile
  gives the reason `profile`.
- "The admission does not select one" needed a rule, because the admission always takes the first
  passing match. Rule 4 of section 3 is that rule.

## 9. Another reader

A new reader version can give other text for the same bytes. If the source also changes, nobody can
tell if the reader or the source lost a quote (#882). So these are two steps, and each one changes
one thing:

1. `drift(store, packet)` and `groundgate drift --store DIR PACKET` read the stored source of the old
   packet again with the installed reader. The bytes are the same, so each difference comes from the
   reader.
2. `recheck` takes the new packet of step 1 and the new capture. The reader is the same, so each
   difference comes from the source.

**The refusal.** `recheck` gives `not_checked` with the reason `reader` when the two readings have
other source bytes and other readers. With the same bytes it continues, because the cause is then
known. It continues also when `old.reader` is null, because there is nothing to compare.

**What another reader is.** A reading records the name and the version of its reader, and its
options. The option of the Docling adapter has the digest of each model. Two readings have another
reader when one of these is different:

- the name or the version, without the marks `+tesseract` and `+open-table`;
- the version of tesseract, if OCR read a page of each one;
- an option other than `pages`.

The marks do not count because they come from the source: a new edition can have one scanned page more.
`pages` is a choice of the call.

A reading does not record the version of `pdfminer.six` or of another library. If you upgrade one and
not groundgate, `recheck` sees the same reader. Run `drift` after such an upgrade too. It does not use
the reading cache, so it always runs the installed reader.

**The steps of `drift`.** It reads the bytes of the old reading with the same pages and options. Then
it makes the report of section 7, with these differences:

- The new packet keeps the pin and the document source of the old packet.
- A reading that is not complete does not stop the call. If the old packet has no completeness, the
  new packet has none.
- If the text is the same, each candidate stays as it is, and the old judgments go into the new packet
  if the call gives none. They are answers about the same candidate in the same text.

`drift` runs only the reader of groundgate. For a reading of an adapter, read the source again with
that adapter and give the new reading to `recheck`.
