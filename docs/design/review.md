# Review: the step that collects a person's answers

Status: approved on 2026-10-20, issue #287. The formats of section 5 (#408), `review tasks`
(#409), `review resolve` (#410), `review serve` (#411) and the command `review measures` (#412)
are built. Calibrate labels through the review server (issue 6, #413) and `answer@2` are built.
The review API of section 14 (#649) is built.
The first measure of section 13, issue 5, waits for answers. This note changes no
decision. The review step keeps its data in the store of [store.md](store.md) (#288), so the two
notes go together. The last section lists the code issues.

## 1. The answers in short

| Question (#287) | My answer | Section |
|---|---|---|
| Where the step goes | After `admit`: `read -> extract -> admit -> review -> app`. `report` stays the read-only page. | 3 |
| How an answer reaches the app | Outside `admit`. An answer never changes the receipt and never enters `admit` as a judgment. A resolution with no model reads the receipt and the answers. | 2, 6 |
| How a correction is checked | It is a new candidate with a person as proposer. It goes through `admit` with the other candidates of the packet. | 6.2 |
| The formats | Four store kinds: `review-policy@1`, `task@1`, `answer@1` (and `answer@2`) and `resolution@1`. | 5 |
| `unsure` | It never settles a task. The task stays open for another reviewer. | 6.1 |
| Two reviewers who disagree | The slot is `disputed`, and the app gets no value. Only a reviewer that the review policy names as a lead settles it. | 6.1 |
| The six item kinds | One question template and one view for each. Format 1 builds number, text and long span. Model text has its input since 0.15 (#531). Closed set and structure wait for their inputs. | 7 |
| The UI | A local server, `groundgate review serve`, with the standard library only and no script from another host. | 8, 9 |
| Answers as labels | A review answer and an audit answer are not labels for a bound, because the person saw the proposed value (SPEC §4.18). A review answer counts for a measure only after #234 shows agreement for its kind. | 10 |

## 2. Three options

**A. Answers as recorded judgments.** SPEC §2.6 already lets a person be a judge, so the app
could send each answer back into `admit` as a judgment. But a judgment answers only the
questions `key` and `field_match`, with a probability, about a candidate in the packet. It
cannot choose between two values, correct a value or move a span. To widen it changes
decisions, so it is a new spec version. The receipt then also mixes the record of the gate with
the record of the person.

**B. A review layer outside `admit`.** The receipt stays the record of the gate. Tasks and
answers are new records beside it, and a resolution combines them with no model. A correction
is a candidate, so the gate still checks its span. This changes no decision and needs no spec
version.

**C. Formats only.** groundgate defines the formats and the resolution, and each app builds its
own page. This is less code. But most of the time goes into the page, and the bench label pages
show that small details change the answers (section 8). Nothing would measure the page.

I choose B. It keeps the property of C: the formats are public, and the groundgate page is one
client of them.

## 3. The step and what a user sees

The module is `groundgate.review`. It is outside `admit`, as `groundgate.extract` is. It calls
`admit`, and the core never imports it. It uses only the standard library.

```bash
groundgate review tasks    --store DIR PACKET            # write the tasks of one packet
groundgate review serve    --store DIR --reviewer ana    # answer them in the browser
groundgate review resolve  --store DIR PACKET --reviewer ana --reviewer ben
                                                         # write and print the resolution
groundgate review measures --store DIR                   # the measures of section 10
```

`PACKET` is the store key of one `admit` call (store.md §5). `review resolve` reads the answer
log of each `--reviewer`. The store interface cannot list logs, and a log file has the digest of
the name, not the name (store.md §6). The resolution names each log that it read. A user sees
this:

1. `review serve` prints `http://127.0.0.1:<port>/#<token>`. The user opens it.
2. The page shows one item. The source page with the value in a box is on the left. The
   question, the choices and the keys are on the right.
3. The user presses one key. The next item opens, and the page shows how many items are left.
4. To correct a value, the user selects it in the text. If the gate refuses the selection, the
   page shows the reason at once.
5. `review resolve` prints one line for each field: the final value, or the reason that there is
   none.

## 4. Terms

- A **slot** is one thing that a person decides: a field and a key, or one decision of a
  `multiple` field.
- A **task** asks about one slot. The **review policy** sets which slots get a task.
- An **answer** is what one reviewer gives for one task.
- The **resolution** gives the final state and value of each slot. The app reads it.
- An **audit** task asks about an admitted value that the review policy picked at random. The
  page does not show that the gate admitted it.
- A **lead** is a reviewer whose answer settles a dispute.

## 5. The formats

Each format is a store kind with a version. A new version is a new kind, so an old key never
gets a new meaning (store.md §4). Each format gets a JSON Schema in the package, as
`candidate.schema.json` does.

### 5.1 The review policy

```json
{"format": "review-policy@1",
 "audit": {"rate": "0.02", "seed": "2026-10-lease"},
 "agree": 1,
 "leads": ["ana"],
 "rejected": false}
```

- `audit.rate` is the share of admitted slots that get an audit task. `"0"` turns the audit off.
- A slot gets an audit task when the first 8 bytes of SHA-256 over `seed`, the packet key, the
  field and the key, as an integer divided by 2^64, are less than `rate`. The pick is a function
  of the policy, so it needs no log, and anyone can check it. Section 6.3, point 2, gives the
  exact bytes and the comparison.
- `agree` is how many reviewers must agree before a slot resolves. The default is 1.
- `leads` names the reviewers who can settle a dispute. The default is none.
- `rejected: true` also makes a task for a slot whose decisions are all rejected. The default
  is false.

### 5.2 The task

`review tasks` makes a task for each slot that one of these rules selects:

1. A slot with a `needs_verification` decision. Its choices are each decision of the slot that
   passed, in decision order. A rejected decision of the slot shows as another reading, with no
   choice key.
2. A coverage entry `REQUIRED_FIELD_MISSING`. The task has no choice.
3. An audit pick: a slot with exactly one passed decision, and that decision is admitted. A
   closed set field with one option gets no audit task (section 7, #769).
4. With `rejected: true`, a slot whose decisions are all rejected.

```json
{"format": "task@1",
 "packet": "sha256:...",
 "slot": {"field": "total_revenue", "key": "2025", "decisions": [3, 7]},
 "item": "number", "mode": "review", "template": "number@1",
 "question": "Which amount is total revenue for 2025?",
 "parts": ["amount", "scale", "sign", "unit", "field", "key"],
 "codes": ["CONFLICTING_CANDIDATES"],
 "choices": [{"decision": 3, "value": "4200000", "unit": "USD", "shown": "$4,200,000 (written 4,200, in thousands)",
              "evidence": {"start": 18120, "end": 18125}},
             {"decision": 7, "value": "4200", "unit": "USD", "shown": "$4,200",
              "evidence": {"start": 18120, "end": 18125}}],
 "places": [{"start": 18120, "end": 18125, "page": 41, "box": [72.0, 310.5, 101.2, 321.0]}]}
```

- `mode` is `review` or `audit`.
- With one choice, the question names that value: "Is total revenue for 2025 $4,200,000
  (written 4,200, in thousands)?"
- `template` names the question template and its version. If a bad question gives bad answers,
  a later analysis finds every answer to that template (#287, rule 3).
- `parts` lists each part that the person checks. The question names each of them (section 8).
  The core has no period, so the period comes from the field name, its description or its key.
- A task holds offsets, pages and boxes. It holds no document text other than the values that its
  question and choices quote. The page reads the text from the store. Thus `forget` can remove
  the text and keep the tasks, and `forget --all` also removes the values (store.md §8).
- The task names no review policy. The same packet always gives the same task bytes for a slot,
  so a task always has the same key, and a new policy keeps the answers (section 6.3, point 1).
- `slot.decisions` lists each decision of the slot, passed or rejected, in receipt order. The
  page reads a rejected decision from the receipt.

### 5.3 The answer

An answer is one record of an answer log (store.md §6). Each reviewer writes a separate log for
each packet.

```json
{"format": "answer@1", "task": "sha256:...", "reviewer": "ana",
 "verdict": "correct",
 "decision": null,
 "candidate": {"id": "review-1", "field": "total_revenue", "key": "2025", "value": "4200000",
               "unit": "USD", "proposer": "person:ana",
               "evidence": [{"start": 18120, "end": 18125},
                            {"role": "scale", "start": 17002, "end": 17025}]},
 "codes_kept": [],
 "statements": null, "nodes": null,
 "reason_seen": false, "keys": 3, "ms": 8400, "time": "2026-10-20T10:31:07Z"}
```

| Verdict | Means | Needs |
|---|---|---|
| `confirm` | The only choice is right. | nothing |
| `choose` | This choice is right. | `decision` |
| `correct` | No choice is right. The right value is at the selected span. | `candidate` |
| `adjust_span` | The value is right, but its span starts or ends at another place. | `candidate` |
| `not_in_document` | The document does not give this field. | nothing |
| `unsure` | The person cannot tell. | nothing |
| `wrong` | The shown value is not this field, and the person gives no other value. `answer@2` only. | nothing |

- `candidate` is a normal candidate (SPEC §2.5). The checks ignore `proposer`, but the candidate
  digest covers it.
- `codes_kept` lists each code of a correction that the person saw and kept (section 6.2).
- `statements` is for a model text task (section 7): one verdict for each statement, in the
  order of the statements. Such an answer has the verdict `confirm`. In each other answer,
  `statements` is null. `nodes` is for structure, and it is null.
- `reason_seen`, `keys`, `ms` and `time` are for the measures. The resolution never reads them.
- `failure` is the cause of a wrong value (#881). It is optional, and a writer can leave it out.
  The resolution never reads it, and `groundgate report --store` counts it.

| `failure` | The cause |
|---|---|
| `character` | The reading has a wrong character. |
| `table_structure` | The reading puts a cell in the wrong row, column or heading. |
| `reading_order` | The reading has the text in the wrong order. |
| `missing_region` | The reading does not have a part of the page. |
| `hidden_text` | The reading has text that a person cannot see. |
| `place` | The value is right, and its place is wrong. |
| `extractor` | The reading is right, and the extractor gave a wrong value. |

Only `choose`, `correct`, `adjust_span`, `not_in_document` and `wrong` take a cause, because
`confirm` and `unsure` change no value. A label takes none: its reviewer saw no value (§5.5), or
the question is about the field only (section 11).

`answer@2` is `answer@1` with the verdict `wrong` and the member `field_keys` (#406). A calibrate
label uses it (section 11). `field_keys` is the list of the keys of the field that the value
gives, each one time, for `confirm` on a calibrate key task. The list can be empty. In each other
answer, `field_keys` is null. The name is not `keys`, because `keys` already counts the keys
that the person pressed. A reader takes both formats, and `review serve` writes `answer@1` for
each answer that `answer@1` can hold.

### 5.4 The resolution

```json
{"format": "resolution@1", "packet": "sha256:...", "policy": "sha256:...",
 "answers": [{"reviewer": "ana", "head": "sha256:..."}],
 "slots": [{"field": "total_revenue", "key": "2025", "decisions": [3, 7], "status": "corrected",
            "value": "4200000", "unit": "USD", "evidence": {"start": 18120, "end": 18125},
            "receipt": "sha256:...", "task": "sha256:...", "statements": null, "nodes": null}]}
```

`answers` names the head of each answer log that the resolution read, in code point order of
the reviewer name. Thus the app can show which answers it used. `receipt` is the correction
receipt when the value comes from a correction. If not, it is the receipt of the packet. Slots
are in code point order of the field, then of the key with null first, then of the first
decision. `decisions` tells apart two slots of a `multiple` field. `statements` and `nodes` are
null in format 1 (section 7).

| Status | The app gets |
|---|---|
| `admitted` | The value of the gate. There is no task, or an audit agrees. |
| `confirmed`, `chosen`, `corrected` | The value of the person. |
| `not_in_document` | No value. The person says that the document does not give it. |
| `rejected` | No value. Each decision was rejected, and the policy makes no task. |
| `open` | No value. No answer settles the task yet. |
| `disputed` | No value. Two reviewers disagree. |

### 5.5 The label tasks of the blind audit

The blind audit of SPEC §4.18 picks whole documents, and each field and key of a picked
document gets an audit task. `groundgate calibrate audit tasks` writes these tasks to the
store as **label tasks**:

- A label task is a `task@1` with the mode `audit` and a slot with no decision. It has no
  choice, no code and no place. The item and the template come from the type of the field, and
  the question asks for the value, as for a required field with no decision.
- So a label task is the same for a field with an admitted value and a field with none. The
  existence of the task tells nothing of the decisions. An audit task of §5.1 is only for an
  admitted slot, so its existence tells the actor that the gate admitted a value.
- No other task has the mode `audit` and no decision. A label task is not the task of a slot,
  so §6.3 point 1 does not apply to it.
- The command needs the profile of the log entry. A packet does not name its profile, so the
  profile must decide the text and the candidates of the packet to the decisions of the packet
  receipt. The command refuses a packet with a review task in the store.
- A label task takes `correct`, `not_in_document` and `unsure`. Its answer is a label (§6.1
  rule 9). For a closed set field, `correct` names one option (§7, #696).
  `groundgate calibrate audit labels` maps the answers to `groundgate_audit_label` records, and `calibrate measure --audit` counts them (SPEC §4.18). The command makes the
  labels of the label tasks in `labels.jsonl` equal to the current answers. So a later
  `unsure` takes out the label of an earlier `correct`.
- The page leaves out the label tasks of a packet that has another task, and its start lines
  say so. The page has no blind group, and another task can show a value, such as the choices
  of a review task or an audit task. The review API keeps the label tasks, because its groups
  keep the blind tasks apart (§4.20). The rebuilt queue `views/review-queue.json` lists the
  tasks of the page, so it leaves out the same label tasks (#766).
- In the review API, a label task comes before the ordinary audit task of the same field and
  key in the order of the blind tasks (SPEC §4.20). An actor who got the ordinary audit task
  thus never gets the label task of the same field and key after it, and the label stays
  blind to the gate (#766).
- The schema of the packet must be the schema of the profile. The page and the API check a
  correction to a label task with the person's candidate only, as `audit labels` does.

The review API gives a label task as a blind task.

## 6. The resolution rules

### 6.1 Answers

The resolution is a pure function of the packet, the review policy, the tasks and the answer
logs. It reads no clock and calls no model. The same inputs give the same bytes.

1. The latest answer of each reviewer to a task counts. The log keeps the earlier answers.
2. `unsure` counts as no answer. The queue gives the task to another reviewer next.
3. `confirm` is the same as `choose` of the only choice. A task with two or more choices has no
   `confirm`.
4. Two answers agree when they have the same verdict and the same target. The target of
   `choose` is the decision. The target of `correct` and `adjust_span` is the canonical value,
   unit and key for a number, the start, the end and the option for a closed set (#696), and
   the start and end for other text. `not_in_document` has no target.
5. A slot resolves when at least `agree` reviewers give answers that agree, and no reviewer
   gives an answer that disagrees.
6. If two answers disagree, the slot is `disputed`. The latest answer of a lead settles a
   dispute alone. With two or more leads, their latest answers must agree with each other
   (section 6.3, point 4). With no lead, the slot stays `disputed`.
7. An audit answer that confirms the value keeps the slot `admitted`. A `correct` answer whose
   target is the target of the admitted decision also confirms it: a blind actor gives the
   same value with no view of it. Each other answer, except `unsure`, removes the admitted
   value. Rules 1 to 6 then apply to the answers of the slot.
8. `wrong` has no target, so it settles nothing. The slot stays `open` until another answer
   settles it. Under rule 7, `wrong` removes an admitted value.
9. An answer to a calibrate task or to a label task of the blind audit (§5.5) is a label, not a
   review answer. The resolution checks it against its task, and it settles no slot. It runs no
   correction, so it changes no receipt. The measures leave it out.

Under rule 7, the gate is wrong when one person says so. That is safe for the app, because it
gets no value until the answers settle. The measure counts an escape only when the slot then
resolves to another value or to `not_in_document`.

### 6.2 Corrections go through `admit`

A `correct` or `adjust_span` answer holds a candidate. The resolution runs `admit` one time for
each such answer, with:

- the text, schema, policy, references and packs of the packet;
- the candidates of the packet, without the candidates of the slot, and with the person's
  candidate;
- the judgments of the packet, without the judgments of the removed candidates. A judgment for
  a candidate that is not in the packet makes the packet invalid (SPEC §2.6).

The writer of the answer chooses the id of the person's candidate. It must differ from each
candidate id of the packet: if not, a judgment can apply to the wrong candidate, and the
decision of the person's candidate is not clear. A writer can take the first of `review-1`,
`review-2` and so on that no candidate of the packet has. The resolution stops on an id of the
packet, as section 6.3, point 5, says.

The other candidates stay, so a relation (SPEC §3.4) checks the person's value against the
other fields. The resolution takes from this correction receipt only the decision of the
person's candidate, and it keeps the receipt in the store.

1. If that decision is `admitted`, the correction counts.
2. If it is `needs_verification`, the correction counts only when `codes_kept` holds each of its
   codes. Before the person keeps a code, the page shows it in plain words from
   `codes.DESCRIPTIONS`.
3. If it is `rejected`, the correction never counts. The page shows the code at once, and the
   person selects again.

Rule 2 finds a typing error. If the person types 4,200 for a value under "in thousands", the
gate flags `SCALE_WORD`, and the person must keep that code with one more key. If the gate gives
`PART_MISSING`, the page asks the person to select the part, for example the scale line, and it
adds the part as a role item.

The server runs the same `admit` call when the person answers, so the page shows the outcome at
once. The resolution runs it again and does not trust the server.

### 6.3 Points that the cases settle

The note review (#397) left open points, and the cases of #408 need an answer for each. The
cases under `tests/review/cases/` name these points as rules `6.3.1` to `6.3.9`.

1. **A policy change keeps the answers.** A task names no review policy. Each slot has at most
   one task, and the receipt sets its mode: `audit` for a slot with one passed decision that is
   admitted, and `review` for each other slot. An answer counts when its task is the task of a
   slot of the packet, also when the current policy does not make that task. The policy sets
   which tasks the queue shows, and `agree` and `leads`. Thus a new lead or a new audit rate
   never removes an answer.
2. **The audit pick.** H is the first 8 bytes, big-endian, of SHA-256 over the ASCII bytes
   `groundgate-audit/1:` and then the UTF-8 canonical JSON (RFC 8785) of the list
   `[seed, packet key, field, key, decision]`. `key` is null for a field without keys.
   `decision` is the receipt index of the decision for a `multiple` field, and null for other
   fields. JSON quotes each string, so two different lists never give the same bytes. `rate` is
   a decimal string with at most 18 digits after the point, and no last 0 after the point. With
   `rate` = n / 10^d, the slot gets an audit task when H * 10^d < n * 2^64. This is integer
   arithmetic, with no float. `tests/review/audit-picks.json` has vectors.
3. **The status names.** A slot that resolves to a choice is `confirmed` when its task has one
   choice, and `chosen` when it has two or more. `correct` and `adjust_span` give `corrected`.
   An audit confirm gives `admitted` (rule 7).
4. **Two leads.** The latest answers of the leads settle a dispute when they agree with each
   other. If two leads disagree, the slot stays `disputed`. A lead whose latest answer is
   `unsure` has no answer.
5. **An answer that breaks its task.** For example: `confirm` on a task with no choice or with
   two or more choices, `choose` of a decision that is not a choice, or a candidate for another
   field or key. Then the resolution stops with an error that names the reviewer and the
   sequence of the record. It does not skip the record, because the server checks each answer
   before the write (section 9, rule 8), so such a record shows a fault.
6. **Agreeing corrections at two spans.** For a number, two corrections at different spans can
   agree (rule 4). The value, the evidence and the receipt then come from the correction of the
   first reviewer in code point order of the name.
7. **A correction that does not count** (section 6.2, rules 2 and 3) is no answer under rules 4
   to 6. Under rule 7 it still removes an admitted value, because the person said that the value
   is wrong.
8. **The kept codes.** `codes_kept` must hold each code of the correction decision that is not
   informational. `EVIDENCE_REANCHORED`, `VALUE_DERIVED`, `KEY_CITED`, `ADMITTED_BY_POLICY` and
   `MODEL_CLEARED` do not need a key.
9. **The order.** Section 5.4 gives the order of `answers` and of `slots`.

## 7. Item kinds

In format 1, the field type selects the kind. A `number` or `integer` field gives `number`. A
`string` field with `options` (SPEC §2.3) gives `closed_set`. Each other `string` field gives
`text`, or `span` when the value has more than 300 characters or a line break.

| Kind | The question names | The view | Answer | Format 1 |
|---|---|---|---|---|
| `number` | the amount as written and in full, scale, sign, unit, field, key | the page with the value in a box | all six verdicts | yes |
| `text` | the entity and its role: "Is 'Example Holdings Ltd' the lessor, not the lessee?" | the full sentence, with a mark at each end of the span | all six verdicts | yes |
| `span` | the start and the end | the start and the end with their context, and the middle closed | all six verdicts; the arrow keys move an end | yes |
| `closed_set` | the option, and that no other option fits | the quote and the option list; one key chooses another option | `confirm`, `choose`, `not_in_document`, `unsure`; an audit task also takes `correct` | yes, from 0.15 (#530) |
| `model_text` | each statement | the model text beside the source; each statement next to its cited span, with the words that differ marked | `statements`: `supported`, `unsupported` or `unsure` for each | from an input (#531) |
| `structure` | each node of a page | the page with the nodes in boxes; accept or correct in bulk | `nodes`: the nodes accepted and corrected | no |

Format 1 reserves the kind names and the members `statements` and `nodes`. A later kind adds a
template and a view, and it does not change `answer@1`.

**The OCR crop.** When a reading names the tesseract reader (#7), the text that the person
checks is the reader's text, not the printed page. So the view of a `number`, `text` or `span`
task also shows a crop of the scan at each place of the task, next to the reader's text. The
crop is a view, not a kind: it changes no task, answer or template. The page shows it for each
place of such a document, also when the reader has no doubt there, so the crop never tells the
person the reason (section 8). The reading records OCR for the document, not for each page,
so each place of that document gets a crop. The crop comes from the source in the store each time. After
`forget` of the source, the page says that the scan is gone and shows the text only (#537).

- A **closed set** task comes from a `string` field with `options` (SPEC §2.3, #530). The task
  has the template `closed_set@1` and the member `options`: the options of the field in
  schema order. The page shows the list and marks the option of each choice. A number key
  chooses the option of another candidate. The options are a closed list, so the task takes
  no typed value and no new span: the page and `resolve` refuse `correct`, `adjust_span` and
  `wrong`. `answer@1` does not change.
- A **closed set field with one option** gets no audit task (#769). The gate can admit only
  that option, and an audit task is only for an admitted slot. So the option list of the task
  would tell the proposed value to an actor of the review API, although the `body` is null.
  `make_tasks` leaves the slot out of the audit pick, so the audit of the review policy does
  not sample such a slot. A review task of the field stays, because it is not blind. Three
  points keep older stores and the blind audit correct:
  - A release before this rule made the task. `Review` and `resolve` still know it
    (`make_tasks` with `stored`), so an answer to it still resolves. The page and the review
    API still give it. The API cannot leave it out: the first record of an actor fixes its
    group (SPEC §4.20), so an actor who answered that task would get a second blind task of
    the packet. A store with no such task has no blind task with one option and a decision.
    Issue #858 is for the task of an older store: a later change keeps it in the group
    history and does not give it, or gives it without its options.
  - A label task of the blind audit (section 5.5) for such a field stays. It has no decision,
    so it is the same with and without an admitted value, and its one option tells nothing of
    a decision. The option comes from the schema, which the labeler can read. The rate rule
    of SPEC §4.18 needs a label for each admitted value, so a field without a label task
    would stop the rule for its route.
  - The other fix, a task without its options and a typed value, keeps the audit sample. It
    needs a new answer path for one rare field shape, so it is not in this change.
- An **audit task of a closed set** also takes `correct` (#696). The review API does not give
  the actor the proposed option (SPEC §4.20), so the actor names one option: the value is the
  option, and the span is the text that gives it. This is a normal correction, and the gate
  checks it with steps 5 and 10 of SPEC §3. A value that is not an option gets
  `OPTION_INVALID`. The page asks it with the key `n`. A closed set review task still refuses
  `correct`, because its choices hold each option that the gate found. Rule 4 gives the target
  of a closed set as its span and its option, because one span can give two options. So under
  rule 7, the admitted option keeps the slot `admitted` only at the span of the admitted
  decision. Another option at that span corrects the slot, and the same option at another span
  corrects the slot to the same value. Two reviewers who name different options at one span
  do not agree.
- **When the closed set target applies.** The rule changes no decision and no receipt. It
  changes only the status that the resolution gives. A stored `resolution@1` object does not
  change. These code paths resolve the answer logs again, and they use the new rule:
  `groundgate review resolve` (it writes a new `resolution@1` object), `groundgate review
  measures`, the page of `groundgate review serve`, and `groundgate export --resolution`, which
  resolves again and compares the result with the stored object. `groundgate store rebuild` builds only the
  views, and it does not resolve. Before #696, `resolve` refused each `correct` on a closed set
  task, and the target of `choose` is the decision. So no stored answer of an earlier version
  gets a different resolution, and no stored resolution stops to match its inputs.
- A **model text** task comes from an input that the app gives: the model text and its
  statements, each with a cited span. The core never admits model text (#285). A statement is
  not a candidate. The resolution gives the verdict of each statement, not a value. Section
  7.1 gives the input and its rules.
- A **structure** task is only for a node that the app uses, for example a node that a field
  cites (#285).

### 7.1 The model text input

An app gives one `model-text@1` object for each model text of a packet (#531):

```json
{"format": "model-text@1", "packet": "sha256:...", "name": "summary",
 "text": "Revenue was $4.2 million. The lease ends in 2030.",
 "statements": [{"start": 0, "end": 25, "cites": [{"start": 18120, "end": 18160}]},
                {"start": 26, "end": 49, "cites": []}]}
```

- `name` has the form of a field name. It is not a field of the schema of the packet.
- `text` is the model text, in NFC, at most 64 KiB as UTF-8.
- A statement is a span of `text` in UTF-8 bytes. There are 1 to 200 statements, in order,
  and no two overlap.
- `cites` holds 0 to 8 spans of the document text of the packet, in UTF-8 bytes. A cite cannot
  name a reference. A statement with no cite is permitted, and the page says that it cites
  no text.
- Each span starts and ends at the start of a character.

`groundgate review tasks --store DIR PACKET --model-text FILE` checks the object, writes it to
the store and writes its task. A bad object writes nothing. The task has these members:

- `item` is `model_text`, `template` is `model_text@1` and `mode` is `review`. The review
  policy does not select it: each model text of the store gives a task.
- `slot` is `{"field": name, "key": null, "decisions": []}`. `choices` and `codes` are empty.
- `places` has each cited span.
- `model_text` is `{"key", "statements"}`: the store key of the input and the count of its
  statements. Only a model text task has this member, so each other task keeps its bytes.
- The task holds no model text. The page reads the text from the store.

The page shows each statement next to the start of each cited span. A word of the statement
that no cited span has gets a mark. A word is a run of letters, digits and `_`, and case does
not count. The keys `y`, `w` and `u` give `supported`, `unsupported` and `unsure` for the
current statement, and Enter saves when each statement has a verdict.

The resolution has one slot for each model text, after the slots of the receipt, in the order
of the name and then of the task key. Two answers agree when each statement has the same
verdict. Rules 2, 5 and 6 of section 6.1 apply to the whole answer. An answer with only
`unsure` does not count. The status is `open`, `disputed` or `confirmed`. A confirmed slot
gives `statements`, and its value is null.

The input holds text that can quote the document. So `forget` removes each `model-text@1`
that names the packet, and keeps the task, the answers and the resolution (store.md §8).

## 8. The page

These rules come from the bench label pages, where I measured what works.

- **The source.** For a PDF, the page draws the source page from the word boxes of
  `layout.json` as positioned text, with the value in a box. For HTML, it shows the original
  page in a sandboxed frame (section 9). It marks the value there only when the value text
  occurs one time on the page. If not, the page says so. For plain text, it shows the lines
  around the value. For a document that a reading read with OCR, the page also shows the crop
  of each place (section 7). The crop is the box of the place with 24 points of the page on
  each side, cut at the page edge, rendered in gray. If the `ocr` extra is not installed, the
  page shows the text and the line "Install groundgate[ocr] to see the scan".
- **The question names every part.** "$4,200,000 (written 4,200, in thousands)", not "4,200".
  On the bench, most wrong answers came from a part that the question did not name, usually the
  scale. If the scale line is on an earlier page, the page shows that page too, or names it.
- **Conflicts side by side.** Each choice shows its value and its span. One key picks one.
- **One key for each answer.** `y` confirm, `1` to `9` choose, `x` not in the document, `u`
  unsure. `n` opens the choices and the selection, and `s` starts a selection. `r` shows the
  reason. `f` gives the next cause of a wrong value (§5.3). The arrow keys go back and forward.
- **A correction is a selection.** The page reads the selected number with the core reader and
  shows the value in full. The person can type the value instead, and the gate then checks it
  against the span. Before the page saves, it compares the value with the scale words above the
  number and with the sign of the number and of each choice. If they do not agree, the page
  shows the parts and asks again (#496).
- **The reason is closed.** The page shows no outcome and no code until the person presses `r`.
  This applies to each task, so a review task with one choice and an audit task look the same.
  The answer records `reason_seen`.
- **Order.** The default order is `conflicts` (#915). The page shows the tasks with conflicting
  candidates first, then the tasks with a failed scale or unit citation, then the rest. Inside
  each group, the tasks are grouped by document and in page order. `review serve --order page`
  gives the page order alone. A blind task, a label task or an audit task, keeps its place of the
  page order in each order, so the order tells nothing about it. The order changes no decision
  and drops no task. The review API keeps its fixed order, and an application can sort the
  tasks itself. After an answer, the next task opens, and the page shows how many are left. A
  task that this reviewer answered, or a slot that is resolved, leaves the queue.

  The order puts the attention where the wrong values are. `bench/review_order/results.json`
  counts the review tasks of the saved `runner` arm of the four requested sets that have a clear
  label. `bench/review_order/score.py` makes it from the runs and the sealed labels:

  | Tasks | Count | With a wrong value among the choices |
  |---|---:|---:|
  | Conflicting candidates | 73 | 73 |
  | No conflict, a scale or unit citation failed | 164 | 14 |
  | All other tasks | 414 | 1 |

  A conflict has a wrong value by its definition: two readings of one field do not agree. In
  page order, a person who stops early leaves conflicts open. The 1 of 414 is not a reason to
  admit those values, because a right number can still have a wrong citation, and the sample is
  small: the 95% upper bound is 1.1%.
- **Forms (#916).** A review task with two or more choices has one of three forms. `review serve
  --form` selects it. The default is `today`, the page of 1.3.0. `context` shows each choice with
  its row name, its column heading, its group heading and its unit, from the table around its value.
  `place` shows the field and the page first. The choices and their marks show only after the person
  selects a place on the page. Before that, the OCR crops of the places do not show, and the frame
  of an HTML source has no mark. `mixed` gives each task one of the three forms by HMAC-SHA-256 of
  its task key, for the measure of #916. The key is new for each `Review`, so a reviewer cannot get
  the form of a task from the proposals of its packet. A blind task, a task with one choice, a
  closed set task and a model text task always have the form `today`. A form changes no answer
  format, and an answer in each form stays a suggestion: it sets no bound.

The bench measured the pdf.js page view, not the word-box view. Issue 5 measures the word-box
view on a development split before I say that it is as good. The page loads no script from
another host (section 9). If the word-box view gives less agreement, a later issue adds a PDF
renderer to the package as data, with its license.

## 9. Security

The report page stays as it is: no scripts, and a Content-Security-Policy that blocks them.

The review page needs a script, so it is a separate local server. Its rules:

1. Bind to `127.0.0.1` only. Refuse a request whose `Host` header is not `127.0.0.1:<port>`.
   This stops DNS rebinding.
2. Make a random token at start with `secrets`. Put it in the start URL after `#`, so that it
   does not go into a server log. Each API request sends it in a header. Refuse a request
   without it, so that another site cannot write an answer. A frame cannot send a header, so
   the frame URL of rule 6 holds a random ticket instead. A ticket works one time and gives
   only the source of its task.
3. Accept a POST only with `Content-Type: application/json` and a body of at most 64 KiB.
4. Send a CSP header with each response: `default-src 'none'; script-src 'self'; style-src
   'self'; connect-src 'self'; frame-src 'self'; img-src 'self'; form-action 'none'; base-uri
   'none'; frame-ancestors 'none'`. The script and the style are files in the package. The
   frame response of rule 6 gets the CSP of rule 6 in place of this CSP.
5. Put document text into the page only with `textContent`, never with `innerHTML`.
6. Serve an HTML source in a frame with `sandbox=""` and its own CSP, `default-src 'none';
   style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'; frame-ancestors
   http://127.0.0.1:<port>; sandbox`. It runs no script and loads no image. The CSP does not
   stop a meta refresh or a link that the person clicks, so the server changes each
   `http-equiv` and `href` attribute name to `data-equiv` and `data-href`. Thus the frame
   cannot go to another host. Only the review page can hold the frame.
7. Read objects only by a store key that matches `sha256:[0-9a-f]{64}`. Take no path or URL from
   a document, a reply, a task or a request.
   Give the page no store key (#768). A store key is a hash of its object. The key of a task
   is a hash over the packet key, and the packet key comes from the proposed value. With a
   key, a person can make an object for each guess of the value and compare the hashes. A
   label task of the blind audit (section 5.5) shows no value, so that comparison would tell
   the value before the label. Thus a request and a response name a task by its task ID:
   `task:` and the HMAC-SHA-256 of the task key, as in the review API (section 14). The key of
   the HMAC is random for each start of the server. This applies to each task, because each
   task key of a packet is a hash over the same packet key. The rule has three more parts:
   - The queue puts two packets of one document name in the order of the IDs of the packets,
     and two tasks at one offset in the order of their task IDs. An order by a key would tell
     a part of it.
   - A store key in a request gives status 400, for a task of the store and for no task. The
     server makes the ID of each task and compares. It never looks for a name of a request
     in the store.
   - The message of a refused answer log has no path, because the path of a log has the
     packet key.

   The answer log and the views of the store still name a task by its key.
8. Check each answer against its task before the write: a verdict that the kind permits, a
   decision in the choices, and a span inside the text.
9. A crop is an image response for a one-time ticket, as the frame of rule 6, because an
   `img` element cannot send the header. A ticket gives only one place of its task. The
   server renders the crop in a child process (`python -I -S -B`), with a time limit of 10 seconds,
   at most 2^22 pixels (a larger box renders at a lower dpi, as `MAX_PIXELS` in read/ocr.py)
   and a response of at most 4 MiB. On a time-out or an error, the page shows the text only.
   The response has `Content-Type: image/png`, `X-Content-Type-Options: nosniff` and the CSP
   `default-src 'none'`.

The server is for one local user. `--reviewer` is a name that the user gives, and the server
does not authenticate it. Any holder of the token can answer as that name, also when the review
policy names it as a lead. Thus a lead answer is not an authenticated act.

A PR for the server needs a security review. `groundgate calibrate label --store` uses this
server, so the calibrate label page follows the same rules (issue 6, section 11).

## 10. Answers as labels, and the measures

An answer is not blind when the person sees the proposed value. This applies to a review answer
and to an audit answer, also with `reason_seen` false (SPEC §4.18). #234 measures whether review
answers agree with blind labels on items that the reviewer did not label.

1. Only a blind audit label, the answer to a label task that never shows the proposed value, and
   a gold set label count for the bound of a route (SPEC §4.18). A review answer and an audit
   answer never count for a bound (#916).
2. A review answer counts for a measure of its kind only after #234 shows agreement for that
   kind. It still sets no bound.
3. An answer on a document in the development split can go into the learning loop of #383. No
   answer on a document in the held-out split goes into it. The split comes from the `splits`
   log (store.md §10).

`review measures` gives these measures for each kind, and for each field in that kind:

- the time for each item, from `ms`;
- the share of items answered with one key, from `keys`;
- the agreement of the answers with blind labels (#234);
- the escapes that the audit finds (section 6.1, rule 7).

The first two measures show that the review is fast. The last two show that it is right. A
faster page that lowers agreement is a loss. The measures never put the kinds in one average,
because a long span or a summary takes much more time than a number. Each kind has its own
extra measure:

| Kind | Extra measure |
|---|---|
| `text`, `span` | The share of answers that move a span end, and how far |
| `closed_set` | The share of answers that choose another option |
| `model_text` | The time for each statement, and the share of statements marked `unsupported` |
| `structure` | The time for each page, and the share of nodes corrected |
| OCR crop | The time for each item, and the share of answers that correct the value, on tasks whose `codes` hold `READ_DOUBT`, and on the other tasks of a document read with OCR |

## 11. Fit with other work

- **#288, the store.** Tasks, review policies, correction receipts and resolutions are objects.
  Answers are logs. The queue and the measures are views.
- **#385, calibrate in groundgate.** A calibrate item is a blind task, and a calibrate label is
  an answer. Issue 6 moves `groundgate calibrate label` onto this server. Calibrate keeps its
  work folder, and its labels come from a view of the answer logs. The mapping:
  1. `calibrate sample --store DIR` writes one `packet@1` for each document. Its text is the
     document, `source`, `reading`, `judgments` and `run` are null, and its receipt decides the
     same candidates as the sample. Thus each item is one decision of the receipt.
  2. Each item becomes one `task@1` with the template `calibrate_field@1` or
     `calibrate_key@1`. The mode is `audit`, and the task has no code. The slot holds the one
     decision of the item. A key task is only for a decision with `KEY_NOT_AT_VALUE`, and a
     field task is only for an admitted decision, as in the sample. The packet schema holds the
     description of each field, from the schema or from `--descriptions`, and the question of
     the task shows it. A blank `--descriptions` value removes the description, so the
     question shows none. A field task has the value as its one choice. A key task has no
     choice, so the page does not show the key of the candidate. `tasks.json` in the work
     folder maps each item id to its packet and its task.
  3. A label is an `answer@2`. For the field question, `confirm` is true, `wrong` is false, and
     `unsure` is null. For the key question, `confirm` with `field_keys` gives the list of keys,
     and `unsure` is null.
  4. The server and the resolution accept a calibrate task only when the packet gives the same
     task bytes. A calibrate task takes no correction, `/api/reason` gives no code and no
     outcome, and `/api/check` refuses it.
  5. `calibrate label --store DIR --reviewer NAME` opens this server on the tasks of the work
     folder. `calibrate ask --store DIR --reviewer NAME` reads the labels from the answer logs,
     and keeps the head of each log in the meta of the judge answers. `calibrate report --store
     DIR` reads the logs only up to those heads, so a later answer cannot change a scored
     report. Without `--store`, a 0.10 work folder works as before, with `labels.json`.
- **#383, the development split.** Section 10, point 3.
- **#285, the document model.** 0.13 has the document model. The `structure` kind, and a node id as
  a place in a task, come in 0.14 (#414).
- **#66.** A model that answers review tasks is a judge. It stays outside `admit`, and this note
  adds none.

## 12. Changes to other docs

- `docs/howto/review.md` keeps the report page. When the server ships, it gets a second part
  for the answers.
- `docs/design/hybrid-decisions.md`: a person on the review page gives an answer, not a
  judgment. A person can still give a judgment as SPEC §2.6 says.
- `CONTEXT.md` gets the terms of section 4.

## 13. Code issues

I open these after the maintainer approves this note and store.md. Issues 1 to 3 wait for store
issues 1 and 2. No issue changes a decision.

1. **Review formats, with resolution cases by hand.** JSON Schemas for the four formats. Cases
   under `tests/review/cases/`: a packet, a policy, answers and the expected resolution, written
   by hand before the code. They cover each rule of section 6. Done in #408, with the points of
   section 6.3.
2. **`groundgate review tasks`.** The rules of section 5.2, the audit pick, and the templates
   `number@1`, `text@1` and `span@1`.
3. **`groundgate review resolve`.** The rules of section 6, with corrections through `admit` and
   the correction receipts in the store.
4. **`groundgate review serve`.** The page of section 8 and the rules of section 9, for
   `number`, `text` and `span`. Needs a security review.
5. **`groundgate review measures`, and a first measure.** The measures of section 10 on the
   development split of a bench set, with blind labels, beside #234. It gives the agreement of
   the word-box view, so that I can compare it with the pdf.js pages of the bench.
6. **Calibrate labels through the review server.** After #385. Calibrate items become blind
   tasks, and `labels.json` becomes a view. Needs a security review.
7. **Later kinds.** `structure` with #414 in 0.14. `closed_set` after a spec issue for the
   options. `model_text` has its input in 0.15 (#531, section 7.1). The OCR crop is a view
   (section 7, #537).

## 14. The review API

`review serve` is for a person at one computer. A program, or a page on another server, needs
the tasks and the answers over HTTP (#649). `groundgate review api` gives them. SPEC §4.20 owns
the contract: the operations, the errors and the claim check. This section gives the reasons.

- **One answer path.** The API makes the answer record with `Review.write`, the call of the
  page. So the checks of section 9, rule 8, and the gate check of section 6.2 are the same, and
  the same answer gives the same record. The API body gives a span in UTF-8 bytes, the unit of
  SPEC §2.2. The page sends UTF-16 units, because a browser counts in them.
- **The actor comes from the claim.** A body cannot name the reviewer. With a signed claim, a
  lead answer is an act of the holder of that claim. With a static token, it is not, as for
  `review serve`.
- **HMAC only in version 1.** The standard library has HMAC-SHA-256, so the core gets no
  package. The issuer and the service share the secret. A signature with a public key needs a
  package. If a user needs one, it goes behind an extra in a later release.
- **No state outside the store.** The service opens the store for each request and closes it.
  It holds no queue, no answer and no log lock between two requests, so the CLI and the API
  work on one store. It keeps a cache in which a store key names each entry, because an object
  never changes (#697). The cache holds the task and model text objects that a request read,
  and each packet decided again, under the packet key and the keys of its tasks and model
  texts. So a request lists the objects two times, reads only the objects that are new, and
  decides only a packet whose tasks or model texts changed. The answer logs are read again for
  each request. An entry of a packet records each object that its decision got from the
  store. If one of them leaves the store, for example after a `forget`, the next request
  decides the packet again, and the packet then gives no task. An object that the store no
  longer lists leaves the cache.
- **An audit task is blind.** On the page, an audit task shows its value, and the person
  confirms it (section 8). #643 changed what counts as a label: a person who saw the proposed
  value gives no label for a bound. So the API gives an audit task with no value, and takes
  only `correct`, `not_in_document` and `unsure` for it. The resolution rules do not change.
  Under rule 7 of section 6.1, a blind correction removes the admitted value, and the slot then
  resolves to the value of the person. If that value is the admitted value, the app gets the
  same value with the status `corrected`.
- **No response gives a key of the store.** A store key is a hash of its object, and the
  object of an audit task holds the proposed value. With the key, a person can make an object
  for each guess and compare the hashes, with no request. The packet holds the value too, and
  the key of each other task of the packet is a hash over the packet key. So is the key of a
  model text and the entry hash of an answer. A rule for the blind task only left these open
  (#698). So the rule is for each response: a task has an opaque ID, an HMAC of its task key,
  and a task body, an answer record and an error message have no store key. The key of the
  HMAC is random for each start of the service. It is not state: it comes from no store and
  goes to none, and a client reads the list again after a new start. The service never looks
  for the ID of a request in the store: it makes the ID of each task and compares. A lookup by
  a key would let the time of a `not_found` tell if the key is in the store. The cache does
  not change this: the work of a request depends on the store and on the earlier requests, not
  on the ID in the request. The cost is a client that cannot name a packet or a log entry. A
  client that needs them reads the store.
- **No response gives an index of the receipt.** The receipt sorts its decisions by the digest
  of the candidate. So the indexes of the choices of a review task tell where the candidate of
  a blind task of the same packet is in that order, and a person can test a guess against
  that. A choice has its number in its task, from 1, and an answer names a choice by that
  number. The service finds the decision, so the record in the store does not change.
- **A choice names the source of its evidence.** The evidence of a choice can be a span of a
  reference, and the offsets alone do not tell. Each choice has the `source` and the `ref` of
  its decision. The document response also gives `references`: the text of each reference
  that a choice of the task cites, in code point order of the id (#702). A client reads the
  span of a choice in the text of its source. A blind task gives an empty list, because it
  has no choice to tell. The list is a new response member, so it is a compatible change in
  version 1.
- **A calibrate label task is not in version 1.** It shows its value on purpose, and
  `calibrate label` serves it. An audit task for a closed set is a blind task: its `correct`
  names one option as its `value`, so `answer@1` holds it with no new member (#696). The task
  response gives the options of the field, from the schema.
- **Each actor gets one group of a packet (#703).** Each rule above closed one path from the
  data of a packet to the hidden value of a blind task. They did not close the class. A review
  task can have a code from a relation with the hidden candidate, a statement of a model text
  can state the hidden value, and the outcome of the check of a correction can change with it.
  So the service gives each actor one group of the tasks of a packet: one blind task, or the
  other tasks. SPEC §4.20 has the steps. The state is the answer logs: the first record of an
  actor fixes its group, and an actor with no record gets the first blind task that has fewer
  than `agree` actors, and then the other tasks. The count reads each record, so it never goes
  down, and an actor never changes from the other tasks to a blind task. Thus a model text task
  is a task of the API again, in the review group. The service takes the lock of the log of the
  actor before it reads the group for an answer, so two answers at the same time cannot go to
  two groups. A new blind task in a packet would break the rule for an actor who got the other
  tasks, so `review tasks` adds no audit task to a packet that has tasks. The cost: a packet
  with a blind task needs more actors, and an actor cannot choose its group.
- **The store records `agree` at start.** The review API writes a `review-api-state@1` object
  and saves its key in `state/review-api`. If the store has no answer log, the first start
  records the policy value. If the store has an answer log, also an empty one, and no
  record, the server stops. Set the policy to the `agree` value the store used before.
  Start `groundgate review api` with `--first-agree N` and give that same value for N. Use
  this option only to make the first record. A task read writes no answer. If you give a
  higher value, the server could give a blind task to an actor who already read the review
  group. A later start can keep or lower the value. To raise the value when the store has
  an answer log, use a new store. Keep the old answers with the old value. The server
  stops if it cannot read or validate the recorded value. Only one review API server can
  use the store at a time. If a crash leaves `state/review-api.lock`, the next start
  stops with an error. Delete this file only when no review API server runs on this store.
- **The check of a blind correction reads no hidden candidate.** For a correction of a blind
  task, the `admit` call of section 6.2 has only the candidate of the correction. It leaves out
  each other candidate of the packet, also the candidates of the review tasks, because a
  relation can join one to the blind field.
  So the outcome of the check does not depend on a hidden value. The resolution
  still reads each candidate and does not trust the server. So a blind correction that the API
  takes can count as no answer in the resolution, for example when a relation fails with the
  hidden candidate. Under point 7 of section 6.3, it then removes the admitted value, and a
  person looks at the slot again.
- **Small on purpose.** Version 1 has four operations. It has no reason, no check without a
  write, no word boxes, no crop and no HTML frame. A page on this API (#647) can add an
  operation in version 1, because an addition is compatible.

The server follows the rules of section 9 that apply to an API: it binds to `127.0.0.1`, it
checks the `Host` header, it takes a POST only as `application/json` of 64 KiB at most, it reads
objects only by a store key, and it checks each answer before the write. It sends no page and
no script. A PR for it needs a security review.
