from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

import groundgate as gg
from groundgate.cli import main
from groundgate.read import Layout, ReadError, markup, read
from groundgate.read.document import read_document
from groundgate.read.markup import html_nodes, html_text, xml_text
from groundgate.read.pdf import LIGATURES
from groundgate.review.serve import _html_gives

from pdfgen import make_pdf


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    path = tmp_path / "label.pdf"
    path.write_bytes(
        make_pdf(
            [
                [
                    (72, 720, "Dosage"),
                    (72, 690, "Start at 500 mg once daily."),
                    (72, 675, "Do not exceed 2,000 mg per day."),
                ],
                [(72, 720, "Café staff: up to 3 filings.")],
                [],
            ]
        )
    )
    return path


def test_pdf_text_pages_and_words(pdf: Path) -> None:
    doc = read(pdf)
    assert doc.text == (
        "Dosage\n\nStart at 500 mg once daily.\nDo not exceed 2,000 mg per day."
        "\n\fCafé staff: up to 3 filings.\n\f"
    )
    assert doc.layout is not None
    assert [p.number for p in doc.layout.pages] == [1, 2, 3]
    assert doc.warnings == (
        "page 3 has no text layer; OCR the PDF first (for example with ocrmypdf), "
        "or read it with --ocr",
    )
    raw = doc.text.encode()
    for w in doc.layout.words:
        assert raw[w.start : w.end].decode().strip() == raw[w.start : w.end].decode()
    assert doc.layout.document_sha256 == gg.digest("document", {"text": doc.text})


def test_pdf_locate_maps_a_span_to_page_boxes(pdf: Path) -> None:
    doc = read(pdf)
    assert doc.layout is not None
    start = doc.text.encode().index(b"2,000 mg")
    boxes = doc.layout.locate(start, start + len(b"2,000 mg"))
    assert len(boxes) == 1
    box = boxes[0]
    assert box.page == 1
    assert 792 - 675 - 12 <= box.top < box.bottom <= 792 - 675 + 4
    two_lines = doc.layout.locate(0, doc.layout.pages[0].end)
    assert len(two_lines) == 3
    assert doc.layout.page_at(start) == 1
    cafe = doc.text.encode().index("Café".encode())
    assert doc.layout.page_at(cafe) == 2
    assert doc.layout.page_at(len(doc.text.encode()) + 5) is None


def test_ligatures_are_expanded() -> None:
    assert "\ufb01nal \ufb02ow".translate(LIGATURES) == "final flow"


def test_pdf_page_selection(pdf: Path) -> None:
    doc = read(pdf, pages=[2, 9])
    assert doc.text == "Café staff: up to 3 filings."
    assert doc.layout is not None
    assert [p.number for p in doc.layout.pages] == [2]
    assert doc.warnings == ("the PDF has fewer pages than requested (1 extracted)",)


def test_layout_round_trip(pdf: Path) -> None:
    layout = read(pdf).layout
    assert layout is not None
    assert Layout.from_dict(json.loads(json.dumps(layout.to_dict()))) == layout
    with pytest.raises(gg.PacketError):
        Layout.from_dict({"groundgate_layout": "9"})
    with pytest.raises(gg.PacketError):
        Layout.from_dict({**layout.to_dict(), "words": [[1, 2]]})
    raw = layout.to_dict()
    with pytest.raises(gg.PacketError, match="text order"):
        Layout.from_dict({**raw, "words": raw["words"][::-1]})
    with pytest.raises(gg.PacketError, match="text order"):
        Layout.from_dict({**raw, "pages": raw["pages"][::-1]})
    absent = {k: v for k, v in raw.items() if k != "document_sha256"}
    with pytest.raises(gg.PacketError, match="malformed layout: 'document_sha256'"):
        Layout.from_dict(absent)
    for bad in ({"a": 1}, "sha256:00", None):
        with pytest.raises(gg.PacketError, match="document_sha256 is not a digest"):
            Layout.from_dict({**raw, "document_sha256": bad})


def _store_layout() -> dict[str, Any]:
    """A minimal layout object of the shape the store can hold."""
    return {
        "groundgate_layout": "0.1",
        "document_sha256": "sha256:" + "0" * 64,
        "pages": [{"page": 1, "width": 612.0, "height": 792.0, "start": 0, "end": 10}],
        "words": [[0, 2, 1, 10.0, 20.0, 30.0, 30.0]],
    }


def test_layout_rejects_a_box_that_is_not_a_finite_number() -> None:
    """`float()` accepts "nan", "inf" and "1e999"; a layout must not.

    Only an edited store can hold such a box (`read` writes finite ones), but
    `report --store` renders whatever the layout says, so a NaN coordinate
    must be rejected at the boundary instead of rendered.
    """
    assert Layout.from_dict(_store_layout()) is not None
    for bad in ("nan", "inf", "-inf", "1e999"):
        with pytest.raises(gg.PacketError, match="malformed layout: page size"):
            Layout.from_dict(
                {
                    **_store_layout(),
                    "pages": [{"page": 1, "width": bad, "height": 792.0, "start": 0, "end": 10}],
                }
            )
        with pytest.raises(gg.PacketError, match="malformed layout: page size"):
            Layout.from_dict(
                {
                    **_store_layout(),
                    "pages": [{"page": 1, "width": 612.0, "height": bad, "start": 0, "end": 10}],
                }
            )
        with pytest.raises(gg.PacketError, match="malformed layout: a word box"):
            Layout.from_dict({**_store_layout(), "words": [[0, 2, 1, bad, 20.0, 30.0, 30.0]]})
        with pytest.raises(gg.PacketError, match="malformed layout: a word box"):
            Layout.from_dict({**_store_layout(), "words": [[0, 2, 1, 10.0, bad, 30.0, 30.0]]})


def test_a_pdf_decision_admits_against_extracted_text(pdf: Path) -> None:
    doc = read(pdf)
    start = doc.text.encode().index(b"2,000 mg")
    cand = {
        "field": "max_daily_dose",
        "value": "2000",
        "unit": "mg",
        "evidence": {"start": start, "end": start + 8, "text": "2,000 mg"},
    }
    schema = {"fields": {"max_daily_dose": {"type": "integer", "unit": "mg", "comparator": "le"}}}
    (d,) = gg.admit(doc.text, schema, [cand]).decisions
    assert (d.outcome, d.codes) == ("admitted", ())


TABLE_PAGE = [
    (72, 720, "Statement of things"),
    (72, 705, "(in thousands)"),
    (300, 680, "2025"),
    (400, 680, "2024"),
    (72, 665, "Assets:"),
    (72, 650, "Cash"),
    (300, 650, "$ 1,234"),
    (400, 650, "$ 1,100"),
    (72, 635, "Total assets"),
    (300, 635, "5,678"),
    (400, 635, "4,321"),
    (72, 600, "These notes are part of the statement."),
]


def test_pdf_table_rows_are_lines_with_tabs(tmp_path: Path) -> None:
    """The column headings and the heading in the label column join the table (#230)."""
    path = tmp_path / "table.pdf"
    path.write_bytes(make_pdf([TABLE_PAGE]))
    doc = read(path)
    assert doc.text == (
        "Statement of things\n(in thousands)\n\n"
        "\t2025\t2024\nAssets:\nCash\t$ 1,234\t$ 1,100\nTotal assets\t5,678\t4,321\n\n"
        "These notes are part of the statement."
    )
    assert doc.text == read(path).text
    raw = doc.text.encode()
    assert [raw[w.start : w.end].decode() for w in doc.layout.words] == doc.text.split()


LENDING_ROWS = [
    (72, 670, "North Gate"), (200, 670, "8,833"), (300, 670, "70,220"),
    (72, 650, "South Gate"), (200, 650, "1,204"), (300, 650, "9,310"),
]  # fmt: skip


def test_pdf_heading_row_with_a_blank_first_cell_keeps_its_columns(tmp_path: Path) -> None:
    """A heading row with no text in the label column gets an empty label slot, so each heading
    is in the column of its numbers (#895)."""
    path = tmp_path / "lending.pdf"
    path.write_bytes(make_pdf([[(72, 720, "Lending"), (200, 690, "Loans"), (300, 690, "Returns"),
                                *LENDING_ROWS]]))  # fmt: skip
    extracted, document = read_document(path)
    assert extracted.text == (
        "Lending\n\n\tLoans\tReturns\nNorth Gate\t8,833\t70,220\nSouth Gate\t1,204\t9,310"
    )
    (table,) = [n.id for n in document.nodes if n.kind == "table"]
    for column, heading, number in ((1, "Loans", "8,833"), (2, "Returns", "70,220")):
        top, row = document.cell(table, 0, column), document.cell(table, 1, column)
        assert top is not None and row is not None
        assert extracted.text[top.start : top.end] == heading
        assert extracted.text[row.start : row.end] == number


def test_pdf_heading_cell_over_two_columns_keeps_its_line(tmp_path: Path) -> None:
    """A heading cell that overlaps two columns has no single column, so the row keeps its cells
    as they are (#895)."""
    path = tmp_path / "lending.pdf"
    heading = [(200, 690, "Loans of the year and Returns"), (450, 690, "Note")]
    path.write_bytes(make_pdf([[(72, 720, "Lending"), *heading, *LENDING_ROWS]]))
    assert read(path).text.startswith("Lending\n\nLoans of the year and Returns\tNote\n")


def test_pdf_prose_side_by_side_is_no_table(tmp_path: Path) -> None:
    """Two columns of prose keep their lines: no part of a row holds only numbers."""
    path = tmp_path / "prose.pdf"
    page = [
        (72, 700, "The fund holds 100 acres of land and"),
        (320, 700, "more text in the right column"),
        (72, 686, "other things that it reports here."),
        (320, 686, "with 2,000 words in it."),
    ]
    path.write_bytes(make_pdf([page]))
    assert read(path).text == (
        "The fund holds 100 acres of land and\nother things that it reports here.\n\n"
        "more text in the right column\nwith 2,000 words in it."
    )


def test_pdf_one_number_beside_prose_is_no_table(tmp_path: Path) -> None:
    """A table has two or more table rows: one number in a column of prose stays in its column."""
    path = tmp_path / "one.pdf"
    page = [
        (72, 700, "The plan covers a minor child"),
        (320, 700, "Adult members pay"),
        (72, 686, "Minor"),
        (320, 686, "500"),
    ]
    path.write_bytes(make_pdf([page]))
    assert read(path).text == "The plan covers a minor child\nMinor\n\nAdult members pay\n500"


def test_pdf_numbers_in_two_columns_of_prose_are_no_table(tmp_path: Path) -> None:
    """A row of long prose between two number rows keeps them in two tables of one row, so in
    no table."""
    path = tmp_path / "two.pdf"
    page = [
        (72, 700, "Minor"),
        (320, 700, "500"),
        (72, 686, "and the rest of the text goes on here"),
        (320, 686, "and more text about the plan here"),
        (72, 672, "Senior"),
        (320, 672, "300"),
    ]
    path.write_bytes(make_pdf([page]))
    assert read(path).text == (
        "Minor\nand the rest of the text goes on here\nSenior\n\n"
        "500\nand more text about the plan here\n300"
    )


def test_pdf_two_columns_of_prose_next_to_a_table_keep_their_lines(tmp_path: Path) -> None:
    """Above or below a table, a row joins only as a column heading: a long part right of the
    label column, such as a line of prose, stops the walk."""
    path = tmp_path / "next.pdf"
    page = [
        (72, 760, "The left column of prose has a long line here and", 7),
        (320, 760, "the right column of prose has a long line too and", 7),
        (72, 730, "Notes"),
        (72, 700, "Cash"),
        (300, 700, "1"),
        (72, 686, "Land"),
        (300, 686, "2"),
        (72, 660, "Below the table the left column goes on with prose", 7),
        (320, 660, "and the right column goes on with more of its prose", 7),
    ]
    path.write_bytes(make_pdf([page]))
    text = read(path).text
    assert "Cash\t1\nLand\t2" in text
    assert text.count("\t") == 2


def test_pdf_a_table_never_takes_the_rows_of_the_next(tmp_path: Path) -> None:
    """Each row is written once: no row below a table joins it."""
    path = tmp_path / "following.pdf"
    page = [
        (72, 700, "Cash"),
        (300, 700, "1"),
        (72, 686, "Land"),
        (300, 686, "2"),
        (72, 660, "one two three four five six", 7),
        (320, 660, "seven eight nine ten eleven twelve", 7),
        (72, 640, "Debt"),
        (300, 640, "3"),
        (72, 626, "Equity"),
        (300, 626, "4"),
    ]
    path.write_bytes(make_pdf([page]))
    text = read(path).text
    assert text.startswith("Cash\t1\nLand\t2\n\n")
    assert text.count("Debt") == 1
    assert text.endswith("Debt\t3\nEquity\t4")


def test_pdf_number_cells_take_the_signs_of_the_builtin_units() -> None:
    """A cell such as "₹ 1,234" holds only numbers, so its row can be a table row."""
    from groundgate.read.layout import Box
    from groundgate.read.pdf import NUMBER_CHARS, _number_cell
    from groundgate.text import builtin_units

    signs = {p for prefixes, _ in builtin_units().values() for p in prefixes if len(p) == 1}
    assert signs <= NUMBER_CHARS
    box = Box(1, 0, 0, 1, 1)
    assert _number_cell([("₹", box), ("1,234", box)])
    assert not _number_cell([("Rs", box), ("1,234", box)])
    assert _number_cell([("$", box), ("\u2014", box)])  # a dollar sign and a dash: no amount
    assert not _number_cell([("$", box)])


def test_pdf_a_number_row_in_a_table_is_cut_into_cells(tmp_path: Path) -> None:
    """A row of only numbers between two table rows gets tabs too, also as one text line."""
    path = tmp_path / "numbers.pdf"
    page = [
        (72, 700, "Cash"),
        (300, 700, "1"),
        (400, 700, "2"),
        (300, 686, "3" + " " * 28 + "4"),  # the 4 on the second column
        (72, 672, "Debt"),
        (300, 672, "5"),
        (400, 672, "6"),
    ]
    path.write_bytes(make_pdf([page]))
    assert read(path).text == "Cash\t1\t2\n\t3\t4\nDebt\t5\t6"


def test_pdf_prose_across_the_number_columns_ends_the_table(tmp_path: Path) -> None:
    """A wide gap inside one text line of a table row is a cell break too."""
    path = tmp_path / "split.pdf"
    page = [
        (72, 714, "Cash"),
        (300, 714, "1,234"),
        (400, 714, "1,100"),
        (72, 700, "Land"),
        (300, 700, "200"),
        (400, 700, "100"),
        (72, 686, "A line of prose that crosses the number columns of the table here."),
        (72, 672, "Debt"),
        (300, 672, "500"),
        (400, 672, "400"),
        (72, 650, "Total"),
        (300, 650, "1,234" + " " * 22 + "5,678"),  # the 5,678 on the second column
    ]
    path.write_bytes(make_pdf([page]))
    assert read(path).text == (
        "Cash\t1,234\t1,100\nLand\t200\t100\n\n"
        "A line of prose that crosses the number columns of the table here.\n\n"
        "Debt\t500\t400\nTotal\t1,234\t5,678"
    )


def test_a_key_item_admits_a_value_in_the_second_column_of_a_pdf_table(tmp_path: Path) -> None:
    """With a tab after the row label, the column rule reads a PDF table as an HTML one."""
    path = tmp_path / "table.pdf"
    path.write_bytes(make_pdf([TABLE_PAGE]))
    text = read(path).text
    schema = {
        "fields": {
            "total_assets": {
                "type": "number",
                "keys": ["2025", "2024"],
                "aliases": ["total assets"],
                "multiple": True,
            }
        }
    }
    cand = {
        "field": "total_assets",
        "value": "4321000",
        "key": "2024",
        "evidence": [
            {"text": "4,321"},
            {"role": "field", "text": "Total assets"},
            {"role": "key", "text": "2024"},
            {"role": "scale", "text": "(in thousands)"},
        ],
    }
    (d,) = gg.admit(text, schema, [cand]).decisions
    assert (d.outcome, d.codes) == ("admitted", ("VALUE_DERIVED", "KEY_CITED"))
    (d,) = gg.admit(text.replace("\t", "   "), schema, [cand]).decisions
    assert d.outcome == "needs_verification"


def test_pdf_superscripts_never_fuse_with_the_number(tmp_path: Path) -> None:
    # "count 10" then a raised, smaller "9", then "/L": x per Helvetica advance widths
    x = 72 + 12 * (0.5 * 5 + 0.278 + 0.556 * 2)
    path = tmp_path / "sup.pdf"
    path.write_bytes(
        make_pdf([[(72, 700, "count 10"), (x, 705, "9", 7), (x + 7 * 0.556, 700, "/L")]])
    )
    assert read(path).text == "count 10^9/L"


def test_pdf_drops_text_outside_the_visible_page(tmp_path: Path) -> None:
    path = tmp_path / "proof.pdf"
    path.write_bytes(make_pdf([[(72, 800, "Draft proof 99"), (72, 700, "Fee: $5.")]]))
    doc = read(path)
    assert doc.text == "Fee: $5."
    assert doc.warnings == ("page 1: dropped 3 words drawn outside the visible page",)


def test_pdfminer_breaks_ties_by_first_seen_order_not_by_address() -> None:
    from pdfminer import layout

    from groundgate.read.pdf import _stable_ids

    class Box:
        pass

    a, b = Box(), Box()
    with _stable_ids():
        stable_id = vars(layout)["id"]
        assert [stable_id(b), stable_id(a), stable_id(b)] == [0, 1, 0]
    assert "id" not in vars(layout)  # pdfminer gets the builtin back


def test_pdf_errors(tmp_path: Path, pdf: Path) -> None:
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4 not really")
    with pytest.raises(ReadError, match="not a readable PDF"):
        read(bad)
    for pages in ([0], []):
        with pytest.raises(ReadError, match="1-based"):
            read(pdf, pages=pages)
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(make_pdf([]))
    assert read(empty).warnings == ("no pages were extracted",)


@pytest.mark.parametrize(
    ("html", "text"),
    [
        ("<p>One</p><p>Two  <b>bold</b>\n words</p>", "One\n\nTwo bold words"),
        ("<ul><li>a</li><li>b</li></ul>", "a\nb"),
        ("<table><tr><td>Dose</td> <td>500 mg</td></tr><tr><td>Max</td></tr></table>",
         "Dose\t500 mg\nMax"),
        ("<head><title>x</title><style>p{}</style></head><script>1</script><p>A &amp; B</p>",
         "A & B"),
        ("<html><head><title>T</title><body><p>Hi there</p></body></html>", "Hi there"),
        ("<head><meta charset=utf-8><p>No body tag</p>", "No body tag"),
        ("line<br>break<br/>again", "line\nbreak\nagain"),
        ("<pre>  keep\n  this</pre><p>x</p>", "  keep\n  this\n\nx"),
        ("10<sup>9</sup>/L, CO<sub>2</sub>, 500 mg<sup>1</sup> 2", "10^9/L, CO_2, 500 mg^1 2"),
        ("10<sup>9</sup>5", "10^9 5"),
        ("<p>Fee <span hidden>$9,000</span>$500</p>", "Fee $500"),
        ('<div style="display: none"><p>$9,000</p><br></div><p style="color:red">$500</p>',
         "$500"),
        ("<div hidden><div>x</div>y</div>z<input hidden>w", "zw"),
    ],
)  # fmt: skip
def test_html(html: str, text: str) -> None:
    assert html_text(html) == text


@pytest.mark.parametrize(
    ("xml", "text"),
    [
        ('<?xml version="1.0" encoding="UTF-8"?><document xmlns="urn:hl7-org:v3"><section>'
         "<title>Dosage <content>500 mg</content></title><text><paragraph>Take "
         "<sup>1</sup>it.</paragraph><paragraph>Again</paragraph></text></section></document>",
         "Dosage 500 mg\n\nTake ^1it.\n\nAgain"),
        ('<r xmlns:h="urn:x"><h:paragraph>a</h:paragraph><h:paragraph>b</h:paragraph></r>',
         "a\n\nb"),
        ("<r>A<![CDATA[ 5 mg ]]>B<script>x</script></r>", "A 5 mg B"),
        ("<r>950<SU>1</SU></r>", "950^1"),
        ('<r>10<E T="51">9</E>5</r>', "10^9 5"),
        ('<r>H<E T="52">2</E>O</r>', "H_2O"),
        ('<r>see <E T="03">Note 1</E>, 7<E>8</E></r>', "see Note 1, 78"),
        ('<r>7<note T="51">8</note></r>', "7  8"),
    ],
)  # fmt: skip
def test_xml(xml: str, text: str) -> None:
    assert xml_text(xml.encode()) == text


@pytest.mark.parametrize(
    ("xml", "text"),
    [
        # The reader does not know these names, so each element can be a value.
        ("<r><min>10</min><max>12</max></r>", "10  12"),
        ("<r><min>10</min> <max>120</max></r>", "10  120"),
        ("<r><given>Ann</given><family>Lee</family></r>", "Ann Lee"),
        ("<r>30.9<footnote>3 times</footnote></r>", "30.9  3 times"),
        ("<r><min>10</min><max>.5</max></r>", "10 .5"),
        ("<r><min>10.</min><max>5</max></r>", "10. 5"),
        ("<r><min>10</min><max>-5</max></r>", "10 -5"),
        ("<r><min>10</min><x>,</x><max>12</max></r>", "10, 12"),
        ("<r><min>5</min><max>$10</max></r>", "5 $10"),
        # A sign or a unit stays at its number.
        ("<r><value>10</value><unit>%</unit></r>", "10%"),
        ("<r><value>10</value><unit>mg</unit></r>", "10 mg"),
        ("<r><currency>$</currency><amount>10</amount></r>", "$10"),
        ("<r><sign>-</sign><amount>10</amount></r>", "-10"),
        # A format does not divide a word or a number.
        ("<r><content>1</content><content>0</content></r>", "10"),
        ("<r>H<b>2</b>O, <i>1</i>0</r>", "H2O, 10"),
        ("<r><a>10</a><b>12</b></r>", "10  12"),
        ('<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:r><w:t>1'
         "</w:t></w:r><w:r><w:t>0</w:t></w:r></w:p>", "10"),
        ("<r><msup><mrow><mn>1</mn><mi>x</mi></mrow><mn>2</mn></msup></r>", "1x^2"),
        ("<r><math display='block'><mn>3</mn><mfrac><mn>1</mn><mn>2</mn></mfrac></math>5</r>",
         "3 1/2 5"),
        # A browser can hide a part of a formula, a text of a drawing or an element of a page.
        ("<r><msup><mn style='x'>20</mn><mn>1</mn></msup></r>", "201"),
        ("<r><msup><mn>20</mn><mrow><mn style='x'>1</mn></mrow></msup></r>", "201"),
        ("<r><msup><mn>20</mn><mn>1</mn><mn>3</mn></msup></r>", "2013"),
        ("<r><msup>20<mn>1</mn></msup></r>", "201"),
        ("<r><math style='x'><msup><mn>20</mn><mn>1</mn></msup></math></r>", "201"),
        ("<r><math><mn style='x'>20</mn><mfrac><mn>1</mn><mn>2</mn></mfrac></math></r>", "201/2"),
        ("<r><math><semantics><mn>3</mn><msup><mn>20</mn><mn>1</mn></msup></semantics></math></r>",
         "3201"),
        ("<svg><text x='-9999'>20</text><text>1</text></svg>", "201"),
        ("<r><a>10</a><svg><text>20</text></svg><b>12</b></r>", "102012"),
        ("<html xmlns='http://www.w3.org/1999/xhtml'><p>10<x-y style='x'>20</x-y>1</p></html>",
         "10201"),
        ("<r><msup> <mn>10</mn> <mn>9</mn> </msup> 5</r>", "10^9 5"),
        ("<r>3<mfrac><mn>1</mn><mn>2</mn></mfrac></r>", "3 1/2"),
        ("<r><msubsup><mi>x</mi><mn>1</mn><mn>2</mn></msubsup></r>", "x_1^2"),
    ],
)  # fmt: skip
def test_two_values_of_an_xml_file_do_not_join(xml: str, text: str) -> None:
    assert xml_text(xml.encode()) == text
    assert markup.xml_nodes(xml.encode())[0] == text


def test_two_xml_values_are_not_one_number() -> None:
    text = xml_text(b"<fee><min>10</min><max>120</max></fee>")
    schema = {"fields": {"fee": {"type": "integer"}}}
    evidence = {"start": 0, "end": len(text.encode()), "text": text}
    for value, codes in (("10120", ("VALUE_NOT_IN_EVIDENCE",)), ("120", ())):
        item = {"field": "fee", "value": value, "evidence": evidence}
        assert gg.admit(text, schema, [item]).decisions[0].codes == codes


@pytest.mark.parametrize(
    ("cell", "right", "joined"),
    [("950<SU>1</SU>", "950", "9501"), ('10<E T="51">9</E>', None, "109")],
)
def test_a_raised_sign_in_an_xml_cell_is_not_a_digit_of_the_number(
    cell: str, right: str | None, joined: str
) -> None:
    xml = f"<r><TABLE><TR><TD>Widget</TD><TD>{cell}</TD></TR></TABLE></r>".encode()
    text = xml_text(xml)
    assert markup.xml_nodes(xml)[0] == text
    schema = {"fields": {"limit": {"type": "integer"}}}

    def outcome(value: str, quote: str) -> str:
        evidence = [{"source": "document", "role": "value", "text": quote}]
        candidate = {"id": "a", "field": "limit", "value": value, "evidence": evidence}
        return gg.admit(text, schema, [candidate]).decisions[0].outcome

    cited = text.split("\t")[1]
    assert outcome(joined, cited) == "rejected"
    if right is not None:
        assert outcome(right, cited) == "admitted"


def test_deep_hidden_html_reads_in_linear_time() -> None:
    # Each end tag closes the top hidden element without a scan of the open elements. Before
    # the fix, this test took about 47 s; now it takes about 0.5 s.
    n = 60_000
    page = "<div hidden>" + "<span>" * n + "x" + "</span>" * n + "</div><p>after</p>"
    assert html_text(page) == "after"
    assert read_document("x.html", data=page.encode())[0].text == "after"
    stray = "<div hidden>" + "<span>" * n + "</b>" * 200_000 + "</div><p>after</p>"
    assert html_text(stray) == "after"  # an end tag of no open element is ignored
    assert html_text("<div hidden><b><i>x</b>y</div>z") == "z"  # </b> also closes <i>


def test_html_with_too_many_open_hidden_elements_is_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    fits = "<div hidden>" + "<b>" * (markup.MAX_HIDDEN - 1) + "</div>z"
    assert html_text(fits) == "z"
    page = fits.replace("<div hidden>", "<div hidden><b>").encode()
    message = f"x.html: HTML with more than {markup.MAX_HIDDEN} open elements"
    with pytest.raises(ReadError, match=message):
        read("x.html", data=page)
    with pytest.raises(ReadError, match=message):
        read_document("x.html", data=page)
    assert not _html_gives(page.decode(), "z")  # the review page shows the text view
    (tmp_path / "x.html").write_bytes(page)
    assert main(["read", str(tmp_path / "x.html")]) == 2
    assert "HTML with more than" in capsys.readouterr().err


@pytest.mark.parametrize(
    "xml",
    [
        b'<!DOCTYPE r [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]><r>&b;</r>',
        b'<!DOCTYPE r SYSTEM "file:///etc/passwd"><r>x</r>',
        b"<?xml version='1.0'?>\n<!DOCTYPE r><r>x</r>",
    ],
)
def test_xml_with_a_doctype_is_refused(xml: bytes) -> None:
    for reader in (read, read_document):
        with pytest.raises(ReadError, match=r"^x\.xml: XML with a DOCTYPE is not read$"):
            reader("x.xml", data=xml)


def test_deep_xml_is_refused_and_not_a_recursion_error(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    depth = markup.MAX_XML_DEPTH
    fits = b"<a>" * depth + b"x" + b"</a>" * depth
    assert read("x.xml", data=fits).text == "x"
    assert read_document("x.xml", data=fits)[0].text == "x"
    message = f"^x\\.xml: XML deeper than {depth} elements is not read$"
    for n in (depth + 1, 5_000, 200_000):
        deep = b"<a>" * n + b"</a>" * n
        for reader in (read, read_document):
            with pytest.raises(ReadError, match=message):
                reader("x.xml", data=deep)
    (tmp_path / "deep.xml").write_bytes(b"<a>" * 5_000 + b"</a>" * 5_000)
    assert main(["read", str(tmp_path / "deep.xml")]) == 2
    assert "deeper than" in capsys.readouterr().err


def test_the_xml_walk_keeps_the_order_of_text_and_tails() -> None:
    xml = b"<r>a<p>b<script>no</script>c<p>d</p>e</p>f<td>g</td><td>h</td></r>"
    assert xml_text(xml) == "a\n\nbc\n\nd\n\ne\n\nfg\th"  # the same as the recursive walk
    nodes = markup.xml_nodes(xml)[1]
    assert [(r.start, r.end, r.parent) for r in nodes] == [(1, 11, None), (5, 8, 0), (14, 15, None),
                                                           (16, 17, None)]  # fmt: skip


def test_html_xml_and_text_files(tmp_path: Path) -> None:
    (tmp_path / "a.html").write_text("<p>Cafe\u0301</p>", encoding="utf-8")
    assert read(tmp_path / "a.html").text == "Café"
    assert read(tmp_path / "a.html").layout is None
    (tmp_path / "e.html").write_text("<script>x</script>", encoding="utf-8")
    assert read(tmp_path / "e.html").warnings == ("e.html: no text was extracted",)
    (tmp_path / "b.txt").write_bytes("\ufeffline one\r\nline two".encode())
    assert read(tmp_path / "b.txt").text == "line one\nline two"
    (tmp_path / "c.txt").write_bytes(b"\xff\xfe")
    with pytest.raises(ReadError):
        read(tmp_path / "c.txt")
    (tmp_path / "d.docx").write_bytes(b"")
    with pytest.raises(ReadError):
        read(tmp_path / "d.docx")
    (tmp_path / "f.xml").write_bytes(
        "<r>Caf\u00e9</r>".encode("latin-1").replace(
            b"<r>", b'<?xml version="1.0" encoding="latin-1"?><r>'
        )
    )
    assert read(tmp_path / "f.xml").text == "Café"
    (tmp_path / "g.xml").write_bytes(b"<r>unclosed")
    with pytest.raises(ReadError, match="well-formed"):
        read(tmp_path / "g.xml")


ROOT = Path(__file__).parent.parent
CACHE = Path(os.environ.get("GROUNDGATE_BENCH_ROOT", ROOT)) / "bench"


def _cached_bench_sources() -> list[tuple[Path, list[int] | None, str]]:
    """Find cached copies of the benchmark PDFs by source hash."""
    dirs = [d for d in (CACHE / "afr" / ".cache", CACHE / ".cache") if d.is_dir()]
    by_sha = {hashlib.sha256(f.read_bytes()).hexdigest(): f for d in dirs for f in d.glob("*.pdf")}
    sources = json.loads((ROOT / "bench" / "afr" / "sources.json").read_text())["sources"]
    return [
        (by_sha[s["sha256"]], s["select"]["pages"], s["id"])
        for s in sources
        if s["sha256"] in by_sha
    ]


def test_read_gives_the_bytes_of_the_pinned_bench_texts() -> None:
    """Pin current reader bytes separately from the published 0.8 benchmark inputs (#599)."""
    pins = json.loads((ROOT / "tests/fixtures/afr_reader_sha256.json").read_text(encoding="utf-8"))
    cases = _cached_bench_sources()
    if not cases:
        pytest.skip("no local bench cache (set GROUNDGATE_BENCH_ROOT to a checkout with one)")
    for path, pages, source_id in cases:
        text = read(path, pages=pages).text
        assert hashlib.sha256(text.encode("utf-8")).hexdigest() == pins[source_id], source_id


def test_cli_read_writes_the_text_and_extract_names_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "a.txt").write_text("line one\n", encoding="utf-8")
    assert main(["read", str(tmp_path / "a.txt")]) == 0
    assert capsys.readouterr().out == "line one\n"
    for old in (["a.txt"], ["-o", "x", "a.txt"], ["--pages", "1-2", "a.pdf"], ["--layout", "l"]):
        assert main(["extract", *old]) == 2
        assert "groundgate read FILE" in capsys.readouterr().err


@pytest.mark.parametrize(
    "page",
    [
        "<table><tr><th>Card</th><th>Key</th></tr><tr><td>10</td><td>12</td></tr></table>",
        "<table><tr><td>10</td><td></td><td>12</td></tr></table>",
        "<table><tr><td><p>10</p></td><td>12</td></tr></table><p>a</p>",
        "<table><tr><td>a<table><tr><td>1</td><td>2</td></tr></table>b</td><td>c</td></tr></table>",
        "<table><tr><td>1</td><td hidden>x</td><td>3</td></tr></table>",
        "<table><tbody><tr><td>1</td><td>2</td></tr></tbody><tbody><tr><td>3</td></tr></table>",
    ],
)
def test_a_cell_with_no_end_tag_gives_the_text_of_a_cell_with_one(page: str) -> None:
    from groundgate.read.markup import html_nodes

    want = html_text(page)
    bare = page.replace(" hidden>x</td>", " hidden>x<end>")
    bare = bare.replace("</td>", "").replace("</th>", "").replace("<end>", "</td>")
    assert html_text(bare) == want == html_nodes(bare)[0]


def test_two_cells_with_no_end_tag_are_not_one_number() -> None:
    page = "<table><tr><th>Card<th>Key<tr><td>10<td>12</table>"
    assert html_text(page) == "Card\tKey\n10\t12"


@pytest.mark.parametrize(
    ("page", "text"),
    [
        ("<table><tr><td>1<tr><td>2</table>", "1\n2"),
        ("<table><thead><tr><th>A<th>B<tbody><tr><td>1<td>2</table>", "A\tB\n1\t2"),
        ("<table><tr><td>1<td>2<tfoot><tr><td>3<td>4</table>", "1\t2\n3\t4"),
        ("<ul><li>10<li>12</ul>", "10\n12"),
        ("<p>10<p>12", "10\n\n12"),
        ("<dl><dt>10<dd>12</dl>", "10\n12"),
    ],
)
def test_other_elements_with_no_end_tag_stay_apart(page: str, text: str) -> None:
    assert html_text(page) == text


@pytest.mark.parametrize(
    ("page", "text"),
    [
        ("<select><option>10</option><option>12</option></select>", "10  12"),
        ("<select><option>10<option>12</select>34", "10  12  34"),
        ("<button>10</button><button>12</button>", "10  12"),
        ("<ruby>10<rt>12</rt></ruby>34", "10  12  34"),
        ("<details><summary>10</summary>12</details>", "10  12"),
        ("10<details><summary>x</summary>120</details>5", "10 x 120  5"),
        ("10<sup>9</sup><button>5</button>", "10^9  5"),
        ("10 <button>120</button>", "10  120"),  # one space can group the digits of a number
        ("10<button> 120</button>", "10  120"),
        ("<button>10</button><button>k</button>", "10 k"),
        ("<b>10</b><button><sup>9</sup></button>", "10 ^9"),
        # Text that already stands apart does not change.
        ("Press <button>Save</button> now.", "Press Save now."),
        ("<ruby>a<rp>(</rp><rt>b</rt><rp>)</rp></ruby>", "a(b)"),
        ("<p>10</p><button>12</button><p>14</p>", "10\n\n12\n\n14"),
        ("<button></button>10<noscript><button>x</button></noscript>12", "1012"),
        # A list of choices or a form does not divide the row of a table.
        (
            "<table><tr><td>a</td><form><td><select><option>10<option>120</select></td>"
            "<td><button>5</button></td></form></tr></table>",
            "a\t10  120\t5",
        ),
    ],
)
def test_elements_that_a_browser_shows_apart_do_not_join(page: str, text: str) -> None:
    from groundgate.read.markup import html_nodes

    assert html_text(page) == text == html_nodes(page)[0]


@pytest.mark.parametrize(
    "page",
    [
        # A browser ignores these tags, so the page shows one number.
        "10</button>120",
        "10</form>120",
        "10</option></select></legend>120",
        "10<tfoot>120",
        "<form>10<form>120</form></form>",
        "<option><p>10</option>120",
        "<button><object>10</button>120</object>",
        "<b><button>10</b>120</button>",
        "<table><tr><td><button>10</button></td></tr></table><p>10</button>120",
        # It ends the form at the end of the open ``div``.
        "<form><div>10</form>120</div>",
        "10<datalist></datalist>120",
        "10<datalist><option value=5></datalist>120",
        "10<dialog></dialog>120",
    ],
)
def test_a_tag_with_no_effect_on_the_page_does_not_divide_a_number(page: str) -> None:
    assert html_text("<div>" + page + "</div>").split("\n")[-1] == "10120"


@pytest.mark.parametrize(
    ("page", "text"),
    [
        ("<button/>10</button>120", "10  120"),
        ("<details><p>1</p>10</details>120", "1\n\n10  120"),
        ("<ruby>a<rt>10</ruby>120", "a 10  120"),
        ("<b><option>10</b>120", "10  120"),
        ("<button><b>10</button>120", "10  120"),
        ("<select><option>10<select>120", "10  120"),
        ("<optgroup><option>10<optgroup>120", "10  120"),
    ],
)
def test_an_element_that_ends_with_a_different_tag_stays_apart(page: str, text: str) -> None:
    assert html_text(page) == text


@pytest.mark.parametrize(
    "piece",
    ["<button>", "</button>", "<option></p>", "<div><dd></dd>", "<ruby><rt>", "<table><td><option>",
     "<form><p></form>", "<b><option></b>", "<datalist>", "<a><p>"],
)  # fmt: skip
def test_the_open_elements_need_linear_work(piece: str) -> None:
    from time import process_time

    def cost(n: int) -> float:
        start = process_time()
        html_text(piece * n)
        return process_time() - start

    cost(100)
    small, large = cost(2_000), cost(16_000)
    assert large < 40 * max(small, 0.005)  # quadratic work takes 64 times


@pytest.mark.parametrize(
    ("page", "text"),
    [
        ("10<dialog>x</dialog>120", "10x120"),
        ("10<dialog open>x</dialog>120", "10x120"),
        ("10<dialog><button>x</button></dialog>120", "10x120"),
        ("10<dialog><form><button>x</button></form></dialog>120", "10x120"),
        ("10<datalist><option>x<option>y</datalist>120", "10xy120"),
        ("10<button popover>x</button>120", "10x120"),
        ("10<form popover=auto><button>x</button></form>120", "10x120"),
        ("10<audio><button>x</button></audio>120", "10x120"),
        *(
            (f"<{tag}><button>10</button><button>120</button></{tag}>", "10120")
            for tag in ("audio", "canvas", "meter", "object", "progress", "video")
        ),
        # A browser shows the label of an option, and no text of a list outside an option.
        ("10<select><option label=choice>120</option></select>5", "101205"),
        ("10<select><option label=a>120<option label=b>7</select>5", "1012075"),
        ("<select><option label=10>10<option>12<option>14</select>", "1012  14"),
        ("10<select>120</select>5", "101205"),
        ("<select>10<option>120</option>7</select>5", "1012075"),
        ("<select><optgroup label=a>10<option>120</select>5", "10120  5"),
        ("<option>10</option><select></select>120<option>5</option>", "10  120  5"),
        ("10<meter></meter>120", "10120"),
        *(
            (page.format(tag), "105120")
            for tag in ("canvas", "meter", "object", "progress", "video")
            for page in (
                "10<{0}>5</{0}>120",
                "<button>10</button><{0}>5</{0}><button>120</button>",
                "10<{0}><b>5</b></{0}><form></form>120",
            )
        ),
        ("10<meter>5</meter>120<button>20</button>", "105120  20"),
        ("<select><option>10<form></form>120</option></select>", "10120"),
        ("<select><option>10</form>120</option></select>", "10120"),
        ("<select><option><button>10</button><button>120</button></select>", "10120"),
        ("<select><optgroup>10<fieldset></fieldset>120</select>", "10120"),
        ("<select><option>10<form></form></option><option>120</select>5", "10  120  5"),
        ("<select><option>5</select><button>10</button>120", "5  10  120"),
        ("<select><option>10<input type=hidden>120</select>5", "10  1205"),
        ("<select><option>10<b><input>120</b></select>5", "10  1205"),
        ("<select><option>10<object><input>120</object>7</select>5", "1012075"),
        # Browsers have two sets of rules for an element in a list.
        ("<select><option>10<textarea>120</textarea></select>5", "101205"),
        ("<select><option>10<textarea></textarea>120</select>5", "101205"),
        ("<select><option>10<textarea hidden></textarea>120</select>5", "101205"),
        ("<select><option>10<keygen>120</select>5", "101205"),
        ("<select><object></select>10</object>120</select>5", "101205"),
        ("<option>10<keygen><option>120</keygen></option>5", "10  120  5"),
        ("<select><svg><select></select>10</svg>120</select>5", "101205"),
        ("<select><option>10<div>1</div>20</select>5", "10\n1\n20  5"),
        ("<input>10<select><option>120</select>5", "10  120  5"),
        ("<select><optgroup>10<optgroup></optgroup>120</optgroup>5</select>", "101205"),
        ("<dialog>10<dialog><form></dialog>120</dialog>", "10120"),
        # A tag in a hidden element, a template or a raw text.
        ("<button>10<div hidden></button></div>120</button>5", "10  1205"),
        ("<button>10<div hidden></div>120</button>5", "10120  5"),
        ("10<div hidden><button></button></div>120", "10120"),
        ("10<span hidden/><button></button></span>120", "10120"),
        ("<button>10<template></style></button></template>120</button>5", "10120  5"),
        ("<button>10<template/></button></template>120</button>5", "10120  5"),
        ("<button>10<noscript></button></noscript>120</button>5", "10120  5"),
        ("<button>10<noscript><iframe></noscript></iframe></noscript>120</button>5", "101205"),
        ("<button>10<noscript><!--</noscript></button>--></noscript>120</button>5", "101205"),
        ("<button>10<textarea/></button></textarea>120</button>5", "10120  5"),
        # An ``svg`` or a ``math`` has its own elements.
        ("<button>10<svg><button></button></svg>120</button>5", "10120  5"),
        ("<button>10<svg></button>120</svg></button>5", "10  1205"),
        ("<button>10<svg><g><p></svg></button>120</button>5", "10\n\n1205"),
        ("<button>10<svg><desc></button></desc></svg>120</button>5", "10120  5"),
        ("<svg><style>a<b</style></svg>10<button></button>120", "10120"),
        # A browser opens a ``b`` again after a block closed it.
        ("<button>10<b></button><rt>120</b>1</rt>5", "10  1201  5"),
        ("10<b><rt><div></b></div>120</rt>5", "10\n1205"),
        ("<table><form>10</form><tr><td>1<button>120</button>5</table>", "10\n1  120  5"),
        ("<html><frameset><frame>10<button></button>120</frameset>", "10120"),
        ("<title>a</title><p></p><frameset>10<button></button>120</frameset>", "a\n\n10120"),
        ("<frameset></frameset>10<button>120</button>", "10120"),
        ("<body><frameset>10<button>120</button></frameset>", "10  120"),
        ("10<frameset><button>120</button></frameset>", "10  120"),
        ("<br><frameset>10<button>120</button></frameset>", "10  120"),
        # A style can hide a text or move it, so an element with a style gives no space, and
        # nothing in it does. The same holds for a dialog, a popover and each unknown element.
        *(
            (f"{start}<button>10</button><button>120</button>{end}", "10120")
            for start, end in (
                ('<div style="d\\69splay:none">', "</div>"),
                ('<span style="opacity:0">', "</span>"),
                ("<b style=font-size:0><i>", "</i></b>"),
                ("<div popover>", "</div>"),
                ("<dialog>", "</dialog>"),
                ("<dialog open>", "</dialog>"),
                ("<x-y>", "</x-y>"),
                ("<marquee>", "</marquee>"),
                ("<body style=opacity:0>", ""),
                ("", "<body style=opacity:0>"),
            )
        ),
        ('10<button style="all:unset">120</button>5', "101205"),
        ("<button><b style=opacity:0></button>10<button>5</button>", "105"),
        # These give no space either, as before #970.
        ("<form>10</form><form>120</form>", "10120"),
        ("10<textarea>120</textarea><fieldset>5</fieldset>", "101205"),
        ("10<rp><button></button></rp>120", "10120"),
        ("10<math><button></button></math>120", "10120"),
        # The "/" ends an ``svg``.
        ("<svg/><button>10</button>120", "10  120"),
        ("<svg><path/></svg><button>10</button>120", "10  120"),
        ("<ruby>10<rt>12<rp></rp>34</ruby>", "10  12  34"),
        ("a<dialog><button>10</button><button>12</button></dialog>b", "a1012b"),
        ("<button>10<dialog>x</button>120", "10x120"),
        ("<button>10</button><dialog></dialog>120", "10  120"),
        ("<button>10</button><dialog>x</dialog>", "10x"),
    ],
)
def test_a_dialog_does_not_divide_the_text_around_it(page: str, text: str) -> None:
    assert html_text(page) == text


def test_two_choices_in_a_table_row_are_not_one_number() -> None:
    from groundgate import admit

    page = "<table><tr><td>Fee</td><td><button>10</button> <button>120</button></td></tr></table>"
    text = html_text(page)
    schema = {"fields": {"fee": {"type": "integer"}}}
    evidence = {"start": 0, "end": len(text.encode()), "text": text}
    for value, codes in (("10120", ("VALUE_NOT_IN_EVIDENCE",)), ("120", ())):
        item = {"field": "fee", "value": value, "evidence": evidence}
        assert admit(text, schema, [item]).decisions[0].codes == codes


@pytest.mark.parametrize(
    ("page", "text"),
    [
        # The reader cannot know that a browser shows a text of a drawing or an image, so the two
        # numbers join and the gate admits no part of the result.
        ("<svg><text>10</text><text>12</text></svg>", "1012"),
        ("<svg viewBox='0 0 9 9'><text x='-9999' y='5'>20</text><text y='5'>1</text></svg>", "201"),
        ("<svg><text>10</text></svg>120", "10120"),
        ("<svg><text>1<tspan>0</tspan><tspan x='5'>12</tspan></text></svg>", "1012"),
        ("10<img src='a.png' alt=''>12", "1012"),
        ("10<img src='a.png' width='20'/>12", "1012"),
        ("5 <img src='a.png'> mg", "5 mg"),
        ("<math><msup><mn>10</mn><mn>9</mn></msup></math>", "10^9"),
        ("<math>\n<msup>\n<mn>10</mn>\n<mn>9</mn>\n</msup>\n</math>5", "10^9 5"),
        ("<math><msup><mrow><mn>1</mn><mi>x</mi></mrow><mn>2</mn></msup></math>", "1x^2"),
        ("<math><msubsup><mi>x</mi><mn>1</mn><mn>2</mn></msubsup></math>", "x_1^2"),
        ("<math><mfrac><mn>1</mn><mn>2</mn></mfrac></math>", "1/2"),
        ("3<math><mfrac><mn>1</mn><mn>2</mn></mfrac></math>5", "3 1/2 5"),
        # ``1+2/3`` is a different number, and a fraction with no line is no fraction.
        ("<math><mfrac><mrow><mn>1</mn><mo>+</mo><mn>2</mn></mrow><mn>3</mn></mfrac></math>",
         "1+2  3"),
        ("<math><mfrac linethickness='0'><mn>5</mn><mn>2</mn></mfrac></math>", "5  2"),
        # A browser can read different tags, so the parts are not known.
        ("<svg><![CDATA[ > ]]></svg><math><msup><mn>10</mn><mn>9</mn></msup></math>", "109"),
    ],
)  # fmt: skip
def test_svg_texts_images_and_formulas(page: str, text: str) -> None:
    assert html_text(page) == text
    assert html_nodes(page)[0] == text


@pytest.mark.parametrize("inner", ["</rt>", "<span></rt></span>"])
def test_an_end_tag_does_not_pass_an_open_search(inner: str) -> None:
    page = f"<ruby><rt>10<search hidden>{inner}</search>120</rt></ruby>"
    assert html_text(page) == "10120"


@pytest.mark.parametrize(
    ("name", "page"),
    [
        ("a.html", "<math><msup><mn style='opacity:0'>20</mn><mn>1</mn></msup></math>"),
        ("a.html", "<svg><text x='-9999'>20</text><text>1</text></svg>"),
        ("a.xml", "<svg xmlns='http://www.w3.org/2000/svg'><text x='-9999'>20</text><text>1</text>"
         "</svg>"),
    ],
)  # fmt: skip
def test_a_number_that_a_page_hides_is_not_admitted(name: str, page: str) -> None:
    text = read(name, data=page.encode()).text
    schema = {"fields": {"n": {"type": "integer"}}}
    item = {"field": "n", "value": "20",
            "evidence": {"start": 0, "end": len(text.encode()), "text": text}}  # fmt: skip
    assert gg.admit(text, schema, [item]).decisions[0].codes == ("VALUE_NOT_IN_EVIDENCE",)


HALF = "<mfrac><mn>1</mn><mn>2</mn></mfrac>"


@pytest.mark.parametrize(
    ("page", "text"),
    [
        (f"<math><mn>3</mn>{HALF}<mn>5</mn></math>", "3 1/2 5"),
        (f"<math display='block'><semantics><mrow><mn>3</mn><mstyle scriptlevel='0'>{HALF}</mstyle>"
         "</mrow></semantics></math>", "3 1/2"),
        # A sign or a space makes a number of a part. So a formula gives them only if a browser
        # shows it and each element in it.
        ("<math><msup><mn style='opacity:0'>20</mn><mn>1</mn></msup></math>", "201"),
        ("<math><msup><mn>20</mn><mrow><mn style='x'>1</mn></mrow></msup></math>", "201"),
        ("<math><msup><mtext><span>20</span></mtext><mn>1</mn></msup></math>", "201"),
        ("<math><msup><semantics><mrow/><mn>20</mn></semantics><mn>1</mn></msup></math>", "201"),
        ("<math><msup style='x'><mn>20</mn><mn>1</mn></msup></math>", "201"),
        ("<math><msup><mn style='x'>20</mn><msup><mn>3</mn><mn>1</mn></msup></msup></math>",
         "2031"),
        # A browser shows an exponent with one part or with three parts on one line.
        ("<math><msup><mn>20</mn><mn>1</mn><mn>3</mn></msup></math>", "2013"),
        ("<math><mfrac><mn>20</mn></mfrac></math>1", "201"),
        ("<math><msup><mn>20</mn>", "20"),
        # It shows no text outside a token.
        ("<math><msup>20<mn>1</mn></msup></math>", "201"),
        (f"<math>20{HALF}</math>", "201/2"),
        (f"<math><mn style='x'>20</mn>{HALF}</math>", "201/2"),
        (f"<math>{HALF}<mn style='x'>20</mn></math>", "1/220"),
        (f"<math>{HALF}</math><i style='x'>20</i>", "1/220"),
        # The other formulas of the page keep their signs.
        ("<math><msup><mn>10</mn><mn>9</mn></msup></math> "
         "<math><msup><mn style='x'>20</mn><mn>1</mn></msup></math> "
         "<math><msup><mn>10</mn><mn>6</mn></msup></math>", "10^9 201 10^6"),
        (f"<math><mn>3</mn><mrow mathsize='0'>{HALF}</mrow><mn>5</mn></math>", "3125"),
        (f"<math><mn>3</mn><mphantom>{HALF}</mphantom><mn>5</mn></math>", "3125"),
        (f"<math><semantics><mn>3</mn>{HALF}</semantics></math>", "312"),
        (f"3<div style='x'><math>{HALF}</math>5</div>", "3\n125"),
        (f"<body style='x'>3<math>{HALF}</math>5", "3125"),
        (f"3<svg><desc><math>{HALF}</math></desc></svg>5", "3125"),
        # A ``math`` in a drawing is no formula, and a browser shows no text of it.
        (f"<svg><text>3<math>{HALF}</math>5</text></svg>", "3125"),
    ],
)  # fmt: skip
def test_only_a_shown_formula_gives_a_space(page: str, text: str) -> None:
    assert html_text(page) == text
    assert html_nodes(page)[0] == text


@pytest.mark.parametrize(
    ("page", "text"),
    [
        # A ``span`` ends a formula, but not in an element that has HTML in it.
        ("<math><annotation-xml>10<span>1</span><button>12</button>", "101  12"),
        ("<math><desc>10<span>1</span><button>12</button>", "101  12"),
        ("<math><annotation-xml encoding='text/HTML'>10<span>1</span><button>12</button>", "10112"),
        ("<svg><desc>10<span>1</span><button>12</button>", "10112"),
        # A ``</li>`` ends no item outside the open list.
        ("<ul><li style='x'><ul>0</li>10<button>12</button>", "0\n1012"),
        # The first of four equal elements ends at its own end tag.
        ("<b style='x'><b><b><b><b>1</b></b></b></b>0<button>12</button></b>", "1012"),
        ("<p><b>10</p></b><button>12</button>", "10\n\n12"),  # no element is open at ``</b>``
        ("<a>1<x-y><table><a></a></table><a>0</a><button>12</button></x-y>", "1\n\n012"),
        # A browser that does not know ``search`` ends the ``option`` in it.
        ("<search><button>10</button>12</search>", "10  12"),
        ("<option>10<search>1</option></search>5</option>12", "101512"),
        ("<b>10<search>1</b><button>12</button></search>", "10112"),
    ],
)
def test_the_open_elements_are_those_of_a_browser(page: str, text: str) -> None:
    assert html_text(page) == text


def test_each_special_element_of_html_stops_an_end_tag() -> None:
    from groundgate.read.nesting import SPECIAL

    html = {
        "address", "applet", "area", "article", "aside", "base", "basefont", "bgsound",
        "blockquote", "body", "br", "button", "caption", "center", "col", "colgroup", "dd",
        "details", "dir", "div", "dl", "dt", "embed", "fieldset", "figcaption", "figure",
        "footer", "form", "frame", "frameset", "h1", "h2", "h3", "h4", "h5", "h6", "head",
        "header", "hgroup", "hr", "html", "iframe", "img", "input", "keygen", "li", "link",
        "listing", "main", "marquee", "menu", "meta", "nav", "noembed", "noframes", "noscript",
        "object", "ol", "p", "param", "plaintext", "pre", "script", "search", "section",
        "select", "source", "style", "summary", "table", "tbody", "td", "template", "textarea",
        "tfoot", "th", "thead", "title", "tr", "track", "ul", "wbr", "xmp",
    }  # fmt: skip
    no_content = {
        "area", "base", "basefont", "bgsound", "br", "col", "embed", "hr", "img", "input",
        "keygen", "link", "meta", "param", "source", "track", "wbr",
    }  # fmt: skip
    # The reader keeps no place for these, or reads no tag in them.
    apart = {
        "body", "frame", "frameset", "head", "html", "noembed", "noframes", "noscript",
        "script", "style", "template", "title",
    }  # fmt: skip
    headings = {f"h{n}" for n in range(1, 7)}  # one name, ``h``, for the six
    assert html - no_content - apart - headings == SPECIAL - {"h"}


@pytest.mark.parametrize("piece", ["<div>", "<x{}>", "<table><td>"])
def test_the_open_elements_of_a_page_have_a_limit(piece: str) -> None:
    from groundgate.read.nesting import MAX_OPEN

    page = "".join(piece.format(n) for n in range(MAX_OPEN))
    if piece != "<table><td>":
        assert html_text(page + "10") == "10"
    with pytest.raises(ReadError, match="more than 65536 open elements"):
        html_text(page + "<b>10")


@pytest.mark.parametrize(
    ("page", "text"),
    [
        ("<svg><![CDATA[ > ]]></svg>10<button>20</button>", "1020"),
        ("10<!-- --><button>20</button>", "10  20"),
        ("10<!-- --!><button>20</button><!-- -->", "10  20"),
        ("<noscript><b>a</b></noscript>10<button>20</button>", "10  20"),
    ],
)
def test_a_page_that_a_browser_reads_as_different_tags_gets_no_space(page: str, text: str) -> None:
    assert html_text(page) == text
    assert html_nodes(page)[0] == text


def test_a_comment_that_a_browser_ends_early_gives_no_space() -> None:
    """A browser ends the comment at ``<!-->``, so the ``xmp`` is open and has no button in it.
    Some versions of ``html.parser`` read a button there."""
    assert html_text("10<!--><xmp>--><button>20</button></xmp>") in (
        "1020",
        "10--><button>20</button>",
    )


def test_closed_elements_do_not_count_for_the_limit() -> None:
    assert html_text("<span><button>5</button></span>" * 70_000).split() == ["5"] * 70_000
