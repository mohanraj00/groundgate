"""The signs of an HTML page that its text does not show (#962): struck text, a table cell with no
end tag, an element that the reader left out, an image, and text that is only in an attribute.

``read_document(path, signs=True)`` gives them in the member ``signs`` of ``document@1``. The
reader does not evaluate a stylesheet, so it finds only ``del``, ``s``, ``strike`` and an inline
``line-through``.

A struck place ends at its end tag, or at the end of its table cell. With no end tag and no cell, it
goes on to the end of the page. So a fault in the markup gives a place that is too long, and not a
struck amount with no sign.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field

from .nodes import Kept, nfc_map

REASONS = ("attribute_text", "hidden", "image", "no_end_tag", "struck")
WITH_TEXT = {"attribute_text", "image"}  # the reasons whose sign has the member ``text``
STRUCK_TAGS = {"del", "s", "strike"}
CELLS = {"td", "th"}
GROUPS = {"thead", "tbody", "tfoot"}
# The full name of the property: a custom property such as ``--text-decoration`` strikes nothing.
_DECORATION = re.compile(r"(?<![\w-])(?:-webkit-|-moz-)?text-decoration(?:-line)?(?![\w-])", re.I)
# The value can also come from another place, such as ``var(--old)``. That is then a struck place.
_LINE_THROUGH = re.compile(r"\b(?:line-through\b|(?:var|env|attr|if)\()", re.I)
_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-f]{1,6})(?:\r\n|[ \t\r\n\f])?|([^\r\n\f]))", re.I)


@dataclass
class Sign:
    """A place and its reason. A reader makes it when the place opens, so a list of signs is in
    the order of the page."""

    start: int
    end: int
    reason: str
    text: str | None = None  # the ``alt`` of an image or the text of the attribute


@dataclass
class _Table:
    """The open places of one table. The first one is for the page outside a table."""

    marks: dict[str, int] = field(default_factory=dict)  # open tags in a struck element, by name
    row: bool = False  # the open row is struck
    group: bool = False  # the open row group is struck
    cell: tuple[str, Sign] | None = None  # the open cell: its tag, and its sign with no end tag

    def struck(self) -> bool:
        return bool(self.marks) or self.row or self.group


def _css_character(escape: re.Match[str]) -> str:
    if escape[1] is None:
        return escape[2]
    code = int(escape[1], 16)
    valid = 0 < code < 0x110000 and not 0xD800 <= code < 0xE000
    return chr(code) if valid else "\ufffd"


def _struck_style(style: str) -> bool:
    """Whether an inline style strikes the text. One search from the first name in each part is
    sufficient, so the time is linear in the length of the style. A ``;`` in a comment or after a
    ``\\`` ends no declaration. So a style with one of these is one part, and it can give a
    struck place that a browser does not show, but it cannot hide one."""
    if "\\" in style or "/*" in style:
        parts = [_CSS_ESCAPE.sub(_css_character, style)]
    else:
        parts = style.split(";")
    for part in parts:
        name = _DECORATION.search(part)
        if name and _LINE_THROUGH.search(part, name.end()):
            return True
    return False


def struck(tag: str, attrs: list[tuple[str, str | None]]) -> bool:
    return tag in STRUCK_TAGS or any(
        name == "style" and value and _struck_style(value) for name, value in attrs
    )


class Signs:
    """Collects the signs while the HTML reader runs. ``position`` gives the current length of
    the text that the writer collected."""

    def __init__(self, position: Callable[[], int]) -> None:
        self.position = position
        self.found: list[Sign] = []
        self.tables = [_Table()]
        self.struck_tables = 0  # the entries of ``tables`` with a struck place
        self.open_struck: Sign | None = None

    def _change(self, change: Callable[[_Table], None]) -> None:
        """Change the innermost table, and open or close the struck place."""
        table = self.tables[-1]
        self.struck_tables -= table.struck()
        change(table)
        self.struck_tables += table.struck()

    def _settle(self) -> None:
        if self.struck_tables and self.open_struck is None:
            self.open_struck = self._here("struck")
        elif not self.struck_tables and self.open_struck is not None:
            self.open_struck.end = self.position()
            self.open_struck = None

    def _here(self, reason: str, text: str | None = None) -> Sign:
        at = self.position()
        self.found.append(Sign(at, at, reason, text))
        return self.found[-1]

    def _leave_cell(self, table: _Table) -> None:
        if table.cell is not None:
            table.cell[1].end = self.position()
            table.cell[1].reason = "no_end_tag"
            table.cell = None
        table.marks.clear()

    def start(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
        closes_p: bool,
        hidden: bool,
        void: bool,
    ) -> None:
        """A start tag that the reader does not skip. The reader leaves out a ``hidden`` element
        and gives no tag in it to this class. An element that is ``void`` has no end tag."""
        if hidden and void and tag != "img":
            return
        mark = struck(tag, attrs) and not hidden and not void

        def change(table: _Table) -> None:
            if len(self.tables) > 1 and tag in CELLS | GROUPS | {"tr"}:
                self._leave_cell(table)
                if tag == "tr":
                    table.row = mark
                elif tag in GROUPS:
                    table.row, table.group = False, mark
                elif not hidden:
                    table.cell = (tag, self._here(""))
                    if mark:
                        table.marks[tag] = 1
                return
            if closes_p and tag != "table":  # a page in quirks mode keeps a table in its ``p``
                table.marks.pop("p", None)
            if mark or (tag in table.marks and not hidden and not void):
                table.marks[tag] = table.marks.get(tag, 0) + 1

        self._change(change)
        if tag == "table" and not hidden:
            self.tables.append(_Table())
        self._settle()
        if hidden:
            self._here("hidden")
            return
        values: dict[str, str] = {}
        for name, value in attrs:
            values.setdefault(name, value or "")  # HTML keeps the first of two equal attributes
        if tag == "img":
            self._here("image", values.get("alt"))
        for name in ("title", "summary") if tag == "table" else ("title",):
            if values.get(name, "").strip():
                self._here("attribute_text", values[name])

    def end(self, tag: str) -> None:
        """An end tag outside a hidden element."""
        if tag == "table" and len(self.tables) > 1:
            self._change(lambda table: self._end_table(table))
            self.tables.pop()

        def change(table: _Table) -> None:
            if len(self.tables) > 1 and tag in CELLS | GROUPS | {"tr"}:
                if tag in CELLS:
                    if table.cell is None or table.cell[0] != tag:
                        return  # a browser ignores the end tag of a cell that is not open
                    table.cell = None  # its sign keeps no reason, so ``done`` leaves it out
                self._leave_cell(table)
                if tag not in CELLS:
                    table.row = False
                if tag in GROUPS:
                    table.group = False
            elif tag in table.marks:
                table.marks[tag] -= 1
                if not table.marks[tag]:
                    del table.marks[tag]

        self._change(change)
        self._settle()

    def _end_table(self, table: _Table) -> None:
        self._leave_cell(table)
        table.row = table.group = False

    def done(self) -> list[Sign]:
        """The signs at the end of the page, as places of the collected text."""
        while len(self.tables) > 1:
            self._change(self._end_table)
            self.tables.pop()
        self._change(self._end_table)
        self._settle()
        return [s for s in self.found if s.reason]


def place(raw: str, text: str, found: list[Sign]) -> list[Sign]:
    """The signs as code point spans of ``text``, the final text of the writer's text ``raw``, in
    text order. A struck place loses the whitespace at its two ends, and goes when it is empty."""
    kept = Kept(raw)
    result = "".join(raw[a:b] for a, b in zip(kept.starts, kept.ends, strict=True))
    moved = nfc_map(result, [kept(p) for s in found for p in (s.start, s.end)])
    if moved is None or unicodedata.normalize("NFC", result) != text:
        # A letter and its mark are in two places, so no place is exact: each one is all the text
        seen: set[str] = set()
        out = []
        for s in found:
            if s.reason in WITH_TEXT or s.reason not in seen:
                out.append(Sign(0, len(text), s.reason, _nfc(s.text)))
            seen.add(s.reason)
        return out
    out = []
    for s in found:
        start, end = moved[kept(s.start)], moved[kept(s.end)]
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if start < end or s.reason != "struck":
            out.append(Sign(start, end, s.reason, _nfc(s.text)))
    return sorted(out, key=lambda s: s.start)  # signs at one place keep the order of the page


def _nfc(text: str | None) -> str | None:
    return None if text is None else unicodedata.normalize("NFC", " ".join(text.split()))
