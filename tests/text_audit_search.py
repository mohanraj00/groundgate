"""Two searches for a text layer that the audit lets through, but that the gate reads in another way
than the page (#879).

The first one makes each text of some parts, up to a size. There is no random part and no seed. It
puts the texts that ``text_audit`` takes as equal, as one word or word for word, into one group. In
one group, ``admit`` must admit the same values for each text.

The second one takes lines of a page with $5 and makes each text layer that differs from the line in
one word. It also takes away all words before or after the number. The gate must admit no value from
the layer that it does not admit from the page.

``test_text_audit.py`` runs the small forms. This command runs the full forms in about 5 minutes:

    uv run python tests/text_audit_search.py
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from collections.abc import Iterator, Sequence

from groundgate import admit
from groundgate.read.layout import Box
from groundgate.read.text_audit import Found, _plain, audit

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
    return out | {n * power for n in out for power in (1000, 1_000_000)}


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


# Lines of a page, and the marks and the words that the layer can have in addition
LINES = [
    "$5",
    "no more than $5",
    "up to $5",
    "not more than $5",
    "at least $5",
    "about $5",
    "$5 or less",
    "$5 or more",
    "$5 million",
    "$5 thousand or less",
    "between $5 and $9",
    "$5 to $9",
    "$5 - $9",
    "( $5 )",
    "- $5",
    "$5 USD",
    "$5 per month",
    "paid $5 and",
    "less than a total of $5",
]
HIDDEN = [
    ".",
    ",",
    ";",
    ":",
    "-",
    "(",
    ")",
    "\u2022",
    "\u00b7",
    "\u2026",
    "....",
    "xx",
    "7",
    "not",
    "million",
    "$",
    "\u20ac",
    "USD",
]
VALUES = (5, -5, 5000, -5000, 5_000_000, -5_000_000)


def placed(words: list[str], shape: str = "line") -> list[Found]:
    """Each word at its place on one line. With ``shape``, the tops of the line are not the same, or
    the page has a line break before or after the number."""
    out, x, top = [], 0.0, 0.0
    for n, word in enumerate(words):
        if (n and (shape, word) == ("before", "$5")) or (shape, words[n - 1]) == ("after", "$5"):
            x, top = 0.0, 15.0
        up = n % 2 * 1.5 if shape == "uneven" else 0.0
        out.append((word, Box(1, x, top + up, x + 6 * len(word), top + up + 10)))
        x += 6 * len(word) + 4
    return out


def gaps(words: list[Found]) -> list[str]:
    """The text before each word: a line break if the word starts a line."""
    pairs = itertools.pairwise(words)
    return ["", *("\n" if b.top - a.top > 5 else " " for (_, a), (_, b) in pairs)][: len(words)]


def layers(page: list[Found], hidden: list[str]) -> Iterator[list[Found]]:
    """The text layers that differ from the page in one word: a hidden word in a gap or on top of
    a word, a mark in a word, another word, and no word, also with a wider word at its place. And
    the layers that have only the words up to the number, those from it, and the number."""
    number = next(i for i, (word, _) in enumerate(page) if word == "$5")
    yield from (page[: number + 1], page[number:], [page[number]])
    for n, (word, box) in enumerate(page):

        def put(text: str, left: float, right: float, box: Box = box) -> Found:
            return text, Box(1, left, box.top, right, box.bottom)

        for text in hidden:
            for left, right in (
                (box.x0 - 3, box.x0 - 1),
                (box.x0, box.x1),
                (box.x1 + 1, box.x1 + 3),
            ):
                after = left > box.x0
                yield [*page[: n + after], put(text, left, right), *page[n + after :]]
            for cut in range(len(word) + 1) if word != "$5" else ():
                yield [*page[:n], (word[:cut] + text + word[cut:], box), *page[n + 1 :]]
            if word != "$5":
                yield [*page[:n], (text, box), *page[n + 1 :]]
        if word != "$5":
            rest = [*page[:n], *page[n + 1 :]]
            yield rest
            for m in {max(0, n - 1), min(n, len(rest) - 1)}:  # a word that covers the lost word
                text, near = rest[m]
                if abs(near.top - box.top) < 5:
                    wide = put(text, min(box.x0, near.x0), max(box.x1, near.x1), near)
                    yield [*rest[:m], wide, *rest[m + 1 :]]


def given(words: list[Found], agrees: list[bool]) -> set[tuple[str, int]]:
    """The values of $5 that ``admit`` admits, with the label before the line, after it, and
    directly before the number. A full stop in the line cuts only the first two from the number. The
    candidate cites the number, or all of the text from it."""
    out = set()
    for beside in (False, True):
        text, doubt, at = "" if beside else "Fee", [], 0
        for (word, _), gap, good in zip(words, gaps(words), agrees, strict=True):
            text += gap or ("" if beside else " ")
            if word == "$5":
                text += "Fee " if beside else ""
                at = len(text.encode())
            start = len(text.encode())
            text += word
            if not good:
                doubt.append({"start": start, "end": len(text.encode()), "confidence": 0})
        end = len(text.encode())
        text += "\n" if beside else " Fee\n"
        for cited, stop in (("number", at + 2), ("rest", end)):
            for label in (at - 4,) if beside else (0, end + 1):
                for value in VALUES:
                    row = {"id": "c1", "field": "fee", "value": value, "unit": "USD", "evidence": [
                        {"source": "document", "role": "value", "start": at, "end": stop},
                        {"source": "document", "role": "field", "start": label, "end": label + 3},
                    ]}  # fmt: skip
                    (decision,) = admit(text, SCHEMA, [row], doubt=doubt).decisions
                    if decision.outcome == "admitted":
                        out.add((cited, value))
    return out


def search_lines(lines: list[str], hidden: list[str]) -> tuple[int, int, list[str]]:
    """The number of layers, how many of them the gate reads as a value that the page does not give
    if nothing is in doubt, and the layers for which the audit does not stop this."""
    count, wrong, bad = 0, 0, []
    for line, shape in itertools.product(lines, ("line", "uneven", "before", "after")):
        page = placed(line.split(), shape)
        right = {value for _, value in given(page, [True] * len(page))}
        for layer in layers(page, hidden):
            count += 1
            if {value for _, value in given(layer, [True] * len(layer))} <= right:
                continue
            wrong += 1
            if not {value for _, value in given(layer, audit(layer, gaps(layer), page))} <= right:
                bad.append(" ".join(t for t, _ in layer) + " | " + line + " | " + shape)
    return count, wrong, bad


if __name__ == "__main__":
    count, groups, bad = search(FULL)
    print(f"{count} texts, {groups} groups with two or more texts, {len(bad)} with two results")
    print("\n".join(ascii(group) for group in bad))
    layers_, wrong, missed = search_lines(LINES, HIDDEN)
    print(
        f"{layers_} layers, {wrong} give a wrong value with no audit, {len(missed)} with the audit"
    )
    print("\n".join(ascii(line) for line in missed))
    raise SystemExit(bool(bad or missed))
