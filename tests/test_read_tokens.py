"""The tokenizer of the HTML reader. The text of a page must not depend on the patch version of
Python, as it did with ``html.parser`` (#999)."""

from __future__ import annotations

import ast
import hashlib
import random
from pathlib import Path
from time import process_time

import pytest

import groundgate
from groundgate.read import ReadError
from groundgate.read.markup import html_text
from groundgate.read.tokens import Attribute, Tokenizer


class _Parts(Tokenizer):
    def __init__(self) -> None:
        self.parts: list[tuple[object, ...]] = []

    def handle_starttag(self, tag: str, attrs: list[Attribute]) -> None:
        self.parts.append(("start", tag, *attrs))

    def handle_startendtag(self, tag: str, attrs: list[Attribute]) -> None:
        self.parts.append(("empty", tag, *attrs))

    def handle_endtag(self, tag: str) -> None:
        self.parts.append(("end", tag))

    def handle_data(self, data: str) -> None:
        self.parts.append(("text", data))

    def handle_comment(self, data: str) -> None:
        self.parts.append(("comment", data))


def _parts(page: str) -> list[tuple[object, ...]]:
    tokens = _Parts()
    tokens.feed(page)
    return tokens.parts


# Written by hand from the tokenizer rules of the HTML standard. The CDATA section is not (#1001).
@pytest.mark.parametrize(
    ("page", "parts"),
    [
        ("a &lt; b &amp;", [("text", "a < b &")]),
        ("<P Class=X id='1' b>", [("start", "p", ("class", "X"), ("id", "1"), ("b", None))]),
        ("<a b=1 b=2/>", [("start", "a", ("b", "1"), ("b", "2/"))]),
        ("<a b='>'/>", [("empty", "a", ("b", ">"))]),
        ("<a =b c= >", [("start", "a", ("=b", None), ("c", ""))]),
        ("<a b='&lt;&copy=1&copy;&#49;'>", [("start", "a", ("b", "<&copy=1©1"))]),
        ("</b x='>'>1", [("end", "b"), ("text", "1")]),
        ("1</>2", [("text", "1"), ("text", "2")]),
        ("1</ x>2", [("text", "1"), ("comment", " x"), ("text", "2")]),
        ("1</", [("text", "1"), ("text", "</")]),
        ("1 < 2", [("text", "1 "), ("text", "<"), ("text", " 2")]),
        # A page that ends in a tag has no such tag.
        ("1<b", [("text", "1")]),
        ("1<b a='>2", [("text", "1")]),
        ("<!-->1<!--->2", [("comment", ""), ("text", "1"), ("comment", ""), ("text", "2")]),
        ("<!-- a --!>1<!-- b -->", [("comment", " a "), ("text", "1"), ("comment", " b ")]),
        ("<!-- a --> --><!-- b --", [("comment", " a "), ("text", " -->"), ("comment", " b ")]),
        ("<!DOCTYPE html>1<?x?>2", [
            ("comment", "DOCTYPE html"), ("text", "1"), ("comment", "?x?"), ("text", "2")]),
        ("<![CDATA[ > ]]>1", [("comment", "[CDATA[ > "), ("text", "1")]),
        # The text of these elements has no tag in it.
        ("<iframe><b>1</b></iframe>2", [
            ("start", "iframe"), ("text", "<b>1</b>"), ("end", "iframe"), ("text", "2")]),
        ("<title>&lt;<b></TITLE >", [("start", "title"), ("text", "<<b>"), ("end", "title")]),
        ("<style>&lt;</styles></style>", [
            ("start", "style"), ("text", "&lt;</styles>"), ("end", "style")]),
        ("<script><!--</script>1", [
            ("start", "script"), ("text", "<!--"), ("end", "script"), ("text", "1")]),
        # In a comment of a script, an inner script has its own end tag.
        ("<script><!--<script></script>1</script>2", [
            ("start", "script"), ("text", "<!--<script></script>1"), ("end", "script"),
            ("text", "2")]),
        ("<script><!--<script>--></script>2", [
            ("start", "script"), ("text", "<!--<script>-->"), ("end", "script"), ("text", "2")]),
        ("<script><!--><script></script>2", [
            ("start", "script"), ("text", "<!--><script>"), ("end", "script"), ("text", "2")]),
        ("<script><!--<script></script>1", [
            ("start", "script"), ("text", "<!--<script></script>1")]),
        ("<xmp></xmp>", [("start", "xmp"), ("end", "xmp")]),
        ("<textarea>1</p>", [("start", "textarea"), ("text", "1</p>")]),
        ("<plaintext>1</plaintext>", [("start", "plaintext"), ("text", "1</plaintext>")]),
    ],
)  # fmt: skip
def test_the_parts_of_a_page_are_those_of_the_standard(
    page: str, parts: list[tuple[object, ...]]
) -> None:
    assert _parts(page) == parts


PIECES = [
    '<', '</', '>', '/>', '/', '=', "'", '"', '--', '<!--', '-->', '--!>', '<!-->', '<!--->',
    '', '<!', '<?', '<![CDATA[', ']]>', '&amp;', '&#49;', '&#x31', '&#', '&', '&copy',
    '&copy=1', ';', 'a', 'x=y', "a='1'", 'b="2"', '10', '12', '<p>', '</p>', '<b>', '</b>',
    '<b/>', '<b', "a='", '<td>', '<tr>', '<button>', '</button>', '<option>', '<textarea>',
    '</textarea>', '<title>', '</title>', '<script>', '</script>', '<style>', '</style>',
    '<iframe>', '</iframe>', '<noscript>', '</noscript>', '<xmp>', '</xmp/>', '<s>', '</s>',
    '<sup>', '</sup>', '<!doctype>', '<svg/>',
]  # fmt: skip


def test_each_python_gives_the_same_text() -> None:
    """One digest for each Python in CI. If a change of the reader gives a new digest, compare the
    texts with the reader before, and then change the digest."""
    r = random.Random(991)
    digest = hashlib.sha256()
    for _ in range(4000):
        page = "".join(
            PIECES[int(r.random() * len(PIECES))] for _ in range(1 + int(r.random() * 14))
        )
        try:
            text = html_text(page)
        except ReadError as e:
            text = str(e)
        digest.update(text.encode() + b"\0")
    assert digest.hexdigest() == "ea7e689a2fdb4af85cce54210ac8d10e04f385c95d2ebbdc602a39d6c678bb35"


def test_no_module_uses_the_html_parser_of_python() -> None:
    root = Path(groundgate.__file__).parent
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import | ast.ImportFrom):
                names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
                assert "html.parser" not in names, path


def test_a_character_reference_has_no_limit_of_digits() -> None:
    """``int`` refuses more than 4,300 digits, and then the reader stopped with a ``ValueError``."""
    assert html_text("10 &#" + "9" * 5000 + "; 12") == "10 \ufffd 12"
    assert html_text("10 &#" + "0" * 5000 + "49; 12") == "10 1 12"


# For each state of the tokenizer: the start of the page, and the piece that repeats.
@pytest.mark.parametrize(
    ("start", "piece"),
    [
        ("", "a "), ("", "<"), ("", "<1"), ("", "&"), ("", "&#"), ("", "&#1"), ("&#", "1"),
        ("", "&copy"), ("&", "a"), ("", "<a>"), ("", "<a"), ("<", "a"), ("", "</a>"), ("", "</a"),
        ("", "</"), ("", "</>"), ("", "</ >"), ("", "<!>"), ("", "<!"), ("", "<?>"), ("", "<?"),
        ("", "<!---->"), ("", "<!-->"), ("", "<!--"), ("", "<!---"), ("<!--", "-"), ("<!--", "--!"),
        ("", "<![CDATA[]]>"), ("", "<![CDATA["), ("<![CDATA[", "]]"), ("", "<!doctype x>"),
        ("", "<a b>"), ("", "<a b"), ("<a ", "/ "), ("<a ", "= "), ("<a ", "b "), ("", '<a b="'),
        ("", '<a b=""'), ("", "<a b='"), ("", "<a b=c"), ("", "<a b='&amp;&#1;'>"),
        ("", "<a b='&"), ("", "<a/"), ("", "<p a='x' "), ("", "<title>&amp;</title>"),
        ("", "<title>&"), ("", "<textarea><"), ("", "<style><</style>"), ("<style>", "</style"),
        ("", "<script></script>"), ("", "<script>"), ("<script>", "</script"),
        ("", "<script><!--</script>"), ("<script>", "<!--<script></script>"),
        ("<script>", "<!-->"), ("<script><!--", "-"), ("", "<plaintext>"),
    ],
)  # fmt: skip
def test_the_work_is_linear(start: str, piece: str) -> None:
    def cost(n: int) -> float:
        page = start + piece * n
        begin = process_time()
        _parts(page)
        return process_time() - begin

    cost(100)
    small, large = cost(4_000), cost(64_000)
    assert large < 64 * max(small, 0.002)  # quadratic work takes 256 times
