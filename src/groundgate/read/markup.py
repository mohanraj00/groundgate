"""HTML and XML to text with the standard library. Block elements become line breaks.

HTML goes through ``html.parser``; XML (including HL7 SPL, the format of FDA drug labels on
DailyMed) goes through ``xml.etree``, so CDATA, namespaces and markup inside ``<title>`` behave
the same on every Python version.

- Superscripts and subscripts are marked ``^`` and ``_``: ``10<sup>9</sup>`` reads ``10^9``,
  never ``109``. The exponent, the index and the fraction of MathML get the signs ``^``, ``_``
  and ``/``.
- An HTML cell with no end tag ends at the next cell of its row, as in a browser, so a tab is
  between the two.
- HTML elements hidden with the ``hidden`` attribute or an inline ``display:none`` or
  ``visibility:hidden`` style are dropped: text a reader cannot see is not evidence. Stylesheets
  are not evaluated. A hidden cell, row or row group can keep its place in the grid, so its
  table, and each table that holds it, gives no rows and no cells.

An XML file has no list of its elements. So the reader puts a space between two values at the edge
of an element that it does not know (``_joins``).

The input is untrusted. HTML with more than MAX_HIDDEN open elements inside a hidden element is
refused. XML with a DOCTYPE is refused, so no entity is declared or loaded, and XML deeper than
MAX_XML_DEPTH elements is refused. Each refusal is a ``ReadError`` with no file name; the caller
adds the name.

``html_nodes`` and ``xml_nodes`` also give the nodes of the document model (``document.py``).
They use the same writer, so the text is the text of ``html_text`` and ``xml_text``.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any, NoReturn

from .nesting import FORMATTING, FORMULA, MATH, TOKENS, Attrs, Math, Nesting, plain
from .nodes import MAX_SPAN, Kept, Raw, Tracker, nfc_map, span_number
from .signs import MAX_SIGNS, RAW, Sign, Signs, limit, place
from .tags import Tags, differ, unsure

SKIP = {"script", "style", "noscript", "template"}
HEAD = {"head", "title", "meta", "link", "style", "script", "base", "noscript", "template"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
        "track", "wbr"}  # fmt: skip
PARAGRAPH = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "dl", "blockquote", "pre",
    "section", "article", "header", "footer", "nav", "aside", "main", "figure", "hr",
    "title", "paragraph", "caption", "list",
}  # fmt: skip
LINE = {"div", "li", "tr", "dt", "dd", "br", "figcaption", "address", "item", "thead", "tbody"}
CELL = {"td", "th"}
SCRIPTS = {"sup": "^", "sub": "_"}
GPO_TYPES = {"51": "sup", "52": "sub"}  # the ``T`` of an ``E`` in XML of the US GPO
# The XML elements that do not divide a word or a number: the names for a format, a link or a place
# in the text, and the parts of a formula. An element with another name can be a value of its own.
XML_INLINE = {
    "ac", "anchor", "bold", "content", "del", "emph", "emphasis", "hi", "ins", "italic", "linkhtml",
    "mark", "monospace", "overline", "phrase", "roman", "sc", "span", "sub", "sup", "target",
    "underline",
    "maction", "math", "menclose", "mi", "mn", "mo", "mpadded", "mrow", "ms", "msqrt", "mstyle",
    "mtext", "semantics", "tspan", *MATH,
} | {name for name in FORMATTING if len(name) > 1 and name != "code"}  # fmt: skip
# The writer already divides the text at these.
XML_JOINS = XML_INLINE | PARAGRAPH | LINE | CELL
XHTML = "{http://www.w3.org/1999/xhtml}"
PAGE, HIDDEN, SHOWN = "page", "hidden", "shown"
WORD = re.compile(r"\{[^}]*/(?:wordprocessingml|word)/")  # Word can divide a number into two runs
# The end of one value and the start of the next one.
_VALUE_END = re.compile(r"[^\W_][.,]?$")
_VALUE_START = re.compile(r"[^\W_]|[-.,+\u2212$\u20ac\xa3\xa5]{1,2}\d")
_WS = re.compile(r"\s+")
_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)
MAX_HIDDEN = 2**16  # open elements inside a hidden HTML element
MAX_XML_DEPTH = 512  # the same limit as the XML of a DOCX or XLSX file (office.py)


def _refuse(message: str) -> NoReturn:
    from . import ReadError  # read/__init__.py imports this module

    raise ReadError(message)


class _Writer:
    """Collects text runs and block breaks, collapsing whitespace as a browser does."""

    def __init__(self, xml: bool = False) -> None:
        self.xml = xml  # an edge gives a space only between two values
        self.out: list[str] = []
        self.size = 0  # the length of the text in ``out``, for the nodes of a document
        self.pending = 0  # newlines owed before the next text
        self.cell_gap = False
        self.after_script = False
        self.after_mark = False  # the last text is a sign of MathML
        self.apart = False  # an element of ``nesting.APART`` starts or ends before the next text
        self.gaps = False  # whether such an element gave a space

    def start(self, tag: str) -> None:
        if tag in PARAGRAPH:
            self.block(2)
        elif tag in LINE:
            self.block(1)
        elif tag in CELL and self.cell_gap:
            self.out.append("\t")
            self.size += 1
            self.cell_gap = False
        elif tag in SCRIPTS:
            self.text(SCRIPTS[tag], raw=True)

    def end(self, tag: str) -> None:
        if tag in PARAGRAPH:
            self.block(2)
        elif tag in LINE:
            self.block(1)
        elif tag in CELL:
            self.cell_gap = True
        elif tag in SCRIPTS:
            self.after_script = True

    def mark(self, sign: str) -> None:
        """A sign between two parts of a formula."""
        if not sign.strip() and (self.pending or not self.out):
            return
        self.text(sign, raw=True)
        self.after_mark = True

    def edge(self, fraction: bool, scripted: bool) -> None:
        """The next text is after a formula, or it is a fraction, which is not a part of the number
        before it: 3 1/2."""
        last = self.out[-1][-1:] if self.out and not self.pending else ""
        digit = fraction and last.isdigit()
        self.after_script = self.after_script or digit or (scripted and bool(last))

    def block(self, newlines: int) -> None:
        if self.out:
            self.pending = max(self.pending, newlines)
        self.cell_gap = False

    def text(self, data: str, pre: bool = False, raw: bool = False) -> None:
        if self.cell_gap and not data.strip():
            return
        if not (pre or raw):
            data = _WS.sub(" ", data)
            at_line_start = not self.out or self.pending or self.out[-1].endswith(("\n", "\t"))
            if at_line_start or self.out[-1].endswith(" "):
                data = data.lstrip(" ")
        if self.after_mark and not raw:
            data = data.lstrip()
        if not data:
            return
        self.after_mark = False
        if self.apart and data.strip():
            self.apart = False
            data = self._gap(data) + data
        if self.after_script and data[0].isdigit():
            data = " " + data  # "10<sup>9</sup>5" must not read as "10^95"
        self.after_script = False
        if self.pending:
            self.out.append("\n" * self.pending)
            self.size += self.pending
            self.pending = 0
        self.out.append(data)
        self.size += len(data)

    def _gap(self, data: str) -> str:
        """The spaces that keep ``data`` apart from the text before it. Two digits get two
        spaces, because one space can group the digits of a number (SPEC §4.1)."""
        before = "".join(part[-2:] for part in self.out[-2:])
        if not before or self.pending or before.endswith(("\n", "\t")):
            return ""
        last, first = before.rstrip()[-1:], data.lstrip()[0]
        if last in ("(", "\uff08") or first in (")", "\uff09"):
            return ""  # the brackets of an ``rp`` around an ``rt``
        if self.xml and not (
            _VALUE_END.search(before.rstrip()) and _VALUE_START.match(data.lstrip())
        ):
            return ""
        need = 2 if last.isdigit() and first.isdigit() else 1
        have = len(before) - len(before.rstrip()) + len(data) - len(data.lstrip())
        self.gaps = self.gaps or need > have
        return " " * (need - have)

    def result(self) -> str:
        lines = "".join(self.out).split("\n")
        return "\n".join(line.rstrip(" \t") for line in lines).strip("\n")


def _hidden(attrs: list[tuple[str, str | None]]) -> bool:
    for name, value in attrs:
        if name == "hidden" or (name == "style" and value and _HIDDEN_STYLE.search(value)):
            return True
    return False


class _HTML(HTMLParser):
    def __init__(self, nodes: bool = False, signs: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.w = _Writer()
        self.nodes = Tracker(lambda: self.w.size) if nodes else None
        self.signs = Signs(lambda: self.w.size) if signs else None
        self.tags = Tags()  # for the signs
        self.shown = Tags()  # the tags that a browser does not read as text
        self.skip = 0
        self.pre = 0
        self.cells = [False]  # for each open table, whether a cell is open in its row
        self.in_head = False
        self.nesting = Nesting()
        self.quiet = False  # the page can be hidden, so no element gives a space
        self.marks = False  # whether a formula got a sign or a space
        # A fraction starts, or a formula ends, before the next text.
        self.fraction = self.scripted = False
        self.dark = False  # whether a browser can hide the last text (``nesting.dark``)
        self.hide: list[str] = []  # open elements from the outermost hidden one inward
        self.hidden: dict[str, int] = {}  # the number of each tag in ``hide``

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._count(tag, attrs)
        if tag == "head":
            self.in_head = True
            return
        if self.in_head and tag not in HEAD:
            self.in_head = False  # </head> is optional in HTML
        if self.signs is not None and not (self.hide or self.in_head or self.skip or tag in SKIP):
            self.signs.start(tag, attrs, tag in CLOSES_P, _hidden(attrs), tag in VOID)
        elif self.signs is not None and self.skip and not self.hide and not self.signs.page:
            self.signs.skipped(tag, attrs)
        if self.hide or (_hidden(attrs) and tag not in VOID):
            if not self.hide and tag in GRID_TAGS and self.nodes is not None:
                self.nodes.drop_table()  # the hidden part can keep its place in the grid
            if tag not in VOID:
                if len(self.hide) >= MAX_HIDDEN:
                    _refuse(f"HTML with more than {MAX_HIDDEN} open elements in a hidden element "
                            "is not read")  # fmt: skip
                self.hide.append(tag)
                self.hidden[tag] = self.hidden.get(tag, 0) + 1
            self._edge(tag, True, attrs, seen=False)
            return
        if tag in SKIP:
            self.skip += 1
            if self.signs is not None and tag in ("template", "noscript"):
                self.signs.unread()
        elif tag == "pre":
            self.pre += 1
        if not self.in_head:
            if self.nodes is not None and not self.skip:
                _close_implied(self.nodes, tag)
            self._cell(tag, start=True)
        self._edge(tag, True, attrs)
        if not self.in_head:
            self.w.start(tag)
            if self.nodes is not None and not self.skip and tag in HTML_ROLES:
                _open_html(self.nodes, tag, attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._count(tag, attrs)
        if self.signs is not None and tag == "template":
            self.signs.page = True  # the reader takes its text, and a browser does not end it here
        if self.signs is not None and self.skip and not self.hide:
            self.signs.skipped(tag, attrs)
        if self.signs is not None and not (self.hide or self.in_head or self.skip or tag in SKIP):
            hidden = _hidden(attrs)
            self.signs.start(tag, attrs, tag in CLOSES_P, hidden, tag in VOID)
            # In HTML, the ``/`` does not end an element, so a struck place and a table stay open.
            # The reader reads the parts of a table as empty, so such a part has its end tag. The
            # ``/`` ends an ``svg``, a ``math`` and each element in one, also a struck one (#988).
            self.signs.odd = self.signs.odd or tag in RAW | {"title"}
            if self.nesting.ends(tag, attrs):
                if not hidden and tag not in VOID:
                    self.signs.close(tag)
            elif (
                tag in GRID_TAGS | {"svg", "math"}
                and not hidden
                and not self.signs.strikes(tag, attrs)
            ):
                self.signs.empty(tag)
        if self.hide or self.in_head or _hidden(attrs):
            if not self.hide and tag in GRID_TAGS and self.nodes is not None and _hidden(attrs):
                self.nodes.drop_table()
            self._edge(tag, True, attrs, seen=False, closed=True)
            return
        if self.nodes is not None and not self.skip and tag in HTML_ROLES:
            _close_implied(self.nodes, tag)
        self._edge(tag, True, attrs, closed=True)
        if tag in PARAGRAPH | LINE:
            self.w.start(tag)
        if (
            self.nodes is not None and not self.skip and tag in HTML_ROLES
        ):  # an XHTML <td/> is an empty cell
            _open_html(self.nodes, tag, attrs)
            self.nodes.close(tag)

    def handle_endtag(self, tag: str) -> None:
        self._count(tag, None)
        if tag == "head":
            self.in_head = False
            return
        if self.hide:
            if self.hidden.get(tag):  # close the innermost open ``tag`` and each element in it
                while True:
                    top = self.hide.pop()
                    self.hidden[top] -= 1
                    if top == tag:
                        break
            self._edge(tag, False, [])
            return
        if self.signs is not None and not (self.in_head or self.skip or tag in SKIP):
            self.signs.end(tag)
        elif self.signs is not None and self.skip:
            self.signs.skipped_end(tag)
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "pre":
            self.pre = max(0, self.pre - 1)
        if not self.in_head:
            if self.nodes is not None and not self.skip and tag in HTML_ROLES:
                self.nodes.close(tag)
            self._cell(tag, start=False)
        self._edge(tag, False, [])
        if not self.in_head:
            self.w.end(tag)

    def _count(self, tag: str, attrs: Attrs | None) -> None:
        if self.signs is not None:
            self.tags.add(tag, attrs)
        if not self.nesting.raw or (attrs is None and tag == self.nesting.raw):
            self.shown.add(tag, attrs)

    def _cell(self, tag: str, start: bool) -> None:
        """End the open cell of the row before the next cell, because ``</td>`` is optional in
        HTML. Without it, the texts of two cells join into one number (#967)."""
        if self.skip:
            return
        if tag == "table":
            if start:
                self.cells.append(False)
            elif len(self.cells) > 1:
                self.cells.pop()
        elif tag in CELL:
            if start and self.cells[-1]:
                self.w.end(tag)
            self.cells[-1] = start
        elif tag in ("tr", "thead", "tbody", "tfoot"):
            self.cells[-1] = False

    def _edge(
        self, tag: str, start: bool, attrs: Attrs, seen: bool = True, closed: bool = False
    ) -> None:
        near = self.nesting
        near.mark, near.fraction, near.scripted = "", False, False
        edge = near.start(tag, attrs, tag in VOID, seen, closed) if start else near.end(tag)
        self.w.apart = self.w.apart or (edge and not self.quiet)
        if self.skip or self.in_head or self.hide:
            return
        if self.quiet:
            return
        self.scripted = self.scripted or near.scripted
        if near.mark:
            self.w.mark(near.mark)
            self.marks, self.scripted = True, False
        self.fraction = self.fraction or near.fraction

    def handle_comment(self, data: str) -> None:
        self.nesting.inside(data)

    def handle_decl(self, decl: str) -> None:
        self.nesting.inside(decl)

    def handle_pi(self, data: str) -> None:
        self.nesting.inside(data)

    def unknown_decl(self, data: str) -> None:
        self.nesting.inside(data)

    def handle_data(self, data: str) -> None:
        if not self.in_head:
            self.nesting.text(data)
        if self.signs is not None and "<" in data:
            self.signs.unread()
        if not (self.skip or self.in_head or self.hide):
            if data.strip():
                # A text that a browser can hide gets no space, so its number is not alone.
                last, self.dark = self.dark, self.nesting.dark()
                self.w.apart = self.w.apart and not (last or self.dark)
                if (self.fraction or self.scripted) and not (last or self.dark):
                    self.w.edge(self.fraction, self.scripted)
                    self.marks = True
            elif self.nesting.between():
                return
            self.fraction = self.scripted = False
            self.w.text(data, pre=bool(self.pre))


def _parse_html(source: str, nodes: bool = False, signs: bool = False) -> _HTML:
    p = _HTML(nodes, signs)
    p.feed(source)
    p.close()
    p.nesting.finish()
    # If a browser reads different tags, the open elements are not known: give no space and no sign
    # of a formula. If the page can be hidden, give none too. If a browser can show a part of a
    # formula in a different form, that formula gives none.
    written = p.w.gaps or p.marks
    silent = written and differ(source, p.shown)
    quiet = silent or (written and p.nesting.restyled)
    if quiet or (written and p.nesting.doubts):
        doubts = p.nesting.doubts
        p = _HTML(nodes, signs)
        p.quiet, p.nesting.silent, p.nesting.skipped = quiet, silent, doubts
        p.feed(source)
        p.close()
    return p


def html_text(source: str) -> str:
    return _parse_html(source).w.result()


def html_nodes(source: str, signs: list[Sign] | None = None) -> tuple[str, list[Raw], Raw | None]:
    """The NFC text of ``html_text``, its nodes and the open table at a stop, if present. A list
    ``signs`` gets the signs of the page (``signs.py``) as code point spans of the text."""
    p = _parse_html(source, nodes=True, signs=signs is not None)
    assert p.nodes is not None
    raws = p.nodes.done()
    open_table = p.nodes.open_table_at_stop
    text, raws = _final(p.w, raws, open_table)
    if signs is not None and p.signs is not None:
        p.signs.page = p.signs.page or unsure(source, p.tags)
        found = place("".join(p.w.out), text, p.signs.done())
        limit(len(found), MAX_SIGNS, "signs")
        signs.extend(found)
    return text, raws, open_table


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _xml_tag(e: ET.Element) -> str:
    """The local name of an element. The raised and lowered signs of the US Government
    Publishing Office get the HTML names: ``SU``, and ``E`` with the type 51 or 52."""
    tag = _local(e.tag)
    if tag == "su":
        return "sup"
    if tag == "e":
        return GPO_TYPES.get(e.attrib.get("T", ""), tag)
    return tag


def _joins(e: ET.Element, tag: str, mixed: bool) -> bool:
    """Whether the text of an XML element joins the text beside it. A name of one letter, such as
    ``b``, is a format only if the element around it is ``mixed``: it has a text of its own."""
    if isinstance(e.tag, str) and WORD.match(e.tag):
        return True
    return tag in XML_JOINS or (mixed and tag in ("a", "b", "e", "i", "q", "s", "u"))


def _formulas(root: ET.Element) -> tuple[set[int], set[int]]:
    """The elements of MATH that a browser shows as such, with each element in them, and the
    elements of a ``semantics`` that it does not show, by ``id``."""
    whole: set[int] = set()
    unseen: set[int] = set()
    for e in reversed(list(root.iter())):  # each element comes before the one around it
        tag = _local(e.tag)
        if tag not in FORMULA:
            continue
        if tag == "semantics":
            unseen.update(map(id, e[1:]))
        parts = len(e) == len(MATH[tag]) + 1 if tag in MATH else tag != "semantics" or len(e) == 1
        inside = not len(e) if tag in TOKENS else not _mixed(e) and all(id(c) in whole for c in e)
        if parts and inside and plain(e.attrib.items()):
            whole.add(id(e))
    return whole, unseen


def _mixed(e: ET.Element) -> bool:
    return bool((e.text or "").strip()) or any((child.tail or "").strip() for child in e)


def xml_text(data: bytes) -> str:
    """Text of an XML document. Raises ``xml.etree.ElementTree.ParseError``, or ``ReadError``
    for a DOCTYPE or an element deeper than MAX_XML_DEPTH."""
    return _xml(data, None).result()


def xml_nodes(data: bytes) -> tuple[str, list[Raw], Raw | None]:
    """The NFC text of ``xml_text``, its nodes and the open table at a stop, if present. An
    SPL document (HL7 v3) gives headings from its section titles, and lists. Other XML gives
    paragraphs and the tables of the HTML names."""
    w = _Writer(xml=True)
    nodes = Tracker(lambda: w.size)
    _xml(data, nodes, w)
    raws = nodes.done()
    open_table = nodes.open_table_at_stop
    return (*_final(w, raws, open_table), open_table)


class _Builder(ET.TreeBuilder):
    """A tree builder that refuses a DOCTYPE and an element deeper than MAX_XML_DEPTH, while
    expat parses. The refusal of a DOCTYPE comes before expat reads its entity declarations."""

    def __init__(self) -> None:
        super().__init__()
        self.depth = 0

    def start(self, tag: Any, attrs: Any) -> ET.Element:
        self.depth += 1
        if self.depth > MAX_XML_DEPTH:
            _refuse(f"XML deeper than {MAX_XML_DEPTH} elements is not read")
        return super().start(tag, attrs)

    def end(self, tag: Any) -> ET.Element:
        self.depth -= 1
        return super().end(tag)

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        _refuse("XML with a DOCTYPE is not read")


def _parse_xml(data: bytes) -> ET.Element:
    parser = ET.XMLParser(target=_Builder())
    parser.feed(data)
    root: ET.Element = parser.close()
    return root


def _xml(data: bytes, nodes: Tracker | None, w: _Writer | None = None) -> _Writer:
    w = w or _Writer(xml=True)
    root = _parse_xml(data)
    spl = isinstance(root.tag, str) and root.tag.startswith("{" + SPL_NAMESPACE + "}")
    whole, unseen = _formulas(root)
    dark = fraction = scripted = False  # as in ``_HTML``
    # A walk with a stack, not with recursion: each frame is the element, its tag, its role,
    # the number of sections around it, its next children, whether it is mixed, whether it joins the
    # text beside it, its parts if it is a formula, and its site on a page: PAGE in a drawing or an
    # XHTML element, HIDDEN or SHOWN in a formula, or "".
    Frame = tuple[ET.Element, str, str | None, int, Any, bool, bool, "Math | None", str]

    def enter(
        e: ET.Element, sections: int, mixed: bool, around: Math | None, site: str
    ) -> Frame | None:
        nonlocal fraction, scripted
        tag = _xml_tag(e)
        if site == PAGE or tag == "svg" or (isinstance(e.tag, str) and e.tag.startswith(XHTML)):
            site = PAGE
        elif tag == "math":
            site = SHOWN if not site and plain(e.attrib.items()) else HIDDEN
        elif site == SHOWN:
            known = tag in FORMULA and id(e) not in unseen and plain(e.attrib.items())
            site = SHOWN if known else HIDDEN
        sign = around.part(tag) if around is not None else ""
        if tag in SKIP:
            return None
        if sign:
            w.mark(sign)
            scripted = False
        joins = site == PAGE or _joins(e, tag, mixed)
        w.apart = w.apart or not joins
        math = None
        if tag in MATH and id(e) in whole and site in ("", SHOWN):
            math = Math(tag, e.attrib.get("linethickness"))
            fraction = fraction or tag == "mfrac"
        w.start(tag)
        role = (SPL_ROLES if spl else XML_ROLES).get(tag) if nodes is not None else None
        if nodes is not None and role is not None:
            members: dict[str, object] = {}
            if role == "heading":
                members["level"] = min(max(sections, 1), 6)
            elif role == "cell":
                values, twice, clash = _xml_cell(e)
                if clash:
                    nodes.drop_table()
                members = _cell_members(
                    tag,
                    values.get("rowspan"),
                    values.get("colspan"),
                    values.get("scope"),
                    "headers" in values,
                    twice,
                )
            nodes.open(tag, role, "markup", members)
        if tag == "section":
            sections += 1
        text(e.text, tag, math, site)
        return e, tag, role, sections, iter(e), _mixed(e), joins, math, site

    def text(data: str | None, tag: str, around: Math | None, site: str) -> None:
        """A text in the element ``tag``, but not the whitespace between two parts of a formula."""
        nonlocal dark, fraction, scripted
        if not data or (around is not None and not data.strip()):
            return
        if data.strip():
            last, dark = dark, bool(site) and (site != SHOWN or tag not in TOKENS)
            w.apart = w.apart and not (last or dark)
            if not (last or dark):
                w.edge(fraction, scripted)
        fraction = scripted = False
        w.text(data)

    first = enter(root, 0, False, None, "")
    stack = [first] if first is not None else []
    while stack:
        e, tag, role, sections, children, mixed, joins, math, site = stack[-1]
        child = next(children, None)
        if child is not None:
            frame = enter(child, sections, mixed, math, site)
            if frame is not None:
                stack.append(frame)
            else:
                text(child.tail, tag, math, site)
            continue
        stack.pop()
        if nodes is not None and role is not None:
            nodes.close(tag)
        w.end(tag)
        w.apart = w.apart or not joins
        scripted = scripted or math is not None
        if stack:
            text(e.tail, stack[-1][1], stack[-1][7], stack[-1][8])
    return w


def _xml_cell(e: ET.Element) -> tuple[dict[str, str], bool, bool]:
    """The table attributes of an XML cell by their names in small letters, as the reader takes
    the name of the element (#966). Then whether the cell has two forms of one name, such as
    ``colspan`` and ``COLSPAN``, and whether two forms give two spans. Then the places of the
    cells after it are not known."""
    values: dict[str, str] = {}
    twice = clash = False
    for name, value in e.attrib.items():
        name = name.lower()
        if name not in _CELL_ATTRIBUTES:
            continue
        if name in values:
            twice = True
            clash = clash or (name.endswith("span") and values[name] != value)
        values.setdefault(name, value)
    return values, twice, clash


SPL_NAMESPACE = "urn:hl7-org:v3"
TABLE_ROLES = {"table": "table", "tr": "row", "td": "cell", "th": "cell"}
HTML_BLOCKS = {
    "p", "pre", "blockquote", "div", "dl", "dt", "dd", "figcaption", "address", "section",
    "article", "header", "footer", "nav", "aside", "main", "figure", "caption",
}  # fmt: skip
HTML_ROLES = {
    **{f"h{n}": "heading" for n in range(1, 7)},
    **dict.fromkeys(HTML_BLOCKS, "block"),
    "ul": "list", "ol": "list", "li": "item",
    **TABLE_ROLES,
}  # fmt: skip
SPL_ROLES = {"title": "heading", "paragraph": "block", "list": "list", "item": "item",
             **TABLE_ROLES}  # fmt: skip
XML_ROLES = {
    **dict.fromkeys((PARAGRAPH | LINE) - {"table", "tr", "thead", "tbody", "br", "hr"}, "block"),
    **TABLE_ROLES,
}
# An HTML start tag of these closes an open ``p`` (the HTML parsing rules, in button scope).
CLOSES_P = HTML_BLOCKS - {"caption"} | {
    "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "table", "hr", "form", "fieldset",
    "details", "dialog", "hgroup", "menu",
}  # fmt: skip
# A hidden element of these can keep its place in the grid (``visibility:hidden``), so the
# reader cannot place the cells after it.
GRID_TAGS = {"td", "th", "tr", "thead", "tbody", "tfoot"}
P_SCOPE = {"table", "td", "th", "caption", "html", "button", "object", "template"}
HEADINGS = {f"h{n}" for n in range(1, 7)}


def _cell_members(
    tag: str,
    rowspan: str | None,
    colspan: str | None,
    scope: str | None,
    headers: bool,
    twice: bool = False,
) -> dict[str, object]:
    """The members of a cell. The document keeps no ``scope`` and no ``headers``, so a cell gets
    a null header when they can put it under other headers than its column: a ``scope`` other
    than ``row`` or ``col``, any ``headers`` attribute, or a table attribute that the tag gives
    twice. A ``th`` with ``scope="row"`` or ``scope="col"`` gets its header from its row.
    ``rowspan="0"`` spans the rest of the row group, so it counts as the largest span."""
    header: bool | None = tag == "th"
    if (scope or "").strip().lower() not in ("", "col") or headers or twice:
        header = None
    rows = span_number(rowspan)
    zero = (rowspan or "").strip()
    if zero and zero.isascii() and zero.isdigit() and not zero.strip("0"):
        rows = MAX_SPAN
    members: dict[str, object] = {"rows": rows, "columns": span_number(colspan), "header": header}
    named = (scope or "").strip().lower()
    if tag == "th" and named in ("row", "col") and headers is False and not twice:
        members["scope"] = named  # ``Tracker.done`` sets the header from the row
    return members


def _close_implied(nodes: Tracker, tag: str) -> None:
    """Close the elements that an HTML start tag ends without an end tag, such as an open
    ``li`` before the next ``li``."""
    if tag in CLOSES_P:
        nodes.close_any({"p"}, P_SCOPE)
    if tag in HEADINGS and nodes.stack and nodes.stack[-1][0] in HEADINGS:
        nodes.close(nodes.stack[-1][0])
    if tag == "li":
        nodes.close_any({"li"}, {"ul", "ol", "table"})
    elif tag in ("td", "th"):
        nodes.close_any({"td", "th"}, {"tr", "table"})
    elif tag in ("tr", "thead", "tbody", "tfoot"):
        nodes.close_any({"tr"}, {"table"})


_CELL_ATTRIBUTES = frozenset({"rowspan", "colspan", "scope", "headers"})


def _open_html(nodes: Tracker, tag: str, attrs: list[tuple[str, str | None]]) -> None:
    role = HTML_ROLES[tag]
    members: dict[str, object] = {}
    if role == "heading":
        members["level"] = int(tag[1])
    elif role == "cell":
        values: dict[str, str | None] = {}
        for name, value in attrs:
            values.setdefault(name, value)  # HTML keeps the first of two equal attributes
        names = [name for name, _ in attrs if name in _CELL_ATTRIBUTES]
        members = _cell_members(
            tag,
            values.get("rowspan"),
            values.get("colspan"),
            values.get("scope"),
            "headers" in values,
            len(names) != len(set(names)),
        )
    nodes.open(tag, role, "markup", members)


def _final(w: _Writer, raws: list[Raw], open_table: Raw | None = None) -> tuple[str, list[Raw]]:
    """Give the NFC text and node offsets in code points. If a composition crosses an offset,
    keep only the open table at a stop, if present."""
    import unicodedata

    raw = "".join(w.out)
    kept = Kept(raw)
    text = w.result()
    final = unicodedata.normalize("NFC", text)
    if kept.size != len(text):  # pragma: no cover - Kept follows _Writer.result
        return final, []
    closed = [r for r in raws if r.end >= 0]
    moved = nfc_map(text, [kept(p) for r in closed for p in (r.start, r.end)])
    if moved is None:
        if open_table is None:
            return final, []
        # The writer starts a table on a new line, so its start survives NFC. If the offset
        # cannot be mapped, include the whole text in the unknown span.
        moved = nfc_map(text, [kept(open_table.start)])
        open_table.start = moved[kept(open_table.start)] if moved is not None else 0
        open_table.end = len(final)
        open_table.parent = None
        return final, [open_table]
    for r in closed:
        r.start, r.end = moved[kept(r.start)], moved[kept(r.end)]
    return final, raws
