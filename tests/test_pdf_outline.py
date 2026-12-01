"""The headings of a PDF from its bookmarks (#805)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pdfminer.pdftypes import PDFObjRef
from pdfminer.psparser import LIT

import groundgate as gg
from groundgate.passage import document_outline
from groundgate.read import pdf_outline, read
from groundgate.read.document import read_document
from groundgate.read.pdf import LIGATURES, read_pdf
from groundgate.read.pdf_outline import Bookmark, bookmarks

from pdfgen import Mark, make_pdf

PAGES = [
    [
        (72, 720, "4 Payment", 16),
        (72, 690, "The rent is due on the first day."),
        (72, 660, "4.1 Café fees", 14),
        (72, 630, "The late fee is $25."),
    ],
    [(72, 720, "5 Term", 16), (72, 690, "The term is 12 months.")],
]
MARKS: list[Mark] = [(1, "4 Payment", 0, 730), (2, "4.1 Café fees", 0, 676), (1, "5 Term", 1, None)]
SCHEMA = {"fields": {"section": {"type": "passage", "multiple": True}}}


def _headings(path: Path, pages: list[int] | None = None) -> tuple[str, list[tuple[int, str]]]:
    extracted, document = read_document(path, pages)
    data = extracted.text.encode("utf-8")
    heads = [(n.level, data[n.start : n.end].decode()) for n in document.of_kind("heading")]
    assert all(n.basis == "markup" for n in document.of_kind("heading"))
    return extracted.text, heads


@pytest.mark.parametrize("named", [False, True])
def test_bookmarks_give_headings_and_the_text_does_not_change(tmp_path: Path, named: bool) -> None:
    plain, marked = tmp_path / "plain.pdf", tmp_path / "marked.pdf"
    plain.write_bytes(make_pdf(PAGES))
    marked.write_bytes(make_pdf(PAGES, outline=MARKS, named=named))
    text, heads = _headings(marked)
    assert heads == [(1, "4 Payment"), (2, "4.1 Café fees"), (1, "5 Term")]
    assert _headings(plain) == (text, [])  # no outline source gives no outline, as now
    assert read(marked).text == read(plain).text == text
    assert read(marked).layout.to_dict() == read(plain).layout.to_dict()  # type: ignore[union-attr]
    _, document = read_document(marked)
    kinds = [n.kind for n in document.nodes]
    assert kinds == ["heading", "paragraph", "heading", "paragraph", "heading", "paragraph"]


def test_a_passage_at_a_bookmarked_heading_is_admitted(tmp_path: Path) -> None:
    path = tmp_path / "lease.pdf"
    path.write_bytes(make_pdf(PAGES, outline=MARKS))
    extracted, document = read_document(path)
    text, outline = extracted.text, document_outline(document)
    data = text.encode("utf-8")
    start = data.index(b"4 Payment")
    end = data.index(b"$25.") + len(b"$25.")
    cand = {"id": "a", "field": "section", "value": "4",
            "evidence": [{"start": start, "end": end}]}  # fmt: skip
    decision = gg.admit(text, SCHEMA, [cand], outline=outline).to_dict()["decisions"][0]
    assert decision["outcome"] == "admitted" and decision["codes"] == []
    plain = gg.admit(text, SCHEMA, [cand]).to_dict()["decisions"][0]
    assert plain["codes"] == ["PASSAGE_NOT_AT_HEADING"]


def test_a_heading_in_one_text_box_with_its_paragraph(tmp_path: Path) -> None:
    pages = [[(72, 720, "Scope"), (72, 706, "This part covers the scope."),
              (72, 692, "Terms"), (72, 678, "A term is a word.")]]  # fmt: skip
    path = tmp_path / "tight.pdf"
    path.write_bytes(make_pdf(pages, outline=[(1, "Scope", 0, None), (1, "Terms", 0, 700)]))
    text, heads = _headings(path)
    assert "\n\n" not in text  # pdfminer gives one block, and the heading splits its nodes
    assert heads == [(1, "Scope"), (1, "Terms")]


def test_a_title_on_two_lines_gives_one_heading(tmp_path: Path) -> None:
    pages = [[(72, 720, "Part 2 Limits on"), (72, 706, "the deduction"), (72, 670, "Body.")]]
    path = tmp_path / "two.pdf"
    path.write_bytes(make_pdf(pages, outline=[(1, "Part 2  Limits on the deduction", 0, 735)]))
    assert _headings(path)[1] == [(1, "Part 2 Limits on\nthe deduction")]


def test_a_bookmark_with_no_match_gives_no_heading(tmp_path: Path) -> None:
    marks: list[Mark] = [(1, "4 Pay", 0, 730), (1, "5 Term", 0, 730), (1, "4.1 Café fees", 9, 1)]
    path = tmp_path / "miss.pdf"
    path.write_bytes(make_pdf(PAGES, outline=marks))
    assert _headings(path)[1] == []  # a part of a line, the wrong page, a page that is not there


def test_the_place_of_the_bookmark_selects_the_line(tmp_path: Path) -> None:
    pages = [[(72, 760, "Fees"), (72, 720, "Rent is due."), (72, 680, "Fees", 14),
              (72, 650, "The fee is $25.")]]  # fmt: skip
    path = tmp_path / "twice.pdf"
    path.write_bytes(make_pdf(pages, outline=[(1, "Fees", 0, 700)]))
    text, heads = _headings(path)
    data = text.encode("utf-8")
    _, document = read_document(path)
    (head,) = document.of_kind("heading")
    assert head.start == data.rindex(b"Fees") and heads == [(1, "Fees")]
    path.write_bytes(make_pdf(pages, outline=[(1, "Fees", 0, None)]))
    assert _headings(path)[1] == []  # two matches and no place: no heading


def test_one_line_is_in_one_heading_and_deep_levels_give_none(tmp_path: Path) -> None:
    marks: list[Mark] = [(1, "4 Payment", 0, 730), (1, "4 Payment", 0, 730)]
    marks += [(k, f"Level {k}", 0, None) for k in range(2, 7)]  # no line has these titles
    marks.append((7, "4.1 Café fees", 0, 676))  # below level 6
    path = tmp_path / "deep.pdf"
    path.write_bytes(make_pdf(PAGES, outline=marks))
    assert _headings(path)[1] == [(1, "4 Payment")]


def test_only_the_pages_read_give_headings(tmp_path: Path) -> None:
    path = tmp_path / "lease.pdf"
    path.write_bytes(make_pdf(PAGES, outline=MARKS))
    assert _headings(path, [2])[1] == [(1, "5 Term")]


def test_an_outline_above_the_limit_gives_no_headings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "lease.pdf"
    path.write_bytes(make_pdf(PAGES, outline=MARKS))
    monkeypatch.setattr(pdf_outline, "MAX_BOOKMARKS", 2)
    assert _headings(path)[1] == []
    monkeypatch.setattr(pdf_outline, "MAX_BOOKMARKS", 3)
    assert len(_headings(path)[1]) == 3


def test_a_page_above_the_match_limit_gives_no_headings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "lease.pdf"
    path.write_bytes(make_pdf(PAGES, outline=MARKS))
    monkeypatch.setattr(pdf_outline, "MAX_MATCH_WORK", 3)  # page 1: two marks, each one run
    assert _headings(path)[1] == [(1, "5 Term")]
    monkeypatch.setattr(pdf_outline, "MAX_MATCH_WORK", 4)
    assert len(_headings(path)[1]) == 3


class _Doc:
    """Objects by id, for the outline walk."""

    def __init__(self, objects: dict[int, Any]) -> None:
        self.objects = objects

    def getobj(self, objid: int) -> Any:
        return self.objects[objid]


def test_a_cycle_in_the_outline_or_the_name_tree_ends() -> None:
    doc = _Doc({})
    ref = {n: PDFObjRef(doc, n) for n in range(1, 8)}  # type: ignore[arg-type]
    page = [ref[7], LIT("XYZ"), 0, 500, 0]
    doc.objects.update({
        1: {"First": ref[2], "Last": ref[3]},
        2: {"Title": b"A", "Dest": page, "Next": ref[3], "First": ref[3]},
        3: {"Title": b"B", "A": {"S": LIT("GoTo"), "D": b"b"}, "Next": ref[2]},
        4: {"Kids": [ref[5], ref[4]]},
        5: {"Names": [b"b", page], "Kids": [ref[4]]},
        7: {"Type": LIT("Page")},
    })  # fmt: skip
    catalog = {"Outlines": ref[1], "Names": {"Dests": ref[4]}}
    entries = pdf_outline._entries(catalog)
    assert [(level, title) for level, title, _ in entries] == [(1, "A"), (2, "B")]
    names = pdf_outline._names(catalog, {b"b", b"none"})
    assert set(names) == {b"b"}
    assert pdf_outline._place(catalog, b"b", names) == (7, 500.0)
    assert pdf_outline._place(catalog, b"none", names) is None
    assert pdf_outline._place(catalog, [ref[7], LIT("Fit")], names) == (7, None)
    assert pdf_outline._place(catalog, [ref[7], LIT("XYZ"), 0, float("nan")], names) == (7, None)
    assert pdf_outline._place(catalog, [ref[7], LIT("XYZ"), 0, True], names) == (7, None)
    assert pdf_outline._place(catalog, [ref[7], LIT("XYZ"), 0, 10**400], names) == (7, None)
    assert pdf_outline._place(catalog, [3, LIT("Fit")], names) is None
    assert pdf_outline._place({"Dests": {"old": page}}, LIT("old"), {}) == (7, 500.0)


def test_a_reference_cycle_gives_no_object() -> None:
    doc = _Doc({})
    ref = {n: PDFObjRef(doc, n) for n in range(1, 10)}  # type: ignore[arg-type]
    page = [ref[7], LIT("XYZ"), 0, ref[8], 0]
    doc.objects.update({
        1: {"First": ref[2]},
        2: {"Title": b"A", "Dest": ref[8], "Next": ref[3]},  # 8 and 9 name each other
        3: {"Title": ref[9], "Dest": page, "Next": ref[4]},
        4: {"Title": b"C", "Dest": page},
        7: {"Type": LIT("Page")},
        8: ref[9],
        9: ref[8],
    })  # fmt: skip
    assert pdf_outline.resolve(ref[8]) is None
    entries = pdf_outline._entries({"Outlines": ref[1]})
    assert [title for _, title, _ in entries] == ["C"]
    assert pdf_outline._place({}, entries[0][2], {}) == (7, None)
    assert pdf_outline._entries({"Outlines": ref[8]}) == []
    assert pdf_outline._names({"Names": {"Dests": ref[9]}}, {b"a"}) == {}


def test_a_malformed_outline_gives_no_heading_and_no_error(tmp_path: Path) -> None:
    plain = tmp_path / "plain.pdf"
    plain.write_bytes(make_pdf(PAGES))
    data = make_pdf(PAGES, outline=MARKS)
    for old, new in ((b"/Dest [", b"/Dest 7"), (b"/Title <", b"/Title 7")):
        path = tmp_path / "broken.pdf"
        path.write_bytes(data.replace(old, new))  # the same length, so the offsets stay
        text, heads = _headings(path)
        assert text == _headings(plain)[0] and heads == []
    huge = make_pdf(PAGES, outline=MARKS[:1]).replace(
        b"/XYZ 0 730 0", b"/XYZ 0 1" + b"0" * 400 + b" 0"
    )
    path = tmp_path / "huge.pdf"
    path.write_bytes(huge)  # a top too large for a float is no place
    assert _headings(path) == (_headings(plain)[0], [(1, "4 Payment")])


def test_read_pdf_reads_bookmarks_only_for_nodes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []

    def counted(fp: Any, ligatures: Any) -> dict[int, list[Bookmark]]:
        calls.append(1)
        return {}

    monkeypatch.setattr("groundgate.read.pdf.bookmarks", counted)
    path = tmp_path / "lease.pdf"
    path.write_bytes(make_pdf(PAGES, outline=MARKS))
    read_pdf(path)
    assert calls == []
    read_pdf(path, nodes=[])
    assert calls == [1]


def test_a_file_that_the_outline_code_cannot_read_gives_no_bookmarks(tmp_path: Path) -> None:
    path = tmp_path / "junk.pdf"
    path.write_bytes(b"%PDF-1.4\nnot a PDF\n")
    with path.open("rb") as fp:
        assert bookmarks(fp, LIGATURES) == {}
        assert fp.tell() == 0


def test_the_place_on_a_rotated_page(tmp_path: Path) -> None:
    pages = [[(72, 60, "Fees"), (72, 100, "Rent is due."), (72, 140, "Fees", 14),
              (72, 170, "The fee is $25.")]]  # fmt: skip
    path = tmp_path / "turned.pdf"
    # on a page turned 180 degrees, user space y = 700 is 700 points below the displayed top:
    # between the two lines, so only the lower "Fees" (the last in the text) is below it
    path.write_bytes(make_pdf(pages, rotation=180, outline=[(1, "Fees", 0, 700)]))
    extracted, document = read_document(path)
    (head,) = document.of_kind("heading")
    assert head.start == extracted.text.encode("utf-8").rindex(b"Fees")
    path.write_bytes(make_pdf(pages, rotation=90, outline=[(1, "Fees", 0, 700)]))
    assert _headings(path)[1] == []  # no vertical place, and two matches
