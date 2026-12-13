"""A search for two texts that the text layer audit takes as equal, but that the gate reads in two
ways (#879).

It makes each text of some parts, up to a size. There is no random part and no seed. It puts the
texts that ``text_audit`` takes as equal, as one word or word for word, into one group. In one
group, ``admit`` must admit the same values for each text. ``test_text_audit.py`` runs the small
form. This command runs the full form in about 20 seconds:

    uv run python tests/text_audit_search.py
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from collections.abc import Iterator, Sequence

from groundgate import admit
from groundgate.read.text_audit import _plain

SCHEMA = {"fields": {"fee": {"type": "number", "unit": "USD", "aliases": ["Fee"]}}}
Form = list[tuple[Sequence[str], tuple[int, ...], int]]
# The parts of a text, the numbers of parts, and the least number of "1" in a text
SMALL: Form = [("1$ -\u2212\u2013.,()K\u00b2", (2, 3, 4), 0)]
FULL: Form = [
    ("12$ \u2009\u00a0-\u2212\u2013\u00ad.,()%\u00b2\u200b;'\uff11\u00bdkKmM", (2, 3, 4), 0),
    ("1$ \u00a0-\u2212.,()k%", (5,), 2),
    ("1$ -\u2212,()", (6,), 2),
    (("$", "1", "234", "000", " ", ".", "-", "(", ")", "million", "USD"), (3, 4, 5), 1),
]


def texts(form: Form) -> Iterator[str]:
    """Each text with a currency sign and a digit, and with no space at its ends."""
    for characters, sizes, least in form:
        for size in sizes:
            for chars in itertools.product(characters, repeat=size):
                text = "".join(chars)
                if (
                    text == text.strip()
                    and "$" in text
                    and (size < 4 or text.count("$") == 1)
                    and any(c.isnumeric() for c in text)
                    and text.count("1") >= least
                    and unicodedata.is_normalized("NFC", text)
                ):
                    yield text


def numbers(text: str) -> set[float]:
    """The numbers that a reader can find in ``text``, with each use of the separators."""
    out = set()
    for found in re.findall("[0-9][0-9.,]*", text.replace("\uff11", "1")):
        raw = found.rstrip(".,")
        for number in (raw.replace(",", ""), raw.replace(".", "").replace(",", "."),
                       raw.replace(",", "").replace(".", "")):  # fmt: skip
            if number.count(".") < 2:
                out.add(float(number))
    return out | {n * 1000 for n in out}


def admitted(text: str, values: set[float]) -> set[float]:
    """The values that ``admit`` admits. The candidate cites all of ``text``, or one number."""
    spans = [(0, len(text)), *(m.span() for m in re.finditer(r"[$]?[0-9][0-9.,]*", text))]
    out = set()
    for start, end in spans:
        place = [5 + len(text[:n].encode()) for n in (start, end)]
        for value in values | {-v for v in values}:
            row = {"id": "c1", "field": "fee", "value": int(value) if value % 1 == 0 else value,
                   "unit": "USD", "evidence": [
                       {"source": "document", "role": "value", "start": place[0], "end": place[1]},
                       {"role": "field", "text": "Fee"}]}  # fmt: skip
            (decision,) = admit(f"Fee: {text} \n", SCHEMA, [row]).decisions
            if decision.outcome == "admitted":
                out.add(value)
    return out


def search(form: Form) -> tuple[int, int, list[list[str]]]:
    """The number of texts, the number of groups with two or more texts, and the groups that the
    gate reads in two ways."""
    groups: dict[str | tuple[str, ...], list[str]] = {}
    count = 0
    for text in texts(form):
        groups.setdefault(_plain(text), []).append(text)
        if len(text.split()) > 1:  # each word of the page has its own OCR word
            groups.setdefault(tuple(map(_plain, text.split())), []).append(text)
        count += 1
    many = [group for group in groups.values() if len(group) > 1]
    bad = []
    for group in many:
        values = set().union(*map(numbers, group))
        given = [admitted(text, values) for text in group]
        if any(found != given[0] for found in given):
            bad.append(group)
    return count, len(many), bad


if __name__ == "__main__":
    count, groups, bad = search(FULL)
    print(f"{count} texts, {groups} groups with two or more texts, {len(bad)} with two results")
    print("\n".join(ascii(group) for group in bad))
    raise SystemExit(bool(bad))
