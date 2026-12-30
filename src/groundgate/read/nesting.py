"""The open elements of an HTML page. A browser ignores some tags, for example an end tag with
no open element, and such a tag must not divide a number (#970)."""

from __future__ import annotations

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
    "audio", "canvas", "datalist", "iframe", "math", "noembed", "noframes", "object", "rp", "svg",
    "title", "video",
}  # fmt: skip
# The content of one of these is for a browser that does not know the element.
FALLBACK = NEVER_SEEN | {"meter", "progress"}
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
# After one of these, or after a text, a browser ignores a ``frameset``.
NO_FRAMESET = {
    "applet", "area", "body", "br", "button", "dd", "dt", "embed", "hr", "iframe", "img", "li",
    "listing", "marquee", "object", "pre", "select", "table", "textarea", "wbr", "xmp",
}  # fmt: skip
OUTSIDE = {"body", "frame", "frameset", "head", "html"}
MAX_OPEN = 2**16  # the open elements that a page can have
MAX_ITEM_DEPTH = 8  # the elements between two items that the search for the open item passes


class Nesting:
    """``start`` and ``end`` give True if an element of APART starts or ends at the tag."""

    def __init__(self) -> None:
        # The name of each open element, the place of the last SPECIAL and BOUNDARY element up to
        # it, and whether it stands apart.
        self.open: list[tuple[str, int, int, bool]] = []
        self.at: dict[str, list[int]] = {}
        self.unseen: list[int] = []  # the places of the elements that do not divide the page
        self.form = False
        self.body = False  # whether a ``frameset`` is too late
        self.frames = False  # after a ``frameset``, a browser shows no text of the page

    def _place(self, name: str) -> int:
        places = self.at.get(name)
        return places[-1] if places else -1

    def _push(self, name: str, apart: bool) -> None:
        here = len(self.open)
        if here == MAX_OPEN:
            from . import ReadError  # read/__init__.py imports this module

            raise ReadError(f"HTML with more than {MAX_OPEN} open elements is not read")
        _, special, boundary, _ = self.open[-1] if self.open else ("", -1, -1, False)
        special = here if name in SPECIAL else special
        self.open.append((name, special, here if name in BOUNDARY else boundary, apart))
        self.at.setdefault(name, []).append(here)

    def _pop(self, place: int) -> bool:
        """Close each element from ``place``. If this ends the outermost unseen element, no element
        in it counts."""
        apart = False
        outer = self.unseen[0] if self.unseen and self.unseen[0] >= place else len(self.open)
        while len(self.open) > place:
            name, _, _, stands_apart = self.open.pop()
            if name:
                self._drop(name)
            if self.unseen and self.unseen[-1] == len(self.open):
                self.unseen.pop()
            apart = apart or (stands_apart and len(self.open) < outer)
        return apart

    def _forget(self, name: str, place: int) -> None:
        """Take the last open ``name`` out, and keep the elements in it open."""
        self._drop(name)
        self.open[place] = ("", *self.open[place][1:])

    def _drop(self, name: str) -> None:
        """Take out the last place of ``name``. A name with no place needs no memory."""
        self.at[name].pop()
        if not self.at[name]:
            del self.at[name]

    def in_fallback(self) -> bool:
        return any(map(self.at.get, FALLBACK))

    def _pop_implied(self, names: set[str]) -> bool:
        place = len(self.open)
        while place and self.open[place - 1][0] in names:
            place -= 1
        return self._pop(place)

    def start(self, tag: str, void: bool, popover: bool, styled: bool) -> bool:
        """An element that is ``styled`` can stand in the line, so it gives no gap."""
        apart = tag in APART and not (popover or styled)
        if self.at.get("select"):
            apart = apart and tag in CHOICES
        if tag == "frameset" and not self.body:
            self.frames = True
        self.body = self.body or tag in NO_FRAMESET
        table = self._place("table")
        if tag in OUTSIDE or (tag in PARTS and table < 0):
            return False
        name = "h" if len(tag) == 2 and tag[0] == "h" and tag[1] in "123456" else tag
        boundary = self.open[-1][2] if self.open else -1
        closed = False
        if tag in PARTS:
            parents = ["table"]
            if tag in ("td", "th", "tr"):
                parents += GROUPS
            if tag in ("td", "th"):
                parents.append("tr")
            closed = self._pop(max(self._place(p) for p in parents) + 1)
        elif tag == "table" and boundary == table >= 0:
            closed = self._pop(table)  # a ``table`` in no cell ends the open one
        elif tag == "form":
            if self.form:
                return False
            self.form = True
        elif tag in ("button", "select") and self._place(tag) >= max(boundary, 0):
            closed = self._pop(self._place(tag))
            if tag == "select":
                return closed  # a ``select`` in a ``select`` only ends it
        elif tag == "input" and boundary == self._place("select") >= 0:
            closed = self._pop(boundary)  # an ``input`` ends the list box
        elif tag == "a":
            closed = self.end(tag)
        elif tag in ITEMS:
            closed = self._pop_item(ITEMS[tag])
        elif tag in ("option", "optgroup"):
            closed = self._pop_implied({"option"})
        elif tag in RUBY and self._place("ruby") > boundary:
            closed = self._pop_implied(IMPLIED - ({"rtc"} if tag in ("rp", "rt") else set()))
        if name in CLOSES_P and self._place("p") > max(boundary, self._place("button")):
            closed = self._pop(self._place("p")) or closed
        if name == "h" and self.open and self.open[-1][0] == "h":
            self._pop(len(self.open) - 1)
        if tag == "form" and self.open and self.open[-1][0] in {"table", "tr"} | GROUPS:
            return closed  # an empty ``form`` between the rows
        if not void:
            if popover or tag == "dialog" or tag in NEVER_SEEN:
                self.unseen.append(len(self.open))
            self._push(name, apart)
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
        name = "h" if len(tag) == 2 and tag[0] == "h" and tag[1] in "123456" else tag
        place = self._place(name)
        if tag == "form":
            form, self.form = self.form, False
            if not form:
                return False
        if place < 0:
            return False
        _, special, boundary, _ = self.open[-1]
        if tag == "table" or tag in PARTS:
            return place >= self._place("table") and self._pop(place)
        if name in SCOPED:
            barrier = boundary
        elif tag == "p":
            barrier = max(boundary, self._place("button"))
        else:
            barrier = special
        if place < barrier:
            if tag not in FORMATTING or place < boundary:
                return False
            self._forget(name, place)  # a browser ends it in each block, and the blocks stay
            return self._pop(special + 1)
        if tag == "form":
            closed = self._pop_implied(IMPLIED)
            if place < len(self.open) - 1:  # its open elements stay in it
                self._forget(tag, place)
                return closed
        return self._pop(place)
