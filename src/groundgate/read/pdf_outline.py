"""The headings of a PDF from its bookmarks (#805). Needs ``pip install groundgate[pdf]``.

The document outline of a PDF (the bookmarks) gives a title, a level and a destination for each
entry: a page and, for most destinations, a place on the page. A bookmark gives a heading node
only when lines of the reader text on its page are equal to its title. The reader text does not
change: a heading is information only, as each node is.

The rule, for each bookmark in outline order:

1. The title, after NFC, the ligatures of the reader and whitespace collapse, is equal to one to
   ``HEADING_LINES`` consecutive lines of a prose block on the page of the destination. Table
   blocks give no heading.
2. When the destination gives a place, the lines must not end more than ``DEST_SLACK`` points
   above it, and the highest such match wins. When it gives no place, or the page has a
   rotation of 90 or 270 degrees, the title must match one run of lines on the page, or the
   bookmark gives no heading.
3. A line is in at most one heading. A bookmark below level 6 gives no heading, because a
   heading has a level from 1 to 6.

So a heading always has the text of its bookmark, on the page of its bookmark. A bookmark with
no match, a destination that the reader cannot find, or a malformed entry gives no heading and
no error. An outline with more than ``MAX_BOOKMARKS`` entries gives no headings, and a page
whose matching looks at more than ``MAX_MATCH_WORK`` runs gives no headings.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Callable, Sequence
from typing import Any, BinaryIO, NamedTuple, cast

MAX_BOOKMARKS = 2**14  # the outline entries of one read; a larger outline gives no headings
MAX_NAME_NODES = 2**14  # the nodes of the destination name tree that one read visits
MAX_REFS = 32  # the indirect references that one resolve follows; a longer chain is no object
MAX_MATCH_WORK = 2**20  # the runs that the matching of one page looks at; above: no headings
MAX_LEVEL = 6  # the levels of a heading node
HEADING_LINES = 3  # the lines of one heading
DEST_SLACK = 12.0  # PDF points: a heading can end this far above the place of its bookmark
_TOP = {"XYZ": 3, "FitH": 2, "FitBH": 2, "FitR": 5}  # the index of the top in a destination


def resolve(x: Any) -> Any:
    """``x`` with its indirect references resolved, as ``pdfminer.pdftypes.resolve1``, but a
    chain of more than ``MAX_REFS`` references, as two objects that name each other, gives None
    and not an endless loop."""
    from pdfminer.pdftypes import PDFObjRef

    for _ in range(MAX_REFS):
        if not isinstance(x, PDFObjRef):
            return x
        x = x.resolve()
    return None if isinstance(x, PDFObjRef) else x


class Bookmark(NamedTuple):
    level: int  # 1 to MAX_LEVEL
    title: str  # normalized as the line text (``normal``)
    top: float | None  # the place on the page, in PDF user space, or None


def normal(text: str, ligatures: dict[int, str]) -> str:
    """``text`` as a heading compares it: ligatures, NFC and single spaces."""
    return " ".join(unicodedata.normalize("NFC", text.translate(ligatures)).split())


def bookmarks(fp: BinaryIO, ligatures: dict[int, str]) -> dict[int, list[Bookmark]]:
    """The bookmarks of the PDF in ``fp``, by the object id of the page of each destination,
    in outline order. A file that the outline code cannot read gives no bookmarks. The page
    read then gives its own error, as before."""
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import PDFException
    from pdfminer.psexceptions import PSException

    fp.seek(0)
    try:
        doc = PDFDocument(PDFParser(fp))
        entries = _entries(doc.catalog)
        names = _names(doc.catalog, {d for _, _, d in entries if isinstance(d, bytes)})
        out: dict[int, list[Bookmark]] = {}
        for level, title, dest in entries:
            place = _place(doc.catalog, dest, names)
            text = normal(title, ligatures)
            if place is not None and text:
                out.setdefault(place[0], []).append(Bookmark(level, text, place[1]))
        return out
    except (PDFException, PSException, TypeError, ValueError, KeyError, AttributeError):
        return {}
    finally:
        fp.seek(0)


def _entries(catalog: dict[str, Any]) -> list[tuple[int, str, Any]]:
    """The level, the title and the destination of each outline entry, in outline order. The
    walk keeps a list, not the call stack, and visits each object once."""
    from pdfminer.pdftypes import PDFObjRef
    from pdfminer.psparser import LIT
    from pdfminer.utils import decode_text

    root = resolve(catalog.get("Outlines"))
    if not isinstance(root, dict):
        return []
    out: list[tuple[int, str, Any]] = []
    todo: list[tuple[Any, int]] = [(root.get("First"), 1)]
    seen: set[int] = set()
    visits = 0
    while todo:
        ref, level = todo.pop()
        if isinstance(ref, PDFObjRef):
            if ref.objid in seen:
                continue
            seen.add(ref.objid)
        item = resolve(ref)
        if not isinstance(item, dict):
            continue
        visits += 1
        if visits > MAX_BOOKMARKS:
            return []
        todo.append((item.get("Next"), level))
        if level < MAX_LEVEL:
            todo.append((item.get("First"), level + 1))
        title = resolve(item.get("Title"))
        dest = resolve(item.get("Dest"))
        action = resolve(item.get("A"))
        if dest is None and isinstance(action, dict) and resolve(action.get("S")) is LIT("GoTo"):
            dest = resolve(action.get("D"))
        if isinstance(title, bytes) and dest is not None:
            out.append((level, decode_text(title), dest))
    return out


def _names(catalog: dict[str, Any], wanted: set[bytes]) -> dict[bytes, Any]:
    """The named destinations in ``wanted``, from the name tree of the catalog. The walk visits
    at most MAX_NAME_NODES nodes, each one once."""
    from pdfminer.pdftypes import PDFObjRef

    found: dict[bytes, Any] = {}
    names = resolve(catalog.get("Names"))
    if not wanted or not isinstance(names, dict):
        return found
    todo: list[Any] = [names.get("Dests")]
    seen: set[int] = set()
    visits = 0
    while todo and len(found) < len(wanted):
        ref = todo.pop()
        if isinstance(ref, PDFObjRef):
            if ref.objid in seen:
                continue
            seen.add(ref.objid)
        node = resolve(ref)
        if not isinstance(node, dict):
            continue
        visits += 1
        if visits > MAX_NAME_NODES:
            break
        pairs = resolve(node.get("Names"))
        if isinstance(pairs, list):
            for i in range(0, len(pairs) - 1, 2):
                key = resolve(pairs[i])
                if isinstance(key, bytes) and key in wanted and key not in found:
                    found[key] = pairs[i + 1]
        kids = resolve(node.get("Kids"))
        if isinstance(kids, list):
            todo.extend(reversed(kids))
    return found


def _place(
    catalog: dict[str, Any], dest: Any, names: dict[bytes, Any]
) -> tuple[int, float | None] | None:
    """The page object id and the top of a destination, or None."""
    from pdfminer.pdftypes import PDFObjRef
    from pdfminer.psparser import PSLiteral

    if isinstance(dest, bytes):
        dest = resolve(names.get(dest))
    elif isinstance(dest, PSLiteral):  # a name in the Dests dictionary of the catalog (PDF 1.1)
        old = resolve(catalog.get("Dests"))
        dest = resolve(old.get(dest.name)) if isinstance(old, dict) else None
    if isinstance(dest, dict):
        dest = resolve(dest.get("D"))
    if not isinstance(dest, list) or len(dest) < 2 or not isinstance(dest[0], PDFObjRef):
        return None
    kind = resolve(dest[1])
    at = _TOP.get(kind.name) if isinstance(kind, PSLiteral) and isinstance(kind.name, str) else None
    top = resolve(dest[at]) if at is not None and at < len(dest) else None
    if type(top) not in (int, float):  # a bool is not a number
        return dest[0].objid, None
    try:
        value = float(cast(float, top))
    except OverflowError:  # an integer too large for a float
        return dest[0].objid, None
    return dest[0].objid, value if math.isfinite(value) else None


class Run(NamedTuple):
    block: int
    first: int  # the first row of the run
    last: int  # the last row of the run
    top: float  # the top of the run, in points from the top of the visible page
    bottom: float


def match(
    table: Sequence[Sequence[Sequence[Sequence[tuple[str, Any]]]]],
    kinds: Sequence[str | None],
    marks: Sequence[Bookmark],
    place_of: Callable[[float], float | None],
) -> dict[tuple[int, int], tuple[int, int]]:
    """The headings of one page: for the first row of each heading, ``(block, row)``, its last
    row and its level. ``table`` holds the blocks of the page, each a list of rows of cells of
    words with boxes. ``place_of`` gives the place of a destination top on the page, in points
    from the top of the visible page as the boxes, or None when the page has no such place."""
    runs: dict[str, list[Run]] = {}
    for bi, rows in enumerate(table):
        if kinds[bi] is not None:
            continue
        texts = [" ".join(" ".join(t for cell in row for t, _ in cell).split()) for row in rows]
        tops = [min(box.top for cell in row for _, box in cell) for row in rows]
        bottoms = [max(box.bottom for cell in row for _, box in cell) for row in rows]
        for first in range(len(rows)):
            for last in range(first, min(first + HEADING_LINES, len(rows))):
                text = " ".join(texts[first : last + 1])
                run = Run(
                    bi, first, last, min(tops[first : last + 1]), max(bottoms[first : last + 1])
                )
                runs.setdefault(text, []).append(run)
    out: dict[tuple[int, int], tuple[int, int]] = {}
    used: set[tuple[int, int]] = set()
    work = 0
    for mark in marks:
        work += len(runs.get(mark.title, ())) + 1
        if work > MAX_MATCH_WORK:  # many equal titles and lines: a fixed bound, not a slow read
            return {}
        free = [
            r
            for r in runs.get(mark.title, ())
            if not any((r.block, i) in used for i in range(r.first, r.last + 1))
        ]
        place = None if mark.top is None else place_of(mark.top)
        if place is None:
            chosen = free[0] if len(free) == 1 else None
        else:
            below = [r for r in free if r.bottom >= place - DEST_SLACK]
            chosen = min(below, key=lambda r: r.top) if below else None
        if chosen is None:
            continue
        used.update((chosen.block, i) for i in range(chosen.first, chosen.last + 1))
        out[(chosen.block, chosen.first)] = (chosen.last, mark.level)
    return out
