"""The audit of a PDF text layer: compare each word with OCR of the page image (#879).

A text layer can be wrong. A font map can give other characters than the page shows, and hidden
text gives characters that a person cannot see. With ``audit=True``, ``read`` renders each page
that has a text layer and gives the image to ``read/ocr.py``. This module compares the two. A word
that does not agree goes into ``doubt`` with the confidence 0, so ``admit`` gives a value on it to
a person (SPEC §2.1, §4.16).

The words of the two readings are put together by their place, because one reading can have
``$ 95`` where the other has ``$95``. A group of words agrees when its characters are the same:

- The case, the kind of quote and the kind of dash make no difference.
- In a word with no digit, only the letters count. OCR often loses a comma or a full stop.
- In a word with a digit, each character counts, but not a ``.``, ``,``, ``;`` or ``:`` at its end.

- A gap in a number counts, also one beside its sign or its parenthesis. ``$12 345`` and ``$12345``
  do not agree, because the gate reads ``$12`` as a number of its own. ``- $95`` and ``-$95`` do not
  agree, because the gate reads the first one with no sign.

When a group does not agree, a word of it still agrees if one OCR word at its place has the same
characters. A word with no OCR word at its place is not on the page image, so it is hidden text
or the engine did not see it. The audit cannot tell the two apart, and each one goes to a person.

A word of only dots, bullets or private-use characters always agrees: it is a leader or a list mark,
it holds no value, and the engine gives a row of leader dots in another form.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from itertools import islice

from .layout import Box

SHARE = 0.5  # of the smaller height, and of the smaller width for two words that are the same
TOUCH = 0.3  # of the smaller width: two words are in one group
MOST = 64  # OCR words at the place of one word. More is a false box, and the word is in doubt.
# The code points that are one character for the comparison: quotes, double quotes and dashes
_SAME = {
    **dict.fromkeys((0x2018, 0x2019, 0x201A, 0x201B, 0x2032, 0x60, 0xB4), "'"),
    **dict.fromkeys((0x201C, 0x201D, 0x201E, 0x201F, 0x2033, 0xAB, 0xBB), '"'),
    **dict.fromkeys((*range(0x2010, 0x2016), 0x2212, 0xAD), "-"),
}
_MARKS = set(".\u2026\u00b7\u2022\u25cf\u25aa\u25e6")  # leader dots and bullets
Found = tuple[str, Box]


def _plain(text: str) -> str:
    """``text`` as the comparison reads it (module docstring)."""
    out = unicodedata.normalize("NFKC", text.translate(_SAME)).casefold()
    out = "".join(out.split())
    if any(c.isdigit() for c in out):
        return out.rstrip(".,;:")
    return "".join(c for c in out if c.isalnum()) or out


def _mark(text: str) -> bool:
    return all(c in _MARKS or unicodedata.category(c) == "Co" for c in text)


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    """The shared part of two ranges, as a share of the shorter one."""
    shorter = min(a1 - a0, b1 - b0)
    shared = min(a1, b1) - max(a0, b0)
    if shorter <= 0:  # a range with no length is in the other one, or it is not
        return 1.0 if shared >= 0 else 0.0
    return max(0.0, shared / shorter)


def _near(a: Box, b: Box, width: float) -> bool:
    return (
        _overlap(a.top, a.bottom, b.top, b.bottom) >= SHARE
        and _overlap(a.x0, a.x1, b.x0, b.x1) >= width
    )


def _gap(a: str, b: str) -> bool:
    """Whether a gap between the characters ``a`` and ``b`` can give another number."""
    return (
        a in "-+("
        or b == ")"
        or (a.isdigit() and (b.isdigit() or b in ".,-+"))
        or (a in ".," and b.isdigit())
    )


def _joined(words: Sequence[Found]) -> tuple[str, list[int]]:
    """The characters of ``words`` from left to right, and with a digit in them, the places of
    the gaps that can give another number."""
    out = ""
    gaps = []
    for text, _ in sorted(words, key=lambda w: (w[1].x0, w[1].x1)):
        for piece in unicodedata.normalize("NFKC", text.translate(_SAME)).split():
            if out and _gap(out[-1], piece[0]):
                gaps.append(len(out))
            out += piece
    return _plain(out), gaps if any(map(str.isdigit, out)) else []


def agreement(words: Sequence[Found], seen: Sequence[Found]) -> list[bool]:
    """For each word of a page text layer, if it agrees with ``seen``, the OCR words of the same
    page. The boxes are in points from the top-left of the visible page."""
    order = sorted(range(len(seen)), key=lambda j: seen[j][1].top)
    tallest = max((b.bottom - b.top for _, b in seen), default=0.0)
    tops = [seen[j][1].top for j in order]
    near: list[list[int]] = []
    for _, box in words:
        at = (
            order[n]
            for n in _between(tops, box.top - tallest, box.bottom)
            if _near(box, seen[order[n]][1], TOUCH)
        )
        found = list(islice(at, MOST + 1))
        near.append(found if len(found) <= MOST else [])
    # a group: the words that share an OCR word, and their OCR words
    group = list(range(len(words)))

    def root(i: int) -> int:
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    first: dict[int, int] = {}
    for i, js in enumerate(near):
        for j in js:
            group[root(i)] = root(first.setdefault(j, i))
    members: dict[int, tuple[list[int], set[int]]] = {}
    for i, js in enumerate(near):
        mine, theirs = members.setdefault(root(i), ([], set()))
        mine.append(i)
        theirs.update(js)
    out = [False] * len(words)
    for mine, theirs in members.values():
        same = bool(theirs) and _joined([words[i] for i in mine]) == _joined(
            [seen[j] for j in theirs]
        )
        for i in mine:
            text, box = words[i]
            out[i] = (
                same
                or _mark(text)
                or any(
                    _joined([seen[j]]) == _joined([words[i]]) and _near(box, seen[j][1], SHARE)
                    for j in near[i]
                )
            )
    return out


def _between(tops: Sequence[float], low: float, high: float) -> range:
    from bisect import bisect_left, bisect_right

    return range(bisect_left(tops, low), bisect_right(tops, high))
