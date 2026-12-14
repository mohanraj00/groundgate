"""The second reader as a proposer (#880): the citations move by the place on the page, and a value
goes in only when the two candidates agree at the same span."""

from __future__ import annotations

from typing import Any

import pytest

from groundgate import admit
from groundgate.adapters.docling import PageWord, convert
from groundgate.canonical import digest
from groundgate.extract import second as second_reader
from groundgate.extract.second import PROPOSER, SpanMap, propose_second
from groundgate.extract.structure import propose
from groundgate.model import Schema
from groundgate.read.document import Document
from groundgate.read.layout import Box, Layout, Page, Word
from groundgate.store import key

SCHEMA = {"fields": {"fee": {"type": "number", "aliases": ["Late fee"], "keys": ["2025", "2026"]}}}
POLICY = {"proposers": {"model": "corroborate", PROPOSER: "corroborate"}}
ROWS = [["Item", "2025", "2026"], ["Late fee", "1.50", "2.00"]]
PLACE = {"Item": (10, 10), "2025": (110, 10), "2026": (210, 10),
         "Late": (10, 30), "fee": (35, 30), "1.50": (110, 30), "2.00": (210, 30)}  # fmt: skip


def rect(word: str) -> tuple[float, float, float, float]:
    x, top = PLACE[word]
    return x, top, x + 20, top + 10


def first(text: str = "Item 2025 2026\nLate fee 1.50 2.00") -> tuple[str, Layout]:
    """The text of the own reader: the same words at the same places, with no table."""
    words, at = [], 0
    for word, name in zip(text.split(), PLACE, strict=True):
        start = text.index(word, at)
        at = start + len(word)
        words.append(Word(start, at, Box(1, *rect(name))))
    layout = Layout(
        digest("document", {"text": text}), (Page(1, 300, 100, 0, len(text)),), tuple(words)
    )
    return text, layout


def second(rows: list[list[str]] = ROWS) -> tuple[Document, Layout]:
    """The reading of a layout model, with a table that has heading cells."""
    cells = []
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            boxes = [rect(name) for name in ROWS[r][c].split()]
            box = {"l": boxes[0][0], "t": boxes[0][1], "r": boxes[-1][2], "b": boxes[0][3]}
            cells.append(
                {"text": text, "bbox": box, "column_header": r == 0, "row_header": c == 0 < r,
                 "start_row_offset_idx": r, "end_row_offset_idx": r + 1,
                 "start_col_offset_idx": c, "end_col_offset_idx": c + 1}
            )  # fmt: skip
    prov = [{"page_no": 1, "bbox": {"l": 0, "t": 0, "r": 300, "b": 100}, "charspan": [0, 0]}]
    table = {"prov": prov, "data": {"num_rows": 2, "num_cols": 3, "table_cells": cells}}
    exported = {
        "pages": {"1": {"page_no": 1, "size": {"width": 300, "height": 100}}},
        "body": {"children": [{"$ref": "#/tables/0"}]},
        "tables": [table],
    }
    extracted, nodes, doubt = convert(exported, {1: [PageWord(w, rect(w)) for w in PLACE]})
    text = extracted.text
    option = {"pipeline": "standard", "ocr": False, "models": []}
    document = Document.from_dict(
        {"format": "document@1", "source": key("source@1", b"pdf"), "nodes": nodes, "doubt": doubt,
         "text": key("text@1", text.encode()), "reader": {"name": "docling", "version": "1"},
         "options": {"pages": None, "docling": option}},
        text,
    )  # fmt: skip
    document._verified_reading = document._reading_identity()  # as after read_docling
    assert extracted.layout is not None
    return document, extracted.layout


def model(text: str, quote: str, of: str = "2026") -> dict[str, Any]:
    """The candidate of an extractor for the fee of one year."""
    evidence = []
    for role, words in (("value", quote), ("field", "Late fee"), ("key", of)):
        start = text.index(words)
        evidence.append(
            {"source": "document", "role": role, "start": start, "end": start + len(words)}
        )
    return {"id": "m", "proposer": "model", "field": "fee", "key": of, "value": quote,
            "evidence": evidence}  # fmt: skip


def decide(text: str, layout: Layout, rows: list[dict[str, Any]], read: Any) -> dict[str, Any]:
    found = propose_second(layout, *read, Schema.from_dict(SCHEMA))
    rows = [*rows, *({**c, "id": f"s{n}"} for n, c in enumerate(found))]
    return {d.candidate_id: d for d in admit(text, SCHEMA, rows, POLICY).decisions}


def test_a_citation_moves_to_the_first_text() -> None:
    text, layout = first()
    found = propose_second(layout, *second(), Schema.from_dict(SCHEMA))
    assert [(c["key"], c["value"], c["proposer"]) for c in found] == [
        ("2025", "1.50", PROPOSER), ("2026", "2.00", PROPOSER),
    ]  # fmt: skip
    quotes = [text[i["start"] : i["end"]] for i in found[1]["evidence"]]
    assert set(quotes) == {"2.00", "Late fee", "2026"}


def test_two_readers_that_agree_admit_the_value() -> None:
    text, layout = first()
    decisions = decide(text, layout, [model(text, "2.00")], second())
    assert decisions["m"].outcome == "admitted"


def test_a_value_that_the_second_reader_puts_in_another_column_goes_to_review() -> None:
    text, layout = first()
    # the extractor takes the fee of 2025 for 2026
    decisions = decide(text, layout, [model(text, "1.50")], second())
    assert decisions["m"].outcome == "needs_verification"


def test_a_value_that_the_second_reader_does_not_have_goes_to_review() -> None:
    text, layout = first()
    read = second([ROWS[0], ["Late fee", "1.50", ""]])
    decisions = decide(text, layout, [model(text, "2.00")], read)
    assert decisions["m"].outcome == "needs_verification"
    assert "NOT_CORROBORATED" in decisions["m"].codes


def test_another_character_in_the_second_reading_goes_to_review() -> None:
    text, layout = first()
    read = second([ROWS[0], ["Late fee", "1.50", "2.08"]])
    decisions = decide(text, layout, [model(text, "2.00")], read)
    assert decisions["m"].outcome == "needs_verification"
    assert all(d.outcome != "admitted" for d in decisions.values() if d.key == "2026")


def test_a_span_with_no_place_or_with_a_gap_has_no_span_in_the_first_text() -> None:
    _, layout = first()
    _, other = second()
    words = other.words
    assert SpanMap(layout, other)(words[0].start, words[0].end) == (0, 4)
    far = Word(words[0].start, words[0].end, Box(2, 10, 10, 30, 20))
    assert SpanMap(layout, Layout(other.document_sha256, other.pages, (far,)))(0, 4) is None
    # a span of the second text over two words that are not side by side in the first text
    apart = (Word(0, 2, words[0].box), Word(3, 5, words[-1].box))
    assert SpanMap(layout, Layout(other.document_sha256, other.pages, apart))(0, 5) is None


def test_a_reading_that_is_not_checked_proposes_nothing() -> None:
    _, layout = first()
    document, other = second()
    document._verified_reading = None
    assert propose_second(layout, document, other, Schema.from_dict(SCHEMA)) == []


@pytest.mark.parametrize("box", [Box(1, 10, 10, 10, 20), Box(1, 500, 10, 520, 20)])
def test_an_empty_or_distant_box_gives_no_span(box: Box) -> None:
    _, layout = first()
    _, other = second()
    moved = Layout(other.document_sha256, other.pages, (Word(0, 4, box),))
    assert SpanMap(layout, moved)(0, 4) is None


@pytest.mark.parametrize("step", [0, 30])
def test_many_words_at_one_place_or_on_one_line_have_a_limit(
    step: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With ``step`` 0 each word is at one place, and with 30 the words are side by side."""
    boxes = [Box(1, step * n, 10, step * n + 20, 20) for n in range(200)]
    words = tuple(Word(3 * n, 3 * n + 2, box) for n, box in enumerate(boxes))
    layout = Layout("", (), words)
    compared = 0
    real = second_reader._common

    def count(a: Box, b: Box) -> float:
        nonlocal compared
        compared += 1
        return real(a, b)

    monkeypatch.setattr(second_reader, "_common", count)
    assert SpanMap(layout, layout)(0, 599) == (0, 599)
    assert compared == 200 * 200
    compared = 0
    monkeypatch.setattr(second_reader, "LIMIT", 1000)
    place = SpanMap(layout, layout)
    assert place(0, 599) is None
    assert place(0, 2) is None  # the limit is for all spans of one call together
    assert compared == 1000


def test_a_field_with_no_keys_gets_no_candidate() -> None:
    """The structure reader also reads a line and a table with no headings for such a field."""
    text = "Late fee: 5"
    words = tuple(Word(a, b, Box(1, 10 * a, 10, 10 * b, 20)) for a, b in ((0, 4), (5, 9), (10, 11)))
    layout = Layout("", (), words)
    line = Document.from_dict(
        {"format": "document@1", "source": key("source@1", b"pdf"), "nodes": [], "doubt": [],
         "text": key("text@1", text.encode()), "reader": {"name": "other", "version": "1"},
         "options": {"pages": None}},
        text,
    )  # fmt: skip
    line._verified_reading = line._reading_identity()
    plain = Schema.from_dict({"fields": {"fee": {"type": "number", "aliases": ["Late fee"]}}})
    assert [c["value"] for c in propose(text, line, plain)] == ["5"]
    assert propose_second(layout, line, layout, plain) == []
