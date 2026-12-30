"""The number report of a cited answer (SPEC §4.21, #941).

``check_numbers`` says if each number of a model answer is printed in a passage that the answer
cites. It is apart from ``admit``: it changes no decision and no receipt, and no model is in it.
"""

from __future__ import annotations

import bisect
import functools
import heapq
import io
import re
import unicodedata
from array import array
from collections import deque
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import chain, groupby, pairwise
from typing import Any

from .admit import _MONTH_ABBREVIATIONS, _MONTH_NAMES, _dates
from .canonical import Offsets, digest, is_nfc
from .fold import fold_text, folded_word
from .model import DATE_FORMATS
from .text import (
    BASE_VOCABULARY,
    Token,
    _ends_sentence,
    _name_pattern,
    canonical,
    heading_reach,
    normalize_ws,
    qualifier_spans,
    scale_span,
    scaled_value,
    tokens,
    using,
)
from .unicode13 import first_unsettled

FORMAT = "answer-numbers@1"
MAX_ANSWER = 65_536  # UTF-8 bytes
MAX_PASSAGES = 128
MAX_WORD = 64  # the code points of a place where a changed word can be
MAX_PASSAGE_BYTES = 262_144  # UTF-8 bytes of all the passages together
MAX_EXPRESSIONS = 10_000  # in the answer and the passages together
_CONTEXT = 500  # the most code points of a sentence that are read before and after a number

_ID = re.compile(r"[A-Za-z][A-Za-z0-9._:-]{0,127}")
_BEFORE = "([{\"'\u201c\u2018\u00ab~\u2248<>\u2264\u2265"
_AFTER = ")]}\"'\u201d\u2019\u00bb.,;:!?"
_MARKS = "*_"  # the emphasis marks of Markdown
_BLANK_LINE = re.compile(r"\n[ \t\r]*\n")
_BULLET = re.compile(r"(?m)^ *([-+])(?= )")
_LABEL = re.compile(r"(?m)^ *([0-9]{1,3}[.)])(?= +[^\s])")
_DASH = re.compile("[-\u2013]")
_AFTER_TIME = re.compile(r"\.(\s*)(\S)")
_TIME_DASH = re.compile(r"([^-\u2013]+?)\.?[-\u2013][0-9][^-\u2013]*")
_PLAIN = re.compile(r"(?!0[0-9])[0-9]")
_GROUP_SPACES = " \u00a0\u2009\u202f"

_UNITS_OF_TEN = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_WORDS = {
    w: n
    for n, w in enumerate(
        ("zero", *_UNITS_OF_TEN, "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
         "sixteen", "seventeen", "eighteen", "nineteen")
    )
}  # fmt: skip
_TENS = {
    w: 10 * n
    for n, w in enumerate(
        ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"), 2
    )
}
_COUNTS = frozenset({"hundred", "hundreds", "dozen", "dozens"})
_FRACTIONS = frozenset(
    {"half", "halves", "third", "thirds", "quarter", "quarters", "fourths", "fifths", "sixths",
     "eighths", "tenths", "hundredths", "thousandths"}
)  # fmt: skip
_TIMES = frozenset({"am", "pm", "a.m", "p.m", "o'clock", "o\u2019clock"})
_SHORT_SCALES = frozenset({"k", "m", "mn", "bn", "tn"})  # "5 bn" has no scaled value (SPEC §4.1)
_SIGNS = frozenset("/\u00d7\u00f7")
_SCALES = frozenset(w + s for w in BASE_VOCABULARY._SCALE_EXP for s in ("", "s"))
_ALONE = _COUNTS | _SCALES | {"half", "halves", "twice"}


def _whole(words: Iterable[str]) -> str:
    longest_first = sorted(words, key=len, reverse=True)
    return rf"(?<![^\W_])(?:{'|'.join(map(folded_word, longest_first))})(?![^\W_])"


@dataclass(frozen=True)
class _Unit:
    code: str
    pattern: re.Pattern[str]


@functools.cache
def _units() -> tuple[dict[str, str], tuple[_Unit, ...]]:
    """The folds of the unit prefixes with their codes, and the forms after a number."""
    voc = BASE_VOCABULARY
    prefixes: dict[str, str] = {}
    after = []
    for code, (before, suffixes) in voc.units.items():
        prefixes.update(dict.fromkeys(map(fold_text, before), code))
        forms = set(suffixes)
        if code in voc.CURRENCY_NAMES:  # "one dollar"
            forms |= {s[:-1] for s in suffixes if s.islower() and s.endswith("s")}
        for form in forms:
            edge = r"(?![A-Za-z0-9])" if form[-1].isalnum() else ""
            after.append(_Unit(code, re.compile(folded_word(form) + edge)))
    after.append(_Unit("%", re.compile(rf"{_name_pattern('per cent')}(?![^\W_])")))
    for code, (names, _) in voc.CURRENCY_NAMES.items():
        named = "|".join(map(_name_pattern, [*names, code]))
        after.append(_Unit(code, re.compile(rf"(?:{named})(?![^\W_])")))
    return prefixes, tuple(after)


@functools.cache
def _number_words() -> re.Pattern[str]:
    plain = [w for w in _WORDS if w != "one"]
    tens, ones = "|".join(map(folded_word, _TENS)), "|".join(map(folded_word, _UNITS_OF_TEN))
    counted = "|".join([_whole(_COUNTS | _SCALES | _FRACTIONS | _TIMES),
                        *(u.pattern.pattern for u in _units()[1])])  # fmt: skip
    return re.compile(
        rf"(?<![^\W_])(?:(?P<ten>{tens})(?:[- ](?P<unit>{ones}))?|(?P<plain>{_whole(plain)})"
        rf"|(?P<one>{folded_word('one')})(?![^\W_])(?P<counted>(?=(?:\s*|-)(?:{counted})))?)"
        r"(?![^\W_])"
    )


class _Text:
    """A text after the steps of SPEC §4.21, with the place of each code point in the original."""

    def __init__(self, original: str) -> None:
        self.original = original
        self.text = original
        self.starts: Sequence[int] = range(len(original))
        self.ends: Sequence[int] = range(1, len(original) + 1)

    def replace(self, spans: Iterable[tuple[int, int, str]]) -> None:
        """Replace each span (start, end, new text). The spans are in order and apart."""
        text = io.StringIO()
        starts, ends = array("i"), array("i")
        at = 0
        for a, b, new in spans:
            text.write(self.text[at:a])
            text.write(new)
            starts.extend(self.starts[at:a])
            ends.extend(self.ends[at:a])
            starts.extend([self.starts[a]] * len(new))
            ends.extend([self.ends[b - 1]] * len(new))
            at = b
        if at:
            self.text = text.getvalue() + self.text[at:]
            starts.extend(self.starts[at:])
            ends.extend(self.ends[at:])
            self.starts, self.ends = starts, ends

    def place(self, a: int, b: int) -> tuple[int, int]:
        return self.starts[a], self.ends[b - 1]


@dataclass(frozen=True)
class _Run:
    start: int
    end: int
    core: tuple[int, int]
    inner: tuple[int, int]  # the core without the brackets that stay in it
    word: str  # the core, folded
    number: bool  # whether the core holds a number character


@dataclass(frozen=True)
class _Expression:
    start: int
    end: int
    kind: str
    value: str
    unit: str | None = None
    comparators: tuple[str, ...] = ()
    other: str | None = None

    @property
    def key(self) -> tuple[Any, ...]:
        return self.kind, self.value, self.unit, self.comparators, self.other


def _has_number(text: str) -> bool:
    return any(unicodedata.category(ch)[0] == "N" for ch in text)


def _edges(text: str, a: int, b: int, more: str = "") -> tuple[int, int]:
    while a < b and text[a] in _BEFORE + more:
        a += 1
    while b > a and text[b - 1] in _AFTER + more:
        b -= 1
    return a, b


@functools.cache
def _seeds(ascii_only: bool) -> re.Pattern[str]:
    """A number character, or a word that is an expression with no number character."""
    numbers = "0-9"
    if not ascii_only:
        numbers = "".join(ch for ch in map(chr, range(0x110000)) if _has_number(ch))
    return re.compile(rf"[{numbers}]+|{_whole(_ALONE)}")


def _words_with(
    text: str, found: Iterable[re.Match[str]], before: int = 0, after: int = 0
) -> Iterator[tuple[int, int]]:
    """The place of each word that holds one of the matches, with some words before and after it.
    The other words cost almost nothing, so a long text with few numbers is fast."""
    places = iter(found)
    place = next(places, None)
    held: deque[tuple[int, int]] = deque(maxlen=before)
    left = 0
    for m in re.finditer(r"\S+", text):
        if place is None and not left:
            return
        if place is not None and place.start() < m.end():
            while place is not None and place.start() < m.end():
                place = next(places, None)
            yield from held
            held.clear()
            yield m.span()
            left = after
        elif left:
            yield m.span()
            left -= 1
        else:
            held.append(m.span())


def _runs(text: str) -> Iterator[_Run]:
    """The words that can be in an expression. The longest rows of "Joined runs" have four words,
    and a unit is in the word after the scale."""
    seeds = _seeds(text.isascii()).finditer(text)
    for start, end in _words_with(text, seeds, before=4, after=4):
        inner = a, b = _edges(text, start, end)
        if a < b and a > start and b < end and text[a - 1] + text[b] == "()":
            a, b = a - 1, b + 1
        core = text[a:b]
        yield _Run(start, end, (a, b), inner, fold_text(core), _has_number(core))


class _Runs:
    """The runs of a text. A text of 1 MB can have 500,000 of them, so only their places are kept,
    and a run is made again when it is read."""

    def __init__(self, runs: Iterable[_Run]) -> None:
        self.starts = array("i")
        self.places = array("i")  # five for each run: its end, its core and its inner core
        self.numbers = bytearray()
        for r in runs:
            self.starts.append(r.start)
            self.places.extend((r.end, *r.core, *r.inner))
            self.numbers.append(r.number)
        self.text = ""
        self.recent: dict[int, _Run] = {}

    def __len__(self) -> int:
        return len(self.starts)

    def __getitem__(self, i: int) -> _Run:
        i = range(len(self.starts))[i]
        if i not in self.recent:
            if len(self.recent) == 64:
                self.recent.clear()
            end, a, b, c, d = self.places[5 * i : 5 * i + 5]
            word, number = fold_text(self.text[a:b]), bool(self.numbers[i])
            self.recent[i] = _Run(self.starts[i], end, (a, b), (c, d), word, number)
        return self.recent[i]

    def before(self, at: int) -> int:
        """The number of the runs that start at ``at`` or before it."""
        return bisect.bisect_right(self.starts, at)


def _prepare(original: str, ids: Iterable[str] | None) -> tuple[_Text, list[Any], list[Any]]:
    """The steps before the numbers. ``ids`` is None for a passage. It gives the text, the
    markers and the parts that are not checked."""
    t = _Text(original)
    t.replace(
        (i, i + 1, "")
        for start, end in _words_with(t.text, re.finditer(f"[{_MARKS}]+", t.text))
        for a, b in [_edges(t.text, start, end, _MARKS)]
        for i in chain(range(start, a), range(b, end))
        if t.text[i] in _MARKS
    )
    markers = []
    if ids:
        names = "|".join(map(re.escape, sorted(ids, key=len, reverse=True)))
        listed = rf"(?:{names})(?: *[,;] *(?:{names}))*"
        found = list(re.finditer(rf"\({listed}\)|\[{listed}\]", t.text))
        markers = [
            (i, *t.place(*m.span())) for m in found for i in re.split(" *[,;] *", m[0][1:-1])
        ]
        t.replace((*m.span(), " ") for m in found)
    t.replace((*m.span(1), " ") for m in _BULLET.finditer(t.text))
    dropped = []
    if ids is not None:
        dropped = [t.place(*m.span(1)) for m in _LABEL.finditer(t.text)]
    t.replace((*m.span(1), " ") for m in _LABEL.finditer(t.text))

    def words() -> Iterator[tuple[int, int, str]]:
        for m in _number_words().finditer(t.text):
            if m["one"] is not None and m["counted"] is None:
                if ids is not None:
                    dropped.append(t.place(*m.span()))
                continue
            if m["ten"] is not None:
                n = _TENS[fold_text(m["ten"])] + _WORDS.get(fold_text(m["unit"] or ""), 0)
            else:
                n = _WORDS[fold_text(m["plain"] or m["one"])]
            yield *m.span(), str(n)

    t.replace(words())
    return t, markers, sorted(dropped)


def _joining(text: str, at: int) -> bool:
    """Whether a code point that is not ASCII and can be a part of a word is at ``at``."""
    if not 0 <= at < len(text) or text[at].isascii():
        return False
    category = unicodedata.category(text[at])
    return category[0] in "LMN" or category == "Cf"


@functools.cache
def _listed_words() -> tuple[re.Pattern[str], re.Pattern[str], re.Pattern[str]]:
    """The listed words, and the unit prefixes and the codes at the start and at the end."""
    voc = BASE_VOCABULARY
    before = {*_units()[0], *voc.CURRENCY_NAMES}
    words = before | {s for _, suffixes in voc.units.values() for s in suffixes}
    words |= {n for names, _ in voc.CURRENCY_NAMES.values() for n in names}
    words |= {"dollar", "euro", "rupee", "per cent", *voc._CONTINUES}
    words |= _COUNTS | _SCALES | _FRACTIONS | _TIMES | _SHORT_SCALES

    def any_of(names: Iterable[str]) -> str:
        return "|".join(map(_name_pattern, sorted(names, key=len, reverse=True)))

    return (
        re.compile(any_of(words)),
        re.compile(any_of(before)),
        re.compile(rf"(?:{any_of(before)})\Z"),
    )


def _plain(text: str) -> tuple[str, list[int]]:
    """``text`` with no marks and no format characters, and the place of each code point."""
    out, places = [], []
    for i, ch in enumerate(text):
        for part in unicodedata.normalize("NFD", ch):
            if unicodedata.category(part)[0] != "M" and unicodedata.category(part) != "Cf":
                out.append(part)
                places.append(i)
    return "".join(out), [*places, len(text)]


def _changed_after(text: str, at: int, listed: re.Pattern[str]) -> int | None:
    """The end of a listed word at ``at`` that a letter, a mark or a hidden code point changes."""
    place = text[at : at + MAX_WORD]
    if place.isascii():
        return None
    plain, places = _plain(place)
    m = listed.match(plain)
    if m is None:
        return None
    end = places[m.end() - 1] + 1
    if _joining(text, at + end):
        return at + end
    if m.group()[-1].isalnum() and _is_letter(text[at + end : at + end + 1]):
        return None  # a longer word
    return at + end if place[:end] != m.group() else None


def _changed_before(word: str) -> bool:
    """Whether a unit prefix or a code is changed at the start or the end of ``word``."""
    _, first, last = _listed_words()
    if word.isascii():
        return False
    if _changed_after(word, 0, first):
        return True
    place = word[-MAX_WORD:]
    plain, places = _plain(place)
    m = last.search(plain)
    if m is None:
        return False
    start = places[m.start()]
    if _joining(place, start - 1):
        return True
    if m.group()[0].isalnum() and _is_letter(place[max(start - 1, 0) : start]):
        return False
    return place[start:] != m.group()


def _is_letter(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()


def _unit_after(text: str, at: int) -> tuple[str, int] | None:
    """The code and the end of the longest unit form at ``at``."""
    found = [
        (m.end(), u.code)
        for u in _units()[1]
        if (m := u.pattern.match(text, at)) and not _joining(text, m.end())
    ]
    return max(found)[::-1] if found else None


def _number(
    text: str, core: tuple[int, int]
) -> tuple[Token, str, int, list[tuple[str, int, int]]] | None:
    """A core as a number: the token, the value, the end of its scale and its units, or None
    when it is no number."""
    a, b = core
    prefixes = _units()[0]
    start = fold_text(text[a : min(b, a + max(map(len, prefixes)))])
    size = max((len(p) for p in prefixes if start.startswith(p)), default=0)
    units = [(prefixes[start[:size]], a, a + size)] if size else []
    tok = next(iter(tokens(text, a + size, b)), None)
    if tok is None or tok.start != a + size or tok.value is None:
        return None
    value, at = tok.value, tok.end
    if span := scale_span(text, tok):
        scaled = scaled_value(text, tok)
        if scaled is None:
            return None
        value, at = scaled, span[1]
    if at < b:
        unit = _unit_after(text, at)
        if unit is None and text[at:b] in BASE_VOCABULARY._CONTINUES:
            unit = prefixes[text[at:b]], b
        if unit is None or unit[1] != b:
            return None
        units.append((unit[0], at, b))
        at = b
    return tok, canonical(value), at, units


class _Reader:
    """The expressions of one text."""

    def __init__(self, text: str) -> None:
        self.text = text
        dashes = array("i")
        self.runs = _Runs(self._parts(text, dashes))
        if dashes:  # so that the "-" of a compact range is no minus sign of its second number
            cuts = zip([0, *(at + 1 for at in dashes)], [*dashes, len(text)], strict=True)
            self.text = "\u2013".join(text[a:b] for a, b in cuts)
        self.runs.text = self.text
        self.used = bytearray(len(self.runs))

    def _parts(self, text: str, dashes: array[int]) -> Iterator[_Run]:
        number = False
        for run in _runs(text):
            yield from self._times(run, dashes) if number else self._divided(run, dashes)
            number = run.number

    def _times(self, run: _Run, dashes: array[int]) -> tuple[_Run, ...]:
        """The run after a number: the two parts of "p.m.-8" in "6 p.m.-8 p.m.", or ``_divided``."""
        a, b = run.core
        m = _TIME_DASH.fullmatch(self.text, a, b)
        if m is None or fold_text(m[1]) not in _TIMES:
            return self._divided(run, dashes)
        at = m.end(1) + (self.text[m.end(1)] == ".")
        dashes.append(at)
        return (
            _Run(run.start, at, m.span(1), m.span(1), fold_text(m[1]), False),
            _Run(at + 1, run.end, (at + 1, b), (at + 1, b), fold_text(self.text[at + 1 : b]), True),
        )

    def _divided(self, run: _Run, dashes: array[int]) -> tuple[_Run, ...]:
        """The run, or the two numbers of a compact range such as "3-5"."""
        a, b = run.core
        core = self.text[a:b]
        dash = _DASH.search(core)
        if run.core != run.inner or dash is None or not run.number:
            return (run,)
        at = a + dash.start()
        for part in (core[: dash.start()], core[dash.end() :]):
            found = _number(part, (0, len(part)))
            if found is None or not _PLAIN.match(part, found[0].start):
                return (run,)
        dashes.append(at)
        return tuple(
            _Run(s, e, core, core, fold_text(self.text[slice(*core)]), True)
            for s, e, core in ((run.start, at, (a, at)), (at + 1, run.end, (at + 1, b)))
        )

    def _near(self, i: int) -> bool:
        """Whether only whitespace with no blank line is between the cores of i and i + 1."""
        if i + 1 >= len(self.runs):
            return False
        gap = self.text[self.runs[i].core[1] : self.runs[i + 1].core[0]]
        return gap.isspace() and not _BLANK_LINE.search(gap)

    def _month(self, i: int) -> bool:
        return self.runs[i].word in _MONTH_NAMES or self.runs[i].word in _MONTH_ABBREVIATIONS

    def _small(self, i: int) -> bool:
        return re.fullmatch(r"[0-9]{1,3}", self.text[slice(*self.runs[i].core)]) is not None

    def _joined(self, i: int) -> int:
        """The last run of the row of the table "Joined runs" that starts at run i, or i."""
        a = self.runs[i]
        if i + 1 >= len(self.runs) or self.used[i] or self.used[i + 1]:
            return i
        b = self.runs[i + 1]
        if a.word in _MONTH_ABBREVIATIONS and b.number:  # "Jan. 5"
            gap = self.text[a.core[1] : b.core[0]]
            if gap[:1] == "." and gap[1:].isspace() and not _BLANK_LINE.search(gap):
                return i + 1
        if a.number and b.number:  # "USD\u00b2 5"
            gap = self.text[a.end : b.core[0]]
            one_line = gap.isspace() and not _BLANK_LINE.search(gap)
            if one_line and _changed_before(self.text[a.core[0] : a.end]):
                return i + 1
        if not self._near(i):
            return i
        core_a, core_b = (self.text[slice(*r.core)] for r in (a, b))
        near = [self._near(j) for j in (i + 1, i + 2)]
        if a.word in _COUNTS | _SCALES:
            if self._small(i + 1):
                return i + 1
            if b.word == "and" and near[0] and self._small(i + 2):
                return i + 2
            return i
        if b.number and (
            self._month(i)
            or a.word in {"minus", "negative", "point", *_SIGNS}
            or (
                core_a
                and unicodedata.category(core_a[-1]) == "Sc"
                and fold_text(core_a) not in _units()[0]
            )
        ):
            return i + 1
        if not a.number:
            return i
        if b.word in _SCALES:
            plural = b.word not in BASE_VOCABULARY._SCALE_EXP
            return i + 1 if plural or self._joined(i + 1) > i + 1 else i
        if (
            b.word in _COUNTS | _FRACTIONS | _TIMES | _SHORT_SCALES | _SIGNS
            or b.word == "point"
            or self._month(i + 1)
            or re.fullmatch(r"[0-9]+/[0-9]+", core_b)
            or (_has_number(core_b[:1]) and not "0" <= core_b[0] <= "9")
            or (len(core_b) == 1 and unicodedata.category(core_b) == "Sc"
                and core_b not in BASE_VOCABULARY._CONTINUES)
        ):  # fmt: skip
            return i + 1
        gap = self.text[a.core[1] : b.core[0]]
        if len(gap) == 1 and gap in _GROUP_SPACES and re.match(r"[0-9]{3}(?![0-9])", core_b):
            return i + 1
        if (
            b.word == "and"
            and all(near)
            and self.runs[i + 2].word in ("a", "one", "1")
            and self.runs[i + 3].word in _FRACTIONS
        ):
            return i + 3
        return i

    def _dates(self) -> Iterator[_Expression]:
        each = [_dates(self.text, (0, len(self.text)), fmt) for fmt in DATE_FORMATS]
        ordered = heapq.merge(*each, key=lambda d: (d[0], -d[1]))  # so that no list holds them all
        for (a, b), same in groupby(ordered, key=lambda d: d[:2]):
            values = {value for _, _, value in same}
            i, j = self.runs.before(a) - 1, self.runs.before(b - 1) - 1
            if self.runs[i].inner[0] != a or self.runs[j].inner[1] != b:
                continue
            if any(self.used[i : j + 1]):
                continue
            self.used[i : j + 1] = b"\1" * (j + 1 - i)
            if len(values) == 1:
                yield _Expression(a, b, "date", values.pop())
            else:
                yield self._form(a, b)

    def _form(self, a: int, b: int, unit: str | None = None) -> _Expression:
        return _Expression(a, b, "form", normalize_ws(self.text[a:b]), unit)

    def _read(self, i: int, j: int) -> _Expression:
        """The runs i to j as one expression."""
        text = self.text
        a, b = self.runs[i].core[0], self.runs[j].core[1]
        number = _number(text, self.runs[i].core) if i == j else None
        units = number[3] if number else []
        at = number[2] if number else b
        first, last = a, 0  # the edges of a form with a changed word
        if i > 0 and not self.used[i - 1]:
            before = self.runs[i - 1]
            word = fold_text(text[before.core[0] : before.end])
            code = word.upper() if word.upper() in BASE_VOCABULARY.CURRENCY_NAMES else None
            code = code or _units()[0].get(word)
            gap = text[before.end : a]
            if gap.isspace() and not _BLANK_LINE.search(gap):
                if code:
                    units.append((code, before.core[0], before.end))
                elif number and _changed_before(text[before.core[0] : before.end]):
                    first = before.core[0]
        k = self.runs.before(at)
        if k > j + 1 and self.runs[k - 1].number:  # "5 million(6)"
            self.used[k - 1] = True
            return self._form(a, self.runs[k - 1].core[1])
        if at > self.runs[k - 1].core[0] and at >= self.runs[k - 1].end and k < len(self.runs):
            after = self.runs[k]
            if not _BLANK_LINE.search(text, at, after.start) and after.core[0] == after.start:
                unit = _unit_after(text, after.start)
                sign = text[slice(*after.core)]
                if unit is None and len(sign) == 1 and sign in BASE_VOCABULARY._CONTINUES:
                    unit = _units()[0][sign], after.core[1]
                if unit is not None:
                    units.append((unit[0], after.start, unit[1]))
                elif number:
                    last = _changed_after(text, after.start, _listed_words()[0]) or 0
        if number and at > self.runs[j].end:  # the scale word is read
            self.used[k - 1] = True
        if number and at > self.runs[j].end and _joining(text, at):
            last = at  # a changed scale word
        if first < a or last:
            last = max(last, b, at)
            k = j + 1
            while k < len(self.runs) and self.runs[k].start < last:
                self.used[k] = True
                last = max(last, self.runs[k].core[1])
                k += 1
            return self._form(first, last)
        per = None
        if units:
            end = max(e for _, _, e in units)
            per = BASE_VOCABULARY._PER_UNIT.match(text, end)
            if per or len({code for code, _, _ in units}) > 1:
                start = min(a, *(s for _, s, _ in units))
                end = max(b, end, per.end() if per else 0)
                while k < len(self.runs) and self.runs[k].start < end:
                    self.used[k] = True
                    end = max(end, self.runs[k].core[1]) if self.runs[k].number else end
                    k += 1
                return self._form(start, end)
        unit_code = units[0][0] if units else None
        if number is None:
            return self._form(a, b, unit_code)
        return _Expression(number[0].start, number[0].end, "number", number[1], unit_code)

    def read(self, room: int) -> list[_Expression]:
        """The expressions of the text. More than ``room`` of them raise ``ValueError``."""
        out: list[_Expression] = []
        for x in self._dates():
            out.append(x)
            self._check(out, room)
        i = 0
        while i < len(self.runs):
            j = i
            while (k := self._joined(j)) > j:
                j = k
            if not self.used[i]:
                if j > i or self.runs[i].number:
                    self.used[i : j + 1] = b"\1" * (j + 1 - i)
                    self.used[i] = False  # so that the unit before the next one can be read
                    out.append(self._read(i, j))
                    self.used[i] = True
                elif not _ALONE.isdisjoint(self.runs[i].word.split("-")):
                    out.append(self._form(*self.runs[i].core))
            self._check(out, room)
            i = j + 1
        return self._compare(sorted(out, key=lambda x: x.start))

    @staticmethod
    def _check(found: list[_Expression], room: int) -> None:
        if len(found) > room:
            raise ValueError(f"the texts have more than {MAX_EXPRESSIONS} numbers")

    def _dash_between(self, x: _Expression, y: _Expression) -> bool:
        """Whether only the scale and the unit of x, a dash and the unit of y are between them."""
        if x.kind != "number" or y.kind != "number" or y.start - x.end > 200:
            return False
        if _BLANK_LINE.search(self.text, x.end, y.start):
            return False
        at = x.end
        if span := scale_span(self.text, Token(x.start, x.end, None)):
            at = span[1]
        while at < y.start and self.text[at].isspace():
            at += 1
        if unit := _unit_after(self.text, at):
            at = unit[1]
        elif self.text[at] in BASE_VOCABULARY._CONTINUES:
            at += 1
        dash = re.compile(r"\s*[-\u2013]\s*").match(self.text, at)
        return dash is not None and (
            dash.end() == y.start
            or fold_text(self.text[dash.end() : y.start].strip()) in _units()[0]
        )

    def _stop(self, x: _Expression) -> int:
        """The end of an expression for the comparators: with the last dot of a time such as
        "6 p.m.", if that dot does not end a sentence (SPEC §4.21)."""
        if x.kind != "form" or fold_text(self.text[x.end - 3 : x.end]) not in ("a.m", "p.m"):
            return x.end
        m = _AFTER_TIME.match(self.text, x.end)
        if m is None or _BLANK_LINE.search(m[1]):
            return x.end
        goes_on = m[2].islower() or "0" <= m[2] <= "9" or m[2] in BASE_VOCABULARY._CONTINUES
        return x.end + (m[2] in "-\u2013" or (bool(m[1]) and goes_on))

    def _compare(self, found: list[_Expression]) -> list[_Expression]:
        """The expressions with their comparators (SPEC §4.2) and the other ends of ranges."""
        masked, at = [], 0
        stops = [self._stop(x) for x in found]
        for x, stop in zip(found, stops, strict=True):
            size = stop - x.start
            sign = self.text[x.start] if self.text[x.start] in "-\u2212" and size > 1 else ""
            size -= len(sign)
            digits = "1" * size if size < 3 else "1." + "1" * (size - 2)
            masked += [self.text[at : x.start], sign + digits]
            at = stop
        text = "".join(masked) + self.text[at:]
        starts, ends = array("i", [0]), array("i")
        for m in re.finditer(r"\.\s|;\s|•|\n[ \t\r]*\n", text):
            if _ends_sentence(text, m):
                ends.append(m.start())
                starts.append(m.end())
        ends.append(len(text))
        comparators: list[tuple[str, ...]] = []
        others: list[set[int]] = [set() for _ in found]
        for i, (x, stop) in enumerate(zip(found, stops, strict=True)):
            k = bisect.bisect_right(starts, x.start) - 1
            a = max(starts[k], x.start - _CONTEXT)
            b = min(max(ends[k], stop), stop + _CONTEXT)
            beside = (
                max(found[i - 1].start - a, 0) if i else 0,
                stops[i + 1] - a if i + 1 < len(found) else b - a,
            )
            spans = qualifier_spans(text[a:b], Token(x.start - a, stop - a, None), beside)
            comparators.append(tuple(sorted({c for c, _, _ in spans})))
            for c, s, _ in spans:
                if c != "range":
                    continue
                if i + 1 < len(found) and a + s >= stop:
                    others[i].add(i + 1)
                    others[i + 1].add(i)
                elif i and a + s == stops[i - 1]:
                    others[i].add(i - 1)
                    others[i - 1].add(i)
        for i, (x, y) in enumerate(pairwise(found)):
            if self._dash_between(x, y):
                others[i].add(i + 1)
                others[i + 1].add(i)
                for j in (i, i + 1):
                    comparators[j] = tuple(sorted({*comparators[j], "range"}))
        out = []
        for x, got, near in zip(found, comparators, others, strict=True):
            if "range" in got and len(near) != 1 and x.kind != "form":
                x = self._form(x.start, x.end, x.unit)
            out.append(replace(x, comparators=got))
        return [
            replace(x, other=out[min(near)].value) if "range" in x.comparators and len(near) == 1
            else x
            for x, near in zip(out, others, strict=True)
        ]  # fmt: skip


def _text(name: str, value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    if not value.strip():
        raise ValueError(f"{name} is blank")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError(f"{name} holds a lone surrogate") from None
    if first_unsettled(value) is not None:
        raise ValueError(f"{name} holds a character that Unicode 13.0 does not settle")
    if not is_nfc(value):
        raise ValueError(f"{name} is not NFC")
    return value


def _passages(passages: object) -> dict[str, str]:
    if not isinstance(passages, (list, tuple)):
        raise ValueError("passages must be a list")
    if len(passages) > MAX_PASSAGES:
        raise ValueError(f"there are more than {MAX_PASSAGES} passages")
    texts: dict[str, str] = {}
    size = 0
    for n, item in enumerate(passages):
        if not isinstance(item, Mapping) or set(item) != {"id", "text"}:
            raise ValueError(f"passages[{n}] must have the members id and text and no other")
        name = item["id"]
        if not isinstance(name, str) or not _ID.fullmatch(name):
            raise ValueError(f"passages[{n}].id does not match [A-Za-z][A-Za-z0-9._:-]{{0,127}}")
        if name in texts:
            raise ValueError(f"two passages have the id {name}")
        if isinstance(item["text"], str) and len(item["text"]) <= MAX_PASSAGE_BYTES:
            texts[name] = _text(f"passages[{n}].text", item["text"])
            size += len(texts[name].encode())
        elif isinstance(item["text"], str):
            size = MAX_PASSAGE_BYTES + 1
        else:
            raise ValueError(f"passages[{n}].text must be a string")
        if size > MAX_PASSAGE_BYTES:
            raise ValueError(f"the passages have more than {MAX_PASSAGE_BYTES} bytes")
    return texts


def check_numbers(
    answer: str, passages: Sequence[Mapping[str, str]], *, language: str
) -> dict[str, Any]:
    """The number report of ``answer`` (SPEC §4.21): whether each of its numbers is printed in one
    of ``passages``, the passages that it cites, each ``{"id": ..., "text": ...}``.

    The report compares printed numbers only. It does not say that a number is about the right
    thing. An invalid input raises ``ValueError``."""
    if language != "en":
        raise ValueError('language must be "en"')
    if isinstance(answer, str) and len(answer) > MAX_ANSWER:
        raise ValueError(f"the answer has more than {MAX_ANSWER} bytes")
    answer = _text("answer", answer)
    if len(answer.encode()) > MAX_ANSWER:
        raise ValueError(f"the answer has more than {MAX_ANSWER} bytes")
    texts = _passages(passages)
    with using(BASE_VOCABULARY):
        return _report(answer, texts, language)


def _report(answer: str, texts: dict[str, str], language: str) -> dict[str, Any]:
    prepared, markers, dropped = _prepare(answer, texts)
    numbers = _Reader(prepared.text).read(MAX_EXPRESSIONS)
    room = MAX_EXPRESSIONS - len(numbers)
    support: dict[tuple[Any, ...], dict[str, Any]] = {}
    for name, text in texts.items():
        t, _, _ = _prepare(text, None)
        found = _Reader(t.text).read(room)
        room -= len(found)
        if not found:
            continue
        reached = heading_reach(t.text)
        offsets = Offsets(text)
        # the end of the last reached row that starts before the expression, and the next rows
        end, rows = -1, next(reached, None)
        for x in found:
            while rows is not None and rows[0] <= x.start:
                end, rows = max(end, rows[1]), next(reached, None)
            if x.start > end and x.key not in support:
                a, b = map(offsets.to_bytes, t.place(x.start, x.end))
                support[x.key] = {"id": name, "start": a, "end": b}
    offsets = Offsets(answer)

    def span(a: int, b: int) -> dict[str, int]:
        return {"start": offsets.to_bytes(a), "end": offsets.to_bytes(b)}

    lines = []
    for x in numbers:
        match = support.get(x.key)
        code = "number_unclear" if x.kind == "form" else "number_not_cited"
        lines.append(
            {**span(*prepared.place(x.start, x.end)), "kind": x.kind, "value": x.value,
             "unit": x.unit, "comparators": list(x.comparators), "other": x.other,
             "code": None if match else code, "match": match}
        )  # fmt: skip
    status = "no_numbers"
    if lines:
        status = "refused" if any(x["code"] for x in lines) else "supported"
    report = {
        "format": FORMAT,
        "language": language,
        "status": status,
        "answer_sha256": digest("answer", {"text": answer}),
        "passages": [{"id": i, "passage_sha256": digest("passage", {"text": t})}
                     for i, t in texts.items()],
        "markers": [{"id": i, **span(a, b)} for i, a, b in markers],
        "numbers": lines,
        "not_checked": [span(a, b) for a, b in dropped],
    }  # fmt: skip
    return {**report, "report_sha256": digest("answer-numbers", report)}
