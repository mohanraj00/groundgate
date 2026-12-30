"""Text rules (SPEC §4): number tokens, qualifiers, units, whitespace. Offsets are code points."""

from __future__ import annotations

import bisect
import contextlib
import functools
import heapq
import itertools
import re
import unicodedata
from collections.abc import Iterable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import MAX_PREC, Context, Decimal, Inexact, InvalidOperation
from typing import Any

from .fold import LOOK_ALIKE, fold_text, folded_word
from .pack import BASE, combine

_TOKEN = re.compile(r"[-\u2212]?[0-9][0-9,]*(?:\.[0-9]+)?")
# ungrouped, grouped in threes ("200,000"), or grouped the Indian way: the last three digits,
# then pairs ("2,00,000")
_VALID = re.compile(
    r"^[-\u2212]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3}|[0-9]+)(?:\.[0-9]+)?$"
)
# a token grouped in threes with group spaces, on a line that holds a tab (SPEC §4.1, #427)
_GROUP_SPACES = " \u00a0\u2009\u202f"
_GROUPED = re.compile(r"[-\u2212]?[0-9]{1,3}(?:[ \u00a0\u2009\u202f][0-9]{3})+(?:\.[0-9]+)?")
# the sign of the number in the next table cell, not a range dash (SPEC §4.2, #586). After
# whitespace, the token of that number holds the "-", so only the text after a value needs this.
_NEXT_CELL_SIGN = re.compile(r"[^\S\t]*\t\s*-\d")
_SENTENCE_END = re.compile(r"\.\s|;\s|•|\n[ \t\r]*\n")
_BLANK_LINE = re.compile(r"\n[ \t\r]*\n")
_WS_RUN = re.compile(r"\s*")
# "No." before a code such as "DEA-1086": a word that holds a digit or starts with two capitals
_CODE = re.compile(r"\S*?\d|[A-Z]{2}")
_WS = re.compile(r"\s+")
_HYPHEN_BREAK = re.compile(r"-\n\s*")
_WINDOW = 40


# scaleb in this context keeps each digit: the default context rounds to 28 digits (#578)
_EXACT = Context(prec=MAX_PREC, traps=[Inexact])

SCALED_DIGITS = 1_000_000  # the most digits before the decimal point of a scaled value (#580)


@dataclass(frozen=True)
class Token:
    start: int
    end: int
    value: Decimal | None  # None when the digit grouping is invalid


def _to_decimal(tok: str) -> Decimal | None:
    if not _VALID.match(tok):
        return None
    try:
        return Decimal(tok.replace(",", "").replace("\u2212", "-"))
    except InvalidOperation:  # pragma: no cover - the regex admits only valid decimals
        return None


def _letter_or_number(ch: str) -> bool:
    """A Unicode letter or number: general category L or N (SPEC §4.1)."""
    return unicodedata.category(ch)[0] in "LN"


def _number_char(ch: str) -> bool:
    """A Unicode number character: general category N (SPEC §4.1)."""
    return unicodedata.category(ch)[0] == "N"


def _other_number_char(ch: str) -> bool:
    """A number character that is not an ASCII digit."""
    return _number_char(ch) and not "0" <= ch <= "9"


def _other_digits_follow(text: str, i: int) -> bool:
    """Whether a number character other than 0 to 9 comes at ``i``, or after a "." or "," at
    ``i``: the ASCII digits before it start a number in other digits, as in "2" + DEVANAGARI
    ZERO."""
    if i < len(text) and _other_number_char(text[i]):
        return True
    return i + 1 < len(text) and text[i] in ".," and _other_number_char(text[i + 1])


def tokens(
    text: str, start: int = 0, end: int | None = None, *, include_starting_sign: bool = False
) -> list[Token]:
    """Number tokens in text[start:end] (SPEC §4.1). A context scan can include the
    token whose leading sign is immediately before start."""
    stop = len(text) if end is None else end
    return list(_tokens(text, start, stop, include_starting_sign=include_starting_sign))


def first_token_end(text: str, start: int, *, include_starting_sign: bool = False) -> int | None:
    """The end of the first token read from start with the same rules as ``tokens``, or None."""
    found = _tokens(text, start, len(text), include_starting_sign=include_starting_sign)
    return next((t.end for t in found), None)


def _tokens(text: str, start: int, end: int, *, include_starting_sign: bool) -> Iterator[Token]:
    scan = start
    if (
        start > 0
        and _digit(text, start)
        and text[start - 1] in "-\u2212"
        and (start == 1 or not _letter_or_number(text[start - 2]))
    ):
        scan -= 1  # start at the sign, so a scan never reads its digits as positive
    skip = scan if include_starting_sign else start  # also skips past any space-grouped token
    for m in _TOKEN.finditer(text, scan, end):
        s, tok = m.start(), m.group()
        if s < skip:
            continue
        if tok[0] in "-\u2212" and s > 0 and _letter_or_number(text[s - 1]):
            s, tok = s + 1, tok[1:]
        if s > 0 and (_letter_or_number(text[s - 1]) or text[s - 1] in ".,"):
            continue
        if _next_to_group_space(text, s, m.end()):
            grouped = _grouped_at(text, s)
            if grouped is not None:
                # a span that starts or ends inside a space-grouped token reads no part of it
                if grouped.start == s and grouped.end <= end:
                    yield grouped
                skip = grouped.end
                continue
        if _other_digits_follow(text, m.end()):
            continue
        if tok.endswith(","):
            tok = tok[:-1]
        e = s + len(tok)
        if tok == "000" and _scale_zeros(text, s):
            continue  # the 000 of a currency scale, as in "£000", is no token (#313)
        whole = _TOKEN.match(text, s)
        if whole and s + len(whole.group().removesuffix(",")) > end:
            continue  # the number runs past the region: never read a prefix of it
        yield Token(s, e, _to_decimal(tok))


def _digit(text: str, i: int) -> bool:
    return 0 <= i < len(text) and "0" <= text[i] <= "9"


def _next_to_group_space(text: str, s: int, e: int) -> bool:
    """Whether a group space and a digit stand directly before ``s`` or directly after ``e``."""
    before = s >= 2 and text[s - 1] in _GROUP_SPACES and _digit(text, s - 2)
    return before or (e < len(text) and text[e] in _GROUP_SPACES and _digit(text, e + 1))


def _grouped_at(text: str, s: int) -> Token | None:
    """The space-grouped token that holds ``s``, or None."""
    starts, found = _grouped(text, _VOCAB.get())
    i = bisect.bisect_right(starts, s) - 1
    return found[i] if i >= 0 and s < found[i].end else None


@functools.lru_cache(maxsize=64)
def _grouped(text: str, voc: Vocabulary) -> tuple[list[int], list[Token]]:
    """The space-grouped tokens of the text, on its lines that hold a tab (SPEC §4.1, #427), and
    their starts. The text is read once, so many tokens on one line stay linear. The currency
    signs of ``voc`` make the 000 of a currency scale."""
    found: list[Token] = []
    ls = 0
    while ls <= len(text):
        le = text.find("\n", ls)
        le = len(text) if le < 0 else le
        line, ls = (ls, le), le + 1
        if text.find("\t", *line) < 0:
            continue
        for m in _TOKEN.finditer(text, *line):
            s = m.start()
            if found and s < found[-1].end:
                continue
            if text[s] in "-\u2212" and s > 0 and _letter_or_number(text[s - 1]):
                s += 1
            if s > 0 and (_letter_or_number(text[s - 1]) or text[s - 1] in ".,"):
                continue
            if s >= 2 and text[s - 1] in _GROUP_SPACES and _digit(text, s - 2):
                continue  # a match never starts inside a longer one
            g = _GROUPED.match(text, s)
            if g is None:
                continue
            e = g.end()
            if (
                _digit(text, e)
                or (e < len(text) and text[e] in _GROUP_SPACES + ",." and _digit(text, e + 1))
                or _other_digits_follow(text, e)
            ):
                continue
            if text.startswith("000", s) and _scale_zeros(text, s, voc):
                continue  # the 000 of a currency scale, as in "£000", starts no token
            digits = g.group().replace("\u2212", "-")
            for space in _GROUP_SPACES:
                digits = digits.replace(space, "")
            found.append(Token(s, e, Decimal(digits)))
    return [t.start for t in found], found


def _scale_zeros(text: str, s: int, voc: Vocabulary | None = None) -> bool:
    """Whether the 000 at ``s`` is the 000 of a currency scale (SPEC §4.1, #313)."""
    voc = voc or _VOCAB.get()
    sign = s - 1
    if sign > 0 and text[sign] in "'\u2019":
        sign -= 1
    return (
        sign >= 0
        and text[sign] in voc._CONTINUES
        and voc._CURRENCY_SCALE.match(text, sign) is not None
    )


def parse_value(raw: str) -> Decimal | None:
    """Parse a candidate value: a single number token and nothing else."""
    raw = raw.strip()
    found = tokens(raw)
    if len(found) != 1 or found[0].start != 0 or found[0].end != len(raw):
        return None
    return found[0].value


def canonical(value: Decimal) -> str:
    """Canonical decimal string (SPEC §4.1)."""
    if value == 0:
        return "0"
    s = format(value, "f")  # exact; normalize() would round to the context precision
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def normalize_ws(text: str) -> str:
    return _WS.sub(" ", text).strip()


def option_index(value: str, options: Iterable[str]) -> int | None:
    """The index of the option equal after whitespace normalisation (SPEC §3 step 5)."""
    value = normalize_ws(value)
    return next((i for i, option in enumerate(options) if normalize_ws(option) == value), None)


def verbatim_equal(a: str, b: str) -> bool:
    return normalize_ws(_HYPHEN_BREAK.sub("", a)) == normalize_ws(_HYPHEN_BREAK.sub("", b))


def quote_pattern(quote: str) -> re.Pattern[str]:
    """Regex for a quote where each whitespace run matches any whitespace run."""
    parts = normalize_ws(quote).split(" ")
    return re.compile(r"\s+".join(re.escape(p) for p in parts))


def _ends_sentence(text: str, m: re.Match[str]) -> bool:
    """A "." that ends a listed abbreviation is not a sentence end when the next character is a
    lowercase letter, a digit or a currency sign and no blank line comes first. "U.S." never
    ends one, and "No." or "Nos." does not before a code (SPEC §4.2)."""
    voc = _VOCAB.get()
    if not m.group().startswith("."):
        return True
    dot = m.start()
    abbreviation = voc._ABBREVIATION_END.search(
        text, max(0, dot + 1 - voc._ABBREVIATION_MAX), dot + 1
    )
    if not abbreviation:
        return True
    gap = _WS_RUN.match(text, dot + 1)  # in place: no copy of the rest of the text
    assert gap is not None
    nxt = gap.end()
    if _BLANK_LINE.search(gap.group()) or nxt == len(text):
        return True
    word = _listed(voc._ABBREVIATIONS, abbreviation.group())
    if word in voc._JOIN_ALWAYS or (word in voc._JOIN_BEFORE_CODE and _CODE.match(text, nxt)):
        return False
    # only a plain continuation joins; an uppercase letter or punctuation may start a sentence
    ch = text[nxt]
    return not (ch.islower() or "0" <= ch <= "9" or ch in voc._CONTINUES)


# the sentence ends of each text, read once while an index is open (``sentence_index``), and
# kept only while it is open
_SENTENCES: ContextVar[dict[int, tuple[str, list[int], list[int]]] | None] = ContextVar(
    "sentences", default=None
)
# Mention lists belong to _Text and remain fixed for one admission. Hold their identities and
# classifications only while the same admission context is open.
_MIXED_HEADERS: ContextVar[
    dict[tuple[int, int], tuple[str, list[tuple[int, int, str]], set[int]]] | None
] = ContextVar("mixed_headers", default=None)
# the number tokens of each qualifier window, read once while an index is open: the tokens, then
# their starts and their ends in order (#346)
_WINDOW_TOKENS: ContextVar[
    dict[tuple[int, int, int], tuple[str, list[Token], list[int], list[int]]] | None
] = ContextVar("window_tokens", default=None)


@contextlib.contextmanager
def sentence_index() -> Iterator[None]:
    """Read sentence ends and mixed header blocks once, until the block ends."""
    token = _SENTENCES.set({})
    headers = _MIXED_HEADERS.set({})
    windows = _WINDOW_TOKENS.set({})
    try:
        yield
    finally:
        _WINDOW_TOKENS.reset(windows)
        _MIXED_HEADERS.reset(headers)
        _SENTENCES.reset(token)


def _sentence_ends(text: str) -> tuple[list[int], list[int]] | None:
    """The starts and the ends of the sentence ends in a text, in order, or None when no index
    is open. The pattern looks at nothing outside a match, so a match is the same match in any
    part of the text that holds it."""
    index = _SENTENCES.get()
    if index is None:
        return None
    held = index.get(id(text))
    if held is None or held[0] is not text:
        found = [m.span() for m in _SENTENCE_END.finditer(text)]
        held = index[id(text)] = (text, [a for a, _ in found], [b for _, b in found])
    return held[1], held[2]


def sentence(text: str, pos: int, qualifiers: bool = False) -> tuple[int, int]:
    """The sentence around ``pos`` (SPEC §4.2). Only the qualifier window (``qualifiers``) reads
    on past an abbreviation dot: there a join can only add a flag, while key scope and the unit
    search must never reach into the next sentence."""
    left = 0
    index = None if qualifiers else _sentence_ends(text)
    if index is None:
        for m in _SENTENCE_END.finditer(text, 0, pos):
            if not qualifiers or _ends_sentence(text, m):
                left = m.end()
    else:
        starts, ends = index
        i = bisect.bisect_right(ends, pos)
        left = ends[i - 1] if i else 0
        if i == len(ends) or starts[i] >= pos:  # no sentence end holds pos: the next one ends it
            return left, starts[i] if i < len(starts) else len(text)
    right = len(text)
    for m in _SENTENCE_END.finditer(text, pos):
        if not qualifiers or _ends_sentence(text, m):
            right = m.start()
            break
    return left, right


# ------------------------------------------------------------------ qualifiers


def _phrase(p: str) -> str:
    """A qualifier phrase (SPEC §4.2): each word by the fold of its letters (SPEC §4), and each
    whitespace run in the phrase matches any whitespace run."""
    body = r"\s+".join(folded_word(w) for w in p.split())
    return body if not p[0].isalnum() else rf"\b{body}\b"


_INVERT = {"gt": "le", "le": "gt", "lt": "ge", "ge": "lt"}


def _any(patterns: Iterable[str]) -> str:
    """An alternation of patterns, in their order. With no pattern, it matches nothing: an
    empty alternation would match at every point (#334)."""
    return "|".join(patterns) or "(?!)"


def _words(words: list[str]) -> str:
    """An alternation of plain words, each escaped, in the order of the pack."""
    return _any(re.escape(w) for w in words)


def _folded_words(words: list[str]) -> str:
    """An alternation of listed words, each matched by the fold of its letters (SPEC §4), in the
    order of the pack."""
    return _any(folded_word(w) for w in words)


def _listed(words: Iterable[str], found: str) -> str:
    """The first listed word that ``found`` matches by the fold of each letter (SPEC §4). The
    pattern matched ``found`` with the same fold, so the lookup never fails (#350, #356)."""
    key = fold_text(found)
    for w in words:
        if fold_text(w) == key:
            return w
    raise AssertionError(f"{found!r} is no listed word")


def _phrases(phrases: list[str]) -> str:
    """An alternation of phrases: each word by the fold of its letters (SPEC §4), and each
    whitespace run in a phrase matches any whitespace run."""
    return _any(r"\s+".join(folded_word(w) for w in p.split()) for p in phrases)


def _sign_class(signs: str) -> str:
    """A character class of the currency signs. With no sign, it matches nothing."""
    return "[" + re.escape(signs) + "]" if signs else "(?!)"


def qualifiers(text: str, tok: Token) -> set[str]:
    """Comparators that apply to the value at ``tok`` (SPEC §4.2)."""
    return {c for c, _, _ in qualifier_spans(text, tok)}


def qualifier_spans(
    text: str, tok: Token, near: tuple[int, int] | None = None
) -> set[tuple[str, int, int]]:
    """The comparators of ``qualifiers``, each with the span of a text that gives it. Only the
    numbers next to ``tok`` count. A caller that knows where they are gives ``near``, from the start
    of the one before to the end of the one after, so that no other number is read."""
    voc = _VOCAB.get()
    s0, s1 = sentence(text, tok.start, qualifiers=True)
    if near is None:
        nearby, starts, ends = _window_tokens(text, s0, s1)
    else:
        nearby = tokens(text, max(s0, near[0]), min(s1, near[1]))
        starts, ends = [t.start for t in nearby], [t.end for t in nearby]
    i = bisect.bisect_right(ends, tok.start)  # nearby[:i] end at or before the value
    j = bisect.bisect_left(starts, tok.end)  # nearby[j:] start at or after its end
    prev_end = max([s0, tok.start - _WINDOW] + ([ends[i - 1]] if i else []))
    next_start = min([s1, tok.end + _WINDOW] + ([starts[j]] if j < len(starts) else []))
    before, after = text[prev_end : tok.start], text[tok.end : next_start]
    found = _before_qualifiers(text, s0, prev_end, tok.start)
    for c, rx in voc._AFTER_RE.items():
        if m := rx.search(after):
            found.add((c, tok.end + m.start(), tok.end + m.end()))
    rest = _strip_unit_suffix(text[tok.end : s1])
    # the tokens end in order, so only the last one before the value can end at prev_end
    prev = [nearby[i - 1]] if i and ends[i - 1] >= prev_end else []
    at = s1 - len(rest)
    spans: list[tuple[int, int]] = []
    if (m := voc._RANGE_NEXT.match(rest)) and not _NEXT_CELL_SIGN.match(rest):
        spans = [(at, at + m.end())]
    elif (m := voc._AND_NEXT.match(rest)) and (word := _between(text, prev_end, tok.start)):
        spans = [word, (at, at + m.end())]
    elif prev and (
        voc._RANGE_PREV.fullmatch(before) and not voc._CHANGE_FROM.search(text[s0 : prev[-1].start])
    ):
        spans = [(prev_end, tok.start)]
    elif prev and voc._AND_PREV.fullmatch(before):
        word = _between(text, max(s0, prev[-1].start - 20), prev[-1].start)
        spans = [word, (prev_end, tok.start)] if word else []
    return found | {("range", a, b) for a, b in spans}


def _between(text: str, start: int, end: int) -> tuple[int, int] | None:
    """The span of the `between` that applies to the number at ``end``: the one that ends
    text[start:end], else the one of ``_between_words_before``."""
    m = _VOCAB.get()._BETWEEN_END.search(text[start:end].rstrip())
    if m is not None:
        return start + m.start(), start + m.end()
    return _between_words_before(text, end)


def _window_tokens(text: str, s0: int, s1: int) -> tuple[list[Token], list[int], list[int]]:
    """The number tokens of text[s0:s1] with their starts and their ends. While an index is open,
    each window is read once, so many values in one long sentence cost one read (#346). The
    tokens do not overlap, so the starts and the ends are both in order."""
    index = _WINDOW_TOKENS.get()
    key = (id(text), s0, s1)
    held = None if index is None else index.get(key)
    if held is None or held[0] is not text:
        found = tokens(text, s0, s1)
        held = (text, found, [t.start for t in found], [t.end for t in found])
        if index is not None:
            index[key] = held
    return held[1], held[2], held[3]


def _between_words_before(text: str, start: int) -> tuple[int, int] | None:
    """The span of a `between` of the sentence that stands before the number at ``start`` with only
    whitespace and at most six words between them (SPEC §4.2). A word is a run of letters and
    combining marks that starts with a letter. Each `between` is tried."""
    voc = _VOCAB.get()
    s0, _ = sentence(text, start)
    for m in voc._BETWEEN.finditer(text, s0, start):
        words = text[m.end() - 1 : start].split()
        if len(words) <= 6 and text[start - 1].isspace() and all(map(_word, words)):
            return m.span()
    return None


def _word(w: str) -> bool:
    return unicodedata.category(w[0]).startswith("L") and all(
        unicodedata.category(ch)[0] in "LM" for ch in w
    )


def _before_qualifiers(text: str, s0: int, start: int, end: int) -> set[tuple[str, int, int]]:
    """Comparators of the qualifiers in text[start:end], each with its span: the longest of
    overlapping matches, inverted by a negation directly before it in the same sentence."""
    voc = _VOCAB.get()
    window = text[start:end]
    hits = [
        (m.start(), m.end(), c) for c, rx in voc._BEFORE_RE.items() for m in rx.finditer(window)
    ]
    found = set()
    for a, b, c in hits:
        if any(a2 <= a and b <= b2 and (a2, b2) != (a, b) for a2, b2, _ in hits):
            continue  # "more than" inside "no more than"
        first = start + a
        if c in _INVERT and (no := voc._NEGATION_END.search(text[s0:first])):
            c, first = _INVERT[c], s0 + no.start()
        found.add((c, first, start + b))
    return found


def _strip_unit_suffix(rest: str) -> str:
    # "30 mg to 45 mg": skip a short unit word before the range connector.
    voc = _VOCAB.get()
    m = re.match(rf"^\s*[^\s\d]{{1,12}}(?=\s+(?:{voc._WORD_CONNECTOR_CASED})\b)", rest)
    return rest[m.end() :] if m else rest


def _cased(suffix: str) -> list[str]:
    """A scale suffix in lowercase, with a first capital, and in capitals: "bn", "Bn", "BN"."""
    return list(dict.fromkeys([suffix, suffix.capitalize(), suffix.upper()]))


def _currency_form(form: str) -> str:
    """A currency scale form. A form of only digits, as the bare 000, also stops before a "," or
    a "." and a digit, as in "£000,000" (#313)."""
    return re.escape(form) + (r"(?![,.][0-9])" if form.isdigit() else "")


def token_scale(text: str, tok: Token) -> int | None:
    """The power of ten of the token's scale (SPEC §4.1): a scale word after it, or a scale
    suffix directly after it when a currency sign stands directly before it. Else None."""
    found = _token_scale(text, tok)
    return None if found is None else found[0]


def scale_span(text: str, tok: Token) -> tuple[int, int] | None:
    """The span of the scale word or the scale suffix of ``token_scale``, or None."""
    found = _token_scale(text, tok)
    return None if found is None else found[1]


def _token_scale(text: str, tok: Token) -> tuple[int, tuple[int, int]] | None:
    voc = _VOCAB.get()
    m = voc._SCALE.match(text[tok.end : tok.end + 12])
    if m is not None:
        span = (tok.end + m.start(1), tok.end + m.end(1))
        return voc._SCALE_EXP[_listed(voc._SCALE_EXP, m.group(1))], span
    if tok.start > 0 and text[tok.start - 1] in voc._CONTINUES:
        s = voc._SCALE_SUFFIX.match(text, tok.end)
        if s is not None:
            return voc._FORM_EXP[s.group(1)], s.span(1)
    return None


def scale_word(text: str, tok: Token) -> bool:
    """Whether a scale word or a scale suffix follows the token (SPEC §4.1, SCALE_WORD)."""
    return token_scale(text, tok) is not None


def scale_powers() -> frozenset[int]:
    """The power of ten of each scale word and scale suffix that the reader knows, and 0."""
    voc = _VOCAB.get()
    return frozenset({0, *voc._SCALE_EXP.values(), *voc._SUFFIX_EXP.values()})


def scaled_value(text: str, tok: Token) -> Decimal | None:
    """The token's value times its scale, or None (SPEC §4.1)."""
    k = token_scale(text, tok)
    if k is None or tok.value is None:
        return None
    return scale_by(tok.value, k)


def scale_by(value: Decimal, power: int) -> Decimal | None:
    """``value`` times ten to ``power``, or None if the result has more than ``SCALED_DIGITS``
    digits before the decimal point (SPEC §4.1, the digit limit). The limit is on a scale, so
    ``power`` 0 always gives ``value``, the value as written."""
    if power == 0:
        return value
    if value and value.adjusted() + power >= SCALED_DIGITS:
        return None
    return value.scaleb(power, _EXACT)


# ----------------------------------------------------------------------- units


def builtin_units() -> dict[str, tuple[list[str], list[str]]]:
    """The unit table of the base pack (SPEC §4.3): each code with its prefixes and suffixes."""
    return {k: (list(u["prefixes"]), list(u["suffixes"])) for k, u in BASE["units"].items()}


def _prefix_at(head: str, p: str) -> bool:
    """Whether the prefix ``p`` ends ``head``, the text before a token without its trailing
    whitespace. A prefix that starts with a letter or digit does not count after another one
    (SPEC §4.3)."""
    if not head.endswith(p):
        return False
    before = head[: len(head) - len(p)]
    return not (p[0].isalnum() and before and before[-1].isalnum())


def _first_suffix(
    text: str, tok: Token, candidates: Iterable[str], window: int
) -> tuple[int, int, str] | None:
    """The first suffix after ``tok`` (SPEC §4.3): of ``candidates``, the match that starts
    earliest in the token's sentence, the longest one at a tie, as (start, end, suffix) relative
    to the token end. None when there is no match, or when it starts after ``window``."""
    candidates = sorted(set(candidates))
    if not candidates:
        return None
    _, s1 = sentence(text, tok.start)
    region = text[tok.end : min(s1, tok.end + window + max(len(s) for s in candidates))]
    first: tuple[int, int, str] | None = None  # the earliest suffix match, longest at a tie
    for suffix in candidates:
        pat = re.escape(suffix)
        if suffix[-1].isalnum():
            pat += r"(?![A-Za-z0-9])"
        if suffix[0].isalnum():
            pat = r"(?<![A-Za-z0-9])" + pat
        m = re.search(pat, region)
        if m and (first is None or (m.start(), -m.end()) < (first[0], -first[1])):
            first = (m.start(), m.end(), suffix)
    if first is None or first[0] > window:
        return None
    return first


def unit_at(
    text: str,
    tok: Token,
    prefixes: list[str],
    suffixes: list[str],
    window: int,
    table: frozenset[str] = frozenset(),
) -> bool:
    """Whether a unit surface form is at ``tok`` (SPEC §4.3). ``table`` holds the suffixes of
    every unit in the table; the first of them after the number decides."""
    if not prefixes and not suffixes:
        return True
    return unit_span(text, tok, prefixes, suffixes, window, table) is not None


def unit_span(
    text: str,
    tok: Token,
    prefixes: list[str],
    suffixes: list[str],
    window: int,
    table: frozenset[str] = frozenset(),
) -> tuple[int, int] | None:
    """The span of the surface form of ``unit_at``: the longest prefix, else the suffix."""
    head = text[: tok.start].rstrip()
    size = max((len(p) for p in prefixes if _prefix_at(head, p)), default=0)
    if size:
        return len(head) - size, len(head)
    if not suffixes:
        return None
    first = _first_suffix(text, tok, table | set(suffixes), window)
    if first is None or first[2] not in suffixes:
        return None  # "10 mcg (maximum 500 mg)": mcg comes first, so mg is not at 10
    if _VOCAB.get()._PER_UNIT.match(text, tok.end + first[1]):
        return None  # "10 mg/kg", "250 mg/5 mL": a per-unit is not the unit
    return tok.end + first[0], tok.end + first[1]


def units_next(
    text: str, tok: Token, units: dict[str, tuple[list[str], list[str]]], window: int
) -> tuple[tuple[str, ...], bool]:
    """The codes of the unit table with a form next to ``tok``, sorted, and whether the suffix
    among them is a per-unit (SPEC §5, spec 0.10, #362). A per-unit counts here, and a code with
    no forms is never listed. This is a report: no check reads it."""
    voc = _VOCAB.get()
    head = text[: tok.start].rstrip()
    codes = {c for c, (prefixes, _) in units.items() if any(_prefix_at(head, p) for p in prefixes)}
    per = False
    first = _first_suffix(text, tok, (x for _, sufs in units.values() for x in sufs), window)
    if first is not None:
        codes |= {c for c, (_, suffixes) in units.items() if first[2] in suffixes}
        per = voc._PER_UNIT.match(text, tok.end + first[1]) is not None
    return tuple(sorted(codes)), per


# ------------------------------------------------------------------------ keys

_NOT_ALNUM_BEFORE, _NOT_ALNUM_AFTER = r"(?<![^\W_])", r"(?![^\W_])"
# the dashes that match each other in a key or an alias (SPEC §4.5, spec 0.10): not the minus
# sign, which is the sign of a number, and not the em dash
KEY_DASHES = "-\u2010\u2011\u2012\u2013"
DASH_FOLD = str.maketrans(dict.fromkeys(KEY_DASHES, "-"))  # each dash of §4.5 as "-"
_DASH = "[" + re.escape(KEY_DASHES) + "]"
_DASH_BREAK = _DASH + r"(?:[ \r]*\n[ \r]*)?"  # a dash, then one line break


def _key_pattern(key: str) -> str:
    """The regex body of a key: each letter by its fold (SPEC §4), each whitespace run matches any
    whitespace run, each dash any dash, and a dash between two letters also a dash and one line
    break (SPEC §4.5)."""
    words = normalize_ws(key)
    out: list[str] = []
    for i, ch in enumerate(words):
        if ch == " ":
            out.append(r"\s+")
        elif ch in KEY_DASHES:
            between = 0 < i < len(words) - 1 and words[i - 1].isalpha() and words[i + 1].isalpha()
            out.append(_DASH_BREAK if between else _DASH)
        else:
            out.append(folded_word(ch))
    return "".join(out)


def key_mentions(text: str, keys: tuple[str, ...]) -> list[tuple[int, int, str]]:
    """(start, end, key) for each mention of a key, the longer of overlapping ones (SPEC §4.5)."""
    hits = []
    for key in keys:
        rx = re.compile(_NOT_ALNUM_BEFORE + _key_pattern(key) + _NOT_ALNUM_AFTER)
        hits += [(m.start(), m.end(), key) for m in rx.finditer(text)]
    # a sweep in start order, the longer span first: a span is inside another one when an
    # earlier span with a different extent ends at or after its end
    inside, reach = set(), -1
    for a, b in sorted({(a, b) for a, b, _ in hits}, key=lambda s: (s[0], -s[1])):
        if reach >= b:
            inside.add((a, b))
        reach = max(reach, b)
    return [(a, b, k) for a, b, k in hits if (a, b) not in inside]


# a label line (SPEC §4.5): a line of its own, after a blank line or the start of the text and
# before a blank line, that holds at most 12 words, no sentence end and no final "." or ";"
_LABEL_MAX_WORDS = 12
_INNER_END = re.compile(r"[.;]\s")
_LINE_SPACE = " \t\r"


def _label_line_in(text: str, start: int, end: int) -> bool:
    """Whether a label line lies wholly in text[start:end]. A plain scan of the lines, so the
    time is linear in the length of the region."""
    lines = text[start:end].split("\n")
    blank = [not line.strip(_LINE_SPACE) for line in lines]
    # a line needs a full blank line before it (or the start of the text) and a full blank line
    # after it, so it is never the first piece of the region, which may start inside a line
    for i, line in enumerate(lines[:-2]):
        before = (i >= 2 and blank[i - 1]) or (i == 0 and start == 0)
        if not before or not blank[i + 1]:
            continue
        body = line.strip(_LINE_SPACE)
        # the line break counts as whitespace, so a final "." or ";" is a sentence end too
        if body and len(body.split()) <= _LABEL_MAX_WORDS and not _INNER_END.search(body + "\n"):
            return True
    return False


# A table sentence has several keys and enough lines, or a separate recognized header.
_TABLE_BREAKS, _TABLE_KEYS = 3, 2
_KEY_BREAK = re.compile(r"\n[ \t\r]*\n[ \t\r]*\n")


def _separate_header(text: str, mentions: list[tuple[int, int, str]], start: int, pos: int) -> bool:
    """Recognize a separate header line, key-only stream or mixed tabbed header block."""
    last = text.rfind("\n", 0, pos) + 1
    before = max(((a, b, k) for a, b, k in mentions if start <= a < b <= last), default=None)
    if before and _header_key(text, mentions, before[0]):
        return True  # separate key-only lines also form a header in a short table
    mentions = sorted(mentions)
    i = 0
    while i < len(mentions) and mentions[i][0] < start:
        i += 1
    left = start
    while left < last:
        right = text.find("\n", left, last)
        right = last if right < 0 else right
        cursor = left
        keys: set[str] = set()
        clean = True
        while i < len(mentions) and mentions[i][0] < right:
            a, b, k = mentions[i]
            if b > right or text[cursor:a].strip():
                clean = False
            cursor = b
            keys.add(k)
            i += 1
        if len(keys) >= _TABLE_KEYS and (
            "\t" in text[left:right] or (clean and not text[cursor:right].strip())
        ):
            return True
        left = right + 1
    return False


def _own_keys(
    text: str, mentions: list[tuple[int, int, str]], pos: int
) -> list[tuple[int, int, str]] | None:
    """The mentions of the keys that the value's own text names: in a table sentence those of its
    line (maybe none), else those of its sentence, or None when the sentence names no key (SPEC
    §4.5)."""
    s0, s1 = sentence(text, pos)
    inside = [m for m in mentions if s0 <= m[0] and m[1] <= s1]
    if (
        len({k for _, _, k in inside}) >= _TABLE_KEYS and text.count("\n", s0, s1) >= _TABLE_BREAKS
    ) or (inside and _separate_header(text, mentions, s0, pos)):
        # a table sentence: only the value's own line decides
        nl = text.rfind("\n", s0, pos)
        l0 = nl + 1 if nl >= 0 else s0
        l1 = text.find("\n", pos, s1)
        l1 = s1 if l1 < 0 else l1
        return [m for m in mentions if l0 <= m[0] and m[1] <= l1]
    return inside or None


def keys_at(text: str, mentions: list[tuple[int, int, str]], pos: int) -> set[str]:
    """The keys a value at ``pos`` belongs to (SPEC §4.5)."""
    return {k for _, _, k in key_spans(text, mentions, pos)}


def key_spans(
    text: str, mentions: list[tuple[int, int, str]], pos: int
) -> list[tuple[int, int, str]]:
    """The mentions that put their keys at a value at ``pos``: those in its sentence, or in a
    table sentence those on its line, else the nearest mention before it, unless a label line
    stands between them and the value is not in a one-column table under it (SPEC §4.5)."""
    s0, _ = sentence(text, pos)
    named = _own_keys(text, mentions, pos)
    if named is not None:
        return named
    before = [(b, k) for _, b, k in mentions if b <= pos]
    if not before:
        return []
    end, key = max(before)
    at = next(a for a, b, k in mentions if b == end and k == key)
    if key_break(text, end, pos) or _header_key(text, mentions, at):
        return []
    if _label_line_in(text, end, s0) and not _one_column(text, end, pos):
        return []
    return [(at, end, key)]


def _mixed_header_blocks(text: str, mentions: list[tuple[int, int, str]]) -> set[int]:
    """Classify every connected header block once; return its qualifying key-line starts."""
    ordered = sorted(mentions)
    i = 0
    mixed: set[int] = set()
    block_lines: list[int] = []
    block_keys: set[str] = set()
    block_tabbed = False
    blanks = 0

    def finish() -> None:
        nonlocal block_tabbed
        if len(block_lines) >= 2 and len(block_keys) >= _TABLE_KEYS and block_tabbed:
            mixed.update(block_lines)
        block_lines.clear()
        block_keys.clear()
        block_tabbed = False

    left = 0
    while left <= len(text):
        right = text.find("\n", left)
        right = len(text) if right < 0 else right
        while i < len(ordered) and ordered[i][0] < left:
            i += 1
        first = i
        while i < len(ordered) and ordered[i][0] < right:
            i += 1
        spans = [(a, b, k) for a, b, k in ordered[first:i] if b <= right]
        if not text[left:right].strip(" \t\r"):
            blanks += 1
            if blanks >= 2:
                finish()
        else:
            blanks = 0
            tabbed = "\t" in text[left:right]
            clean = bool(spans)
            cursor = left
            for a, b, _ in spans:
                if not tabbed and text[cursor:a].strip():
                    clean = False
                cursor = max(cursor, b)
            if not tabbed and text[cursor:right].strip():
                clean = False
            # A data value ends the header block, even when its row also names a key.
            j = 0
            if clean:
                for token in tokens(text, left, right):
                    while j < len(spans) and spans[j][1] <= token.start:
                        j += 1
                    if j == len(spans) or not (
                        spans[j][0] <= token.start < token.end <= spans[j][1]
                    ):
                        clean = False
                        break
            if clean:
                block_lines.append(left)
                block_keys.update(k for _, _, k in spans)
                block_tabbed = block_tabbed or tabbed
            else:
                finish()
        if right == len(text):
            break
        left = right + 1
    finish()
    return mixed


def _mixed_header_lines(text: str, mentions: list[tuple[int, int, str]], at: int) -> bool:
    """Read mixed-header classification once per text/key set in the admission context."""
    index = _MIXED_HEADERS.get()
    if index is None:
        mixed = _mixed_header_blocks(text, mentions)
    else:
        key = id(text), id(mentions)
        held = index.get(key)
        if held is None or held[0] is not text or held[1] is not mentions:
            held = index[key] = (text, mentions, _mixed_header_blocks(text, mentions))
        mixed = held[2]
    return _line(text, at)[0] in mixed


def _header_key(text: str, mentions: list[tuple[int, int, str]], at: int) -> bool:
    """A key in a tabbed or whitespace-only header cannot act as a prose heading."""
    if _mixed_header_lines(text, mentions, at):
        return True
    la, lb = _line(text, at)
    if "\t" in text[la:lb] and len({k for a, b, k in mentions if la <= a < b <= lb}) >= _TABLE_KEYS:
        return True
    run = header(text, mentions, at)
    starts = {a for a, _ in run}
    if len({k for a, _, k in mentions if a in starts}) < _TABLE_KEYS:
        return False
    a, b = run[0][0], run[-1][1]
    left = text.rfind("\n", 0, a) + 1
    right = text.find("\n", b)
    right = len(text) if right < 0 else right
    return "\t" in text[left:right] or (not text[left:a].strip() and not text[b:right].strip())


def key_break(text: str, start: int, end: int) -> bool:
    """Two adjacent blank lines isolate a block from earlier keys and column evidence."""
    return _KEY_BREAK.search(text, start, end) is not None


def _one_column(text: str, end: int, pos: int) -> bool:
    """Whether a key mention that ends at ``end`` reaches a value at ``pos`` across a label line:
    no page break between them, a tab before the value on its line, and at most one number token
    after the first tab of each line after the mention's line, as in a table with one number
    column under a title (SPEC §4.5, #250)."""
    if "\f" in text[end:pos]:
        return False
    line = text.rfind("\n", 0, pos) + 1
    if "\t" not in text[line:pos]:
        return False
    a = text.find("\n", end) + 1
    while 0 < a <= line:
        b = text.find("\n", a)
        b = len(text) if b < 0 else b
        tab = text.find("\t", a, b)
        if tab >= 0 and len(tokens(text, tab, b)) > 1:
            return False
        a = b + 1
    return True


# -------------------------------------------------------------- evidence items

LONE_DASH = re.compile("(?<!\\S)[-\u2013\u2014](?!\\S)")
_NOT_SPACE = re.compile(r"\S")
_GAP = re.compile(r"[^\S\t\n]+")
_EMPTY_TAB = re.compile(r"(?<=\t)[ \r]*(?=\t|\n|\Z)")
_NEXT_SLOT = re.compile(r"[ \r]*\t[ \r]*(?:[-\u2013\u2014][ \r]*)?(?=\t|\n|\Z)")
_WORD = re.compile(r"[^\W\d_]+")
_LOSS_REACH = 4  # words between a loss word and the value (SPEC §4.6)


def form_next(text: str, tok: Token, prefixes: list[str], suffixes: list[str], window: int) -> bool:
    """Whether a unit form is next to the token (SPEC §3.1): a prefix ends at its start, or a
    suffix starts within ``window`` code points after it in its sentence. A per-unit counts."""
    head = text[: tok.start].rstrip()
    for p in prefixes:
        if head.endswith(p):
            before = head[: len(head) - len(p)]
            if not (p[0].isalnum() and before and before[-1].isalnum()):
                return True
    _, s1 = sentence(text, tok.start)
    region = text[tok.end : min(s1, tok.end + window + max((len(x) for x in suffixes), default=0))]
    for suffix in suffixes:
        pat = re.escape(suffix)
        if suffix[-1].isalnum():
            pat += r"(?![A-Za-z0-9])"
        if suffix[0].isalnum():
            pat = r"(?<![A-Za-z0-9])" + pat
        m = re.search(pat, region)
        if m and m.start() <= window:
            return True
    return False


def brackets_around(text: str, tok: Token, prefixes: list[str]) -> tuple[int, int] | None:
    """The span from "(" to ")" when brackets enclose the token, with only whitespace and unit
    prefixes between "(" and the token and only whitespace between the token and ")" (SPEC
    §4.6), else None."""
    i = tok.start
    longest = sorted(prefixes, key=len, reverse=True)  # "US$" before "$"
    while True:
        j = len(text[:i].rstrip())
        for p in longest:
            if text.endswith(p, 0, j):
                i = j - len(p)
                break
        else:
            i = j
            break
    if i == 0 or text[i - 1] != "(":
        return None
    k = tok.end
    while k < len(text) and text[k].isspace():
        k += 1
    if k == len(text) or text[k] != ")":
        return None
    return i - 1, k + 1


def currency_unit(unit: str, prefixes: list[str]) -> bool:
    """Whether ``unit`` is a currency unit: a code of the currency table, or a unit with a
    prefix that ends with a currency sign (SPEC §4.3, spec 0.10, #365)."""
    voc = _VOCAB.get()
    return unit in voc.CURRENCY_NAMES or any(x[-1] in voc._CONTINUES for x in prefixes)


def minus_sign(text: str, tok: Token) -> bool:
    """Whether the token's value is negative by its leading - or the minus sign (SPEC §3.1)."""
    return tok.value is not None and tok.value < 0 and text[tok.start] in "-\u2212"


def negative_amount(text: str, tok: Token, unit: str | None, forms: list[str]) -> bool:
    """Whether the amount at the token is printed as negative outside the token (SPEC §3.3,
    ``signed_currency``, #912): a minus directly before the currency form, or a table cell that
    holds only brackets around the amount. ``forms`` are the prefixes and suffixes of ``unit``."""
    end = _back(text, tok.start)
    form = _longest_form(text, end, end, unit, forms)
    if 0 < form < end and text[form - 1] in "-\u2212" and not _word_at(text, form - 2):
        return True
    i = _back(text, form, "\t\n")
    if i == 0 or text[i - 1] != "(":
        return False
    i = _back(text, i - 1, "\t\n")
    i = _back(text, _longest_form(text, i, i, unit, forms), "\t\n")
    j = _on(text, _form_end(text, _on(text, _scale_end(text, tok)), unit, forms))
    if j == len(text) or text[j] != ")":
        return False
    j = _on(text, _form_end(text, _on(text, j + 1), unit, forms))
    if "\t" in text[i:j] or "\n" in text[i:j]:
        return False  # a scale word or a currency name can match across a tab or a line break
    left = text[i - 1] if i else "\n"
    right = text[j] if j < len(text) else "\n"
    return left in "\t\n" and right in "\t\n" and "\t" in (left, right)


def _back(text: str, i: int, stop: str = "") -> int:
    """The start of the whitespace run that ends at ``i``, which holds no character of ``stop``."""
    start = len(text[:i].rstrip())
    return max([start, *(text.rfind(c, start, i) + 1 for c in stop)])


def _on(text: str, i: int) -> int:
    """The end of the whitespace run that starts at ``i``, with no tab and no line break."""
    m = _GAP.match(text, i)
    return i if m is None else m.end()


def _scale_end(text: str, tok: Token) -> int:
    """The end of the scale word or the scale suffix of the token, else the end of the token."""
    voc = _VOCAB.get()
    m = voc._SCALE.match(text[tok.end : tok.end + 12])
    if m is not None:
        return tok.end + m.end()
    s = voc._SCALE_SUFFIX.match(text, tok.end) if scale_word(text, tok) else None
    return tok.end if s is None else s.end()


def _form_end(text: str, start: int, unit: str | None, forms: list[str]) -> int:
    """The end of the longest currency form of ``unit`` that starts at ``start``, else ``start``."""
    end = max((start + len(f) for f in forms if f and text.startswith(f, start)), default=start)
    named = None if unit is None else _named_pattern(unit)
    m = None if named is None else named.match(text, start)
    return end if m is None else max(end, m.end())


def bracket_sign(text: str, tok: Token, prefixes: list[str] | None) -> bool:
    """Whether brackets make the token negative (SPEC §4.6). ``prefixes`` is None on a field
    without a unit, where brackets alone do not make a sign."""
    return prefixes is not None and brackets_around(text, tok, prefixes) is not None


def loss_sign(text: str, start: int, end: int, at: int) -> bool:
    """Whether text[start:end] holds a loss word with no negation directly before it and at most
    four words between it and ``at`` (SPEC §4.6)."""
    voc = _VOCAB.get()
    for m in voc._LOSS.finditer(text, start, end):
        if voc._NEGATION.search(text, 0, m.start()):
            continue
        if len(_WORD.findall(text, m.end(), at)) <= _LOSS_REACH:
            return True
    return False


def gain_word(text: str, start: int, end: int) -> bool:
    voc = _VOCAB.get()
    return bool(voc._GAIN.search(text, start, end))


def _lines(text: str) -> Iterator[tuple[int, int]]:
    """The start and the end of each line, with no list of all the lines."""
    start = 0
    while (end := text.find("\n", start)) >= 0:
        yield start, end
        start = end + 1
    yield start, len(text)


def heading_rows(text: str) -> list[tuple[int, int]]:
    """The spans of the table rows that a heading scale reaches, as ``_heading_rows`` gives them."""
    return list(_heading_rows(text))


def _heading_rows(text: str) -> Iterator[tuple[int, int]]:
    """The spans of the table rows that a heading scale reaches (SPEC §4.1), in order and
    merged, in one pass: a line with no tab that holds "in" and a scale word, or any line that
    holds a currency scale, then any blank lines, then the lines with tabs up to the first line
    with no tab."""
    voc = _VOCAB.get()
    rows: tuple[int, int] | None = None
    state = None  # "heading" after a heading line, "table" in its rows
    for start, end in _lines(text):
        line = text[start:end]
        if "\t" in line:
            if state == "table" and rows is not None:
                rows = rows[0], end
            elif state == "heading":
                if rows is not None:
                    yield rows
                rows = start, end
            if state is not None:
                state = "table"
        elif not line.strip():
            if state == "table":
                state = None
        else:
            state = "heading" if in_scale(line, 0, len(line)) else None
        if voc._CURRENCY_SCALE.search(line):  # a currency scale, with or without a tab (spec 0.10)
            state = "heading"
    if rows is not None:
        yield rows


def _name_pattern(name: str) -> str:
    return _STATEMENT_SPACE.join(folded_word(w) for w in name.split())


# a whitespace run that stays on its line: a statement is on one line
_STATEMENT_SPACE = r"[^\S\n]+"


@dataclass(frozen=True)
class HeadingUnit:
    """A currency header or a currency statement, and the rows that it reaches (SPEC §4.3)."""

    start: int
    end: int
    code: str | None  # a statement's currency; None for a header
    form: str  # a header's sign with the letters directly before it; "" for a statement
    reach: tuple[int, int] | None  # the first and the last code point of the rows it reaches

    def reaches(self, pos: int) -> bool:
        return self.reach is not None and self.reach[0] <= pos <= self.reach[1]


_TAB_OR_WORD = re.compile(r"\t|\S")


class _Reach:
    """The rows that the headings of a text reach, for places in ascending order. It keeps only the
    last line and the last rows, so a text of many lines needs no memory for each line, and each
    line is read once."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.end = -1  # of the last line
        self.found: tuple[bool, tuple[int, int] | None] = (False, None)
        self.rows_end = -1

    def at(self, pos: int) -> tuple[bool, tuple[int, int] | None]:
        """Whether the line at ``pos`` has a tab, and the rows after it."""
        if pos > self.end:
            text = self.text
            start = text.rfind("\n", 0, pos) + 1
            self.end = self._line_end(pos)
            self.found = text.find("\t", start, self.end) >= 0, self._rows()
        return self.found

    def _line_end(self, pos: int) -> int:
        end = self.text.find("\n", pos)
        return len(self.text) if end < 0 else end

    def _rows(self) -> tuple[int, int] | None:
        text = self.text
        first = _TAB_OR_WORD.search(text, self.end)  # on the first line that is not blank
        if first is None:
            return None
        start = text.rfind("\n", 0, first.start()) + 1
        if start > self.rows_end:
            end = self._line_end(first.start())
            if text.find("\t", start, end) < 0:
                return None
            while end < len(text):
                after = self._line_end(end + 1)
                if text.find("\t", end + 1, after) < 0:
                    break
                end = after
            self.rows_end = end
        return start, self.rows_end


def heading_units(text: str) -> list[HeadingUnit]:
    """The heading units of the text (SPEC §4.3, spec 0.10, #315). Each one reaches the rows that
    a heading scale on its line reaches (SPEC §4.1): after its line and any blank lines, the lines
    with a tab up to the first line with no tab."""
    return [*_currency_headers(text), *_currency_statements(text)]


def heading_reach(text: str) -> Iterator[tuple[int, int]]:
    """The rows that each heading scale and each heading unit reaches, in the order of their
    starts and with no list of them, because a text of 1 MB can have 500,000 headings."""
    units = [_currency_headers(text), _currency_statements(text)]
    return heapq.merge(_heading_rows(text), *((h.reach for h in u if h.reach) for u in units))


def _currency_headers(text: str) -> Iterator[HeadingUnit]:
    voc = _VOCAB.get()
    reach = _Reach(text)
    for m in voc._CURRENCY_SCALE.finditer(text):
        a = m.start()
        while a > 0 and unicodedata.category(text[a - 1]).startswith("L"):
            a -= 1
        rows = reach.at(m.start())[1]
        yield HeadingUnit(a, m.end(), None, text[a : m.start() + 1], rows)


def _currency_statements(text: str) -> Iterator[HeadingUnit]:
    voc = _VOCAB.get()
    reach = _Reach(text)
    for m in voc._STATEMENT.finditer(text):
        tab, rows = reach.at(m.start())
        if tab:
            continue  # a statement is on a line with no tab
        code = next(c for c in voc.CURRENCY_NAMES if m.group(c) is not None)
        yield HeadingUnit(m.start(), m.end(), code, "", rows)


Units = dict[str, tuple[list[str], list[str]]]


def heading_allows(code: str | None, form: str, units: Units) -> set[str] | None:
    """The unit codes that a heading unit allows, or None for an unknown header (SPEC §4.3)."""
    voc = _VOCAB.get()
    if code is not None:
        return {code}
    have = {c for c, (prefixes, _) in units.items() if form in prefixes}
    if len(form) == 1:
        return have | {c for c, (_, sign) in voc.CURRENCY_NAMES.items() if sign == form}
    return have or None


class HeadingIndex:
    """The heading units of a text, for a check at a token in time that does not grow with the
    number of heading units (#315). Units with the same code and form act the same, so each such
    kind keeps the merged spans of the rows that its units reach."""

    def __init__(self, text: str) -> None:
        found = heading_units(text)
        self.lines = [0] + [m.end() for m in re.finditer("\n", text)]
        self.units = sorted(found, key=lambda h: h.start)
        self.starts = [h.start for h in self.units]
        spans: dict[tuple[str | None, str], list[tuple[int, int]]] = {}
        for h in found:
            if h.reach is not None:
                spans.setdefault((h.code, h.form), []).append(h.reach)
        self.reach: dict[tuple[str | None, str], tuple[list[int], list[int]]] = {}
        for kind, got in spans.items():
            merged: list[list[int]] = []
            for x, y in sorted(got):
                if merged and x <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], y)
                else:
                    merged.append([x, y])
            self.reach[kind] = ([x for x, _ in merged], [y for _, y in merged])

    def reaches(self, kind: tuple[str | None, str], pos: int) -> bool:
        if kind not in self.reach:
            return False
        lo, hi = self.reach[kind]
        i = bisect.bisect_right(lo, pos) - 1
        return i >= 0 and pos <= hi[i]

    def report(
        self, pos: int, units: Units
    ) -> tuple[tuple[tuple[str, tuple[str, ...], bool], ...], tuple[str, ...], tuple[str, ...]]:
        """The heading units that reach the token at ``pos``, for the receipt's
        ``evidence_units`` (SPEC §5, spec 0.10, #362): each header form with the codes that it
        allows (none for an unknown header) and whether the form is cut, the codes of the
        statements, and each code X that is the token's heading currency when the field's unit
        is X. Each is sorted. This is a report: no check reads it, and it never chooses between
        two currencies.

        A form is the sign with all the letters before it, so the text sets its length. A form
        longer than the longest prefix of ``units`` plus 8 code points keeps only its last code
        points up to that limit. The units that reach the token are read as ``held`` reads them,
        from its line back, so the cost does not grow with the units that do not reach it."""
        voc = _VOCAB.get()
        line = self.lines[bisect.bisect_right(self.lines, pos) - 1]
        j = bisect.bisect_left(self.starts, line) - 1
        kinds: set[tuple[str | None, str]] = set()
        while j >= 0 and self.units[j].reaches(pos):
            kinds.add((self.units[j].code, self.units[j].form))
            j -= 1
        limit = max((len(p) for prefixes, _ in units.values() for p in prefixes), default=0) + 8
        found: dict[str, tuple[tuple[str, ...], bool]] = {}
        for code, form in kinds:
            if code is None:
                cut = len(form) > limit
                shown = form[-limit:] if cut else form
                allows = tuple(sorted(heading_allows(None, form, units) or ()))
                found[shown] = (allows, cut or found.get(shown, ((), False))[1])
        headers = tuple((form, allows, cut) for form, (allows, cut) in sorted(found.items()))
        statements = tuple(sorted({code for code, _ in kinds if code is not None}))
        codes = sorted(set(units) | set(voc.CURRENCY_NAMES))
        currency = tuple(c for c in codes if kinds and self.currency(pos, c, units))
        return headers, statements, currency

    def held(self, a: int, b: int, pos: int) -> bool:
        """Whether text[a:b] holds a heading unit that reaches ``pos``. The units that reach a
        token are the last ones before its line, in a row: the heading line of its table and the
        rows above it in the table. So a unit that does not reach the token ends the search, and
        units that reach nothing are never read one by one."""
        line = self.lines[bisect.bisect_right(self.lines, pos) - 1]
        j = bisect.bisect_left(self.starts, min(b, line)) - 1
        while j >= 0 and self.starts[j] >= a:
            h = self.units[j]
            if not h.reaches(pos):
                return False
            if h.end <= b:
                return True
            j -= 1  # this unit runs past the item: try the one before it
        return False

    def _allowing(self, pos: int, units: Units) -> list[tuple[str | None, str, set[str]]]:
        """The kinds of the heading units that reach ``pos`` and are not unknown, each with the
        codes that it allows (SPEC §4.3). An unknown header changes nothing, so only the kinds
        that the currency table and the unit table name are read."""
        voc = _VOCAB.get()
        forms = set(voc._CONTINUES) | {x for pre, _ in units.values() for x in pre}
        kinds = [(c, "") for c in voc.CURRENCY_NAMES] + [(None, f) for f in sorted(forms)]
        out = []
        for code, form in kinds:
            if self.reaches((code, form), pos):
                allowed = heading_allows(code, form, units)
                if allowed is not None:
                    out.append((code, form, allowed))
        return out

    def currency(self, pos: int, unit: str, units: Units) -> bool:
        """Whether the heading currency of the token at ``pos`` is ``unit`` (SPEC §4.3): each
        heading unit that reaches it and is not unknown allows the unit, and a statement or a
        header whose form is a prefix of the unit settles it. groundgate never chooses between
        two currencies."""
        prefixes = units.get(unit, ([], []))[0]
        settled = False
        for code, form, allowed in self._allowing(pos, units):
            if unit not in allowed:
                return False
            settled = settled or code is not None or form in prefixes
        return settled

    def conflict(self, pos: int, unit: str, units: Units) -> bool:
        """Whether the token at ``pos`` has a heading conflict (SPEC §4.3, spec 0.10, #365):
        ``unit`` is a currency unit, and a heading unit that reaches the token and is not
        unknown does not allow it."""
        if not currency_unit(unit, units.get(unit, ([], []))[0]):
            return False
        return any(unit not in allowed for _, _, allowed in self._allowing(pos, units))


def in_scale(text: str, start: int, end: int) -> bool:
    """Whether text[start:end] holds "in" and a scale word, such as "in thousands" (SPEC §4.6)."""
    voc = _VOCAB.get()
    return bool(voc._IN_SCALE.search(text, start, end))


def _named(unit: str | None) -> str | None:
    """A currency name of the row of ``unit`` in the currency table, or its code in capitals,
    matched as in a currency statement (SPEC §4.3, spec 0.11, #423). None when the unit is not
    a code of the currency table."""
    voc = _VOCAB.get()
    names = voc.CURRENCY_NAMES.get(unit or "")
    if names is None or unit is None:
        return None
    alts = _any([*(_name_pattern(n) for n in names[0]), re.escape(unit)])
    return rf"(?<![^\W_])(?:{alts})(?![^\W_])"


_FormPatterns = tuple[re.Pattern[str], re.Pattern[str] | None, re.Pattern[str] | None]
_FORM_CACHE = 256  # the most units whose patterns a vocabulary keeps


def _scale_form_patterns(unit: str | None, forms: tuple[str, ...]) -> _FormPatterns:
    """The patterns of the three scale forms for a field's unit with these prefixes and suffixes
    in the unit table (SPEC §4.6, spec 0.11, #423). The second is None when the unit has no
    currency name, and the third when it has no currency form."""
    voc = _VOCAB.get()
    got = voc._scale_forms.get((unit, forms))
    if got is not None:
        return got
    word = rf"(?<![^\W_])(?:{voc._SCALE_WORDS}){folded_word('s')}?(?![^\W_])"
    named = _named(unit)
    # a currency form: a prefix or a suffix of the unit, or a currency name or the code (§4.3)
    alts = [re.escape(f) for f in sorted(forms, key=len, reverse=True) if f]
    form = "|".join(alts + ([] if named is None else [named]))
    optional = rf"(?:(?:{form})\s*)?" if form else ""
    first = re.compile(rf"(?<![^\W_]){folded_word('in')}\s+{optional}{word}")
    second = None if named is None else re.compile(rf"{word}\s+{folded_word('of')}\s+{named}")
    # a lookahead finds every start, also where two forms overlap, as "$" in "US$"
    third = re.compile(rf"(?=({form})\s*{word})") if form else None
    if len(voc._scale_forms) >= _FORM_CACHE:
        voc._scale_forms.clear()  # a schema can name any unit: the cache does not grow past this
    got = voc._scale_forms[(unit, forms)] = (first, second, third)
    return got


def scale_form(text: str, start: int, end: int, unit: str | None, forms: list[str]) -> bool:
    """Whether text[start:end] holds a scale form for a field whose unit is ``unit``, with these
    prefixes and suffixes in the unit table (SPEC §4.6, spec 0.11, #423): "in", an optional
    currency form and a scale word; a scale word, "of" and a currency name or the code; or a
    currency form and a scale word with no "per" or "/" before the form; or a code scale whose
    currency is the unit (spec 0.12, #568)."""
    voc = _VOCAB.get()
    for m in voc._CODE_SCALE.finditer(text, start, min(len(text), end + 1)):
        if m.end() <= end and ("ZAR" if m.group(1) == "R" else m.group(1)) == unit:
            return True
    first, second, third = _scale_form_patterns(unit, tuple(forms))
    if first.search(text, start, end) or (second is not None and second.search(text, start, end)):
        return True
    for m in () if third is None else third.finditer(text, start, end):
        # the longest currency form that ends where this one ends, also before the item
        j = _longest_form(text, m.start(1), m.end(1), unit, forms)
        while j > 0 and text[j - 1].isspace():
            j -= 1  # only whitespace between "per" or "/" and the form
        if not (j > 0 and text[j - 1] == "/") and not voc._PER_END.search(text, max(0, j - 3), j):
            return True
    return False


_WORD_CHAR = re.compile(r"[^\W_]")


def _word_at(text: str, i: int) -> bool:
    return 0 <= i < len(text) and _WORD_CHAR.match(text, i) is not None


def _name_ends_at(text: str, end: int, name: str) -> int | None:
    """The start of a match of the currency name that ends at ``end``, read backwards as a
    statement matches it (SPEC §4.3): each word by the fold of each letter, and a whitespace run
    on one line between two words. None when no match ends there."""
    pos = end
    words = name.split()
    for n, w in enumerate(reversed(words)):
        a = pos - len(w)
        if a < 0 or fold_text(text[a:pos]) != fold_text(w):
            return None
        pos = a
        if n < len(words) - 1:
            k = pos
            while k > 0 and text[k - 1].isspace() and text[k - 1] != "\n":
                k -= 1
            if k == pos:
                return None
            pos = k
    return None if _word_at(text, pos - 1) or _word_at(text, end) else pos


def _longest_form(text: str, start: int, end: int, unit: str | None, forms: list[str]) -> int:
    """The start of the longest currency form of ``unit`` that ends at ``end``, where a form
    starts at ``start`` (SPEC §4.6, form 3). It can start before the item."""
    voc = _VOCAB.get()
    out = start
    for f in forms:
        if f and len(f) <= end and text.startswith(f, end - len(f)):
            out = min(out, end - len(f))
    names = voc.CURRENCY_NAMES.get(unit or "")
    if names is None or unit is None:
        return out
    a = end - len(unit)  # the code, in capitals, as a whole word
    if a >= 0 and text.startswith(unit, a) and not _word_at(text, a - 1):
        out = min(out, a) if not _word_at(text, end) else out
    for name in names[0]:
        got = _name_ends_at(text, end, name)
        if got is not None:
            out = min(out, got)
    return out


def currency_name(text: str, start: int, end: int, unit: str) -> bool:
    """Whether text[start:end] holds a currency name of ``unit`` or its code in capitals (SPEC
    §4.6, spec 0.11, #423)."""
    pat = _named_pattern(unit)
    return pat is not None and pat.search(text, start, end) is not None


def _named_pattern(unit: str) -> re.Pattern[str] | None:
    """The compiled pattern of ``_named``, or None when the unit has no currency name."""
    voc = _VOCAB.get()
    try:
        pat = voc._names[unit]  # one read: another thread can clear the cache (#423)
    except KeyError:
        if len(voc._names) >= _FORM_CACHE:
            voc._names.clear()
        named = _named(unit)
        pat = voc._names[unit] = None if named is None else re.compile(named)
    return pat


def currency_scale(text: str, start: int, end: int) -> bool:
    """Whether text[start:end] holds a currency scale, such as "£m" (SPEC §4.1)."""
    voc = _VOCAB.get()
    return bool(voc._CURRENCY_SCALE.search(text, start, end))


def item_scale(text: str, start: int, end: int) -> int | None:
    """The power of ten of the first scale word in text[start:end], also with a final "s", or
    of the first currency scale or code scale, whichever comes first."""
    voc = _VOCAB.get()
    for m in voc._ITEM_SCALE.finditer(text, start, end):
        if m.group(1) is not None:
            return voc._SCALE_EXP[_listed(voc._SCALE_EXP, m.group(1))]
        if _whole_code(text, m, end):
            return voc._FORM_EXP[m.group(2) or m.group(4)]
    return None


def code_scale_cut(text: str, start: int, end: int) -> bool:
    """Whether the first scale of text[start:end], read alone, is a code scale that the text
    around it does not hold, as "SEKm" in "MSEKm" (SPEC §4.1, #568). The item's scale then
    comes from a code scale that is not there."""
    voc = _VOCAB.get()
    alone = text[start:end]
    m = voc._ITEM_SCALE.search(alone)
    if m is None or m.group(4) is None:
        return False
    whole = voc._CODE_SCALE.match(text, start + m.start(), min(len(text), end + 1))
    return whole is None or whole.end() > end


def _whole_code(text: str, m: re.Match[str], end: int) -> bool:
    """Whether a match of the item scale pattern is no code scale, or a code scale that the text
    after ``end`` does not continue, as "SEKm" in "SEKmn" (SPEC §4.1, #568)."""
    voc = _VOCAB.get()
    if m.group(4) is None:
        return True
    whole = voc._CODE_SCALE.match(text, m.start(), min(len(text), end + 1))
    return whole is not None and whole.end() <= end


def scale_between(text: str, start: int, end: int, power: int | None) -> bool:
    """Whether text[start:end] holds a scale word, also with a final "s", or a currency scale or
    a code scale whose power of ten is not ``power`` (SPEC §4.6)."""
    voc = _VOCAB.get()
    for m in voc._ITEM_SCALE.finditer(text, start, end):
        if not _whole_code(text, m, end):
            continue
        if m.group(1) is not None or voc._FORM_EXP[m.group(2) or m.group(4)] != power:
            return True
    return False


def holds_form(text: str, start: int, end: int, forms: list[str]) -> bool:
    """Whether text[start:end] holds one of the unit forms as a whole: a form that starts or ends
    with a letter or digit has no letter or digit next to it there (SPEC §4.6)."""
    for form in forms:
        pat = re.escape(form)
        if form[0].isalnum():
            pat = _NOT_ALNUM_BEFORE + pat
        if form[-1].isalnum():
            pat += _NOT_ALNUM_AFTER
        if re.compile(pat).search(text, start, end):
            return True
    return False


def heading_form(cell: str, forms: list[str], others: Iterable[str]) -> tuple[int, int] | None:
    """The span of the unit form of a clear heading cell (SPEC §4.6, the heading cell, #920):
    the cell holds only a form, or ends with a form in its only brackets with no form of another
    unit (``others``) before them. Else None."""
    a, b = len(cell) - len(cell.lstrip()), len(cell.rstrip())
    if cell.endswith(")", 0, b) and cell.count("(") == cell.count(")") == 1:
        head = cell.index("(")
        if any(_heading_pattern(x).search(cell, 0, head) for x in others):
            return None
        a, b = head + 1, b - 1
        a, b = a + len(cell[a:b]) - len(cell[a:b].lstrip()), a + len(cell[a:b].rstrip())
    whole = any(_heading_pattern(x).fullmatch(cell, a, b) for x in forms)
    return (a, b) if whole else None


@functools.lru_cache(maxsize=1024)
def _heading_pattern(form: str) -> re.Pattern[str]:
    """A unit form as a whole in a heading: one of four or more letters in any letter case."""
    # the fold of each letter (SPEC §4), and not re.IGNORECASE, which joins more letters
    pat = folded_word(form) if len(form) >= 4 and form.isalpha() else re.escape(form)
    if form[0].isalnum():
        pat = _NOT_ALNUM_BEFORE + pat
    if form[-1].isalnum():
        pat += _NOT_ALNUM_AFTER
    return re.compile(pat)


@functools.lru_cache(maxsize=1024)
def _overlapping(form: str) -> re.Pattern[str]:
    """The pattern of ``_heading_pattern`` in a lookahead, so that it also finds the overlaps."""
    return re.compile(f"(?=({_heading_pattern(form).pattern}))")


def _heading_matches(text: str, start: int, end: int, form: str) -> Iterator[tuple[int, int]]:
    """Each span of the form in text[start:end] as a clear heading cell matches it, in the order
    of its start, also the ones that overlap."""
    for m in _overlapping(form).finditer(text, start, end):
        if m.end(1) <= end:
            yield m.start(1), m.end(1)


def foreign_heading_form(
    text: str, start: int, end: int, own: Iterable[str], others: Iterable[str]
) -> bool:
    """Whether text[start:end] holds a form of ``others``, as a clear heading cell matches it,
    that lies within no form of ``own`` (SPEC §4.6, ``heading_unit_between``, #935).

    The scan reads the spans in the order of their start and keeps one span of each form in
    memory, so a long cell does not make a list of each overlap."""
    mine = heapq.merge(*(_heading_matches(text, start, end, f) for f in own))
    cover = -1  # the largest end of a form of own that starts at or before the current start
    following = next(mine, None)
    for c, d in heapq.merge(*(_heading_matches(text, start, end, f) for f in others)):
        while following is not None and following[0] <= c:
            cover = max(cover, following[1])
            following = next(mine, None)
        if cover < d:
            return True
    return False


def _form_spans(text: str, start: int, end: int, forms: list[str]) -> list[tuple[int, int]]:
    """The spans of the unit forms as a whole in text[start:end], as holds_form finds them, also
    the ones that overlap."""
    out = []
    for form in forms:
        pat = re.escape(form)
        if form[0].isalnum():
            pat = _NOT_ALNUM_BEFORE + pat
        if form[-1].isalnum():
            pat += _NOT_ALNUM_AFTER
        # a lookahead finds every start, also where two occurrences overlap, as in "$$$"
        found = re.compile(f"(?=({pat}))").finditer(text, start, end)
        out += [(m.start(1), m.end(1)) for m in found if m.end(1) <= end]
    return out


def _line(text: str, pos: int) -> tuple[int, int]:
    """The line that holds the position: from after the line break before it to the next one."""
    end = text.find("\n", pos)
    return text.rfind("\n", 0, pos) + 1, len(text) if end < 0 else end


def _blank(line: str) -> bool:
    """A blank line holds only spaces, tabs or carriage returns (SPEC §4.2)."""
    return not line.strip(" \t\r")


def _table_line(text: str, start: int, end: int) -> bool:
    """A line of a table (SPEC §4.6, unit places): not blank, with a tab or no number token."""
    line = text[start:end]
    return not _blank(line) and ("\t" in line or not tokens(text, start, end))


def _row_cells(
    text: str, start: int, end: int, prefixes: list[str]
) -> list[tuple[int, int]] | None:
    """The cells of a line after its first tab, as (start, end), or None if a slot is ambiguous
    (SPEC §4.5, rule 6). A line whose slots hold only unit prefixes has no cells."""
    tab = text.find("\t", start, end)
    if tab < 0:
        return []
    spans = cell_spans(text, tab + 1, end, prefixes)
    # One tab slot can hold a number cell, a dash, an empty slot, or a lone unit prefix.
    # Prefix-only slots immediately before a number retain the existing numeric columns.
    cursor = 0
    left = tab + 1
    while left <= end:
        right = text.find("\t", left, end)
        right = end if right < 0 else right
        count = 0
        while cursor < len(spans) and spans[cursor][0] <= right:
            if spans[cursor][1] > right:
                return None
            count += 1
            cursor += 1
        body = text[left:right].strip(" \r")
        if count > 1 or (count == 0 and body and body not in prefixes):
            return None
        if right == end:
            return spans
        left = right + 1
    return spans


class UnitPlaces:
    """The unit places of one value (SPEC §4.6): ``places(start, end)`` says whether a unit item
    at text[start:end], which ends at or before the token, holds a form of the unit on the
    value's line, in a caption that reaches its table, or in its column. The table above the
    value is read once, so each item costs only its own line."""

    def __init__(self, text: str, tok: Token, prefixes: list[str], suffixes: list[str]) -> None:
        self.text, self.tok, self.prefixes, self.suffixes = text, tok, prefixes, suffixes
        self.line = _line(text, tok.start)
        va, vb = self.line
        self.table: set[int] = set()  # starts of the table lines directly above the value's line
        self.caption: set[int] = set()  # starts of the lines that can hold a caption
        br = brackets_around(text, tok, prefixes)
        # a prefix before the brackets ends between the whitespace before "(" and the "("
        self.bracket = (-1, -1) if br is None else (len(text[: br[0]].rstrip()), br[0])
        self.n = -1
        self.rows: dict[int, list[tuple[int, int]]] = {}
        self.ends: dict[int, int] = {}  # the end of each table and caption line, by its start
        self.starts: list[int] = []
        if "\t" not in text[va:vb]:
            return
        mine = _row_cells(text, va, vb, prefixes) or []
        self.n = next((i for i, (c, _) in enumerate(mine) if c == tok.start), -1)
        pos = va
        while pos > 0:
            a, b = _line(text, pos - 1)
            if not _table_line(text, a, b):
                break
            self.table.add(a)
            self.ends[a] = b
            pos = a
        self.caption = {a for a in self.table if "\t" not in text[a : self.ends[a]]}
        while pos > 0:  # blank lines, then the caption above the table
            a, b = _line(text, pos - 1)
            if not _blank(text[a:b]):
                if "\t" not in text[a:b] and not tokens(text, a, b):
                    self.caption.add(a)
                    self.ends[a] = b
                break
            pos = a
        self.starts = sorted(self.ends)

    def __call__(self, start: int, end: int) -> bool:
        """Whether the item at text[start:end] holds a form of the unit at a unit place."""
        return next(self.forms(start, end), None) is not None

    def forms(self, start: int, end: int) -> Iterator[tuple[int, int]]:
        """The spans of the forms of the unit in text[start:end] that are at a unit place."""
        forms = [(a, b, True) for a, b in _form_spans(self.text, start, end, self.prefixes)]
        forms += [(a, b, False) for a, b in _form_spans(self.text, start, end, self.suffixes)]
        return ((a, b) for a, b, prefix in forms if self._at(a, b, prefix))

    def _at(self, start: int, end: int, prefix: bool) -> bool:
        """Whether the form at text[start:end] is at a unit place: the place of the form, not of
        the item that holds it."""
        text = self.text
        lo, paren = self.bracket
        if start >= self.line[0] or (prefix and lo <= end <= paren):
            return True
        # the line of the form, from the lines read once above: none is a form on another line
        i = bisect.bisect_right(self.starts, start) - 1
        if i < 0:
            return False
        la = self.starts[i]
        lb = self.ends[la]
        if end > lb:
            return False
        if la in self.caption:
            return True
        if la not in self.table or self.n < 0:
            return False
        if la not in self.rows:  # each row is read once, also for many items on it
            self.rows[la] = _row_cells(text, la, lb, self.prefixes) or []
        row = self.rows[la]
        if self.n >= len(row):
            return False
        c, ce = row[self.n]
        if not text[c:ce].strip(" \r"):  # a blank source slot has no unit to repeat
            return False
        if prefix:  # only whitespace between, found at the first character that is not one
            return end <= c and _NOT_SPACE.search(text, end, c) is None
        return start >= ce and _NOT_SPACE.search(text, ce, start) is None


def _no_number_at(text: str, pos: int) -> bool:
    """Whether the first character at or after pos that is not whitespace is neither the start
    of a number token nor "(" (SPEC §4.5, rule 5). The text may end first."""
    found = _NOT_SPACE.search(text, pos)
    if found is None:
        return True
    at = found.start()
    return text[at] != "(" and all(t.start != at for t in tokens(text, *_line(text, at)))


def _slot_before_cell(text: str, a: int, b: int) -> bool:
    """Whether the prefix at text[a:b] fills its tab slot and the next slot is empty or holds a
    lone dash. That next slot holds the cell of the column (SPEC §4.5, rule 5)."""
    left = a
    while left > 0 and text[left - 1] in " \r":  # no copy of the text before the prefix
        left -= 1
    return left > 0 and text[left - 1] == "\t" and _NEXT_SLOT.match(text, b) is not None


def cell_spans(text: str, start: int, end: int, prefixes: list[str]) -> list[tuple[int, int]]:
    """The table cells in text[start:end] (SPEC §4.5, the column rule), as (start, end): number
    tokens, lone dashes, and a unit prefix that stands alone with no number after it, also where
    two occurrences of a prefix overlap; blank tab slots count too. One position is one cell.
    A prefix that fills its tab slot before an empty slot or a lone dash is not a cell (SPEC
    §4.5, rule 5). An empty unit cell ends where the longest prefix that makes it ends, and a
    cell that is both a number token and an empty cell ends at the later end of the two."""
    toks = tokens(text, start, end)
    numbers = {t.start for t in toks}
    spans = {t.start: t.end for t in toks}
    # one character past the end, so that the lookahead reads the text as it stands
    for m in LONE_DASH.finditer(text, start, min(len(text), end + 1)):
        if m.end() <= end:
            spans.setdefault(m.start(), m.end())
    empty: dict[int, int] = {}
    past: bool | None = None  # whether a cell can end at the end of the range, read once
    for p in prefixes:
        nxt = -1  # the first non-space at or after the end of the last occurrence
        for m in re.finditer(f"(?=({re.escape(p)}))", text[start:end]):  # overlaps count
            a, b = start + m.start(1), start + m.end(1)
            if (a > 0 and not text[a - 1].isspace()) or (b < len(text) and not text[b].isspace()):
                continue
            if b > nxt:  # the ends grow, so each run of whitespace is read once
                found = _NOT_SPACE.search(text, b, end)
                nxt = end if found is None else found.start()
            if nxt >= end:  # the next character is past the range, such as on the next line
                if past is None:
                    past = _no_number_at(text, end)
                if not past:
                    continue
            elif nxt in numbers or text[nxt] == "(" or _slot_before_cell(text, a, b):
                continue
            empty[a] = max(b, empty.get(a, b))
    for a, b in empty.items():  # a prefix that is also a number token is one cell
        spans[a] = max(b, spans.get(a, b))
    for match in _EMPTY_TAB.finditer(text, start, end):
        a, b = match.span()
        # A bounded regex sees end as end-of-text. The real next character must also end
        # the slot; a range that stops at a number must not invent an empty cell there.
        if b == len(text) or text[b] in "\t\n":
            spans.setdefault(a, b)
    return sorted(spans.items())


def cells(text: str, start: int, end: int, prefixes: list[str]) -> list[int] | None:
    """Cell starts, or None if a crossed tab row has ambiguous slots (SPEC §4.5)."""
    la = text.rfind("\n", 0, start) + 1
    while la <= end:
        lb = text.find("\n", la)
        lb = len(text) if lb < 0 else lb
        if "\t" in text[la:lb] and _row_cells(text, la, lb, prefixes) is None:
            return None
        if lb >= end:
            break
        la = lb + 1
    return [a for a, _ in cell_spans(text, start, end, prefixes)]


def header_column(
    text: str, mentions: list[tuple[int, int, str]], run: list[tuple[int, int]]
) -> bool:
    """A tabbed header has one key per consecutive slot, on one physical line."""
    first = run[0][0]
    if _mixed_header_lines(text, mentions, first):
        return False
    la, lb = _line(text, first)
    last_end = _line(text, run[-1][1] - 1)[1]
    if "\t" not in text[la:last_end]:
        return True  # the existing stream with no tabbed header cells
    if run[-1][1] > lb:
        return False  # mixed line and tab boundaries do not define one ordinal sequence
    if any(text[left[1] : right[0]].count("\t") != 1 for left, right in itertools.pairwise(run)):
        return False  # neither skipped slots nor merged key slots may be compressed
    tab = text.find("\t", la, lb)
    first_keys = [(a, b) for a, b, _ in mentions if la <= a < b <= tab]
    begins_with_key = (
        len(first_keys) == 1
        and not text[la : first_keys[0][0]].strip()
        and not text[first_keys[0][1] : tab].strip()
    )
    if first_keys and not begins_with_key:
        return False  # a decorated or merged key slot is not a disposable row label
    start = la if begins_with_key else tab + 1
    return first >= start and not text[start:first].strip(" \r")


def header(text: str, mentions: list[tuple[int, int, str]], at: int) -> list[tuple[int, int]]:
    """The run holding the mention at ``at``: only whitespace and no key break between mentions
    (SPEC §4.5)."""
    spans = sorted((a, b) for a, b, _ in mentions)
    i = next(n for n, (a, _) in enumerate(spans) if a == at)
    lo = hi = i
    while (
        lo > 0
        and not text[spans[lo - 1][1] : spans[lo][0]].strip()
        and not key_break(text, spans[lo - 1][1], spans[lo][0])
    ):
        lo -= 1
    while (
        hi + 1 < len(spans)
        and not text[spans[hi][1] : spans[hi + 1][0]].strip()
        and not key_break(text, spans[hi][1], spans[hi + 1][0])
    ):
        hi += 1
    return spans[lo : hi + 1]


def host(url: str) -> str | None:
    """The host of a URL (SPEC §2.4), or None when it has no "://"."""
    if "://" not in url:
        return None
    rest = url.split("://", 1)[1]
    rest = re.split(r"[/\\?#]", rest, maxsplit=1)[0]
    rest = rest.rsplit("@", 1)[-1]
    if rest.startswith("["):  # an IPv6 literal keeps its brackets and its colons
        end = rest.find("]")
        return (rest if end < 0 else rest[: end + 1]).lower()
    return rest.split(":", 1)[0].lower()


# ------------------------------------------------------------------ the vocabulary


class Vocabulary:
    """The patterns of the text rules, built from one union of vocabulary packs (SPEC §4.7,
    §4.8). Each word is plain text: the patterns escape it. An empty list matches nothing."""

    def __init__(self, pack: dict[str, Any]) -> None:
        self.pack = pack
        self.null_literals = frozenset(pack["null_literals"])
        self.units: dict[str, tuple[list[str], list[str]]] = {
            code: (list(u["prefixes"]), list(u["suffixes"])) for code, u in pack["units"].items()
        }
        self._SENTENCE_WORDS = pack["sentence"]
        self._ABBREVIATIONS: list[str] = self._SENTENCE_WORDS["abbreviations"]
        self._JOIN_ALWAYS = frozenset(
            self._SENTENCE_WORDS["join_always"]
        )  # "U.S." never ends a sentence
        self._JOIN_BEFORE_CODE = frozenset(
            self._SENTENCE_WORDS["join_before_code"]
        )  # "No." before a code
        # a listed abbreviation that ends at a dot, as a whole word: "Rs." but not the end of
        # "Mrs."
        self._ABBREVIATION_END = re.compile(
            r"(?<!\w)(?:" + _folded_words(self._ABBREVIATIONS) + r")\Z"
        )
        self._ABBREVIATION_MAX = max((len(a) for a in self._ABBREVIATIONS), default=0)
        self._CONTINUES = "".join(pack["currency_signs"])  # the currency signs (SPEC §4.1, §4.2)
        self._QUALIFIERS = pack["qualifiers"]
        self._BEFORE: dict[str, list[str]] = self._QUALIFIERS["before"]
        self._AFTER: dict[str, list[str]] = self._QUALIFIERS["after"]
        self._BEFORE_RE = {
            c: re.compile(_any(_phrase(p) for p in ps)) for c, ps in self._BEFORE.items()
        }
        self._AFTER_RE = {
            c: re.compile(_any(_phrase(p) for p in ps)) for c, ps in self._AFTER.items()
        }
        self._NEGATION_END = re.compile(rf"\b(?:{_phrases(self._QUALIFIERS['negations'])})\s+$")
        self._CONNECTORS: list[str] = pack["ranges"]["connectors"]
        self._BETWEEN_WORD, self._AND_WORD = (folded_word(w) for w in pack["ranges"]["pair"])
        self._CONNECTOR = _folded_words(self._CONNECTORS)
        # the word connectors and the second word of the pair: "to", "through", "and"
        word_connectors = [c for c in self._CONNECTORS if c[0].isalnum()] + [
            pack["ranges"]["pair"][1]
        ]
        # _strip_unit_suffix reads the connector words with their case, as before #356.
        self._WORD_CONNECTOR_CASED = _words(word_connectors)
        self._WORD_CONNECTOR = _folded_words(word_connectors)
        self._RANGE_NEXT = re.compile(rf"^\s*(?:{self._CONNECTOR})\s*\S{{0,4}}?(?=[-\u2212]?\d)")
        # one unit or scale word may stand before a word connector: "30 mg to 45",
        # "$1 million to $2"
        self._UNIT_WORD = rf"(?:[^\s\d]{{1,12}}\s+(?=(?:{self._WORD_CONNECTOR})\b))?"
        self._RANGE_PREV = re.compile(rf"\s*{self._UNIT_WORD}(?:{self._CONNECTOR})\s*\S{{0,4}}?")
        self._AND_NEXT = re.compile(rf"^\s*{self._AND_WORD}\s*\S{{0,4}}?(?=[-\u2212]?\d)")
        self._AND_PREV = re.compile(rf"\s*{self._UNIT_WORD}{self._AND_WORD}\s*\S{{0,4}}?")
        self._BETWEEN_END = re.compile(rf"\b{self._BETWEEN_WORD}\s*\S{{0,4}}?$")
        self._BETWEEN = re.compile(rf"(?<![^\W_]){self._BETWEEN_WORD}\s")
        self._CHANGE = _folded_words(pack["changes"]["words"])
        self._DETERMINER = _folded_words(pack["changes"]["determiners"])
        self._NOT_BETWEEN = _folded_words(pack["changes"]["stop_words"])
        self._PLAIN = (
            rf"\s+(?!(?:{self._NOT_BETWEEN})\b)[^\W\d_](?:[^\W\d_]|['\u2019-](?=[^\W\d_]))*"
        )
        # at most six words between the change word and "from", the first of them a
        # determiner or "in", "of" or "to" and then a determiner: "reducing the fee from",
        # "an increase in the fee from"
        self._CHANGE_GAP = (
            rf"(?:\s+(?:{_folded_words(['in', 'of', 'to'])})\s+(?:{self._DETERMINER})"
            rf"(?:{self._PLAIN}){{0,4}}"
            rf"|\s+(?:{self._DETERMINER})(?:{self._PLAIN}){{0,5}})?"
        )
        # "increased from X to Y": Y is the new value, not a range end
        self._CHANGE_FROM = re.compile(
            rf"\b(?:{self._CHANGE}){self._CHANGE_GAP}\s+{folded_word('from')}\s+\S{{0,4}}?$"
        )
        self._SCALE_EXP: dict[str, int] = pack["scale"]["words"]
        # a scale word matches by the fold of each letter, and the lookup folds the same way
        # (SPEC §4, #350, #356)
        self._SCALE_WORDS = _folded_words(list(self._SCALE_EXP))
        final_s = folded_word("s") + "?"
        self._SCALE = re.compile(rf"^\s{{0,2}}({self._SCALE_WORDS})\b")
        # a scale suffix or a currency scale (SPEC §4.1, spec 0.10): the power of ten of each form
        suffixes = pack["scale"]["suffixes"]
        self._SUFFIX_EXP: dict[str, int] = {**suffixes, **pack["scale"]["currency"]}
        # the same for each form that can match, also a capital form of a suffix
        self._FORM_EXP = dict(self._SUFFIX_EXP)
        for suffix in sorted(suffixes):
            for form in _cased(suffix):
                # the lowercase of "SS", a form of the suffix "ß", is another text (SPEC §4.8, #955)
                power = self._SUFFIX_EXP.get(form.lower(), suffixes[suffix])
                self._FORM_EXP.setdefault(form, power)
        self._SUFFIXES = _words([c for s in pack["scale"]["suffixes"] for c in _cased(s)])
        self._SCALE_SUFFIX = re.compile(rf"({self._SUFFIXES})(?![^\W_])")
        currency = _any(_currency_form(f) for f in pack["scale"]["currency"])
        self._CURRENCY_FORM = (
            _sign_class(self._CONTINUES) + rf"({self._SUFFIXES}|{currency})(?![^\W_])"
        )
        self._CURRENCY_SCALE = re.compile(self._CURRENCY_FORM)
        # "not followed by a letter" reads the ASCII letters and the four look-alikes, as re.I
        # read [A-Za-z] before #356 (#363)
        self._PER_UNIT = re.compile(
            rf"\s*(?:/|{folded_word('per')}\b)\s*(?:\d+(?:\.\d+)?\s*)?"
            rf"(?:{_phrases(pack['per_units'])})(?![A-Za-z{''.join(LOOK_ALIKE)}])"
        )
        self._LOSS = re.compile(rf"(?<![^\W_])(?:{_folded_words(pack['sign']['loss'])})(?![^\W_])")
        self._GAIN = re.compile(rf"(?<![^\W_])(?:{_folded_words(pack['sign']['gain'])})(?![^\W_])")
        # "per" before a currency form, with only whitespace between (SPEC §4.6, spec 0.11, #423)
        self._PER_END = re.compile(rf"(?<![^\W_]){folded_word('per')}\Z")
        self._scale_forms: dict[tuple[str | None, tuple[str, ...]], _FormPatterns] = {}
        self._names: dict[str, re.Pattern[str] | None] = {}
        self._IN_SCALE = re.compile(
            rf"(?<![^\W_]){folded_word('in')}\s+(?:{self._SCALE_WORDS}){final_s}(?![^\W_])"
        )
        self._NEGATION = re.compile(
            rf"(?<![^\W_])(?:{_folded_words(pack['sign']['negations'])})\s+\Z"
        )
        # The currency names of a currency statement and the sign that each currency shares (SPEC
        # §4.3, spec 0.10, #315). The pack writes each name out, also in the
        # singular, and the code matches in capitals.
        self.CURRENCY_NAMES: dict[str, tuple[tuple[str, ...], str | None]] = {
            code: (tuple(u["names"]), u["sign"]) for code, u in pack["heading_units"].items()
        }
        self._STATEMENT = re.compile(
            rf"(?<![^\W_]){folded_word('in')}[^\S\n]+"
            rf"(?:(?:{self._SCALE_WORDS}){final_s}[^\S\n]+{folded_word('of')}[^\S\n]+)?(?:"
            + "|".join(
                f"(?P<{code}>{_any(_name_pattern(n) for n in names)}|{code})"
                for code, (names, _) in self.CURRENCY_NAMES.items()
            )
            + r")(?![^\W_])"
        )
        # a code scale: a code of the currency table in capitals, or R for ZAR, directly followed
        # by a scale suffix or '000, as in "SEKm" or "R'000" (SPEC §4.1, spec 0.12, #568)
        codes = sorted([*self.CURRENCY_NAMES, "R"], key=len, reverse=True)
        code_suffixes = [
            *(c for x in pack["scale"]["suffixes"] for c in _cased(x)),
            *(f for f in pack["scale"]["currency"] if not f.isdigit()),
        ]
        self._CODE_FORM = rf"(?<![^\W_])({_words(codes)})({_words(code_suffixes)})(?![^\W_])"
        self._CODE_SCALE = re.compile(self._CODE_FORM)
        self._ITEM_SCALE = re.compile(
            rf"(?<![^\W_])({self._SCALE_WORDS}){final_s}(?![^\W_])|"
            + self._CURRENCY_FORM
            + "|"
            + self._CODE_FORM
        )


# the patterns of the base pack alone: a packet with no pack reads them (SPEC §4.7)
BASE_VOCABULARY = Vocabulary(combine(BASE, []))
_VOCAB: ContextVar[Vocabulary] = ContextVar("vocabulary", default=BASE_VOCABULARY)


def vocabulary() -> Vocabulary:
    """The vocabulary of the packet that is read now."""
    return _VOCAB.get()


@contextlib.contextmanager
def using(vocab: Vocabulary) -> Iterator[None]:
    """Read the text rules with ``vocab`` in this context (SPEC §4.8)."""
    reset = _VOCAB.set(vocab)
    try:
        yield
    finally:
        _VOCAB.reset(reset)
