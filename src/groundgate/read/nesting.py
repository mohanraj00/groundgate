"""The open elements of an HTML page. A browser ignores some tags, for example an end tag with
no open element, and such a tag must not divide a number (#970)."""

from __future__ import annotations

import re
from bisect import bisect_left

Attrs = list[tuple[str, "str | None"]]

# HTML elements that a browser shows apart from the text around them, and that give no line in
# the text: a new line in a table cell would divide its row.
APART = {
    "button", "center", "details", "dir", "fieldset", "form", "hgroup",
    "legend", "listing", "marquee", "menu", "meter", "optgroup", "option", "progress", "rt",
    "rtc", "search", "select", "summary", "textarea", "xmp",
}  # fmt: skip
# A browser does not show the text of one of these, or it shows it in a different place. So the text
# joins the text around it, and only a ``dialog`` or a ``popover`` can have gaps in its own text.
NEVER_SEEN = {
    "audio", "canvas", "datalist", "iframe", "noembed", "noframes", "object", "rp", "title",
    "video",
}  # fmt: skip
# The content of one of these is for a browser that does not know the element.
NEVER_READ = NEVER_SEEN | {"meter", "progress"}
FALLBACK = NEVER_READ | {":math", ":svg"}
GROUPS = {"tbody", "tfoot", "thead"}
PARTS = {"caption", "col", "colgroup", "td", "th", "tr"} | GROUPS
# An end tag does not reach an element outside one of these.
BOUNDARY = {"applet", "caption", "marquee", "object", "select", "table", "td", "th"}
# The end tag of a different element does not reach an element outside one of these.
SPECIAL = BOUNDARY | GROUPS | {
    "address", "article", "aside", "blockquote", "button", "center", "colgroup", "dd", "details",
    "dir", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h", "header",
    "hgroup", "iframe", "li", "listing", "main", "menu", "nav", "ol", "p", "plaintext", "pre",
    "section", "select", "summary", "textarea", "tr", "ul", "xmp",
}  # fmt: skip
# The end tag of one of these reaches its element through each element but a BOUNDARY.
SCOPED = (SPECIAL | {"dialog", "search"}) - {"iframe", "p"}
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
# The content of one of these is HTML again.
HTML_POINTS = {
    ":annotation-xml", ":desc", ":foreignobject", ":mi", ":mn", ":mo", ":ms", ":mtext", ":title",
}  # fmt: skip
OUTSIDE = {"body", "frame", "frameset", "head", "html"}
# A style that can put an element in the line, or take it out of its place. A ``\\`` can hide
# the name.
_LAYOUT = re.compile(
    r"(?:^|;|\*/)\s*(?:all\s*[:/]|position\s*[:/](?!\s*(?:relative|static|sticky))"
    r"|display\s*[:/](?!\s*(?:block|flex|flow-root|grid|inline-|list-item|table)))|\\",
    re.I,
)
MAX_OPEN = 2**16  # the open elements that a page can have
# A browser keeps the elements of FORMATTING in one of these apart from the others.
MARKS = {"applet", "caption", "marquee", "object", "td", "th"}
# At the start of one of these, a browser opens no element of FORMATTING again.
NO_REOPEN = (SPECIAL - {"applet", "button", "marquee", "object", "select", "xmp"}) | PARTS | {
    "dialog", "frame", "frameset", "head", "h1", "h2", "h3", "h4", "h5", "h6", "body", "hr", "html",
    "noembed", "noframes", "param", "rb", "rp", "rt", "rtc", "search", "source", "title", "track",
    "base", "link", "meta",
}  # fmt: skip
MAX_ACTIVE = 64  # the open elements of FORMATTING in one cell
MAX_BLOCKS = 7  # the blocks that one end tag of FORMATTING passes
MAX_ITEM_DEPTH = 8  # the elements between two items that the search for the open item passes

_NOTHING = ("", -1, -1, -1, False, False)


class Nesting:
    """``start`` and ``end`` give True if an element of APART starts or ends at the tag."""

    def __init__(self) -> None:
        # The name of each open element, the place of the last SPECIAL, BOUNDARY and HTML element up
        # to it, whether it is hidden, and whether it stands apart.
        self.open: list[tuple[str, int, int, int, bool, bool]] = []
        self.at: dict[str, list[int]] = {}
        self.unseen: list[int] = []  # the places of the elements that do not divide the page
        # The elements of FORMATTING with no end tag: the name, the attributes and the place, or -1
        # if a block closed it. A browser opens such an element again at the next text.
        self.active: list[tuple[str, frozenset[tuple[str, str | None]], int]] = []
        self.marks: list[int] = []  # for each open element of MARKS, the size of ``active``
        self.labels: list[tuple[int, str]] = []  # the place and the ``label`` of open options
        self.raw = ""  # the open element of RAW
        self.foreign_raw = False
        self.templates = 0  # the open ``template`` elements: a tag in one changes nothing outside
        self.form: int | None = None  # the place of the form that a ``</form>`` ends, or -1
        self.body = False  # whether a ``frameset`` is too late
        # No gap from here on: after a ``frameset`` a browser shows no text of the page, and after
        # some rare tags the open elements are not known.
        self.silent = False
        # For a ``textarea`` in a ``select``: whether its end gives a gap, which is the last one.
        self.last: bool | None = None

    def _place(self, name: str) -> int:
        places = self.at.get(name)
        return places[-1] if places else -1

    def _push(self, name: str, apart: bool, seen: bool = True) -> None:
        here = len(self.open)
        if here == MAX_OPEN:
            from . import ReadError  # read/__init__.py imports this module

            raise ReadError(f"HTML with more than {MAX_OPEN} open elements is not read")
        _, special, boundary, html, dark, _ = self.open[-1] if self.open else _NOTHING
        special = here if name in SPECIAL or name in HTML_POINTS else special
        boundary = here if name in BOUNDARY or name in HTML_POINTS else boundary
        html = html if name[0] == ":" else here
        dark = dark or not seen
        self.open.append((name, special, boundary, html, dark, apart and not dark))
        self.at.setdefault(name, []).append(here)
        if name in MARKS:
            self.marks.append(len(self.active))

    def _pop(self, place: int) -> bool:
        """Close each element from ``place``. An element in an unseen one that this ends does not
        count."""
        apart = False
        first = bisect_left(self.unseen, place)
        outer = self.unseen[first] if first < len(self.unseen) else len(self.open)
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
            if self.unseen and self.unseen[-1] == here:
                self.unseen.pop()
            if self.labels and self.labels[-1][0] == here:
                self.labels.pop()
            apart = apart or (stands_apart and here < outer)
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

    def in_fallback(self) -> bool:
        return any(map(self.at.get, FALLBACK))

    def never_read(self, data: str) -> bool:
        """Whether a browser shows the text ``data`` here at no time. It shows the ``label`` of an
        ``option`` in place of its text, and no text of a ``select`` outside an ``option``."""
        return (
            any(map(self.at.get, NEVER_READ))
            or self._place("select") > self._place("option")
            or bool(self.labels and self.labels[-1][1] != " ".join(data.split()))
        )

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
                self.active[i] = (*self.active[i][:2], -1)
                return True
        return False

    def _reopen(self) -> None:
        closed = []
        for i in self._since_mark():
            if self.active[i][2] >= 0:
                break
            closed.append(i)
        for i in reversed(closed):
            name, attrs, _ = self.active[i]
            self.active[i] = (name, attrs, len(self.open))
            self._push(name, False)

    def _format(self, tag: str, attrs: Attrs, seen: bool) -> None:
        """Open an element of FORMATTING. A browser keeps at most three equal ones."""
        key = frozenset(dict(reversed(attrs)).items())
        same = [i for i in self._since_mark() if self.active[i][:2] == (tag, key)]
        if len(same) > 2:
            del self.active[same[2]]
        if len(self._since_mark()) >= MAX_ACTIVE:
            self.silent = True
            return
        self.active.append((tag, key, len(self.open)))
        self._push(tag, False, seen)

    def _unformat(self, tag: str) -> bool | None:
        """The end tag of an element of FORMATTING: it ends the element in each block that is open
        in it, and the blocks stay open. None if there is no such element."""
        i = next((i for i in self._since_mark() if self.active[i][0] == tag), None)
        if i is None:
            return None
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
        if len(blocks) > MAX_BLOCKS:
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
        return name[:1] == ":" and name not in HTML_POINTS

    def _leave_foreign(self) -> bool:
        place = len(self.open)
        while place and self.open[place - 1][0][:1] == ":":
            if self.open[place - 1][0] in HTML_POINTS:
                break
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
        if self.raw:
            self.silent = self.silent or self.foreign_raw
            for _, value in attrs:
                self.inside(value or "")
        if self.silent or self.raw or (self.templates and tag != "template"):
            return False
        names = {name for name, _ in attrs}
        left = False
        if self._in_foreign():
            if tag in LEAVES_FOREIGN or (tag == "font" and names & {"color", "face", "size"}):
                left = self._leave_foreign()
            else:
                if tag in CHOICES | {"input", "keygen", "textarea"} and self.at.get("select"):
                    self.silent = True  # the older rules know no ``svg`` in a ``select``
                if not closed:
                    self._push(":" + tag, False)
                    self.raw = tag if tag in RAW else ""
                    self.foreign_raw = bool(self.raw)
                return False
        if tag == "template":
            self.templates += 1
            return False
        if self.at.get("select") and self._unsure_in_select(tag):
            self.silent = True
            return False
        if tag in RAW:
            self.raw, self.foreign_raw = tag, False
            if tag == "textarea" and self.at.get("select"):
                self.last = seen and not self.open[-1][4]
                return self.last
            if tag in NO_TEXT:
                return False
        if tag not in NO_REOPEN:
            self._reopen()
        if tag in ("math", "svg"):
            if not closed:
                self.unseen.append(len(self.open))
                self._push(":" + tag, False)
            return False
        if tag in FORMATTING:
            if tag == "a" or (tag == "nobr" and self._place(tag) >= max(self._boundary(), 0)):
                left = self._unformat(tag) or left
                self._reopen()
            self._format(tag, attrs, seen)
            return left
        # An element with such a style can stand in the line.
        styled = any(name == "style" and _LAYOUT.search(value or "") for name, value in attrs)
        void = void or tag == "keygen"
        apart = self._start(tag, void, "popover" in names, styled, seen) or left
        if tag == "option" and self._place(tag) == len(self.open) - 1:
            label = next((value for name, value in attrs if name == "label"), None)
            if label:
                self.labels.append((len(self.open) - 1, " ".join(label.split())))
        return apart

    def _unsure_in_select(self, tag: str) -> bool:
        """Whether the older and the newer rules of HTML can have different open elements after the
        start of ``tag`` in a ``select``."""
        if tag in ("input", "select"):
            return self._boundary() != self._place("select")
        return tag in UNSURE_IN_SELECT or tag in RAW - {"script", "textarea"}

    def _boundary(self) -> int:
        return self.open[-1][2] if self.open else -1

    def _start(self, tag: str, void: bool, popover: bool, styled: bool, seen: bool) -> bool:
        seen = seen and not (self.open and self.open[-1][4])
        apart = seen and tag in APART and not (popover or styled)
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
            closed = self._pop(self._place("p")) or closed
        if name == "h" and self.open and self.open[-1][0] == "h":
            self._pop(len(self.open) - 1)
        if not void:
            if tag == "form":
                self.form = len(self.open)
            if popover or tag == "dialog" or tag in NEVER_SEEN:
                self.unseen.append(len(self.open))
            self._push(name, apart, seen)
        return closed or apart

    def _pop_item(self, names: set[str]) -> bool:
        place = self.open[-1][1] if self.open else -1
        for _ in range(MAX_ITEM_DEPTH):
            if place < 0:
                break
            if self.open[place][0] in names:
                return self._pop(place)
            if self.open[place][0] not in ("address", "div", "p"):
                break
            place = self.open[place - 1][1] if place else -1
        return False

    def end(self, tag: str) -> bool:
        if self.raw:
            if tag != self.raw or tag == "plaintext":
                self.silent = self.silent or self.foreign_raw
                return False
            self.raw = ""
            if self.last is not None:
                self.silent = True
                return self.last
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
        if place < barrier:
            self.silent = self.silent or (tag in CHOICES and bool(self.at.get("select")))
            return False
        if tag == "form":
            closed = self._pop_implied(IMPLIED)
            if place < len(self.open) - 1:  # its open elements stay in it
                self._forget(place)
                return closed
        return self._pop(place)
