# groundgate.answer.check_numbers()

Release: 1.5.0 (spec 1.0).

`check_numbers` says if each number of a model answer is printed in a passage that the answer cites.
It is apart from [gg.admit()](admit.md): it changes no decision and no receipt, and no model is in it.
This module is experimental. [SPEC §4.21](../../SPEC.md#421-numbers-of-a-cited-answer) has the rules.

Use it before you show an answer that a model wrote from your passages. It finds a number that the
model changed or made up. It does not find a right number about the wrong thing.

## Call

```text
check_numbers(answer, passages, *, language) -> dict
```

- `answer`: the text of the answer, with at most 65,536 bytes.
- `passages`: only the passages that the answer cites, each `{"id": ..., "text": ...}`. At most 128
  passages and 262,144 bytes. If a passage is in the list but the answer does not cite it, a wrong
  number can find support there.
- `language`: `"en"`, the only value.

A marker such as `(P1)` or `[P1]` with the ID of a passage is not a number. If you know the citations of
each sentence, make one call for each sentence with its passages.

## Example

```python
from groundgate.answer import check_numbers

passages = [
    {"id": "P1", "text": "You can borrow 5 books for 14 days. The late fee is $2 for each day."}
]
answer = "You can borrow five books for 21 days (P1). A late day costs $2 (P1)."
report = check_numbers(answer, passages, language="en")
print(report["status"])
for n in report["numbers"]:
    print(answer.encode()[n["start"] : n["end"]].decode(), n["value"], n["unit"], n["code"])
```

```text
refused
five 5 None None
21 21 days number_not_cited
2 2 USD None
```

## Result

A dict in the format `answer-numbers@1`. Its `status` is one of these:

| Status | Meaning |
|---|---|
| `supported` | Each number of the answer is in a passage, with the same unit and the same limit. |
| `refused` | One number or more has a code. Do not show the answer as checked. |
| `no_numbers` | The answer has no number, so there is nothing to compare. It does not say that the answer is right. |

Each entry of `numbers` has its place in the answer, its value and its `match`, the place in the passage.
A number with no match has one of these codes:

| Code | Meaning |
|---|---|
| `number_not_cited` | No cited passage has this number with this unit and this limit. |
| `number_unclear` | groundgate does not know the value of this form, such as `6 p.m.` or `1/2`, and no passage has the same form. A person must read it. |

`not_checked` has the places of the list labels and of each `one` that does not count, as in "one of the
books". `report_sha256` is the digest of the report.

## Limits

- The report does not know the word after a number. "2 loans" supports "2 books".
- "At least 5" does not support "5", and "5" does not support "at least 5". An answer that drops a limit
  is refused.
- A currency or a unit that is not in the base pack is only a word.
- A unit or a scale word with one more letter that is not ASCII, an accent or a hidden character is unclear.
  It supports only the same text.
- A number that the model computed, such as a sum, is refused, because no passage prints it.

## Errors

`ValueError` for an input that SPEC §4.21 does not permit: for example a blank text, a text that is not NFC,
two passages with one ID, or more than 10,000 numbers.

## See also

- [gg.admit()](admit.md) admits the passages and the facts before an application uses them.
- [gg.digest()](digest.md): `gg.digest("passage", {"text": text})` gives the `passage_sha256` of a passage.
