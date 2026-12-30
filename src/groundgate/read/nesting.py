"""The open elements of an HTML page. A browser ignores some tags, for example an end tag with
no open element, and such a tag must not divide a number (#970)."""

from __future__ import annotations

import re
from bisect import bisect_left

Attrs = list[tuple[str, "str | None"]]

# The only HTML elements that give a space: the choices, buttons and ruby texts of #970, the two
# parts of a ``details``, and an image between two texts (#971). They give no line, because a new
# line in a table cell divides its row.
APART = {"button", "details", "img", "option", "rt", "summary"}
# A browser shows the text of each of these in its place. An element with another name, or with an
# attribute of UNSURE, can hide its text or show a different one. So nothing in it gives a space,
# and its text joins the text around it, as if the reader did not know these elements.
SHOWN = APART | {
    "a", "abbr", "address", "article", "aside", "b", "bdi", "bdo", "big", "blockquote", "caption",
    "center", "cite", "code", "dd", "del", "dfn", "div", "dl", "dt", "em", "fieldset", "figcaption",
    "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hgroup", "i", "ins",
    "kbd", "label", "legend", "li", "main", "mark", "menu", "nav", "nobr", "ol", "optgroup", "p",
    "pre", "q", "ruby", "s", "samp", "search", "section", "select", "small", "span", "strike",
    "strong", "sub", "sup", "table", "tbody", "td", "tfoot", "th", "thead", "time", "tr", "tt", "u",
    "ul", "var",
}  # fmt: skip
UNSURE = {"hidden", "popover", "style"}
# The same for an ``svg``: a ``text`` gives a space, and a ``tspan`` with a place of its own. An SVG
# attribute can hide a text or move it, so each other attribute, and each other element, gives none.
DRAWN = {"a", "g", "svg", "text", "tspan"}
DRAWN_ATTRIBUTES = {
    "class", "font-family", "font-weight", "height", "href", "id", "role", "text-anchor", "version",
    "viewbox", "width", "x", "xmlns", "xmlns:xlink", "xlink:href", "y",
}  # fmt: skip
_COLOR = re.compile(r"#[0-9a-f]{3}(?:[0-9a-f]{3})?|(?!none|transparent|inherit)[a-z]+", re.I)
_MOVE = re.compile(r"\s*translate\([-+.,\d\s]*\)\s*", re.I)
# No size, or one pixel. The value has no whitespace at its ends.
_NO_SIZE = re.compile(r"-.*|\+?0*1?(?:\.\d*)?\s*[a-z%]*", re.I | re.S)
GROUPS = {"tbody", "tfoot", "thead"}
PARTS = {"caption", "col", "colgroup", "td", "th", "tr"} | GROUPS
# An end tag does not reach an element outside one of these.
BOUNDARY = {"applet", "caption", "marquee", "object", "select", "table", "td", "th"}
# The end tag of a different element does not reach an element outside one of these.
SPECIAL = BOUNDARY | GROUPS | {
    "address", "article", "aside", "blockquote", "button", "center", "colgroup", "dd", "details",
    "dir", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h", "header",
    "hgroup", "iframe", "li", "listing", "main", "menu", "nav", "ol", "p", "plaintext", "pre",
    "search", "section", "select", "summary", "textarea", "tr", "ul", "xmp",
}  # fmt: skip
# A browser that does not know ``search`` yet reads it as an unknown element. Where that gives other
# open elements, no element gives a space.
# The end tag of one of these reaches its element through each element but a BOUNDARY.
SCOPED = (SPECIAL | {"dialog"}) - {"iframe", "p"}
CLOSES_P = SCOPED - PARTS - {"applet", "button", "marquee", "object", "select", "textarea"} | {
    "hr", "p",
}  # fmt: skip
ITEMS = {"li": {"li"}, "dd": {"dd", "dt"}, "dt": {"dd", "dt"}}
IMPLIED = {"dd", "dt", "li", "optgroup", "option", "p", "rb", "rp", "rt", "rtc"}
RUBY = {"rb", "rp", "rt", "rtc"}
FORMATTING = {
    "a", "b", "big", "code", "em", "font", "i", "nobr", "s", "small", "strike", "strong", "tt", "u",
}  # fmt: skip
# A list box shows only these apart. A browser ignores a different element in it, or takes only its
# text.
CHOICES = {"optgroup", "option", "select"}
# The older rules of HTML end a list at a ``textarea`` or a ``keygen`` and ignore each other element
# in it. The newer rules keep these in the list. After one of these the open elements can differ.
UNSURE_IN_SELECT = {"keygen", "table"}
# After one of these, or after a text, a browser ignores a ``frameset``.
NO_FRAMESET = {
    "applet", "area", "body", "br", "button", "dd", "dt", "embed", "hr", "iframe", "img", "li",
    "listing", "marquee", "object", "pre", "select", "table", "textarea", "wbr", "xmp",
}  # fmt: skip
# A browser reads no tag in one of these until its end tag.
RAW = {
    "iframe", "noembed", "noframes", "noscript", "plaintext", "script", "style", "textarea",
    "title", "xmp",
}  # fmt: skip
NO_TEXT = {"noscript", "script", "style"}
# In an ``svg`` or a ``math``, each element but one of these is no HTML element. The name of such an
# element starts with ":" here.
LEAVES_FOREIGN = {
    "b", "big", "blockquote", "body", "br", "center", "code", "dd", "div", "dl", "dt", "em",
    "embed", "h1", "h2", "h3", "h4", "h5", "h6", "head", "hr", "i", "img", "li", "listing", "menu",
    "meta", "nobr", "ol", "p", "pre", "ruby", "s", "small", "span", "strike", "strong", "sub",
    "sup", "table", "tt", "u", "ul", "var",
}  # fmt: skip
# The content of one of these is HTML again, in a formula or in a drawing. An ``annotation-xml`` has
# HTML in it only if its ``encoding`` says so.
HTML_POINTS = {
    "math": {"annotation-xml", "mi", "mn", "mo", "ms", "mtext"},
    "svg": {"desc", "foreignobject", "title"},
}
HTML_ENCODINGS = {"application/xhtml+xml", "text/html"}
OUTSIDE = {"body", "frame", "frameset", "head", "html"}
MAX_OPEN = 2**16  # the open elements that a page can have
# A browser keeps the elements of FORMATTING in one of these apart from the others.
MARKS = {"applet", "caption", "marquee", "object", "td", "th"}
# At the start of one of these, a browser opens no element of FORMATTING again.
NO_REOPEN = (SPECIAL - {"applet", "button", "marquee", "object", "select", "xmp"}) | PARTS | {
    "dialog", "frame", "frameset", "head", "h1", "h2", "h3", "h4", "h5", "h6", "body", "hr", "html",
    "noembed", "noframes", "param", "rb", "rp", "rt", "rtc", "search", "source", "title", "track",
    "base", "link", "meta",
}  # fmt: skip
# The signs between the parts of a MathML element. A browser raises, lowers or stacks the parts, so
# with no sign ``10`` and its exponent ``9`` read as 109. A ``style`` can put the parts on one line,
# so an element with an attribute outside FORMULA_ATTRIBUTES gets no sign.
MATH = {"mfrac": "/", "msub": "_", "msubsup": "_^", "msup": "^"}
MATH_TOKENS = {"mi", "mn", "mtext"}
# A formula gives a space at the edge of a fraction or an exponent only if a browser shows it: each
# element around it is one of these, with no attribute but these. A ``semantics`` shows only its
# first element.
FORMULA = {"math", "mrow", "mstyle", "semantics"} | set(MATH)
FORMULA_ATTRIBUTES = {
    "alttext", "class", "display", "displaystyle", "id", "linethickness", "xmlns",
}  # fmt: skip
MAX_ACTIVE = 64  # the open elements of FORMATTING in one cell
MAX_BLOCKS = 7  # the blocks that one end tag of FORMATTING passes
MAX_ITEM_DEPTH = 8  # the elements between two items that the search for the open item passes

_NOTHING = ("", -1, -1, -1, False, False)


def _shown(tag: str, attrs: Attrs) -> bool:
    """Whether a browser shows the text of this element, if it shows the elements around it. It
    shows the ``label`` of an ``option`` in place of its text."""
    names = {name for name, _ in attrs}
    if tag == "img" and ("src" not in names or _no_size(attrs)):
        return False
    known = tag in SHOWN or tag == "img"
    return known and not names & UNSURE and not (tag == "option" and "label" in names)


def _no_size(attrs: Attrs) -> bool:
    """Whether an image has no size, or one pixel. Such an image only counts the visits."""
    return any(
        name in ("height", "width") and _NO_SIZE.fullmatch((value or "").strip())
        for name, value in attrs
    )


def _drawn(tag: str, attrs: Attrs) -> bool:
    """Whether an ``svg`` shows the text of this element in its place."""
    return (
        tag in DRAWN
        and not _no_size(attrs)
        and all(
            name in DRAWN_ATTRIBUTES
            or name.startswith(("aria-", "data-"))
            or (name == "fill" and _COLOR.fullmatch((value or "").strip()))
            or (name == "transform" and _MOVE.fullmatch(value or ""))
            for name, value in attrs
        )
    )


def _formula(tag: str, attrs: Attrs) -> bool:
    """Whether a browser shows this element of a formula, if it shows the elements around it."""
    return tag in FORMULA and all(
        name in FORMULA_ATTRIBUTES
        or name.startswith(("aria-", "data-"))
        or (name == "scriptlevel" and value in ("0", "1", "2"))
        for name, value in attrs
    )


class Math:
    """The parts of an open element of MATH."""

    def __init__(self, tag: str, thickness: str | None, shown: bool = True) -> None:
        self.tag = tag
        self.shown = shown
        # A fraction with no line is not a fraction, for example the two numbers of a binomial.
        self.line = not (thickness or "1").strip().startswith("0")
        self.parts = 0
        self.plain = True  # each part so far is one token

    def part(self, tag: str) -> str:
        """The sign before the next part. A fraction of longer parts gets two spaces and no sign:
        ``1+2/3`` is a different number from (1+2)/3."""
        signs = MATH[self.tag]
        self.parts += 1
        self.plain = self.plain and tag in MATH_TOKENS
        if not 1 < self.parts <= len(signs) + 1:
            return ""
        if self.tag == "mfrac" and not (self.line and self.plain):
            return "  "
        return signs[self.parts - 2]


class Nesting:
    """``start`` and ``end`` give True if an element of APART starts or ends at the tag."""

    def __init__(self) -> None:
        # The name of each open element, the place of the last SPECIAL, BOUNDARY and HTML element up
        # to it, whether its text can be hidden (``dark``), and whether it stands apart.
        self.open: list[tuple[str, int, int, int, bool, bool]] = []
        self.at: dict[str, list[int]] = {}
        # The elements of FORMATTING with no end tag: the name, the attributes, the place, or -1 if
        # a block closed it, and ``_shown``. A browser opens such an element again at the next text.
        self.active: list[tuple[str, frozenset[tuple[str, str | None]], int, bool]] = []
        self.marks: list[int] = []  # for each open element of MARKS, the size of ``active``
        self.raw = ""  # the open element of RAW
        self.foreign_raw = False
        self.templates = 0  # the open ``template`` elements: a tag in one changes nothing outside
        self.form: int | None = None  # the place of the form that a ``</form>`` ends, or -1
        self.body = False  # whether a ``frameset`` is too late
        # No gap from here on: after a ``frameset`` a browser shows no text of the page, and after
        # some rare tags the open elements are not known.
        self.silent = False
        self.math: list[tuple[int, Math]] = []  # the open elements of MATH and their places
        self.mark = ""  # the sign before the element that starts, for the reader to take
        self.fraction = False  # a ``mfrac`` starts
        self.scripted = False  # an element of MATH ended
        self.formula = -1  # the place of the last open element that ``_formula`` permits
        self.first = -1  # the place of a ``semantics`` with no element in it yet
        self.roots: list[tuple[int, str]] = []  # the open ``svg`` and ``math`` elements
        self.points: list[int] = []  # the places of the open elements of HTML_POINTS
        self.restyled = False  # a ``body`` or ``html`` that can hide the page, at any place in it

    def _place(self, name: str) -> int:
        places = self.at.get(name)
        return places[-1] if places else -1

    def _push(self, name: str, apart: bool, seen: bool = True, point: bool = False) -> None:
        here = len(self.open)
        if here == MAX_OPEN:
            from . import ReadError  # read/__init__.py imports this module

            raise ReadError(f"HTML with more than {MAX_OPEN} open elements is not read")
        _, special, boundary, html, dark, _ = self.open[-1] if self.open else _NOTHING
        special = here if name in SPECIAL or point else special
        boundary = here if name in BOUNDARY or point else boundary
        html = html if name[0] == ":" else here
        dark = dark or not seen
        self.open.append((name, special, boundary, html, dark, apart and not dark))
        self.at.setdefault(name, []).append(here)
        if name in MARKS:
            self.marks.append(len(self.active))

    def _pop(self, place: int) -> bool:
        """Close each element from ``place``."""
        apart = False
        while self.math and self.math[-1][0] >= place:
            self.scripted = self.math.pop()[1].shown or self.scripted
        self.formula = min(self.formula, place - 1)
        while self.points and self.points[-1] >= place:
            self.points.pop()
        while self.roots and self.roots[-1][0] >= place:
            self.roots.pop()
        while len(self.open) > place:
            name, *_, stands_apart = self.open.pop()
            here = len(self.open)
            if name:
                self._drop(name)
            if name in FORMATTING:
                if self._close_active(here) and self.at.get("select"):
                    self.silent = True
            elif name in MARKS:
                del self.active[self.marks.pop() :]
            elif name == "form" and self.form == here:
                self.form = -1
                self.silent = self.silent or bool(self.at.get("select"))
            apart = apart or stands_apart
        return apart

    def _forget(self, place: int) -> None:
        """Take an open element out, and keep the elements in it open. The next text is in one of
        those, so this gives no gap."""
        name, special, boundary, html, dark, _ = self.open[place]
        if name:
            self._drop(name, place)
        self.open[place] = ("", special, boundary, html, dark, False)

    def _drop(self, name: str, place: int = -1) -> None:
        """Take out a place of ``name``. A name with no place needs no memory."""
        places = self.at[name]
        if place < 0 or places[-1] == place:
            places.pop()
        else:
            del places[bisect_left(places, place)]
        if not places:
            del self.at[name]

    def dark(self) -> bool:
        """Whether a browser can hide a text here, or show it in a different place. It shows no text
        of a ``select`` outside an ``option``, and no text of an ``svg`` outside a ``text``."""
        hidden = bool(self.open and self.open[-1][4])
        hidden = hidden or (self._in_foreign() and self._place(":text") < 0)
        return hidden or self._place("select") > self._place("option")

    def _pop_implied(self, names: set[str]) -> bool:
        place = len(self.open)
        while place and self.open[place - 1][0] in names:
            place -= 1
        return self._pop(place)

    def _since_mark(self) -> range:
        """The places in ``active`` of the elements of the innermost cell, the last one first."""
        return range(len(self.active) - 1, (self.marks[-1] if self.marks else 0) - 1, -1)

    def _close_active(self, place: int) -> bool:
        for i in self._since_mark():
            if self.active[i][2] == place:
                self.active[i] = (*self.active[i][:2], -1, self.active[i][3])
                return True
        return False

    def _reopen(self) -> None:
        closed = []
        for i in self._since_mark():
            if self.active[i][2] >= 0:
                break
            closed.append(i)
        for i in reversed(closed):
            name, attrs, _, seen = self.active[i]
            self.active[i] = (name, attrs, len(self.open), seen)
            self._push(name, False, seen)

    def _format(self, tag: str, attrs: Attrs, seen: bool) -> None:
        """Open an element of FORMATTING. A browser keeps at most three equal ones."""
        key = frozenset(dict(reversed(attrs)).items())
        same = [i for i in self._since_mark() if self.active[i][:2] == (tag, key)]
        if len(same) > 2:
            del self.active[same[2]]
        if len(self._since_mark()) >= MAX_ACTIVE:
            self.silent = True
            return
        self.active.append((tag, key, len(self.open), seen))
        self._push(tag, False, seen)

    def _unformat(self, tag: str) -> bool | None:
        """The end tag of an element of FORMATTING: it ends the element in each block that is open
        in it, and the blocks stay open. None if there is no such element."""
        i = next((i for i in self._since_mark() if self.active[i][0] == tag), None)
        if i is None:
            return None
        here = len(self.open) - 1
        last = self.open[here][0] if self.open else ""
        if last == tag and all(self.active[i][2] != here for i in self._since_mark()):
            return self._pop(here)  # ``_format`` took it out of ``active``
        place = self.active[i][2]
        if place < 0:
            del self.active[i]
            return False
        if place < self.open[-1][2]:
            return False
        del self.active[i]
        blocks = []
        block = self.open[-1][1]
        while block > place:
            blocks.append(block)
            block = self.open[block - 1][1]
        if not blocks:
            return self._pop(place)
        if len(blocks) > MAX_BLOCKS or self._place("search") > place:
            self.silent = True
            return False
        closed = self._pop(blocks[0] + 1)
        self._forget(place)
        for above, block in zip([*blocks[1:], place], blocks, strict=True):
            for n, here in enumerate(range(block - 1, above, -1)):
                name = self.open[here][0]
                if name in FORMATTING:
                    if n < 3:
                        continue
                    self.active = [a for a in self.active if a[2] != here]
                self._forget(here)
        return closed

    def _in_foreign(self) -> bool:
        name = self.open[-1][0] if self.open else ""
        return name[:1] == ":" and self.points[-1:] != [len(self.open) - 1]

    def ends(self, tag: str, attrs: Attrs) -> bool:
        """Whether the "/" of a tag such as ``<g/>`` ends the element. It does so only for an
        ``svg``, a ``math`` and the elements in them. False if the open elements are not known."""
        if self.silent or self.raw or self.templates:
            return False
        return tag in ("math", "svg") or (self._in_foreign() and not self._leaves(tag, attrs))

    @staticmethod
    def _leaves(tag: str, attrs: Attrs) -> bool:
        """Whether a start tag ends the open ``svg`` or ``math``."""
        font = tag == "font" and any(name in ("color", "face", "size") for name, _ in attrs)
        return font or tag in LEAVES_FOREIGN

    def between(self) -> bool:
        """Whether a text here is between two parts of a MathML element, where whitespace has no
        meaning."""
        return bool(self.math) and self.math[-1][0] == len(self.open) - 1

    def _foreign(self, tag: str, attrs: Attrs, closed: bool) -> bool:
        """The start of an element of an ``svg`` or a ``math``."""
        if self.between():
            self.mark = self.math[-1][1].part(tag)
        if closed:
            return False
        # A ``text`` has no other ``text`` and no group in it.
        drawn = _drawn(tag, attrs) and (tag in ("a", "tspan") or self._place(":text") < 0)
        placed = tag == "tspan" and any(name in ("x", "y") for name, _ in attrs)
        here = len(self.open)
        formula = _formula(tag, attrs)
        shown = formula and self.formula == here - 1
        shown = shown and (self.open[-1][0] != ":semantics" or self.first == here - 1)
        point = tag in HTML_POINTS[self.roots[-1][1]]
        self._push(":" + tag, tag == "text" or placed, drawn, point)
        if tag == "svg" and self.open[here - 1][0] == ":annotation-xml":
            self.roots.append((here, tag))
        encoding = dict(reversed(attrs)).get("encoding") or ""
        if point and (tag != "annotation-xml" or encoding.lower() in HTML_ENCODINGS):
            self.points.append(here)
        self._shows(here, tag, shown)
        if tag in MATH and formula and self.roots[-1][1] == "math":
            line = dict(reversed(attrs)).get("linethickness")
            self.math.append((here, Math(tag, line, shown)))
            self.fraction = shown and tag == "mfrac"
        return self.open[-1][5]

    def _shows(self, here: int, tag: str, shown: bool) -> None:
        self.formula = here if shown else self.formula
        self.first = here if shown and tag == "semantics" else -1

    def _leave_foreign(self) -> bool:
        place = len(self.open)
        point = self.points[-1] if self.points else -1
        while place - 1 > point and self.open[place - 1][0][:1] == ":":
            place -= 1
        return self._pop(place)

    def _in_table(self) -> bool:
        """Whether a table is open, and no cell of it."""
        return self._place("table") > max(map(self._place, ("caption", "td", "th")))

    def inside(self, data: str) -> None:
        """A text, a comment or an attribute. If it has the end tag of the open element of RAW,
        ``html.parser`` and a browser read different tags from here."""
        if self.raw and ("</" + self.raw in data.lower() or (self.foreign_raw and "<" in data)):
            self.silent = True

    def text(self, data: str) -> None:
        if self.raw:
            self.inside(data)
        elif not (self.silent or self.templates):
            shown = bool(data.strip("\t\n\f\r "))
            self.body = self.body or shown
            if self.active and not self._in_foreign() and (shown or not self._in_table()):
                self._reopen()

    def start(
        self, tag: str, attrs: Attrs, void: bool = False, seen: bool = True, closed: bool = False
    ) -> bool:
        """An element that is not ``seen`` gives no gap, but it can end one that gives a gap. A
        ``closed`` tag has a "/" at its end, which counts only in an ``svg`` or a ``math``."""
        names = {name for name, _ in attrs}
        self.restyled = self.restyled or (tag in ("body", "html") and bool(names & UNSURE))
        if self.raw:
            self.silent = self.silent or self.foreign_raw
            for _, value in attrs:
                self.inside(value or "")
        if self.silent or self.raw or (self.templates and tag != "template"):
            return False
        seen = seen and _shown(tag, attrs)
        left = False
        if self._in_foreign():
            if self._leaves(tag, attrs):
                left = self._leave_foreign()
            else:
                if tag in CHOICES | {"input", "keygen", "textarea"} and self.at.get("select"):
                    self.silent = True  # the older rules know no ``svg`` in a ``select``
                apart = self._foreign(tag, attrs, closed)
                if not closed:
                    self.raw = tag if tag in RAW else ""
                    self.foreign_raw = bool(self.raw)
                return apart
        if tag == "template":
            self.templates += 1
            return False
        if self.at.get("select") and self._unsure_in_select(tag):
            self.silent = True
            return False
        if tag in RAW:
            self.raw, self.foreign_raw = tag, False
            if tag == "textarea" and self.at.get("select"):
                self.silent = True  # the older and the newer rules differ after it
                return False
            if tag in NO_TEXT:
                return False
        if tag not in NO_REOPEN:
            self._reopen()
        if tag in ("math", "svg"):
            if not closed:
                here, shown = len(self.open), tag == "math" and not self.dark()
                self._push(":" + tag, False, _drawn(tag, attrs))
                self.roots.append((here, tag))
                self._shows(here, tag, shown and _formula(tag, attrs))
            return False
        if tag in FORMATTING:
            if tag == "a" or (tag == "nobr" and self._place(tag) >= max(self._boundary(), 0)):
                left = self._unformat(tag) or left
                if any(self.active[i][0] == tag for i in self._since_mark()):
                    self.silent = True  # an ``a`` around the open table: a browser moves it
                    return False
                self._reopen()
            self._format(tag, attrs, seen)
            return left
        return self._start(tag, void or tag == "keygen", seen) or left

    def _unsure_in_select(self, tag: str) -> bool:
        """Whether the older and the newer rules of HTML can have different open elements after the
        start of ``tag`` in a ``select``."""
        if tag in ("input", "select"):
            return self._boundary() != self._place("select")
        return tag in UNSURE_IN_SELECT or tag in RAW - {"script", "textarea"}

    def _boundary(self) -> int:
        return self.open[-1][2] if self.open else -1

    def _start(self, tag: str, void: bool, seen: bool) -> bool:
        apart = seen and tag in APART
        if self.at.get("select"):
            apart = apart and tag in CHOICES
        if tag == "frameset" and not self.body:
            self.silent = True
        self.body = self.body or tag in NO_FRAMESET
        table = self._place("table")
        if tag in OUTSIDE or (tag in PARTS and table < 0):
            return False
        name = "h" if len(tag) == 2 and tag[0] == "h" and tag[1] in "123456" else tag
        boundary = self._boundary()
        closed = False
        if tag in PARTS:
            parents = ["table"]
            if tag in ("td", "th", "tr"):
                parents += GROUPS
            if tag in ("td", "th"):
                parents.append("tr")
            closed = self._pop(max(self._place(p) for p in parents) + 1)
        elif tag == "table" and self._in_table():
            closed = self._pop(table)  # a ``table`` in no cell ends the open one
        elif tag == "form":
            if self.form is not None:
                return False
            if self._in_table():
                self.form = -1  # an empty ``form`` between the rows
                return False
        elif tag in ("button", "select") and self._place(tag) >= max(boundary, 0):
            closed = self._pop(self._place(tag))
            if tag == "select":
                return closed  # a ``select`` in a ``select`` only ends it
        elif tag == "input" and boundary == self._place("select") >= 0:
            closed = self._pop(boundary)  # an ``input`` ends the list box
        elif tag in ITEMS:
            closed = self._pop_item(ITEMS[tag])
        elif tag in ("hr", "option", "optgroup") and boundary == self._place("select") >= 0:
            closed = self._pop_implied(IMPLIED - ({"optgroup"} if tag == "option" else set()))
            self.silent = self.silent or self.open[-1][0] not in CHOICES
        elif tag in ("option", "optgroup"):
            closed = self._pop_implied({"option"})
            self.silent = self.silent or bool(self.at.get("select"))
        elif tag in RUBY and self._place("ruby") > boundary:
            closed = self._pop_implied(IMPLIED - ({"rtc"} if tag in ("rp", "rt") else set()))
        if name in CLOSES_P and self._place("p") > max(self._boundary(), self._place("button")):
            if tag == "search" and self.open[self._place("p")][4]:
                self.silent = True
            closed = self._pop(self._place("p")) or closed
        if name == "h" and self.open and self.open[-1][0] == "h":
            self._pop(len(self.open) - 1)
        if not void:
            if tag == "form":
                self.form = len(self.open)
            self._push(name, apart, seen)
            apart = self.open[-1][5]
        return closed or (apart and not self.dark())

    def _pop_item(self, names: set[str]) -> bool:
        place = self.open[-1][1] if self.open else -1
        for _ in range(MAX_ITEM_DEPTH):
            if place < 0:
                break
            if self.open[place][0] in names:
                return self._pop(place)
            if self.open[place][0] not in ("address", "div", "p"):
                self.silent = self.silent or self.open[place][0] == "search"
                break
            place = self.open[place - 1][1] if place else -1
        return False

    def end(self, tag: str) -> bool:
        if self.raw:
            if tag != self.raw or tag == "plaintext":
                self.silent = self.silent or self.foreign_raw
                return False
            self.raw = ""
        if self.templates:
            self.templates -= tag == "template"
            return False
        if self.silent:
            return False
        if self.open and self.open[-1][0][:1] == ":":
            if tag in ("br", "p"):
                self._leave_foreign()
            elif self._place(":" + tag) > self.open[-1][3]:
                return self._pop(self._place(":" + tag))
            elif tag == "foreignobject":
                self.silent = True  # browsers differ here
                return False
        if tag == "form" and self.form is not None and self.form < self._place("select"):
            self.silent = True
            return False
        if tag in FORMATTING:
            closed = self._unformat(tag)
            if closed is not None:
                return closed
        return self._end(tag)

    def _end(self, tag: str) -> bool:
        name = "h" if len(tag) == 2 and tag[0] == "h" and tag[1] in "123456" else tag
        place = self._place(name)
        if tag == "form":
            form, self.form = self.form, None
            place = -1 if form is None else form
        if place < 0:
            return False
        _, special, boundary, *_ = self.open[-1]
        if tag == "table" or tag in PARTS:
            return place >= self._place("table") and self._pop(place)
        if name in SCOPED:
            barrier = boundary
        elif tag == "p":
            barrier = max(boundary, self._place("button"))
        else:
            barrier = special
            self.silent = self.silent or place < self._place("search")
        if tag == "li":
            barrier = max(barrier, self._place("ol"), self._place("ul"))
        elif tag == "search":
            self.silent = self.silent or place < special
        if place < barrier:
            self.silent = self.silent or (tag in CHOICES and bool(self.at.get("select")))
            return False
        if tag == "form":
            closed = self._pop_implied(IMPLIED)
            if place < len(self.open) - 1:  # its open elements stay in it
                self._forget(place)
                return closed
        return self._pop(place)
