"""The audit of a PDF text layer: compare each word with OCR of the page image (#879).

A text layer can be wrong. A font map can give other characters than the page shows, and hidden
text gives characters that a person cannot see. With ``audit=True``, ``read`` renders each page
that has a text layer and gives the image to ``read/ocr.py``. This module compares the two. A word
that does not agree goes into ``doubt`` with the confidence 0, so ``admit`` gives a value on it to
a person (SPEC §2.1, §4.16).

The words of the two readings are put together by their place, because one reading can have
``$ 95`` where the other has ``$95``. A group of words agrees when its characters are the same:

- In a group with no digit and no sign of a currency or a percent, the case, a space and the form
  of a quote or a dash make no difference, and a mark after the last letter makes none, except a
  full stop. Each other mark counts, before the first letter and between two letters: the gate
  compares a string value with its text as it is (SPEC §4.4), so ``ABCD`` does not agree with
  ``AB-CD``. A mark before the first letter also counts because the gate does not read the scale
  word of ``$5 -million``.
- Each other group must have equal texts. Only two differences are permitted, because the gate reads
  the same number with each of them: a no-break space for a space, and in a text that is only one
  amount, a space after the currency sign.

So a gap in a number, a gap beside its sign, another dash or minus sign, a superscript, a full stop
and a lost ``%`` each give a doubt, because the gate can read another number from them.

When a group does not agree, a word of it still agrees if one OCR word at its place has the same
characters. Each OCR word counts for one word only, and no other OCR word can be left at that place.
A word with no OCR word at its place is not on the page image, so it is hidden text or the engine
did not see it. The audit cannot tell the two apart, and each one goes to a person.

A word of only dots, bullets or private-use characters agrees if the engine sees such a word at
its place: it is a leader or a list mark, and the engine gives a row of leader dots in another
form. With no such word, it can be a hidden string value, so it is in doubt.

The gate also reads the words around a number that no item cites, and a doubt on such a word does
not count (#911). So ``audit`` reads each number with the functions of the gate: its qualifiers, its
scale, its sign and the unit beside it. It reads them from the text layer, from the text that the
page shows at the same places, and from the text layer without the words that are not on the page.
If one of these readings is not the same, the number is in doubt. A hidden mark in ``no more than
$5``, or a hidden word in ``$5 million``, gives this doubt. A leader dot or an OCR error in another
word does not. The vocabulary is the base pack, and the units are the built-in units. The first unit
after the number, up to the end of its sentence, must have the same place, the same form and the
same per-unit word in each reading, so each ``unit_window`` of a policy gives the same unit. So must
each form that the gate reads where it cuts its search, such as ``percent`` in ``percentile``. A
minus before a currency sign (``signed_currency``, SPEC §3.3) must be the same too. Each check reads
the whole text, as the gate does, and the qualifiers read the whole sentence of the number, such as
a ``between`` six long words before it. ``audit_pages`` reads the pages of a document in one text,
because the gate reads the words around a number across a page break.

The audit lowers the risk, and it does not prove that a text layer is correct. It can miss a word
beside a number if the engine misreads this word, and it does not compare how a label, a heading or
a table header changes a value. A string value can differ from the page in its case, in a space or
in the form of a quote or a dash, because an engine does not read these reliably.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from functools import lru_cache
from itertools import islice

from ..text import (
    _SENTENCE_END,
    _VOCAB,
    Token,
    _ends_sentence,
    brackets_around,
    builtin_units,
    currency_unit,
    negative_amount,
    qualifiers,
    sentence_index,
    token_scale,
    tokens,
    units_next,
)
from .layout import Box

SHARE = 0.5  # of the smaller height, and of the smaller width for two words that are the same
TOUCH = 0.3  # of the smaller width: two words are in one group
MOST = 64  # OCR words at the place of one word. More is a false box, and the word is in doubt.
AROUND = 400  # the unit window of a prefix, and the characters on each side of a qualifier sentence
# The units by the form before a number, and by the form after it
_PREFIXES: dict[str, tuple[list[str], list[str]]] = {
    unit: (prefixes, []) for unit, (prefixes, _) in builtin_units().items()
}
_SUFFIXES: dict[str, tuple[list[str], list[str]]] = {
    unit: ([], suffixes) for unit, (_, suffixes) in builtin_units().items()
}
# the currency units, with their forms, for the sign of an amount (SPEC §3.3, ``signed_currency``)
_CURRENCIES = [(u, [*p, *s]) for u, (p, s) in builtin_units().items() if currency_unit(u, p)]
# the forms of a quote and of a dash that an engine does not tell apart
_FORMS = str.maketrans(
    {c: "'" for c in "\u2018\u2019\u201a\u201b\u2032`"}
    | {c: '"' for c in "\u201c\u201d\u201e\u2033"}
    | {c: "-" for c in "\u2010\u2011\u2012\u2013"}
)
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
    body = out[places[0] : places[-1] + 1].translate(_FORMS).replace(" ", "").casefold()
    return before.replace(" ", "") + body + ("." if "." in after else "")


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


def audit(
    words: Sequence[Found], gaps: Sequence[str], seen: Sequence[Found], end: str = ""
) -> list[bool]:
    """``agreement``, and a number agrees only if the text around it gives it the same reading on
    the page (module docstring). ``gaps`` has the text between each word and the word before it,
    and ``end`` the text after the last word."""
    return audit_pages([(words, gaps, seen)], end)[0]


def audit_pages(
    pages: Sequence[tuple[Sequence[Found], Sequence[str], Sequence[Found] | None]],
    end: str = "",
) -> list[list[bool]]:
    """``audit`` for the pages of one document, in their order. The reading of a number takes the
    words of each page, so a page break between a number and its scale word is no gap. A page with
    None for its OCR words is not compared: each of its words agrees, as it is. ``end`` is the
    text after the last word of the document, such as the tabs of empty cells."""
    words: list[Found] = []
    gaps: list[str] = []
    out: list[bool] = []
    shown: list[str | None] = []
    rest: list[str | None] = []
    lead: dict[int, str] = {}
    for page, between, seen in pages:
        base = len(words)
        here: list[str | None]
        first: dict[int, str]
        with_rest: list[str | None]
        if seen is None:
            agrees, here, first = [True] * len(page), [t for t, _ in page], {}
            with_rest = list(here)
        else:
            agrees, here, first, free = _compare(page, seen)
            with_rest, first = _with_the_rest(page, here, first, free)
        words += page
        gaps += between
        out += agrees
        shown += here
        rest += with_rest
        lead |= {base + i: t for i, t in first.items()}
    agrees = _numbers(words, gaps, end, out, shown, rest, lead)
    split, at = [], 0
    for page, _, _ in pages:
        split.append(agrees[at : at + len(page)])
        at += len(page)
    return split


def _numbers(
    words: Sequence[Found],
    gaps: Sequence[str],
    end: str,
    out: Sequence[bool],
    shown: Sequence[str | None],
    rest: Sequence[str | None],
    lead: Mapping[int, str],
) -> list[bool]:
    """``out``, and each word of a number is in doubt if the text around the number does not give
    it the same reading on the page (module docstring)."""
    text, places = _text([t for t, _ in words], {}, gaps, end)
    hidden = [None if s is None else t for (t, _), s in zip(words, shown, strict=True)]
    others = [_text(rest, lead, gaps, end)]
    if None in hidden:
        others.append(_text(hidden, {}, gaps, end))
    numbers = [{t.start: t for t in tokens(other)} for other, _ in others]
    agrees = list(out)
    with sentence_index():  # one read of the number tokens of each sentence (#346)
        _doubt_numbers(text, places, others, numbers, out, agrees)
    return agrees


def _doubt_numbers(
    text: str,
    places: list[tuple[int, int]],
    others: list[tuple[str, list[tuple[int, int]]]],
    numbers: list[dict[int, Token]],
    out: Sequence[bool],
    agrees: list[bool],
) -> None:
    """Set ``agrees`` to False for each word of a number of ``text`` that ``others`` read in a
    different way."""
    starts, ends = [a for a, _ in places], [b for _, b in places]
    for token in tokens(text):
        mine = range(bisect_right(ends, token.start), bisect_left(starts, token.end))
        if not any(out[i] for i in mine):
            continue
        for (other, at), found in zip(others, numbers, strict=True):
            same = found.get(at[mine[0]][0] + token.start - places[mine[0]][0])
            if same is None or not _same_reading(text, token, other, same):
                for i in mine:
                    agrees[i] = False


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
            leader = _mark(words[i][0]) and any(_mark(seen[j][0]) for j in near[i])
            out[i] = same or alone or leader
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
    words: Sequence[str | None], lead: Mapping[int, str], gaps: Sequence[str], end: str
) -> tuple[str, list[tuple[int, int]]]:
    """The text of the words, and the place of each word. ``lead`` has the text before a word. An
    absent word has no length, and of the gaps beside it only the widest stays. The text before
    the first word and ``end`` after the last word stay too, such as the tab of an empty cell."""
    parts: list[str] = []
    places: list[tuple[int, int]] = []
    size, gap = 0, ""
    for i, (word, space) in enumerate(zip(words, gaps, strict=True)):
        gap = max(gap, space, key=_width)
        for part, is_word in ((lead.get(i), False), (word, True)):
            if part:
                parts += [gap, part]
                size += len(gap)
                gap = " "
            if is_word:
                places.append((size, size + len(part or "")))
            size += len(part or "")
        if word:
            gap = ""
    return "".join([*parts, max(gap, end, key=_width)]), places


def _width(gap: str) -> tuple[int, bool, int]:
    """The order of two gaps beside an absent word: the line breaks, a tab, then the length."""
    return gap.count("\n"), "\t" in gap, len(gap)


@lru_cache(maxsize=4)
def _qualifier_ends(text: str) -> tuple[list[int], list[int]]:
    """The starts and the ends of the sentence ends of ``text`` that end the sentence of the
    qualifier window (SPEC §4.2, ``sentence`` with ``qualifiers``), in order."""
    found = [m.span() for m in _SENTENCE_END.finditer(text) if _ends_sentence(text, m)]
    return [a for a, _ in found], [b for _, b in found]


@lru_cache(maxsize=64)
def _cut(text: str, start: int, end: int) -> str:
    """``text[start:end]``, one object for each span, so that the index of ``sentence_index``
    reads the number tokens of one sentence once."""
    return text[start:end]


def _qualifier_text(text: str, token: Token) -> tuple[str, Token]:
    """The sentence of the qualifier window of ``token``, with ``AROUND`` characters on each
    side, and the token in it. The gate reads the qualifiers of a number only in that sentence,
    so it reads the same qualifiers there as in all of ``text``. The characters on each side
    keep each sentence end at its edge as the gate reads it."""
    starts, ends = _qualifier_ends(text)
    i = bisect_right(ends, token.start)
    left = ends[i - 1] if i else 0
    j = bisect_left(starts, token.start)
    right = starts[j] if j < len(starts) else len(text)
    start = max(0, left - AROUND)
    return _cut(text, start, right + AROUND), Token(
        token.start - start, token.end - start, token.value
    )


@lru_cache(maxsize=8)
def _qualifiers(cut: str, token: Token) -> frozenset[str]:
    """``qualifiers`` of ``token`` in ``cut``. A sentence that is the same in the two texts, with
    the number at the same place, is read once."""
    return frozenset(qualifiers(cut, token))


def _same_reading(text: str, token: Token, other: str, same: Token) -> bool:
    if token.value != same.value or text[token.start : token.end] != other[same.start : same.end]:
        return False
    return _reading(text, token) == _reading(other, same)


def _reading(text: str, token: Token) -> tuple[object, ...]:
    """What the gate reads from the text around a number (SPEC §4.1 to §4.3, and §4.6). Each
    check reads all of ``text``, as the gate does. Only the qualifiers read the sentence of
    ``_qualifier_text``, which gives the same result in less time."""
    return (
        _qualifiers(*_qualifier_text(text, token)),
        token_scale(text, token),
        units_next(text, token, _PREFIXES, AROUND),
        _unit_reading(text, token),
        [u for u, (p, _) in _PREFIXES.items() if brackets_around(text, token, p)],
        [u for u, forms in _CURRENCIES if negative_amount(text, token, u, forms)],
    )


def _suffix_re(suffix: str, *, after_token: bool = False) -> re.Pattern[str]:
    """A suffix as the gate finds it (SPEC §4.3, ``_first_suffix``). The gate searches from the
    end of the token, so a suffix there has no check of the character before it
    (``after_token``). Each other suffix is in a lookahead, so that ``finditer`` gives each place
    where one starts."""
    pat = re.escape(suffix)
    if suffix[-1].isalnum():
        pat += r"(?![A-Za-z0-9])"
    if after_token:
        return re.compile(pat)
    if suffix[0].isalnum():
        pat = r"(?<![A-Za-z0-9])" + pat
    return re.compile(f"(?=({pat}))")


_SUFFIX_FORMS = sorted({s for _, forms in _SUFFIXES.values() for s in forms})
_SUFFIX_RES = [_suffix_re(s) for s in _SUFFIX_FORMS]
# A suffix that ends with a letter or a digit, with a letter or a digit after it. The gate cuts
# its search after the window and the longest form (``_first_suffix``), so it reads such a
# suffix as a unit when the cut is directly after it. First with the check of the character
# before it, then at the end of a token, where the gate has no such check.
_CUT_FORMS = [s for s in _SUFFIX_FORMS if s[-1].isalnum()]
_CUT_RES = [
    re.compile(("(?<![A-Za-z0-9])" if s[0].isalnum() else "") + f"(?=({re.escape(s)})[A-Za-z0-9])")
    for s in _CUT_FORMS
]
_CUT_AT_TOKEN = [re.compile(f"{re.escape(s)}(?=[A-Za-z0-9])") for s in _CUT_FORMS]
# the suffixes at the end of a token, the longest first
_AT_TOKEN = [_suffix_re(s, after_token=True) for s in sorted(_SUFFIX_FORMS, key=len, reverse=True)]


@lru_cache(maxsize=8)
def _sentence_marks(text: str) -> tuple[list[int], list[int]]:
    """The starts and the ends of the sentence ends of ``text`` (SPEC §4.2), in order."""
    found = [m.span() for m in _SENTENCE_END.finditer(text)]
    return [a for a, _ in found], [b for _, b in found]


def _sentence_span(text: str, pos: int) -> tuple[int, int]:
    """Where the search for a sentence end starts before ``pos``, and the end of the sentence of
    ``pos``: the first sentence end that starts at ``pos`` or later, as ``sentence`` finds it."""
    starts, ends = _sentence_marks(text)
    i = bisect_left(starts, pos)
    left = ends[i - 1] if i else 0
    if left > pos:  # a sentence end holds pos, so a search from pos can find another one
        m = _SENTENCE_END.search(text, pos)
        return pos, len(text) if m is None else m.start()
    return left, starts[i] if i < len(starts) else len(text)


@lru_cache(maxsize=256)
def _suffix_places(text: str, left: int, right: int) -> list[tuple[int, int, str]]:
    """Each unit suffix that starts in ``text[left:right]`` and ends there, as (start, minus
    the length, suffix), in order: the earliest first, and the longest first at a tie."""
    found = [
        (m.start(), -len(m.group(1)), m.group(1))
        for pattern in _SUFFIX_RES
        for m in pattern.finditer(text, left, right)
    ]
    return sorted(found)


@lru_cache(maxsize=256)
def _cut_places(text: str, left: int, right: int) -> list[tuple[int, int, str]]:
    """Each suffix of ``_CUT_RES`` that starts in ``text[left:right]``, as (start, minus the
    length, suffix), in order."""
    found = [
        (m.start(), -len(m.group(1)), m.group(1))
        for pattern in _CUT_RES
        for m in pattern.finditer(text, left, right)
    ]
    return sorted(found)


def _unit_reading(text: str, token: Token) -> tuple[object, ...]:
    """The first unit after ``token`` (``_first_unit``), and each suffix that the gate reads as a
    unit after it when its search is cut directly after the suffix (``_CUT_RES``), up to the place
    of the first unit. Each one has its place after the token, its form and whether a per-unit
    follows it. So each ``unit_window`` of a policy, and each set of units, gives the same unit
    in two texts with the same reading."""
    first = _first_unit(text, token)
    left, right = _sentence_span(text, token.start)
    limit = right if first is None else token.end + first[0]
    cuts = [
        (0, m.group(), _per_unit(text, m.end()))
        for pattern in _CUT_AT_TOKEN
        if (m := pattern.match(text, token.end, right)) is not None
    ]
    if right > token.end:
        places = _cut_places(text, left, right)
        i = bisect_left(places, (token.end + 1, -len(text) - 1, ""))
        for start, _, suffix in islice(places, i, None):
            if start > limit:
                break
            cuts.append((start - token.end, suffix, _per_unit(text, start + len(suffix))))
    return first, tuple(sorted(cuts))


def _first_unit(text: str, token: Token) -> tuple[int, str, bool] | None:
    """The first unit after ``token`` in its sentence, as the gate finds it with a window of each
    size (SPEC §4.3, #879): its place after the end of the token, its form, and whether a per-unit
    follows it, as in ``USD/kg``. A policy can give any ``unit_window``, so the audit has no
    window here. None when the sentence has no unit after the token."""
    left, right = _sentence_span(text, token.start)
    if right <= token.end:
        return None
    for pattern in _AT_TOKEN:  # the earliest place, and the longest form there
        m = pattern.match(text, token.end, right)
        if m is not None:
            return 0, m.group(), _per_unit(text, m.end())
    places = _suffix_places(text, left, right)
    i = bisect_left(places, (token.end + 1, -len(text) - 1, ""))
    if i == len(places):
        return None
    start, _, suffix = places[i]
    return start - token.end, suffix, _per_unit(text, start + len(suffix))


def _per_unit(text: str, end: int) -> bool:
    """Whether a per-unit follows the unit that ends at ``end``, as ``units_next`` reads it."""
    return _VOCAB.get()._PER_UNIT.match(text, end) is not None


def _between(tops: Sequence[float], low: float, high: float) -> range:
    return range(bisect_left(tops, low), bisect_right(tops, high))
