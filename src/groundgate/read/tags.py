"""The tags of an HTML page by the tokenizer rules of the HTML standard. ``html.parser`` cuts some
pages into different tags, and its rules change with the Python version. So the signs of a page
(#962) and the spaces around its elements (#970) compare the two lists of tags."""

from __future__ import annotations

import hashlib
import html
import re

from .signs import FOREIGN, struck

_SPACE = "\t\n\f\r "
_TAG = re.compile(r"</?[A-Za-z]")
_NAME = re.compile(rf"[^{_SPACE}/>]*")
_GAP = re.compile(rf"[{_SPACE}/]*")
_ATTRIBUTE = re.compile(rf"=?[^{_SPACE}/>=]*")
_EQUALS = re.compile(rf"[{_SPACE}]*=[{_SPACE}]*")
_BARE = re.compile(rf"[^{_SPACE}>]*")
_COMMENT_END = re.compile(r"--!?>")
_UPPER = re.compile("[A-Z]+")  # the standard folds only these
# After the start tag of one of these, each character up to its end tag is text.
_TEXT_END = {
    name: re.compile(rf"</{name}(?=[{_SPACE}/>])", re.I | re.A)
    for name in ("iframe", "noembed", "noframes", "noscript", "script", "style", "textarea",
                 "title", "xmp")
}  # fmt: skip


class Tags:
    """A digest of a list of tags. The tags in a ``noscript`` do not count, because a browser that
    runs scripts reads them as text."""

    def __init__(self) -> None:
        self.digest = hashlib.blake2b()
        self.quiet = False
        self.struck = False

    def add(self, name: str, attrs: list[tuple[str, str | None]] | None) -> None:
        """A start tag, or an end tag if ``attrs`` is None."""
        if name == "noscript":
            self.quiet = attrs is not None
        elif self.quiet:
            return
        mark = attrs is not None and struck(name, attrs, True)
        self.struck = self.struck or mark
        kind = "/" if attrs is None else "!" if mark else ""
        self.digest.update(f"<{kind}{name}>".encode("utf-8", "surrogatepass"))

    def same(self, other: Tags) -> bool:
        return self.digest.digest() == other.digest.digest()


def _attributes(source: str, at: int) -> tuple[list[tuple[str, str | None]], int, bool] | None:
    """The attributes from ``at``, the end of the tag and whether a "/" ends it. None if the page
    ends in the tag."""
    found: dict[str, str | None] = {}
    while True:
        gap = _GAP.match(source, at)
        assert gap is not None
        at = gap.end()
        if at == len(source):
            return None
        if source[at] == ">":
            return list(found.items()), at + 1, gap[0].endswith("/")
        name = _ATTRIBUTE.match(source, at)
        assert name is not None
        at = name.end()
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
        found.setdefault(_lower(name[0]), value and html.unescape(value))


def _lower(name: str) -> str:
    return _UPPER.sub(lambda m: m[0].lower(), name)


def unsure(source: str, parsed: Tags) -> bool:
    """Whether ``parsed``, the tags that ``html.parser`` gave, can hide a struck element: the page
    has one, and the tags are different or depend on the ``svg`` or ``math`` around them."""
    tags, certain = _read(source)
    return tags.struck and not (certain and tags.same(parsed))


def differ(source: str, parsed: Tags) -> bool:
    """Whether a browser can read tags that are not ``parsed``, the tags of ``html.parser``."""
    tags, certain = _read(source)
    return not (certain and tags.same(parsed))


def _read(source: str) -> tuple[Tags, bool]:
    """The tags of a page by the rules of the standard, and whether they are certain."""
    tags, foreign, certain, at = Tags(), 0, True, 0
    while (at := source.find("<", at)) >= 0:
        if source.startswith("<!--", at):
            at += 4
            if source.startswith((">", "->"), at):
                at = source.index(">", at) + 1
                continue
            comment = _COMMENT_END.search(source, at)
            if comment is None:
                break
            at = comment.end()
        elif source.startswith(("<!", "<?"), at) or (
            source.startswith("</", at) and not _TAG.match(source, at)
        ):
            certain = certain and not (foreign and source.startswith("<![CDATA[", at))
            at = source.find(">", at + 2) + 1
            if at == 0:
                break
        elif _TAG.match(source, at):
            is_end = source[at + 1] == "/"
            name = _NAME.match(source, at + 1 + is_end)
            assert name is not None
            tag, rest = _lower(name[0]), _attributes(source, name.end())
            if rest is None:
                break
            attrs, at, slash = rest
            tags.add(tag, None if is_end else attrs)
            if tag in FOREIGN and not slash:
                foreign = max(0, foreign + (-1 if is_end else 1))
            if is_end:
                continue
            if tag == "plaintext":
                break
            if tag in _TEXT_END:
                end = _TEXT_END[tag].search(source, at)
                text = source[at : end.start() if end else len(source)]
                if (foreign and "<" in text) or (tag == "script" and "<!--" in text):
                    certain = certain and not (foreign or "<script" in text.lower())
                if end is None:
                    break
                at = end.start()
        else:
            at += 1
    return tags, certain
