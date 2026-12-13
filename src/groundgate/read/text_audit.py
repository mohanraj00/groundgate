"""The audit of a PDF text layer: compare each word with OCR of the page image (#879).

A text layer can be wrong. A font map can give other characters than the page shows, and hidden
text gives characters that a person cannot see. With ``audit=True``, ``read`` renders each page
that has a text layer and gives the image to ``read/ocr.py``. This module compares the two. A word
that does not agree goes into ``doubt`` with the confidence 0, so ``admit`` gives a value on it to
a person (SPEC §2.1, §4.16).

The words of the two readings are put together by their place, because one reading can have
``$ 95`` where the other has ``$95``. A group of words agrees when its characters are the same:

- In a group with no digit and no sign of a currency or a percent, the case makes no difference, and
  a mark in the group or at its end makes none, except a full stop at the end. A mark before the
  first letter counts, because the gate does not read the scale word of ``$5 -million``.
- Each other group must have equal texts. Only two differences are permitted, because the gate reads
  the same number with each of them: another kind of space, and in a text that is only one amount,
  a space after the currency sign.

So a gap in a number, a gap beside its sign, another dash or minus sign, a superscript, a full stop
and a lost ``%`` each give a doubt, because the gate can read another number from them.

When a group does not agree, a word of it still agrees if one OCR word at its place has the same
characters. Each OCR word counts for one word only, and no other OCR word can be left at that place.
A word with no OCR word at its place is not on the page image, so it is hidden text or the engine
did not see it. The audit cannot tell the two apart, and each one goes to a person.

A word of only dots, bullets or private-use characters always agrees: it is a leader or a list mark,
it holds no value, and the engine gives a row of leader dots in another form.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from itertools import islice

from .layout import Box

SHARE = 0.5  # of the smaller height, and of the smaller width for two words that are the same
TOUCH = 0.3  # of the smaller width: two words are in one group
MOST = 64  # OCR words at the place of one word. More is a false box, and the word is in doubt.
_MARKS = set(".\u2026\u00b7\u2022\u25cf\u25aa\u25e6")  # leader dots and bullets
# One amount with a space after its currency sign, ``$`` here. ``$000`` is a scale.
_AMOUNT = re.compile(r"\(?[-\u2212]?\$( )(?!00)[0-9][0-9.,]*\)?")
Found = tuple[str, Box]


def _plain(text: str) -> str:
    """``text`` as the comparison reads it (module docstring)."""
    out = " ".join(text.split())
    if any(c.isnumeric() for c in out):
        one = _AMOUNT.fullmatch("".join("$" if _currency(c) else c for c in out))
        return out.replace(" ", "", 1) if one and one[1] else out
    if any(c in "%‰" or _currency(c) for c in out):
        return out
    places = [i for i, c in enumerate(out) if c.isalnum()]
    if not places:
        return out
    before, after = out[: places[0]], out[places[-1] + 1 :]
    letters = "".join(out[i] for i in places).casefold()
    return before.replace(" ", "") + letters + ("." if "." in after else "")


def _currency(c: str) -> bool:
    return unicodedata.category(c) == "Sc"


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


def _joined(words: Sequence[Found]) -> str:
    return _plain(" ".join(t for t, _ in sorted(words, key=lambda w: (w[1].x0, w[1].x1))))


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
        pairs: dict[int, int] = {}  # an OCR word and its one word
        for i in [] if same else mine:
            text, box = words[i]
            for j in near[i]:
                if (
                    j not in pairs
                    and _plain(seen[j][0]) == _plain(text)
                    and _near(box, seen[j][1], SHARE)
                ):
                    pairs[j] = i
                    break
        paired = set(pairs.values())
        for i in mine:
            alone = i in paired and all(j in pairs for j in near[i])
            out[i] = same or alone or _mark(words[i][0])
    return out


def _between(tops: Sequence[float], low: float, high: float) -> range:
    from bisect import bisect_left, bisect_right

    return range(bisect_left(tops, low), bisect_right(tops, high))
