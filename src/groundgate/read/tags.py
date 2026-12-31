"""The tags of an HTML page for a browser that runs scripts, and whether they are certain. The
reader reads the tags in a ``noscript``, and ``tokens.py`` does not know the elements around a tag.
So the signs of a page (#962) and the spaces around its elements (#970) compare the two lists."""

from __future__ import annotations

import hashlib
import re

from .signs import FOREIGN, struck
from .tokens import RAW, SPACE, tag_at

_COMMENT_END = re.compile(r"--!?>")
_TAG = re.compile(r"</?[A-Za-z]")
# After the start tag of one of these, each character up to its end tag is text.
_TEXT_END = {
    name: re.compile(rf"</{name}(?=[{SPACE}/>])", re.I | re.A) for name in (*RAW, "noscript")
}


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


def unsure(source: str, parsed: Tags) -> bool:
    """Whether ``parsed``, the tags that the reader saw, can hide a struck element: the page
    has one, and the tags are different or depend on the ``svg`` or ``math`` around them."""
    tags, certain = _read(source)
    return tags.struck and not (certain and tags.same(parsed))


def differ(source: str, parsed: Tags) -> bool:
    """Whether a browser can read tags that are not ``parsed``, the tags of the reader."""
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
            read = tag_at(source, at + 1 + is_end)
            if read is None:
                break
            tag, attrs, at, slash = read
            first = dict(reversed(attrs))  # a browser takes the first of two equal attributes
            tags.add(tag, None if is_end else list(first.items()))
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
