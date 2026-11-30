"""The rows of the records in a text, for a null member at a cell with text (SPEC §4.12, spec 1.0,
#820). Step 14 reads the text only here. The spans are code points of the text."""

from __future__ import annotations

import bisect
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from .text import LONE_DASH, tokens

Span = tuple[int, int]
Named = Callable[[tuple[str, ...], int, int], bool]  # a key mention of the words in text[a:b]
_BLANK = re.compile(r"^[^\S\n]*$", re.MULTILINE)


@dataclass
class Page:
    """One text: its lines, its blank lines and the slots of each line, each read once."""

    text: str
    named: Named
    breaks: list[int] | None = None
    blanks: list[int] | None = None  # the start of each blank line
    cells: dict[int, tuple[Span, ...] | None] = field(default_factory=dict)  # by line start
    heads: dict[tuple[str, int, int], dict[str, int] | None] = field(default_factory=dict)

    def line(self, pos: int) -> Span:
        """The start and the end of the line that holds ``pos``."""
        if self.breaks is None:
            self.breaks = [m.start() for m in re.finditer("\n", self.text)]
        i = bisect.bisect_left(self.breaks, pos)
        start = self.breaks[i - 1] + 1 if i else 0
        return start, self.breaks[i] if i < len(self.breaks) else len(self.text)

    def block(self, start: int) -> int:
        """The number of blank lines before the line that starts at ``start``. Two lines that are
        not blank are in one block when no blank line lies between them."""
        if self.blanks is None:
            self.blanks = [m.start() for m in _BLANK.finditer(self.text)]
        return bisect.bisect_left(self.blanks, start)

    def slots(self, start: int, end: int) -> tuple[Span, ...] | None:
        """The slots of the line text[start:end], or None when it has none (SPEC §4.12, rule 3)."""
        if start in self.cells:
            return self.cells[start]
        text, out = self.text, []
        if text.find("\t", start, end) >= 0:
            a = start
            while (tab := text.find("\t", a, end)) >= 0:
                out.append((a, tab))
                a = tab + 1
            out.append((a, end))
        else:
            found = {(t.start, t.end) for t in tokens(text, start, end)}
            found |= {(m.start(), m.end()) for m in LONE_DASH.finditer(text, start, end)}
            cells = sorted(found)
            if not cells:
                out = [(start, end)]
            else:
                ends = [c[1] for c in cells]
                starts = [c[0] for c in cells[1:]] + [end]
                if any(
                    b < a or (a < b and not text[a:b].isspace())
                    for a, b in zip(ends, starts, strict=True)
                ):
                    self.cells[start] = None
                    return None
                out = [(start, cells[0][0]), *cells]
        self.cells[start] = tuple(out)
        return self.cells[start]

    def header(self, fid: str, aliases: Mapping[str, tuple[str, ...]], start: int, count: int
               ) -> dict[str, int] | None:  # fmt: skip
        """The slot where the header of the row at ``start`` names each member: the nearest line
        above, with no blank line between, that has ``count`` slots and names two or more members
        (SPEC §4.12, rule 5). Each line is read once for each record field and slot count."""
        seen: list[int] = []
        found: dict[str, int] | None = None
        block = self.block(start)
        while start > 0:
            start = self.line(start - 1)[0]
            if (fid, count, start) in self.heads:
                found = self.heads[fid, count, start]
                break
            if self.block(start) != block:  # a blank line lies between
                break
            seen.append(start)
            slots = self.slots(start, self.line(start)[1])
            if slots is not None and len(slots) == count:
                names = _names(self.named, aliases, slots)
                if len(names) >= 2:
                    found = names
                    break
        for line in seen:
            self.heads[fid, count, line] = found
        return found


def _names(named: Named, aliases: Mapping[str, tuple[str, ...]], slots: tuple[Span, ...]
           ) -> dict[str, int]:  # fmt: skip
    """The slot where the line names each member: the one slot that holds a mention of an alias
    of the member and no mention of an alias of another member."""
    hits = {m: [k for k, (a, b) in enumerate(slots) if named(words, a, b)]
            for m, words in aliases.items()}  # fmt: skip
    taken = Counter(k for ks in hits.values() for k in ks)
    return {m: ks[0] for m, ks in hits.items() if len(ks) == 1 and taken[ks[0]] == 1}


@dataclass(frozen=True)
class Row:
    """The values of one record in one text that is the document or a reference."""

    field: str
    record: str
    page: Page
    places: tuple[tuple[str, tuple[Span, ...]], ...]  # (member, places) of each value that passed
    open: tuple[str, ...]  # the members with no value that passed and no rejected corroborate


def unread(rows: Sequence[Row], aliases: Mapping[str, Mapping[str, tuple[str, ...]]]
           ) -> dict[tuple[str, str], dict[str, Span]]:  # fmt: skip
    """The span of the slot of each unread member of each record, without the whitespace at its
    two ends (SPEC §4.12, spec 1.0, #820). ``aliases`` maps a record field to the aliases of each
    member that has them."""
    Slots = tuple[tuple[str, tuple[int | None, ...]], ...]
    placed: list[tuple[Row, Span, tuple[Span, ...], Slots]] = []
    for r in rows:
        spans = [p for _, ps in r.places for p in ps]
        if not spans:
            continue
        line = r.page.line(spans[0][0])
        if any(r.page.line(a) != line or b > line[1] for a, b in spans):
            continue  # no row: the places are on two or more lines
        slots = r.page.slots(*line)
        if slots is not None:
            at = tuple((m, tuple(_slot(slots, p) for p in ps)) for m, ps in r.places)
            placed.append((r, line, slots, at))
    # the slots of each member in each group of rows; a value with two or more places gives none
    groups: dict[tuple[str, int, int, int], dict[str, Counter[int]]] = defaultdict(
        lambda: defaultdict(Counter)
    )
    for r, line, slots, at in placed:
        key = (r.field, id(r.page), r.page.block(line[0]), len(slots))
        for m, ks in at:
            if len(ks) == 1 and ks[0] is not None:
                groups[key][m][ks[0]] += 1
    out: dict[tuple[str, str], dict[str, Span]] = {}
    for r, line, slots, at in placed:
        if not r.open or any(k is None for _, ks in at for k in ks):
            continue  # nothing to check, or a place is not wholly in one slot
        group = groups[r.field, id(r.page), r.page.block(line[0]), len(slots)]
        own: dict[str, Counter[int]] = defaultdict(Counter)
        for m, ks in at:
            if len(ks) == 1 and ks[0] is not None:
                own[m][ks[0]] += 1
        names = _Header(r.page, r.field, aliases.get(r.field, {}), line[0], len(slots))
        columns = {m: _column(group[m] - own[m], names, m) for m in {*own, *dict(at), *r.open}}
        index = _index(at, columns)
        if index is None:
            continue  # a value is not in the slot of the known column of its member
        used = {k for _, k in index}
        found = {}
        for m in r.open:
            k = columns[m]
            if k is not None and k not in used:
                a, b = slots[k]
                while a < b and r.page.text[a].isspace():
                    a += 1
                while b > a and r.page.text[b - 1].isspace():
                    b -= 1
                if a < b:
                    found[m] = (a, b)
        if found:
            out[r.field, r.record] = found
    return out


def _index(at: Sequence[tuple[str, tuple[int | None, ...]]], columns: Mapping[str, int | None]
           ) -> list[tuple[str, int]] | None:  # fmt: skip
    """The slot of each value: its one place, or the one of its places in the slot of the known
    column of its member (SPEC §4.12, rule 6). None when the check stops (rule 7)."""
    out = []
    for m, ks in at:
        k = columns[m]
        if len(ks) == 1:
            if k is not None and k != ks[0]:
                return None
            out.append((m, ks[0]))
        elif k is None or ks.count(k) != 1:
            return None
        else:
            out.append((m, k))
    return [(m, k) for m, k in out if k is not None]


@dataclass
class _Header:
    """The header of one row, read only when a member needs it."""

    page: Page
    fid: str
    aliases: Mapping[str, tuple[str, ...]]
    start: int
    count: int
    names: dict[str, int] | None = None
    read: bool = False

    def get(self, m: str) -> int | None:
        if not self.read:
            self.names, self.read = (
                self.page.header(self.fid, self.aliases, self.start, self.count),
                True,
            )
        return None if self.names is None else self.names.get(m)


def _column(sibling: Counter[int], header: _Header, m: str) -> int | None:
    """The column of ``m``: the one slot that the sibling rows give, or the header when they give
    none (SPEC §4.12, rules 4 and 5)."""
    if sibling:
        return next(iter(sibling)) if len(sibling) == 1 else None  # one slot, or they disagree
    return header.get(m)


def _slot(slots: tuple[Span, ...], place: Span) -> int | None:
    """The index of the slot that holds ``place`` wholly, or None."""
    k = bisect.bisect_right([a for a, _ in slots], place[0]) - 1
    return k if k >= 0 and place[1] <= slots[k][1] else None
