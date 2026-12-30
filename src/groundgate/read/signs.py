"""The signs of an HTML page that its text does not show (#962): struck text, a table cell with no
end tag, an element that the reader left out, an image, and text that is only in an attribute.

``read_document(path, signs=True)`` gives them in the member ``signs`` of ``document@1``. The
reader does not evaluate a stylesheet, so it finds only ``del``, ``s``, ``strike`` and an inline
``line-through``.

A struck place ends at its end tag, or at the end of its table cell. With no end tag and no cell, it
goes on to the end of the page. A browser ignores some tags of a page with wrong nesting, such as
the first ``</del>`` of ``<del><button></del></button>``. This module does not build the tree of a
browser. It ends a place only when no open element can make the browser ignore the tag. So a fault
in the markup gives a place that is too long, and not a struck amount with no sign.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from .nodes import Kept, nfc_map

REASONS = ("attribute_text", "hidden", "image", "no_end_tag", "struck")
WITH_TEXT = {"attribute_text", "image"}  # the reasons whose sign has the member ``text``
STRUCK_TAGS = {"del", "s", "strike"}
CELLS = {"td", "th"}
GROUPS = {"thead", "tbody", "tfoot"}
PARTS = CELLS | GROUPS | {"tr"}
OUTSIDE = {"caption", "col", "colgroup"}  # the parts of a table that are in no row
# A browser opens these again when another end tag closed them (the "formatting" elements).
FORMATTING = {
    "a", "b", "big", "code", "em", "font", "i", "nobr", "s", "small", "strike", "strong", "tt", "u",
}  # fmt: skip
MARKERS = {"applet", "caption", "marquee", "object", "td", "template", "th"}
# More start tags that close a ``p``. The text of a page does not depend on them.
ALSO_CLOSES_P = {"address", "center", "dir", "listing", "plaintext", "summary", "xmp"}
ITEMS = {"li": {"li"}, "dd": {"dd", "dt"}, "dt": {"dd", "dt"}}
HEADINGS = {f"h{n}" for n in range(1, 7)}
MAX_SIGNS = 2**16  # a reader and the loader refuse more
MAX_OPEN = 2**16  # the open elements, and the names of the closed ones that can go on
RAW = {"textarea", "xmp", "iframe", "noembed", "noframes", "plaintext"}  # no tags in these
FOREIGN = {"svg", "math"}
# These are special only in an ``svg`` or a ``math``, and another element in the page.
# The start tags that end an ``svg`` or a ``math``, so these are never an element of it.
ALWAYS_HTML = {
    "b", "big", "blockquote", "body", "br", "center", "code", "dd", "div", "dl", "dt", "em",
    "embed", "h1", "h2", "h3", "h4", "h5", "h6", "head", "hr", "i", "img", "li", "listing", "menu",
    "meta", "nobr", "ol", "p", "pre", "ruby", "s", "small", "span", "strike", "strong", "sub",
    "sup", "table", "tt", "u", "ul", "var",
}  # fmt: skip
SOMETIMES = FOREIGN | {
    "annotation-xml", "desc", "foreignobject", "mi", "mn", "mo", "ms", "mtext", "title",
}  # fmt: skip
# An open element of these between an element and its end tag can make a browser ignore that tag. It
# is the union of the scopes of the HTML parsing rules, with the elements that hold no HTML.
BOUNDARY = RAW | SOMETIMES | {
    "applet", "button", "caption", "html", "marquee", "object", "ol", "select", "table", "td", "th",
    "ul",
}  # fmt: skip
# The "special" elements of the HTML parsing rules that have an end tag. An open one of these stops
# the end tag of an element that is not special, such as ``del``.
SPECIAL = BOUNDARY | GROUPS | {
    "address", "article", "aside", "blockquote", "body", "center", "colgroup", "dd", "details",
    "dir", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "frameset",
    "head",
    "header", "heading", "hgroup", "li", "listing", "main", "menu", "nav", "p", "pre", "search",
    "section", "summary", "tr",
}  # fmt: skip
# The full name of the property: a custom property such as ``--text-decoration`` strikes nothing.
_DECORATION = re.compile(r"(?<![\w-])(?:-webkit-|-moz-)?text-decoration(?:-line)?(?![\w-])", re.I)
# The value can also come from another place, such as ``var(--old)``. That is then a struck place.
DECORATIONS = {"text-decoration", "text-decoration-line"}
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


def _sum(a: dict[str, int], b: dict[str, int]) -> dict[str, int]:
    """The two counts together. It changes the longer one, so many small sums stay fast."""
    if len(a) < len(b):
        a, b = b, a
    for tag, n in b.items():
        a[tag] = a.get(tag, 0) + n
    return a


def limit(number: int, most: int, name: str) -> None:
    if number > most:
        from . import ReadError  # read/__init__.py imports this module

        raise ReadError(f"HTML with more than {most} {name} is not read with the option signs")


class _Table:
    """The open elements of one table cell, and the struck row and group. The first one is for the
    page outside a table."""

    def __init__(self) -> None:
        self.open: list[tuple[str, bool]] = []  # each open element: its name, and if it is struck
        self.at: dict[str, list[int]] = {}  # the places in ``open`` of each name
        self.special: list[int] = []  # the places in ``open`` of the special elements
        self.boundary: list[int] = []
        self.marked = 0  # the struck elements in ``open``
        # The elements that another end tag closed, by name. A browser can open them again, so a
        # struck one goes on. ``again`` has the ones with no strike: an end tag closes these first.
        self.loose: dict[str, int] = {}
        self.again: dict[str, int] = {}
        self.depth = 0  # the smallest length of ``open`` while ``loose`` has an entry
        self.outside: tuple[dict[str, int], dict[str, int]] = {}, {}  # the two outside the cell
        self.row = False  # the open row is struck
        self.group: str | None = None  # the open row group
        self.struck_group = False
        self.cell: tuple[str, Sign, int] | None = None  # its tag, its sign and the sign's number
        self.struck_cell = False
        self.stray = False  # the page had two forms, or a ``</form>`` that ended no form
        self.slash = False  # a part was ``<td/>``: the reader ends it, and a browser does not

    def size(self) -> int:
        names = (self.loose, self.again, *self.outside)
        return 1 + len(self.open) + sum(map(len, names))

    def struck(self) -> bool:
        parts = self.row or self.struck_group or self.struck_cell
        return bool(self.marked or self.loose or self.outside[0] or parts)

    def push(self, tag: str, mark: bool) -> None:
        at = len(self.open)
        self.open.append((tag, mark))
        self.at.setdefault(tag, []).append(at)
        if tag in SPECIAL:
            self.special.append(at)
        if tag in BOUNDARY:
            self.boundary.append(at)
        self.marked += mark

    def pop(self, at: int) -> None:
        """Close the element at ``at`` and each element in it."""
        closed = [self._pop() for _ in range(len(self.open) - at)][:-1]
        for tag, mark in closed:
            if mark:
                self.loosen({tag: 1})
        for tag, mark in closed:
            if not mark and (tag in FORMATTING or tag in self.loose):
                self.loosen({tag: 1}, mark=False)
        self.depth = min(self.depth, at)

    def _pop(self) -> tuple[str, bool]:
        tag, mark = self.open.pop()
        self._forget(tag)
        for places in (self.special, self.boundary):
            if places and places[-1] == len(self.open):
                places.pop()
        self.marked -= mark
        return tag, mark

    def _forget(self, tag: str) -> None:
        """Take out the last place of ``tag``. A name with no place needs no memory."""
        self.at[tag].pop()
        if not self.at[tag]:
            del self.at[tag]

    def loosen(self, tags: dict[str, int], mark: bool = True) -> None:
        if mark:
            self.depth = min(self.depth, len(self.open)) if self.loose else len(self.open)
            self.loose = _sum(self.loose, tags)
        else:
            self.again = _sum(self.again, tags)

    def place(self, tag: str) -> int | None:
        return self.at[tag][-1] if self.at.get(tag) else None

    def foreign(self) -> bool:
        return any(self.at.get(tag) for tag in FOREIGN)

    def end(self, tag: str) -> None:
        """An end tag, if no open element can make a browser ignore it."""
        scoped = tag in SPECIAL and tag not in SOMETIMES and tag != "p"
        stops = self.boundary if scoped else self.special
        at = self.place(tag)
        if self.again.get(tag):
            self.again[tag] -= 1
        elif at is not None:
            if tag == "form":  # it ends no element in it, and these stay in it
                self._forget(tag)
                self.at.setdefault("", []).append(at)
                self.open[at] = ("", self.open[at][1])  # no end tag has this name
                # A browser can put an open formatting element into the form
                moved = (
                    self.stray
                    or any(self.again.values())
                    or any(self.at.get(t) for t in FORMATTING)
                )
                if at == len(self.open) - 1 and not (moved and self.open[at][1]):
                    self.pop(at)
            elif stops[-1:] <= [at]:
                self.pop(at)
        elif tag in self.loose and self.special[-1:] < [self.depth]:
            self.loose[tag] -= 1
            if not self.loose[tag]:
                del self.loose[tag]

    def next_item(self, names: set[str]) -> None:
        """A start tag of a list item closes the open item, also from a ``div`` in it."""
        for at in self.special[:-9:-1]:
            name = self.open[at][0]
            if name in names:
                self.pop(at)
            if name not in ("address", "div", "p"):
                return

    def enter(self, cell: tuple[str, Sign, int], mark: bool) -> None:
        self.cell, self.struck_cell = cell, mark
        self.outside = self.loose, self.again
        self.loose, self.again = {}, {}

    def leave(self) -> None:
        """The end of the cell. An element that is open in the table and in no cell stays struck: a
        browser moves it out of the table."""
        if self.cell is None:
            while self.open:
                tag, mark = self._pop()
                self.loosen({tag: 1}, mark)
            self.depth = 0
            return
        while self.open:
            self._pop()
        self.cell, self.struck_cell = None, False
        self.loose, self.again = self.outside
        self.outside = {}, {}
        self.depth = 0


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


def struck(tag: str, attrs: list[tuple[str, str | None]], foreign: bool) -> bool:
    """Whether an element strikes its text. An SVG element can do it with an attribute that has the
    name of the style, and a ``menclose`` of MathML with its ``notation``. These have no effect on
    an HTML element, so they count only with ``foreign``: an ``svg`` or a ``math`` is open."""
    foreign = foreign and tag not in ALWAYS_HTML
    return tag in STRUCK_TAGS or any(
        value
        and (
            (name == "style" and _struck_style(value))
            or (foreign and name in DECORATIONS and _struck_style(f"{name}:{value}"))
            or (foreign and name == "notation" and tag == "menclose" and "strike" in value.lower())
        )
        for name, value in attrs
    )


def _animated(tag: str, attrs: list[tuple[str, str | None]]) -> bool:
    """Whether an SVG animation can strike the text of a different element."""
    values = dict(attrs)
    return tag in ("animate", "set") and (values.get("attributename") or "").strip().lower() in (
        DECORATIONS
    )


class Signs:
    """Collects the signs while the HTML reader runs. ``position`` gives the current length of
    the text that the writer collected."""

    def __init__(self, position: Callable[[], int]) -> None:
        self.position = position
        self.found: list[tuple[int, Sign]] = []  # each sign with its number in the page
        self.number = 0
        self.size = 1  # the sizes of all ``tables`` together
        self.tables = [_Table()]
        self.svg_text = False  # an ``svg`` has text
        self.struck_use = False  # a ``use`` in a struck place, which can show such a text again
        self.struck_tables = 0  # the entries of ``tables`` with a struck place
        self.open_struck: Sign | None = None
        self.raw: str | None = None  # the open element of ``RAW``
        self.inner: dict[str, int] = {}  # the struck elements in an element that is left out
        self.inner_foreign = False  # it had an ``svg`` or a ``math``
        self.odd = False  # a tag such as ``<textarea/>``: the parser reads the tags after it
        self.stray = False
        self.forms = False  # the page had a ``form``
        self.page = False  # the ``body`` is struck, also by the attributes of a second start tag

    def _change(self, change: Callable[[_Table], None]) -> None:
        """Change the innermost table, and open or close the struck place."""
        table = self.tables[-1]
        self.struck_tables -= table.struck()
        self.size -= table.size()
        change(table)
        self.struck_tables += table.struck()
        self.size += table.size()
        limit(self.size, MAX_OPEN, "open elements")

    def _settle(self) -> None:
        if self.struck_tables and self.open_struck is None:
            self.open_struck = self._here("struck")
        elif not self.struck_tables and self.open_struck is not None:
            self.open_struck.end = self.position()
            self.open_struck = None

    def _here(self, reason: str, text: str | None = None) -> Sign:
        at = self.position()
        self.number += 1
        sign = Sign(at, at, reason, text)
        if reason:
            self._keep(self.number, sign)
        return sign

    def _keep(self, number: int, sign: Sign) -> None:
        self.found.append((number, sign))
        limit(len(self.found), MAX_SIGNS, "signs")

    def _leave_cell(self, table: _Table) -> None:
        if table.cell is not None:
            _, sign, number = table.cell
            sign.end, sign.reason = self.position(), "no_end_tag"
            self._keep(number, sign)
        table.leave()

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
        mark = self.strikes(tag, attrs) and not hidden and not void
        if self.tables[-1].foreign():
            self.page = self.page or _animated(tag, attrs)
            self.svg_text = self.svg_text or tag in ("foreignobject", "text")
            self.struck_use = self.struck_use or (tag == "use" and (mark or self.struck_tables > 0))

        table = self.tables[-1]
        if (
            tag == "table"
            and len(self.tables) > 1
            and table.cell is None
            and not table.slash
            and not (self.raw or table.foreign() or table.place("caption") is not None)
        ):
            self.end("table")  # a table in no cell and in no caption ends the open table
        if tag in ("html", "body"):
            self.page = self.page or self.strikes(tag, attrs)
            mark = False
        name = "heading" if tag in HEADINGS else tag
        # A page in quirks mode keeps a table in its ``p``. A browser ignores a ``form`` in a form,
        # and a ``form`` in a table and in no cell is empty.
        closes_p = closes_p or tag in ALSO_CLOSES_P
        only = self.forms or (len(self.tables) > 1 and table.cell is None)
        closes_p = closes_p and tag != "table" and not (tag == "form" and only)
        self.stray = self.stray or (self.forms and tag == "form")
        self.forms = self.forms or tag == "form"
        in_text = self.raw is not None or self.tables[-1].foreign()
        part = tag in PARTS | OUTSIDE and not in_text

        def change(table: _Table) -> None:
            if part and len(self.tables) == 1:  # a browser ignores the tag
                if mark:
                    table.loosen({tag: 1})
                return
            if part:
                self._leave_cell(table)
                if tag in OUTSIDE:
                    table.row, table.struck_group, table.group = False, False, None
                    if not (hidden or void):
                        table.push(tag, mark)
                    return
                if tag in GROUPS:
                    table.row, table.struck_group = False, mark
                    table.group = None if hidden else tag
                    return
                table.group = table.group or "tbody"
                if tag == "tr":
                    table.row = mark
                elif not hidden:
                    table.enter((tag, self._here(""), self.number), mark)
                return
            p = table.place("p")
            if closes_p and tag not in PARTS and p is not None and table.special[-1:] <= [p]:
                table.pop(p)
            if tag == "select" and table.at.get(tag) and not in_text:  # it ends the open one
                table.end(tag)
                if not table.at.get(tag):
                    if mark:
                        table.loosen({tag: 1})
                    return
            if tag in ITEMS:
                table.next_item(ITEMS[tag])
            if not (hidden or void):
                table.push(name, mark)

        self._change(change)
        if not hidden and self.raw is None:
            if tag == "table":
                self.tables.append(_Table())
                self.size += 1
            elif tag in RAW and not in_text:
                self.raw = tag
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
        if tag in ("html", "body") or self.raw == "plaintext" or self.raw not in (None, tag):
            return  # the text after ``</body>`` is in the ``body``
        if self.raw is not None:
            self.raw = None
            self._change(lambda table: table.pop(table.at[tag][-1]))
            self._settle()
            return
        if tag == "table" and len(self.tables) > 1:
            self._change(self._end_table)
            self._leave_table()

        table = self.tables[-1]
        self.stray = self.stray or (tag == "form" and table.place(tag) is None)
        table.stray = self.stray

        def change(table: _Table) -> None:
            if tag not in PARTS or len(self.tables) == 1 or table.place(tag) is not None:
                table.end("heading" if tag in HEADINGS else tag)
            elif table.place("caption") is not None:
                return
            elif tag in CELLS:
                if table.cell is not None and table.cell[0] == tag:
                    table.leave()  # its sign keeps no reason, so ``done`` leaves it out
            elif tag == "tr" or tag == table.group:  # a browser ignores the end of another group
                self._leave_cell(table)
                table.row = False
                if tag in GROUPS:
                    table.group, table.struck_group = None, False

        self._change(change)
        self._settle()

    def _leave_table(self) -> None:
        """Close the innermost table. What is still loose in it goes on after the table."""
        loose, again = self.tables[-1].loose, self.tables[-1].again
        self.size -= self.tables[-1].size()
        self.struck_tables -= self.tables.pop().struck()
        if loose:
            self._change(lambda table: table.loosen(loose))
        self._change(lambda table: table.loosen(again, mark=False))

    def empty(self, tag: str) -> None:
        """The end of a tag such as ``<td/>``."""
        self.tables[-1].slash = self.tables[-1].slash or tag in PARTS
        self.end(tag)

    def close(self, tag: str) -> None:
        """The end of the last element that started: an ``svg``, a ``math`` or one in them."""
        if self.raw is None and self.tables[-1].open[-1:] and self.tables[-1].open[-1][0] == tag:
            self._change(lambda table: table.pop(len(table.open) - 1))
            self._settle()

    def strikes(self, tag: str, attrs: list[tuple[str, str | None]]) -> bool:
        return struck(tag, attrs, tag in FOREIGN or self.tables[-1].foreign())

    def skipped(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """A start tag in an element that the reader leaves out, such as a ``template``. With one of
        ``MARKERS`` in it, a struck element can go on after it."""
        self.inner_foreign = self.inner_foreign or tag in FOREIGN
        if (tag in MARKERS and self.inner) or (tag == "template" and self.inner_foreign):
            self.page = True
        if struck(tag, attrs, self.inner_foreign):
            self.inner[tag] = self.inner.get(tag, 0) + 1
            limit(len(self.inner), MAX_OPEN, "open elements")

    def skipped_end(self, tag: str) -> None:
        if tag in self.inner:
            self.inner[tag] -= 1
            if not self.inner[tag]:
                del self.inner[tag]

    def unread(self) -> None:
        """Markup that the reader takes as text or leaves out. In an ``svg`` or a ``math``, a
        browser reads the tags in it, and one of them can strike each part of the page."""
        self.page = self.page or self.odd or self.tables[-1].foreign()

    def _end_table(self, table: _Table) -> None:
        self._leave_cell(table)
        table.row = table.struck_group = False

    def done(self) -> list[Sign]:
        """The signs at the end of the page, as places of the collected text."""
        while len(self.tables) > 1:
            self._change(self._end_table)
            self._leave_table()
        self._change(self._end_table)
        self._change(lambda table: table.loose.clear())
        self._settle()
        found = [s for _, s in sorted(self.found, key=lambda f: f[0])]
        if self.page or (self.struck_use and self.svg_text):
            found = [s for s in found if s.reason != "struck"]
            found.insert(0, Sign(0, self.position(), "struck"))
        return found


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
