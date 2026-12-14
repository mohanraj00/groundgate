"""A second reader of the same PDF as a proposer (#880). Experimental.

Two readers read one PDF, for example the own PDF reader and the Docling adapter. ``admit`` checks
each candidate on the text of the first reader. ``propose_second`` finds the table values in the
text of the second reader with the structure reader, and moves each citation to the first text by
its place on the page.

If both proposers are ``corroborate`` in the policy, a value goes in only when the two candidates
agree at the same span (SPEC §3.3). Each other value goes to review. This module is not a part of a
decision, and no rule of the gate changes.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from typing import TYPE_CHECKING, Any

from ..read.layout import Box, Layout, Word
from .structure import propose

if TYPE_CHECKING:
    from ..model import Schema
    from ..read.document import Document

Json = dict[str, Any]
PROPOSER = "second-reader"
LIMIT = 2_000_000  # pairs of boxes that one SpanMap compares: a few seconds


def _common(a: Box, b: Box) -> float:
    """The part of the smaller box that the two boxes share, from 0 to 1."""
    wide = min(a.x1, b.x1) - max(a.x0, b.x0)
    high = min(a.bottom, b.bottom) - max(a.top, b.top)
    small = min((c.x1 - c.x0) * (c.bottom - c.top) for c in (a, b))
    return wide * high / small if wide > 0 and high > 0 and small > 0 else 0.0


class SpanMap:
    """The span of the first text at the place of a span of the second text.

    A document can put many words at one place or on one line, so the work has a limit. After
    ``LIMIT`` pairs, each span has no place."""

    def __init__(self, first: Layout, second: Layout) -> None:
        self._left = LIMIT
        self._second = second.words
        self._starts = [w.start for w in second.words]
        self._pages: dict[int, list[tuple[int, Word]]] = {}
        for n, word in enumerate(first.words):
            self._pages.setdefault(word.box.page, []).append((n, word))
        self._tops: dict[int, list[float]] = {}
        self._high: dict[int, float] = {}  # the highest word of each page
        for page, words in self._pages.items():
            words.sort(key=lambda w: w[1].box.top)
            self._tops[page] = [w.box.top for _, w in words]
            self._high[page] = max(w.box.bottom - w.box.top for _, w in words)

    def _at(self, box: Box) -> list[tuple[int, Word]]:
        """The words of the first text at ``box``, with their positions in the text."""
        if box.page not in self._pages:
            return []
        tops = self._tops[box.page]
        low = bisect_left(tops, box.top - self._high[box.page])
        high = bisect_right(tops, box.bottom)
        self._left -= max(0, high - low)
        if self._left < 0:
            return []
        near = self._pages[box.page][low:high]
        return [(n, w) for n, w in near if _common(w.box, box) >= 0.5]

    def __call__(self, start: int, end: int) -> tuple[int, int] | None:
        """The bytes of the first text, or None. Each word of the second span must have a word of
        the first text at its place, and the words of the first text must be one run."""
        at = max(0, bisect_left(self._starts, start) - 1)
        hit: dict[int, Word] = {}
        for n in range(at, len(self._second)):  # a slice would copy the rest of the text each time
            word = self._second[n]
            if word.start >= end:
                break
            if word.end <= start:
                continue
            here = self._at(word.box)
            if not here:
                return None
            hit.update(here)
        if not hit or max(hit) - min(hit) + 1 != len(hit):
            return None
        return hit[min(hit)].start, hit[max(hit)].end


def propose_second(
    first: Layout, second: Document, second_layout: Layout, schema: Schema
) -> list[Json]:
    """The candidates of the second reader, with citations into the text of ``first``.

    ``first`` is the layout of the text that ``admit`` gets. ``second`` and ``second_layout`` are
    the document and the layout of the other reading of the same PDF. A candidate has the value that
    the second reader read, so a value that the first text does not have there does not pass the
    gate. A candidate with a citation that has no place in the first text is left out. Each one has
    the proposer ``second-reader``, and no ``id``. A field with no ``keys`` gets no candidate,
    because the structure reader can read its value from a line outside a table.

    A reading from a file that is not checked proposes nothing, as in the structure reader (#628).
    """
    place = SpanMap(first, second_layout)
    out = []
    for found in propose(second.text, second, schema):
        if found["key"] is None:
            continue
        items = []
        for item in found["evidence"]:
            span = place(item["start"], item["end"])
            if span is None:
                break
            items.append({**item, "start": span[0], "end": span[1]})
        else:
            out.append({**found, "evidence": items, "proposer": PROPOSER})
    return out
