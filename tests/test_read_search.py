"""The spaces of the HTML reader on random pages with a ``search`` in them (#993).

A space divides two numbers, so a wrong space can admit a number that a browser hides. These tests
compare each space with two readings of ``search`` and with the reader before #993.

They do not cover a page of the web, a stylesheet, an element that is not in TAGS, a difference
between browsers that is not about ``search``, and an error that the two readings and the old
reader share (#996). They also do not show that no space is missing.
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

import pytest

from groundgate.read import markup
from groundgate.read.markup import html_text
from groundgate.read.nesting import Nesting

TAGS = {
    "search": 4, "button": 3, "option": 2, "p": 2, "span": 2, "i": 2, "b": 1, "li": 1, "ul": 1,
    "rt": 1, "a": 1, "table": 1, "div": 1, "section": 1, "svg": 1, "x-y": 1, "select": 1,
}  # fmt: skip
PAGES = 6000
# The spaces that the reader of commit 33e902de gives on these pages. This is a record of the old
# reader, not of a correct reading. A change that adds a correct space on one of these pages needs a
# new record, and its PR shows each new place.
BEFORE = Path(__file__).parent / "fixtures" / "search-spaces-before-993.json"


def _pages() -> list[str]:
    """The same pages on each Python version: ``random()`` with a fixed seed does not change."""
    r = random.Random(993)
    tags = [tag for tag, times in TAGS.items() for _ in range(times)]

    def pick(values: list[str]) -> str:
        return values[int(r.random() * len(values))]

    pages = []
    for _ in range(PAGES):
        page, open_tags, number = "", [], 1000
        for _ in range(4 + int(r.random() * 8)):
            x = r.random()
            if x < 0.5:
                tag = pick(tags)
                page += f"<{tag} style='x'>" if r.random() < 0.3 else f"<{tag}>"
                open_tags.append(tag)
            elif open_tags and x < 0.75:
                page += f"</{open_tags.pop()}>"
            else:
                page += f"</{pick(tags)}>"
            if r.random() < 0.45:
                page += str(number)
                number += 1
        pages.append(page + str(number))
    return pages


def _spaces(page: str) -> set[int]:
    """The numbers with spaces after them, and no line, before the next number."""
    return {int(m.group(1)) for m in re.finditer(r"(\d{4}) +(?=\d)", html_text(page))}


def test_a_space_needs_both_readings_of_search(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = _pages()
    found = [_spaces(page) for page in pages]
    monkeypatch.setattr(markup, "Nesting", lambda search: Nesting(search=True))
    standard = [_spaces(page) for page in pages]
    monkeypatch.setattr(markup, "Nesting", lambda search: Nesting(search=False))
    unknown = [_spaces(page) for page in pages]
    assert standard != unknown  # the pages show the difference
    for page, spaces, a, b in zip(pages, found, standard, unknown, strict=True):
        assert spaces == a & b, page


def test_no_space_is_new_against_the_reader_before() -> None:
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    pages = _pages()
    assert len(before) == len(pages)
    for page, old in zip(pages, before, strict=True):
        assert _spaces(page) <= set(old), page
