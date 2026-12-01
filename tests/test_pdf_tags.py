"""The header mark of a PDF table cell from the tagged structure (#827)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from pdfminer.pdftypes import PDFObjRef
from pdfminer.psparser import KWD, LIT

from groundgate.extract.structure import propose
from groundgate.model import Schema
from groundgate.read import pdf_tags, read
from groundgate.read.document import read_document
from groundgate.read.pdf import read_pdf
from groundgate.read.pdf_tags import cell_kinds

from pdfgen import Tag, make_pdf

PAGE = [
    (300, 720, "2024"), (400, 720, "2023"),
    (72, 700, "Revenue"), (300, 700, "120"), (400, 700, "100"),
    (72, 685, "Costs"), (300, 685, "80"), (400, 685, "70"),
]  # fmt: skip
TAGS: list[Tag] = ["TH", "TH", "TD", "TD", "TD", "TD", "TD", "TD"]
MARKED = [None, True, True, False, False, False, False, False, False]  # the corner is empty
NULL = [None] * 9
KEYED = {
    "fields": {"revenue": {"type": "integer", "aliases": ["Revenue"], "keys": ["2024", "2023"]}}
}


def _marks(path: Path) -> list[bool | None]:
    return [c.header for c in read_document(path)[1].of_kind("cell")]


def _write(tmp_path: Path, tags: list[Tag] | None, **kw: Any) -> Path:
    path = tmp_path / "table.pdf"
    path.write_bytes(make_pdf([PAGE], tags=None if tags is None else [tags], **kw))
    return path


def test_th_and_td_give_the_header_mark_and_the_text_does_not_change(tmp_path: Path) -> None:
    plain = tmp_path / "plain.pdf"
    plain.write_bytes(make_pdf([PAGE]))
    path = _write(tmp_path, TAGS)
    assert _marks(path) == MARKED
    assert _marks(plain) == NULL  # no tags give no mark, as before
    extracted = read_document(path)[0]
    assert read(path).text == read(plain).text == extracted.text
    digest = hashlib.sha256(extracted.text.encode("utf-8")).hexdigest()  # the receipt text_sha256
    assert digest == hashlib.sha256(read_document(plain)[0].text.encode("utf-8")).hexdigest()
    assert read(path).layout.to_dict() == read(plain).layout.to_dict()  # type: ignore[union-attr]


def test_the_structure_reader_reads_a_tagged_pdf_table(tmp_path: Path) -> None:
    plain = tmp_path / "plain.pdf"
    plain.write_bytes(make_pdf([PAGE]))
    _, document = read_document(_write(tmp_path, TAGS))
    found = propose(document.text, document, Schema.from_dict(KEYED))
    assert [(c["field"], c["key"], c["value"]) for c in found] == [
        ("revenue", "2024", "120"),
        ("revenue", "2023", "100"),
    ]
    _, untagged = read_document(plain)
    assert propose(untagged.text, untagged, Schema.from_dict(KEYED)) == []


def test_the_nearest_cell_element_and_the_role_map_count(tmp_path: Path) -> None:
    tags: list[Tag] = ["TH/Span", "Head", *(["Cell/Span"] * 6)]
    path = _write(tmp_path, tags, roles={"Head": "TH", "Cell": "Data", "Data": "TD"})
    assert _marks(path) == MARKED


@pytest.mark.parametrize(
    ("change", "marks"),
    [
        ({0: None}, [None, None, True, *MARKED[3:]]),  # a character with no MCID
        ({0: "Artifact"}, [None, None, True, *MARKED[3:]]),
        ({0: "P"}, [None, None, True, *MARKED[3:]]),  # an element in no cell
        ({1: "TD"}, [None, True, False, *MARKED[3:]]),  # the author's mark, also when it is odd
    ],
)
def test_a_cell_with_doubt_gets_null(
    tmp_path: Path, change: dict[int, Tag], marks: list[bool | None]
) -> None:
    tags = list(TAGS)
    for k, tag in change.items():
        tags[k] = tag
    assert _marks(_write(tmp_path, tags)) == marks


def test_a_cell_with_th_and_td_characters_gets_null(tmp_path: Path) -> None:
    page = [(72, 720, "Net"), (93, 720, "sales"), (300, 720, "2024"),
            (72, 700, "Fees"), (300, 700, "5")]  # fmt: skip
    path = tmp_path / "mixed.pdf"
    path.write_bytes(make_pdf([page], tags=[["TH", "TD", "TH", "TD", "TD"]]))
    data = read_document(path)[0].text.encode("utf-8")
    cells = read_document(path)[1].of_kind("cell")
    assert [(data[c.start : c.end].decode(), c.header) for c in cells] == [
        ("Net sales", None),
        ("2024", True),
        ("Fees", False),
        ("5", False),
    ]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (b"/Nums [", b"/Nums 7"),  # a number tree that is not one
        (b"/S /Table", b"/S 7    "),  # an element with no type
        (b"/StructTreeRoot 6", b"/StructTreeRoot 4"),  # a root that is a content stream
    ],
)
def test_a_malformed_tree_gives_no_mark_and_no_error(
    tmp_path: Path, old: bytes, new: bytes
) -> None:
    plain = tmp_path / "plain.pdf"
    plain.write_bytes(make_pdf([PAGE]))
    data = make_pdf([PAGE], tags=[TAGS])
    assert data.count(old) == 1
    path = tmp_path / "broken.pdf"
    path.write_bytes(data.replace(old, new))  # the same length, so the offsets stay
    assert _marks(path) == NULL
    assert read(path).text == read(plain).text


def test_a_cycle_gives_no_mark_for_the_document(tmp_path: Path) -> None:
    tags: list[Tag] = ["TH", "TH", "Div/Span", *(["TD"] * 5)]
    assert _marks(_write(tmp_path, tags)) == [None, True, True, None, *MARKED[4:]]
    assert _marks(_write(tmp_path, tags, cycle=True)) == NULL  # never a part of the marks


def test_a_limit_gives_no_mark_for_the_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, ["TH/Span", "TH/Span", *(["TD/Span"] * 6)])
    assert _marks(path) == MARKED
    monkeypatch.setattr(pdf_tags, "MAX_DEPTH", 1)  # a Span, a TH, a Table: depth 2
    assert _marks(path) == NULL
    monkeypatch.setattr(pdf_tags, "MAX_DEPTH", 256)
    monkeypatch.setattr(pdf_tags, "MAX_NODES", 10)
    assert _marks(path) == NULL


class _Doc:
    """Objects by id, for the tree walk."""

    def __init__(self, objects: dict[int, Any]) -> None:
        self.objects = objects

    def getobj(self, objid: int) -> Any:
        return self.objects[objid]


def test_the_walk_of_the_tree_stops_at_a_cycle() -> None:
    doc = _Doc({})
    ref = {n: PDFObjRef(doc, n) for n in range(1, 10)}  # type: ignore[arg-type]
    doc.objects.update({
        1: {"Type": LIT("StructTreeRoot"), "ParentTree": ref[2]},
        2: {"Kids": [ref[3]]},
        3: {"Nums": [0, [ref[5]]], "Kids": [ref[2]]},  # a number tree with a cycle
        5: {"S": LIT("TH"), "P": ref[1]},
        6: {"S": LIT("Span"), "P": ref[7]},
        7: {"S": LIT("Span"), "P": ref[6]},
        8: ref[9],  # two objects that name each other
        9: ref[8],
    })  # fmt: skip
    walk = pdf_tags._Walk({"StructTreeRoot": ref[1]})
    with pytest.raises(pdf_tags._Malformed):
        walk.kinds()
    doc.objects[3] = {"Nums": [0, [ref[5], None, ref[6]]]}
    with pytest.raises(pdf_tags._Malformed):
        pdf_tags._Walk({"StructTreeRoot": ref[1]}).kinds()
    doc.objects[3] = {"Nums": [0, [ref[5], None, ref[1]]]}
    assert pdf_tags._Walk({"StructTreeRoot": ref[1]}).kinds() == {(0, 0): "TH"}
    for cyclic in (
        {"Nums": [0, [ref[8]]]},
        {"Nums": [0, [ref[5]]], "Kids": [ref[8]]},
        {"Nums": [0, [ref[5]], 1, ref[8]]},  # a good TH array, then a value that never resolves
    ):
        doc.objects[3] = cyclic  # a reference cycle ends, as a malformed tree
        with pytest.raises(pdf_tags._Malformed):
            pdf_tags._Walk({"StructTreeRoot": ref[1]}).kinds()
    # a PDF null in an array (pdfminer gives a keyword) and a last key with no value: as files do
    doc.objects[3] = {"Nums": [0, [ref[5], KWD(b"null")], 1, [KWD(b"null"), ref[5]], 2]}
    assert pdf_tags._Walk({"StructTreeRoot": ref[1]}).kinds() == {(0, 0): "TH", (1, 1): "TH"}
    doc.objects[3] = {"Nums": [0, [ref[5]], [ref[5]], 1]}  # a key that is not a number
    with pytest.raises(pdf_tags._Malformed):
        pdf_tags._Walk({"StructTreeRoot": ref[1]}).kinds()
    walk = pdf_tags._Walk({})
    walk.roles = {"A": LIT("B"), "B": LIT("A")}  # a RoleMap with a cycle
    with pytest.raises(pdf_tags._Malformed):
        walk.role(LIT("A"))


def test_each_member_of_a_repeated_array_counts_to_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    doc = _Doc({})
    ref = {n: PDFObjRef(doc, n) for n in range(1, 6)}  # type: ignore[arg-type]
    doc.objects.update({
        1: {"Type": LIT("StructTreeRoot"), "ParentTree": ref[2]},
        2: {"Nums": [k for n in range(50) for k in (n, ref[3])]},  # 50 keys name one array
        3: [None] * 100,
    })  # fmt: skip
    assert pdf_tags._Walk({"StructTreeRoot": ref[1]}).kinds() == {}
    monkeypatch.setattr(pdf_tags, "MAX_MEMBERS", 1000)  # 50 x 100 members are above it
    with pytest.raises(pdf_tags._Malformed):
        pdf_tags._Walk({"StructTreeRoot": ref[1]}).kinds()


def test_an_artifact_around_an_mcid_gives_no_key() -> None:
    from pdfminer.pdfinterp import PDFResourceManager

    device = pdf_tags.device_class()(PDFResourceManager())
    device.parents, device.marked, device.over, device.figures = 0, [], 0, 0
    device.begin_tag(LIT("Span"), {"MCID": 0})
    assert device.key() == (0, 0)
    device.end_tag()
    device.begin_tag(LIT("Artifact"))
    device.begin_tag(LIT("Span"), {"MCID": 0})  # /Artifact BMC /Span <</MCID 0>> BDC
    assert device.key() is None
    device.end_tag()
    device.end_tag()
    device.begin_tag(LIT("Span"), {"MCID": 0})
    device.begin_tag(LIT("Artifact"))
    assert device.key() is None


def test_read_pdf_reads_the_tree_only_for_nodes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []

    def counted(fp: Any) -> dict[Any, str]:
        calls.append(1)
        return cell_kinds(fp)

    monkeypatch.setattr("groundgate.read.pdf.cell_kinds", counted)
    path = _write(tmp_path, TAGS)
    read_pdf(path)
    assert calls == []
    read_pdf(path, nodes=[])
    assert calls == [1]


def test_a_file_that_the_tree_code_cannot_read_gives_no_kinds(tmp_path: Path) -> None:
    path = tmp_path / "junk.pdf"
    path.write_bytes(b"%PDF-1.4\nnot a PDF\n")
    with path.open("rb") as fp:
        assert cell_kinds(fp) == {}
        assert fp.tell() == 0
