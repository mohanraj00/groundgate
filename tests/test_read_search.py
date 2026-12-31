"""The numbers of the HTML reader on random pages with a ``search`` in them (#993).

A space divides two numbers, and no space joins them. So a wrong place can admit a number that a
person does not see. These tests show that each page has the same numbers for a browser that knows
``search`` and for one that does not, or is not read. They also show that no number is new against
the reader before #993.

They do not cover a page of the web, a stylesheet, an element that is not in TAGS, a difference
between browsers that is not about ``search``, or an error that the two readings and the old reader
share (#996).
"""

from __future__ import annotations

import json
import random
import re
from contextlib import suppress
from pathlib import Path

import pytest

from groundgate.read import ReadError, markup
from groundgate.read.markup import html_text
from groundgate.read.nesting import Nesting

TAGS = {
    "search": 4, "button": 3, "option": 2, "p": 2, "span": 2, "i": 2, "b": 1, "li": 1, "ul": 1,
    "rt": 1, "a": 1, "table": 1, "div": 1, "section": 1, "svg": 1, "x-y": 1, "select": 1,
}  # fmt: skip
PAGES = 6000
# For each page, how many numbers of four digits the reader of commit 33e902de joins in each run.
# This is a record of the old reader, not of a correct reading. A change that divides or joins
# numbers on one of these pages needs a new record, and its PR shows each new place.
BEFORE = Path(__file__).parent / "fixtures" / "search-numbers-before-993.json"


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


def _numbers(page: str) -> list[str]:
    """The numbers of the text. The gate admits a number only as a full run of digits."""
    return re.findall(r"\d+", html_text(page))


def _read(pages: list[str]) -> dict[str, list[str]]:
    out = {}
    for page in pages:
        with suppress(ReadError):
            out[page] = _numbers(page)
    return out


def test_a_page_with_two_readings_of_search_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = _pages()
    found = _read(pages)
    monkeypatch.setattr(markup, "Nesting", lambda search: Nesting(search=True))
    known = _read(pages)
    monkeypatch.setattr(markup, "Nesting", lambda search: Nesting(search=False))
    unknown = _read(pages)
    assert found == {page: known[page] for page in pages if known[page] == unknown[page]}
    assert 0 < len(pages) - len(found) < 0.005 * len(pages)


def test_each_number_is_a_number_of_the_reader_before() -> None:
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    pages = _pages()
    assert len(before) == len(pages)
    for page, numbers in _read(pages).items():
        assert [len(n) // 4 for n in numbers] == before[pages.index(page)], page
