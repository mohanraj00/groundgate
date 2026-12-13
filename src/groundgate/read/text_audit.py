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
  the same number with each of them: a no-break space for a space, and in a text that is only one
  amount, a space after the currency sign.

So a gap in a number, a gap beside its sign, another dash or minus sign, a superscript, a full stop
and a lost ``%`` each give a doubt, because the gate can read another number from them.

When a group does not agree, a word of it still agrees if one OCR word at its place has the same
characters. Each OCR word counts for one word only, and no other OCR word can be left at that place.
A word with no OCR word at its place is not on the page image, so it is hidden text or the engine
did not see it. The audit cannot tell the two apart, and each one goes to a person.

A word of only dots, bullets or private-use characters always agrees: it is a leader or a list mark,
and the engine gives a row of leader dots in another form.

The gate also reads the words around a number that no item cites, and a doubt on such a word does
not count (#911). So ``audit`` reads each number with the functions of the gate: its qualifiers, its
scale, its sign and the unit beside it. It reads them from the text layer, from the text that the
page shows at the same places, and from the text layer without the words that are not on the page.
If one of these readings is not the same, the number is in doubt. A hidden mark in ``no more than
$5``, or a hidden word in ``$5 million``, gives this doubt. A leader dot or an OCR error in another
word does not. The vocabulary is the base pack, and the units are the built-in units.

The audit lowers the risk, and it does not prove that a text layer is correct. It can miss a word
beside a number if the engine misreads this word, and it does not compare how a label, a heading or
a table header changes a value.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from itertools import islice

from ..text import (
    Token,
    brackets_around,
    builtin_units,
    qualifiers,
    token_scale,
    tokens,
    units_next,
)
from .layout import Box

SHARE = 0.5  # of the smaller height, and of the smaller width for two words that are the same
TOUCH = 0.3  # of the smaller width: two words are in one group
MOST = 64  # OCR words at the place of one word. More is a false box, and the word is in doubt.
AROUND = 400  # characters on each side of a number, more than the gate reads in a usual text
WINDOW = 24  # the default unit_window of a policy
# The units by the form before a number, and by the form after it
_PREFIXES: dict[str, tuple[list[str], list[str]]] = {
    unit: (prefixes, []) for unit, (prefixes, _) in builtin_units().items()
}
_SUFFIXES: dict[str, tuple[list[str], list[str]]] = {
    unit: ([], suffixes) for unit, (_, suffixes) in builtin_units().items()
}
_MARKS = set(".\u2026\u00b7\u2022\u25cf\u25aa\u25e6")  # leader dots and bullets
# One amount with a space after its currency sign, ``$`` here. ``$000`` is a scale.
_AMOUNT = re.compile(r"\(?[-\u2212]?\$( )(?!00)[0-9][0-9.,]*\)?")
Found = tuple[str, Box]


def _plain(text: str) -> str:
    """``text`` as the comparison reads it (module docstring)."""
    out = text.strip().replace("\u00a0", " ")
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
    return _compare(words, seen)[0]


def audit(words: Sequence[Found], gaps: Sequence[str], seen: Sequence[Found]) -> list[bool]:
    """``agreement``, and a number agrees only if the text around it gives it the same reading on
    the page (module docstring). ``gaps`` has the text between each word and the word before it."""
    out, shown, lead, free = _compare(words, seen)
    text, places = _text([t for t, _ in words], {}, gaps)
    hidden = [None if s is None else t for (t, _), s in zip(words, shown, strict=True)]
    others = [_text(*_with_the_rest(words, shown, lead, free), gaps)]
    if None in hidden:
        others.append(_text(hidden, {}, gaps))
    starts, ends = [a for a, _ in places], [b for _, b in places]
    numbers = [{t.start: t for t in tokens(other)} for other, _ in others]
    agrees = list(out)
    for token in tokens(text):
        mine = range(bisect_right(ends, token.start), bisect_left(starts, token.end))
        if not any(out[i] for i in mine):
            continue
        for (other, at), found in zip(others, numbers, strict=True):
            same = found.get(at[mine[0]][0] + token.start - places[mine[0]][0])
            if same is None or not _same_reading(text, token, other, same):
                for i in mine:
                    agrees[i] = False
    return agrees


def _compare(
    words: Sequence[Found], seen: Sequence[Found]
) -> tuple[list[bool], list[str | None], dict[int, str], list[Found]]:
    """``agreement``, the text that the page shows for each word, the text before a word, and the
    OCR words that have no word at their place. The text is None for a word that is not on the
    page, and the first word of a group can have the text of the others."""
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
    shown: list[str | None] = [None] * len(words)
    lead: dict[int, str] = {}
    for mine, theirs in members.values():
        same = bool(theirs) and _joined([words[i] for i in mine]) == _joined(
            [seen[j] for j in theirs]
        )
        if same and any(_exact(words[i][0]) for i in mine):
            for i in mine:
                out[i], shown[i] = True, words[i][0]
            continue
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
                    shown[i] = text if _exact(text) else seen[j][0]
                    break
        for i in mine:
            alone = shown[i] is not None and all(j in pairs for j in near[i])
            out[i] = same or alone or _mark(words[i][0])
        # the other OCR words of the group, in their order between the words with a pair
        in_line = sorted(theirs, key=lambda j: (seen[j][1].x0, seen[j][1].x1))
        free = [i for i in mine if shown[i] is None] if len(pairs) < len(theirs) else []
        for i in free:
            shown[i] = ""
        before: list[str] = []
        last: int | None = None
        for j in in_line:
            if j in pairs:
                if before:
                    lead[pairs[j]] = " ".join(before)
                    before = []
                last = pairs[j]
            elif last is None:
                before.append(seen[j][0])
            else:
                shown[last] = f"{shown[last]} {seen[j][0]}"
        if before:
            shown[mine[0]] = " ".join(before)
    used = {j for js in near for j in js}
    return out, shown, lead, [w for j, w in enumerate(seen) if j not in used]


def _exact(text: str) -> bool:
    """If ``_plain`` permits only differences that the gate reads as the same number."""
    return any(c.isnumeric() or c in "%\u2030" or _currency(c) for c in text)


def _with_the_rest(
    words: Sequence[Found],
    shown: Sequence[str | None],
    lead: Mapping[int, str],
    free: Sequence[Found],
) -> tuple[list[str | None], dict[int, str]]:
    """``shown`` and ``lead`` with each OCR word that has no word at its place. So a scale word that
    only the page has counts too. It goes after the nearest word to its left, or else before the
    nearest one to its right. If its line has no word, it goes after the nearest word above it, and
    before the nearest one below it."""
    order = sorted(range(len(words)), key=lambda i: words[i][1].top)
    tallest = max((b.bottom - b.top for _, b in words), default=0.0)
    tops = [words[i][1].top for i in order]
    after: dict[int, list[Found]] = {}
    before: dict[int, list[Found]] = {}
    alone: list[Found] = []
    for text, box in free:
        line = [
            i
            for n in _between(tops, box.top - tallest, box.bottom)
            if _overlap(box.top, box.bottom, words[i := order[n]][1].top, words[i][1].bottom)
            >= SHARE
        ]
        middle = box.x0 + box.x1
        left = [i for i in line if words[i][1].x0 + words[i][1].x1 <= middle]
        if left:
            after.setdefault(max(left, key=lambda i: (words[i][1].x1, i)), []).append((text, box))
        elif line:
            before.setdefault(min(line, key=lambda i: (words[i][1].x0, i)), []).append((text, box))
        else:
            alone.append((text, box))
    for text, box in _lines(alone):
        here = bisect_left(tops, box.top)
        above, below = order[max(0, here - MOST) : here], order[here : here + MOST]
        if above:  # the last one of the words that are as near
            i = min(above, key=lambda i: (*_distance(box, words[i][1]), -words[i][1].x1))
            after.setdefault(i, []).append((text, box))
        if below:
            i = min(below, key=lambda i: (*_distance(box, words[i][1]), words[i][1].x0))
            before.setdefault(i, []).append((text, box))
    out, first = list(shown), dict(lead)
    for i, found in after.items():
        out[i] = " ".join([*filter(None, [out[i]]), *(line for line, _ in _lines(found))])
    for i, found in before.items():
        first[i] = " ".join([*(line for line, _ in _lines(found)), *filter(None, [first.get(i)])])
    return out, first


def _lines(words: Sequence[Found]) -> list[Found]:
    """The lines of ``words`` from top to bottom, each with its text from left to right and its
    box. Two words of one line can have tops that are not the same."""
    lines: list[list[Found]] = []
    for word in sorted(words, key=lambda w: w[1].top + w[1].bottom):
        last = lines[-1][0][1] if lines else None
        if last and _overlap(last.top, last.bottom, word[1].top, word[1].bottom) >= SHARE:
            lines[-1].append(word)
        else:
            lines.append([word])
    out = []
    for line in lines:
        line.sort(key=lambda w: (w[1].x0, w[1].x1))
        boxes = [b for _, b in line]
        out.append(
            (
                " ".join(t for t, _ in line),
                Box(
                    boxes[0].page,
                    min(b.x0 for b in boxes),
                    min(b.top for b in boxes),
                    max(b.x1 for b in boxes),
                    max(b.bottom for b in boxes),
                ),
            )
        )
    return out


def _distance(a: Box, b: Box) -> tuple[float, float]:
    """The distance between two boxes on different lines: between the lines, then on the line."""
    return (
        max(a.top - b.bottom, b.top - a.bottom),
        max(0.0, a.x0 - b.x1, b.x0 - a.x1),
    )


def _text(
    words: Sequence[str | None], lead: Mapping[int, str], gaps: Sequence[str]
) -> tuple[str, list[tuple[int, int]]]:
    """The text of the words, and the place of each word. ``lead`` has the text before a word. An
    absent word has no length, and of the gaps beside it only the widest stays."""
    parts: list[str] = []
    places: list[tuple[int, int]] = []
    size, gap = 0, ""
    for i, (word, space) in enumerate(zip(words, gaps, strict=True)):
        gap = max(gap, space, key=lambda s: (s.count("\n"), "\t" in s, len(s)))
        for part, is_word in ((lead.get(i), False), (word, True)):
            if part:
                before = gap if parts else ""
                parts += [before, part]
                size += len(before)
                gap = " "
            if is_word:
                places.append((size, size + len(part or "")))
            size += len(part or "")
        if word:
            gap = ""
    return "".join(parts), places


def _same_reading(text: str, token: Token, other: str, same: Token) -> bool:
    around = text[max(0, token.start - AROUND) : token.end + AROUND]
    if around == other[max(0, same.start - AROUND) : same.end + AROUND]:
        return token.value == same.value and token.end - token.start == same.end - same.start
    return _reading(text, token) == _reading(other, same)


def _reading(text: str, token: Token) -> tuple[object, ...]:
    """What the gate reads from the text around a number (SPEC §4.1 to §4.3, and §4.6)."""
    start = max(0, token.start - AROUND)
    near = text[start : token.end + AROUND]
    at = Token(token.start - start, token.end - start, token.value)
    return (
        text[token.start : token.end],
        token.value,
        qualifiers(near, at),
        token_scale(near, at),
        units_next(near, at, _PREFIXES, WINDOW),
        units_next(near, at, _SUFFIXES, WINDOW),
        [u for u, (p, _) in _PREFIXES.items() if brackets_around(near, at, p)],
    )


def _between(tops: Sequence[float], low: float, high: float) -> range:
    return range(bisect_left(tops, low), bisect_right(tops, high))
