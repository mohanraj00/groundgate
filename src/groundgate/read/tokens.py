"""Cut an HTML page into tags, comments and text by the tokenizer rules of the HTML standard.

``html.parser`` of Python changes with its patch version: 3.11.9 and 3.11.18 give two texts for one
damaged page, and the work of the older one is quadratic. A text of a page must not depend on the
machine, so the reader does not use it (#999)."""

from __future__ import annotations

import html
import re
from html.entities import html5

SPACE = "\t\n\f\r "
_TAG = re.compile(r"</?[A-Za-z]")
_NAME = re.compile(rf"[^{SPACE}/>]*")
_GAP = re.compile(rf"[{SPACE}/]*")
_ATTRIBUTE = re.compile(rf"=?[^{SPACE}/>=]*")
_EQUALS = re.compile(rf"[{SPACE}]*=[{SPACE}]*")
_BARE = re.compile(rf"[^{SPACE}>]*")
_COMMENT_END = re.compile(r"--!?>")
_COMMENT_CUT = re.compile(r"(?:--!|--|-)\Z")
_REFERENCE = re.compile(r"&(?:#[0-9]+|#[xX][0-9a-fA-F]+|([a-zA-Z][a-zA-Z0-9]*))[;=]?")
_LONG_NUMBER = re.compile(r"&#([0-9]{20,})(;?)")
_UPPER = re.compile("[A-Z]+")  # the standard folds only these
# After the start tag of one of these, each character up to its end tag is text. A character
# reference counts only in the last two.
RAW = ("iframe", "noembed", "noframes", "script", "style", "xmp", "textarea", "title")
_END = {tag: re.compile(rf"</{tag}(?=[{SPACE}/>])", re.I | re.A) for tag in (*RAW, "noscript")}
_SCRIPT = re.compile(rf"<!--(?:-*>)?|-->|</?script(?=[{SPACE}/>])", re.I | re.A)

Attribute = tuple[str, "str | None"]


def lower(name: str) -> str:
    return _UPPER.sub(lambda m: m[0].lower(), name)


def text_end(source: str, at: int, tag: str) -> int:
    """Where the text of an element of RAW, or of a ``noscript``, ends if it starts at ``at``."""
    if tag != "script":
        end = _END[tag].search(source, at)
        return end.start() if end else len(source)
    comment = inner = False  # in a comment of a script, a ``<script>`` has its own end tag
    for m in _SCRIPT.finditer(source, at):
        if m[0] == "<!--":
            comment = True
        elif m[0][-1] == ">":  # the end of a comment, also of ``<!-->``
            comment = inner = False
        elif m[0][1] != "/":
            inner = comment
        elif not inner:
            return m.start()
        else:
            inner = False
    return len(source)


def _text(text: str) -> str:
    """The text with its character references as characters. Python refuses a number with more than
    4,300 digits, and a browser shows U+FFFD for it."""

    def short(m: re.Match[str]) -> str:
        digits = m[1].lstrip("0") or "0"
        return "\ufffd" if len(digits) > 7 else f"&#{digits}{m[2]}"

    return html.unescape(_LONG_NUMBER.sub(short, text))


def _value(text: str) -> str:
    """The value of an attribute. A name such as ``&copy`` before a ``=`` is no reference."""

    def one(m: re.Match[str]) -> str:
        known = m[1] is None or (m[0][-1] != "=" and m[0][1:] in html5)
        return _text(m[0]) if known else m[0]

    return _REFERENCE.sub(one, text)


def tag_at(source: str, at: int) -> tuple[str, list[Attribute], int, bool] | None:
    """The tag whose name starts at ``at``: its name, its attributes, its end and whether a "/" ends
    it. None if the page ends in the tag, so a browser drops it."""
    name = _NAME.match(source, at)
    assert name is not None
    at = name.end()
    found: list[Attribute] = []
    while True:
        gap = _GAP.match(source, at)
        assert gap is not None
        at = gap.end()
        if at == len(source):
            return None
        if source[at] == ">":
            return lower(name[0]), found, at + 1, gap[0].endswith("/")
        attribute = _ATTRIBUTE.match(source, at)
        assert attribute is not None
        at = attribute.end()
        value: str | None = None
        if equals := _EQUALS.match(source, at):
            at = equals.end()
            quote = source[at : at + 1]
            if quote and quote in "\"'":
                end = source.find(quote, at + 1)
                if end < 0:
                    return None
                value, at = source[at + 1 : end], end + 1
            else:
                bare = _BARE.match(source, at)
                assert bare is not None
                value, at = bare[0], bare.end()
        found.append((lower(attribute[0]), value and _value(value)))


class Tokenizer:
    """``feed`` takes the full page and calls a method for each part of it, in order."""

    def handle_starttag(self, tag: str, attrs: list[Attribute]) -> None:
        raise NotImplementedError

    def handle_startendtag(self, tag: str, attrs: list[Attribute]) -> None:
        raise NotImplementedError

    def handle_endtag(self, tag: str) -> None:
        raise NotImplementedError

    def handle_data(self, data: str) -> None:
        raise NotImplementedError

    def handle_comment(self, data: str) -> None:
        """Also for a declaration, a processing instruction and a CDATA section."""
        raise NotImplementedError

    def feed(self, source: str) -> None:
        at, size = 0, len(source)
        while at < size:
            start = source.find("<", at)
            start = size if start < 0 else start
            if at < start:
                self.handle_data(_text(source[at:start]))
            at = self._markup(source, start) if start < size else size

    def _markup(self, source: str, at: int) -> int:
        """Read the part that starts with the "<" at ``at``, and return its end."""
        if not _TAG.match(source, at):
            return self._other(source, at)
        is_end = source[at + 1] == "/"
        read = tag_at(source, at + 1 + is_end)
        if read is None:
            return len(source)
        tag, attrs, at, slash = read
        if is_end:
            self.handle_endtag(tag)
        elif slash:
            self.handle_startendtag(tag, attrs)
        else:
            self.handle_starttag(tag, attrs)
            if tag in RAW or tag == "plaintext":
                end = text_end(source, at, tag) if tag in RAW else len(source)
                text = source[at:end]
                if text:
                    self.handle_data(_text(text) if tag in RAW[-2:] else text)
                at += len(text)
        return at

    def _other(self, source: str, at: int) -> int:
        """A comment, a declaration or a "<" that is text. A CDATA section is one comment (#1001)."""
        size = len(source)
        if source.startswith("<!--", at):
            at += 4
            if source.startswith((">", "->"), at):
                self.handle_comment("")
                return source.index(">", at) + 1
            end = _COMMENT_END.search(source, at)
            self.handle_comment(
                source[at : end.start()] if end else _COMMENT_CUT.sub("", source[at:])
            )
            return end.end() if end else size
        if not source.startswith(("<!", "<?", "</"), at):
            self.handle_data("<")
            return at + 1
        if source.startswith("</>", at):
            return at + 3
        if at + 2 == size and source.startswith("</", at):
            self.handle_data("</")
            return size
        close = "]]>" if source.startswith("<![CDATA[", at) else ">"
        end_at = source.find(close, at + 2)
        first = at + (1 if source[at + 1] == "?" else 2)
        self.handle_comment(source[first : end_at if end_at >= 0 else size])
        return end_at + len(close) if end_at >= 0 else size
