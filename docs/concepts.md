# Concepts

Release: 1.1.0 (spec 1.0).

This page explains how a value goes from a document to your data. One made-up document, the hire
rates of a hall, goes through the full page. Each code block runs, in order, with no API key and
no network, and `tests/test_docs.py` runs them. Each output on the page is the real output.

[SPEC.md](../SPEC.md) gives the rules, and [CONTEXT.md](../CONTEXT.md) gives each term in one
paragraph. To start from a task, use the [use cases](use-cases.md).

Some parts are experimental: a 1.x release can change or remove them. These are the recorded
judgments, `groundgate calibrate`, the extract runner and the readers
([stability.md](stability.md#experimental-parts)). This page says "experimental" where it uses one.

## 1. The flow

```mermaid
flowchart LR
    read["Read<br/>a file becomes text"] --> propose["Propose<br/>your extractor gives candidates"]
    propose --> admit{"Admit<br/>fixed rules decide"}
    admit -- admitted --> export["Export<br/>values with their place in the text"]
    admit -- needs_verification --> review["Review<br/>a person answers"]
    review -- "confirmed or corrected" --> export
    admit -- rejected --> out["No value"]
    admit -. receipt .-> verify["Verify<br/>decide again and compare"]
```

1. **Read**: a reader turns a file into text.
2. **Propose**: an extractor, such as an LLM, gives candidates. Your app owns the extractor.
3. **Admit**: groundgate decides each candidate with fixed rules, and writes a receipt.
4. **Review**: a person answers a question about each value that the rules cannot settle.
5. **Export**: your app gets the final values, each with the place that it cites.
6. **Verify**: at any later time, a person decides again from the same inputs and compares the
   receipts.

Only the steps "propose" and "admit" are necessary. The other steps are there when you need them.

- How-to: [Check your own model's extractions](howto/own-model.md)
- Use case: [1. Check the values that an LLM extracts from one document](use-cases.md#1-check-the-values-that-an-llm-extracts-from-one-document)
- Reference: [SPEC §1](../SPEC.md#1-purpose)

## 2. The inputs

The gate takes four main inputs. Together, the inputs of one decision run are a **packet**.

| Input | What it is |
|---|---|
| Document | The text, in Unicode NFC. A **reading** is the text that a reader made from one file. |
| Schema | The fields that you want, each with its type and its unit. |
| Candidates | The proposed values. Each one names a field and gives its **evidence**: the text that supports the value. |
| Policy | Optional. Your choices, for example what to do with evidence from outside the document. |

First, read the file:

```python
import json
import tempfile
from pathlib import Path

from groundgate.read import read

work = Path(tempfile.mkdtemp())
source = work / "rates.html"
source.write_bytes(b"""<h1>Harbor Hall hire rates</h1>
<p>Edition 3. The day rate is $140. The deposit is about $300. The cleaning fee is $45.</p>
<p>The stage holds 2 metric tons.</p>
""")
reading = read(source)
text = reading.text
print(text)
```

```text
Harbor Hall hire rates

Edition 3. The day rate is $140. The deposit is about $300. The cleaning fee is $45.

The stage holds 2 metric tons.
```

The readers are [experimental](stability.md#experimental-parts). You can also give `admit` a
text from your own reader.

Then write the schema, and get the candidates from your extractor. Here they are typed by hand.
The third one has two digits in the wrong order:

```python
def usd(name, field, value, quote):
    evidence = [{"text": quote}]
    return {"id": name, "field": field, "value": value, "unit": "USD", "evidence": evidence}


schema = {
    "fields": {
        "day_rate": {"type": "integer", "unit": "USD", "required": True},
        "deposit": {"type": "integer", "unit": "USD"},
        "cleaning_fee": {"type": "integer", "unit": "USD"},
    }
}
candidates = [
    usd("rate", "day_rate", "140", "$140"),
    usd("deposit", "deposit", "300", "$300"),
    usd("cleaning", "cleaning_fee", "54", "$45"),
]
```

This page gives no policy, so the defaults apply.

- How-to: [Write a schema](schema.md), and
  [use references, web sources and the model's knowledge](howto/outside-sources.md)
- Use case: [3. Read PDF, HTML, DOCX, XLSX and a scanned page](use-cases.md#3-read-pdf-html-docx-xlsx-and-a-scanned-page)
- Reference: [SPEC §2](../SPEC.md#2-inputs)

## 3. The decision

`admit` gives each candidate one **outcome**, with **reason codes** that say why:

```python
import groundgate as gg


def show(receipt):
    for d in receipt.decisions:
        print(f"{d.candidate_id:<9} {d.value:>4}  {d.outcome:<19} {' '.join(d.codes)}".rstrip())


receipt = gg.admit(text, schema, candidates)
show(receipt)
```

```text
cleaning    54  rejected            VALUE_NOT_IN_EVIDENCE
deposit    300  needs_verification  QUALIFIED_VALUE
rate       140  admitted
```

The receipt sorts the decisions by the digest of the candidate, not by the order of your list.

| Outcome | Meaning | In this document |
|---|---|---|
| `admitted` | Each check passed, and nothing needs a person. | The text gives `$140`. |
| `needs_verification` | Nothing failed, but a person must look. | The text says "about" before `$300`. |
| `rejected` | A check failed. Do not store the value. | The cited text `$45` does not hold 54. |

The rules check what a program can check: the value is at the cited place, it has the right
unit, and nothing near it changes it, such as "about" or "in thousands". The rules call no model.

The gate does not judge the meaning of the text. This candidate gives the day rate as the
cleaning fee. The value and the unit are at the cited place, so the gate admits it:

```python
misread = usd("misread", "cleaning_fee", "140", "$140")
show(gg.admit(text, schema, [misread]))
```

```text
misread    140  admitted
```

So `admitted` does not mean "true". Section 7 shows how a measure finds such a value.

- How-to: [Send the reasons back to the extractor](howto/feedback.md), and
  [check values in financial tables](howto/tables.md)
- Use case: [7. Send the reasons back to the extractor, and decide again](use-cases.md#7-send-the-reasons-back-to-the-extractor-and-decide-again)
- Reference: [SPEC §3](../SPEC.md#3-decision-procedure) gives each check and each code

## 4. The receipt

A **receipt** is the record of one run of the gate. It holds a digest of each input, one
decision for each candidate, each required field with no admitted or flagged candidate
(`coverage`), and a digest of the receipt itself:

```python
body = receipt.to_dict()
print(*body, sep="\n")
```

```text
groundgate
document
references
packs
schema_sha256
policy_sha256
decisions
coverage
judgments
summary
receipt_sha256
```

`groundgate` is the spec version that decided. Each decision also holds the place of its
evidence, as UTF-8 byte offsets in the text:

```python
deposit = next(d for d in body["decisions"] if d["candidate_id"] == "deposit")
start, end = deposit["evidence"]["start"], deposit["evidence"]["end"]
print(body["groundgate"], body["summary"])
print(deposit["outcome"], deposit["codes"], text.encode()[start:end].decode())
```

```text
1.0 {'admitted': 1, 'needs_verification': 1, 'rejected': 1}
needs_verification ['QUALIFIED_VALUE'] $300
```

A decision depends only on its inputs: not on a model, the time or the network. So a person with
the same inputs and the same spec version derives the same receipt, byte for byte. `verify` does
this, and it finds a receipt that someone changed:

```python
print(gg.verify(body, text, schema, candidates).ok)

changed = json.loads(json.dumps(body))
changed["decisions"][0]["outcome"] = "admitted"
print(gg.verify(changed, text, schema, candidates).ok)
```

```text
True
False
```

The receipt holds digests, not the inputs. Keep the inputs too, for example in a store.

- How-to: [Use only the core: admit, verify and the receipt](howto/core-only.md)
- Use case: [9. Audit a past decision](use-cases.md#9-audit-a-past-decision)
- Reference: [SPEC §5](../SPEC.md#5-receipt) and [gg.verify()](api/verify.md)

## 5. The store, the source pin and the completeness

A **store** keeps the documents, the packets, the receipts and the review answers. The key of
each object is a digest of its bytes. One key, the packet key, gives back all that `verify` needs.
`admit` and `verify` also work with no store.

A **source pin** records where the bytes of the document came from: their digest, the URL, the
day and the edition. The **completeness** is the statement of the reader that the text is all of
the source, or that some pages gave no text. The receipt holds both.

The helper `run` runs a `groundgate` command and returns what it prints:

```python
import contextlib
import io

from groundgate.cli import main
from groundgate.store import FolderStore
from groundgate.store.packets import admit_packet


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main([str(a) for a in args])
    assert code == 0, f"the command gave exit {code}"
    return out.getvalue().strip()


folder = work / "store"
origin = ["--origin", "fetched", "--url", "https://example.org/hall/rates.html"]
edition = ["--retrieved", "2026-12-01", "--edition", "Edition 3"]
pin = json.loads(run("store", "pin", "--store", folder, source, *origin, *edition))
reading_key = run("read", "--store", folder, source, "-o", work / "doc.txt")

store = FolderStore(folder)
packet, receipt = admit_packet(
    store, text, schema, candidates, document_id="hall-rates",
    reading=reading_key, pin=pin, completeness=reading.completeness,
)  # fmt: skip
body = receipt.to_dict()
print(body["pin"]["edition"], body["pin"]["retrieved"], body["completeness"])
print(run("verify", "--store", folder, packet))
```

```text
Edition 3 2026-12-01 {'status': 'complete', 'missing': []}
receipt verified
```

The pin changes no decision. `groundgate store check` compares it with the bytes and the text of
the reading, so you find a packet with the wrong edition.

The completeness changes the code of a quote that is not in the text. Here the extractor quotes
`$250`. With a complete reading, the quote is wrong. If page 2 was a scan that nobody read, the
quote can be on that page, and the code says so:

```python
absent = usd("absent", "deposit", "250", "$250")
show(gg.admit(text, schema, [absent], completeness=reading.completeness))
partial = {"status": "partial", "missing": [{"page": 2, "reason": "ocr_off"}]}
show(gg.admit(text, schema, [absent], completeness=partial))
```

```text
absent     250  rejected            QUOTE_NOT_FOUND
absent     250  rejected            SOURCE_NOT_READ
```

- How-to: [Keep the inputs in a store](howto/review.md#8-keep-the-inputs-in-a-store), and
  [read scanned PDFs](howto/scanned-pdfs.md)
- Use case: [5. Pin a source document, and find an edition change](use-cases.md#5-pin-a-source-document-and-find-an-edition-change)
- Reference: [SPEC §9](../SPEC.md#9-the-store-contract) for the store,
  [§4.14](../SPEC.md#414-source-pins) for the pin and
  [§4.16](../SPEC.md#416-completeness-of-a-reading) for the completeness

## 6. The review and the blind audit

A **review task** is one question to a person about one field of a packet. By default, a value
that needs verification gets a task, and a rejected value gets none. The code below uses the calls
behind the commands `groundgate review tasks`, `review serve` and `review resolve`:

```python
from groundgate.review.resolve import write_resolution
from groundgate.review.serve import Review
from groundgate.review.tasks import write_tasks

((task_key, task),) = write_tasks(store, packet).tasks
print(task["question"], task["codes"])
```

```text
Is deposit 300 USD (written 300, not scaled, positive)? ['QUALIFIED_VALUE']
```

The person answers on the review page or through the review API. The **answer** goes into a log
in the store. It does not change the receipt. A **resolution** then gives the final state of each
field, and the export gives the values to your app:

```python
answer = {"decision": None, "codes_kept": [], "reason_seen": False, "keys": 1, "ms": 2100}
Review(store, "ana").answer({**answer, "task": task_key, "verdict": "confirm"})
resolved = write_resolution(store, packet, reviewers=["ana"])

run("export", "--store", folder, packet, "--resolution", resolved.key, "-o", work / "facts.json")
facts = json.loads((work / "facts.json").read_text(encoding="utf-8"))
for fact in facts["facts"]:
    print(fact["field"], fact["value"], fact["status"], fact["citation"]["selector"]["exact"])
for slot in facts["open"]:
    print(slot["field"], "has no value:", slot["status"])
store.close()
```

```text
day_rate 140 admitted $140
deposit 300 confirmed $300
cleaning_fee has no value: rejected
```

A reviewer sees the proposed value, so a review answer cannot measure the gate. A **blind
audit** can. It picks a random sample of the documents that the gate decided with a profile
(section 7), and a person labels each field of a picked document. The person gets the document
and the field, and never the proposed value:

```python
profile = {
    "groundgate_profile": 1,
    "id": "hall-rates",
    "version": "1.0.0",
    "schema": schema,
}
decided = gg.admit(text, None, candidates, profile=profile)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


audit = work / "audit"
write(audit / "audit.json", {"groundgate_audit": 1, "seed": "hall-2026"})
profile_file = write(work / "profile.json", profile)
receipt_file = write(work / "receipt.json", decided.to_dict())
run("calibrate", "audit", "add", "--audit", audit, "--name", "hall-1", "--receipt", receipt_file)
pick = json.loads(run("calibrate", "audit", "pick", "--audit", audit, "--profile", profile_file))
print(pick["picks"][0]["document"], pick["picks"][0]["reason"])
for audit_task in pick["tasks"]:
    print(audit_task["field"], "value" in audit_task)
```

```text
hall-1 minimum
cleaning_fee False
day_rate False
deposit False
```

The reason `minimum` says that the audit takes each document until it has 30 admitted values.
After that, it takes a share of the documents. `groundgate calibrate`, with its audit, is
[experimental](stability.md#experimental-parts).

- How-to: [Answer the tasks on the review page](howto/review.md#9-answer-the-tasks-on-the-review-page),
  and [answer a blind audit task](howto/review-api.md#3-answer-a-blind-audit-task)
- Use case: [4. Send the doubtful values to a person, and export the facts](use-cases.md#4-send-the-doubtful-values-to-a-person-and-export-the-facts)
- Reference: [SPEC §5.2](../SPEC.md#52-reviewed-facts-export) for the export,
  [§4.18](../SPEC.md#418-blind-audit-sample) for the blind audit and
  [§4.20](../SPEC.md#420-review-api) for the review API

## 7. Packs, profiles and the error bound

A **pack** is a file with knowledge for the gate. A vocabulary pack adds words, such as the names
of a unit. It can only add words: it cannot turn off a check. A kind pack gives field templates for
one kind of document, and names the vocabulary packs that the kind needs.

The gate has no words for the unit `t`, so it cannot check that unit. The built-in pack `mass`
gives the words, such as "metric tons". The candidate `fee` cites the cleaning fee as the load of
the stage. Only with the pack does the gate reject it:

```python
def load(name, value, quote):
    return {**usd(name, "stage_load", value, quote), "unit": "t"}


loads = [load("stage", "2", "2 metric tons"), load("fee", "45", "45")]
fields = {"stage_load": {"type": "integer", "unit": "t", "multiple": True}}
show(gg.admit(text, {"fields": fields}, loads))
print("with the pack:")
with_pack = gg.admit(text, {"packs": [{"id": "mass", "version": "1.0.0"}], "fields": fields}, loads)
show(with_pack)
print([p["id"] for p in with_pack.to_dict()["packs"]])
```

```text
fee         45  admitted
stage        2  admitted
with the pack:
fee         45  rejected            UNIT_NOT_IN_EVIDENCE
stage        2  admitted
['mass']
```

A **profile** holds the schema, the policy and the packs of one document family, such as the
rates of halls, under one id and version. It also holds the status of each **route**. A route is
one way that a field gets admitted: by the checks (`checked`), or after a judge clears a flag
(`cleared`). A profile changes no decision. It is the unit that you measure: the receipt names the
profile, so a measure belongs to one version of it.

A **measure** decides a set of documents with the profile, and compares each admitted value with
a label from a person who did not see the decisions. The **bound** is the one-sided 95% upper
bound of the error rate of the admitted values on one route. This run measures the one document of
this page, with the misread value of section 3:

```python
gold = work / "gold"
(gold / "docs").mkdir(parents=True)
(gold / "docs" / "hall-1.txt").write_bytes(text.encode())
write(gold / "candidates" / "hall-1.json", [*candidates[:2], misread])
labels = {"hall-1": {"day_rate": "140", "deposit": "300", "cleaning_fee": "45"}}
write(gold / "labels.json", {"groundgate_gold": 1, "labels": labels})
split = write(work / "split.json", {"groundgate_split": 1, "documents": {"hall-1": "test"}})

inputs = ["--profile", profile_file, "--gold", gold, "--split", split]
run("calibrate", "measure", *inputs, "--date", "2026-12-01", "--out", work / "measure")
report = json.loads((work / "measure" / "report.json").read_text(encoding="utf-8"))
for name, field in report["fields"].items():
    route = field["routes"]["checked"]
    print(f"{name:<12} admitted {route['admitted']}, errors {route['errors']}, "
          f"bound {route['bound']}, {route['status']}")  # fmt: skip
```

```text
cleaning_fee admitted 1, errors 1, bound 1, draft
day_rate     admitted 1, errors 0, bound 0.95, draft
deposit      admitted 0, errors 0, bound 1, draft
```

The measure finds the misread cleaning fee, which the gate cannot find. The day rate has no error,
but one value proves almost nothing, so its bound is 0.95. More labels give a lower bound: with no
error, a bound below the default target of 0.05 needs 59 admitted values on one route. Until then,
the status is `draft`. The labels of a blind audit count in the same measure. Review answers do not.

`groundgate calibrate`, which gives the measure, is
[experimental](stability.md#experimental-parts), and so are the
[recorded judgments](guide.md#recorded-judgments) of a judge. The packs and the profiles are not in
the list of experimental parts.

- How-to: [Keep pack files with receipts](howto/keep-packs.md), and
  [measure a profile on your gold set](calibrate.md#measure-a-profile-on-your-gold-set)
- Use case: [8. Measure an extractor on one document family](use-cases.md#8-measure-an-extractor-on-one-document-family)
- Reference: [SPEC §4.8](../SPEC.md#48-vocabulary-packs) and
  [§4.9](../SPEC.md#49-kind-packs) for the packs, and
  [§4.10](../SPEC.md#410-document-family-profiles) for the profile
