"""The Docling adapter (#878): the mapping of a DoclingDocument to the text, the places, the doubt
and the nodes. The documents here are plain JSON, so these tests need no docling package."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from groundgate import admit
from groundgate.adapters import docling
from groundgate.adapters.docling import PageWord, convert, page_words, read_docling
from groundgate.canonical import digest
from groundgate.extract.structure import propose
from groundgate.model import Schema
from groundgate.read import ReadError, bound
from groundgate.read.document import Document, DocumentError
from groundgate.store import key

HEIGHT = 800.0


def box(left: float, top: float, right: float, bottom: float) -> dict[str, Any]:
    """A box as Docling gives it for a text item: from the bottom-left of the page."""
    return {"l": left, "t": HEIGHT - top, "r": right, "b": HEIGHT - bottom,
            "coord_origin": "BOTTOMLEFT"}  # fmt: skip


def text(label: str, words: str, at: Any, page: int = 1, **more: Any) -> dict[str, Any]:
    prov = [{"page_no": page, "bbox": box(*at), "charspan": [0, len(words)]}]
    return {"label": label, "text": words, "orig": words, "prov": prov, "children": [],
            "content_layer": "body", "parent": {"$ref": "#/body"}, **more}  # fmt: skip


def made(texts: list[Any], tables: Any = (), groups: Any = (), pages: int = 1) -> dict[str, Any]:
    """An exported document. The body has each item that no other item has as a child."""
    document: dict[str, Any] = {"texts": texts, "tables": list(tables), "groups": list(groups)}
    below = {
        c["$ref"] for part in document.values() for item in part for c in item.get("children", [])
    }
    refs = [f"#/{k}/{n}" for k in ("texts", "tables", "groups") for n in range(len(document[k]))]
    size = {"width": 600.0, "height": HEIGHT}
    return {
        **document,
        "body": {"children": [{"$ref": r} for r in refs if r not in below]},
        "pages": {str(n): {"page_no": n, "size": size} for n in range(1, pages + 1)},
    }


def line(words: str, left: float, top: float, confidence: float | None = None) -> list[PageWord]:
    """The page words of one line. Each letter is 5 points wide and 10 points high."""
    out, x = [], left
    for word in words.split():
        out.append(PageWord(word, (x, top, x + 5 * len(word), top + 10), confidence))
        x += 5 * len(word) + 5
    return out


def cell(words: str, row: int, column: int, at: Any = None, **more: Any) -> dict[str, Any]:
    return {"text": words, "start_row_offset_idx": row, "end_row_offset_idx": row + 1,
            "start_col_offset_idx": column, "end_col_offset_idx": column + 1,
            "bbox": None if at is None else dict(zip("ltrb", at, strict=True)), **more}  # fmt: skip


def table(cells: list[Any], rows: int, columns: int, page: int = 1) -> dict[str, Any]:
    prov = [{"page_no": page, "bbox": box(0, 100, 600, 200), "charspan": [0, 0]}]
    return {"label": "table", "prov": prov, "children": [], "content_layer": "body",
            "data": {"table_cells": cells, "num_rows": rows, "num_cols": columns}}  # fmt: skip


def of(nodes: list[dict[str, Any]], words: str, kind: str) -> list[str]:
    data = words.encode("utf-8")
    return [data[n["start"] : n["end"]].decode("utf-8") for n in nodes if n["kind"] == kind]


def test_text_items_give_one_text_with_places_and_nodes() -> None:
    document = made(
        [
            text("title", "Café fees", (50, 20, 200, 30)),
            text("section_header", "Late books", (50, 40, 200, 50), level=2),
            text("text", "The late fee is $2.00 a week.", (50, 60, 300, 70)),
        ]
    )
    words = {
        1: line("Café fees", 50, 20)
        + line("Late books", 50, 40)
        + line("The late fee is $2.00 a week.", 50, 60)
    }
    extracted, nodes, doubt = convert(document, words)
    assert extracted.text == "Café fees\n\nLate books\n\nThe late fee is $2.00 a week."
    assert doubt == [] and extracted.warnings == ()
    assert extracted.completeness == {"status": "complete", "missing": []}
    assert [(n["kind"], n.get("level")) for n in nodes] == [
        ("heading", 1), ("heading", 3), ("paragraph", None),
    ]  # fmt: skip
    assert extracted.layout is not None
    assert extracted.layout.document_sha256 == digest("document", {"text": extracted.text})
    data = extracted.text.encode("utf-8")
    start = data.index(b"$2.00")
    (place,) = extracted.layout.locate(start, start + 5)
    assert (place.page, place.x0, place.top, place.x1, place.bottom) == (1, 130, 60, 155, 70)


def test_a_word_is_in_doubt_if_the_text_layer_does_not_have_it_there() -> None:
    document = made([text("text", "Total 125.00 USD", (50, 20, 200, 30))])
    # the page has 120.00 at the item, and 125.00 at another place
    words = {1: line("Total 120.00 USD", 50, 20) + line("125.00", 50, 300)}
    extracted, _, doubt = convert(document, words)
    # two words of the page are not in the text, so each word of the page is in doubt
    assert doubt == [
        {"start": start, "end": end, "confidence": 0} for start, end in ((0, 5), (6, 12), (13, 16))
    ]
    assert extracted.layout is not None
    (place,) = extracted.layout.locate(6, 12)
    assert (place.x0, place.x1) == (50, 200)  # the box of the item
    assert extracted.warnings == (
        "page 1: docling left out 2 of the words of the page, so this page and the pages beside it "
        "are in doubt",
    )


def test_the_gate_sends_a_word_of_the_model_to_review() -> None:
    document = made([text("text", "Total: 125.00 USD", (50, 20, 200, 30))])
    schema = {"fields": {"total": {"type": "number", "unit": "USD", "aliases": ["Total"]}}}
    evidence = [{"text": "125.00 USD"}, {"role": "field", "text": "Total"}]
    candidate = {"id": "t", "field": "total", "value": "125.00", "unit": "USD"}
    candidate |= {"evidence": evidence}
    outcomes = []
    for page in ("Total: 125.00 USD", "Total: 120.00 USD"):
        extracted, _, doubt = convert(document, {1: line(page, 50, 20)})
        receipt = admit(extracted.text, schema, [candidate], doubt=doubt)
        outcomes.append(receipt.decisions[0].outcome)
    assert outcomes == ["admitted", "needs_verification"]


def decide(items: list[Any], words: dict[int, list[PageWord]], pages: int = 1) -> Any:
    """The decision on the fee 5 USD, with the doubt of the reading and without it."""
    extracted, _, doubt = convert(made(items, pages=pages), words)
    schema = {"fields": {"fee": {"type": "number", "unit": "USD", "aliases": ["Fee"]}}}
    row = {"id": "c", "field": "fee", "value": "5", "unit": "USD",
           "evidence": [{"text": "5 USD"}, {"role": "field", "text": "Fee"}]}  # fmt: skip
    return [admit(extracted.text, schema, [row], doubt=d).decisions[0].outcome for d in ([], doubt)]


FEE = text("text", "Fee 5 USD", (50, 20, 200, 30))
SIGNED = line("Fee", 50, 20) + line("-", 70, 20) + line("5 USD", 76, 20)


def test_a_word_that_docling_leaves_out_does_not_change_a_value() -> None:
    assert decide([FEE], {1: line("Fee 5 USD", 50, 20)}) == ["admitted", "admitted"]
    assert decide([FEE], {1: SIGNED}) == ["admitted", "needs_verification"]
    # the gate reads the scale word of a number also from the next page and from the page before
    plain, scale = line("Fee 5 USD", 50, 20), line("million", 50, 20)
    other = line("other", 90, 20)
    after, before = text("text", "other", (90, 20, 200, 30), page=2), dict(FEE)
    assert decide([FEE, after], {1: plain, 2: scale + other}, 2) == [
        "admitted", "needs_verification",
    ]  # fmt: skip
    before["prov"] = [{**FEE["prov"][0], "page_no": 2}]
    first = text("text", "other", (90, 20, 200, 30))
    assert decide([first, before], {1: scale + other, 2: plain}, 2) == [
        "admitted", "needs_verification",
    ]  # fmt: skip
    # a page between them has no text, and the page after the next one is not in doubt
    far = text("text", "other", (90, 20, 200, 30), page=3)
    assert decide([FEE, far], {1: plain, 2: scale, 3: other}, 3)[1] == "needs_verification"
    end = text("text", "last", (90, 20, 200, 30), page=3)
    three = {1: plain, 2: other, 3: scale + line("last", 90, 20)}
    assert decide([FEE, after, end], three, 3) == ["admitted", "admitted"]


def test_a_sign_that_docling_puts_in_another_block_does_not_change_a_value() -> None:
    sign = text("text", "-", (69, 20, 76, 30))
    for items in ([FEE, sign], [sign, FEE]):
        assert decide(items, {1: SIGNED}) == ["admitted", "needs_verification"]


def test_the_columns_of_a_page_are_not_in_doubt() -> None:
    """Two lines at one height, with more space between them than between two words."""
    items = [text("text", "Fee 5 USD", (50, 20, 100, 30)),
             text("text", "Open all day", (50, 40, 110, 50)),
             text("text", "Closed", (120, 20, 150, 30))]  # fmt: skip
    words = {1: line("Fee 5 USD", 50, 20) + line("Closed", 120, 20)
             + line("Open all day", 50, 40)}  # fmt: skip
    assert convert(made(items), words)[2] == []


def test_a_word_that_docling_joined_at_a_line_end_is_the_only_one_in_doubt() -> None:
    document = made([text("text", "The payment is late", (50, 20, 200, 50))])
    words = {1: line("The pay-", 50, 20) + line("ment is late", 50, 40)}
    extracted, _, doubt = convert(document, words)
    assert extracted.warnings == ()
    assert doubt == [{"start": 4, "end": 11, "confidence": 0}]


def test_ocr_words_keep_the_confidence_of_the_engine() -> None:
    document = made([text("text", "Fee 7.50 paid", (50, 20, 200, 30))])
    words = line("Fee", 50, 20, 1.0) + line("7.50", 70, 20, 0.62) + line("paid", 95, 20)
    _, _, doubt = convert(document, {1: words})
    assert doubt == [{"start": 4, "end": 8, "confidence": 0.62}]


def test_a_token_of_several_page_words_takes_the_lowest_confidence() -> None:
    document = made([text("text", "$7.50", (50, 20, 200, 30))])
    words = line("$", 50, 20, 0.9) + line("7.50", 55, 20, 0.8)
    extracted, _, doubt = convert(document, {1: words})
    assert doubt == [{"start": 0, "end": 5, "confidence": 0.8}]
    assert extracted.layout is not None
    (place,) = extracted.layout.locate(0, 5)
    assert (place.x0, place.x1) == (50, 75)


def test_each_page_word_proves_one_token() -> None:
    document = made([text("text", "5.00 5.00", (50, 20, 200, 30))])
    _, _, doubt = convert(document, {1: line("5.00", 50, 20)})
    assert doubt == [{"start": 5, "end": 9, "confidence": 0}]


def test_a_table_gives_rows_and_cells_at_their_columns() -> None:
    cells = [
        cell("2026", 0, 1, (100, 100, 150, 110), column_header=True),
        cell("Late fee", 1, 0, (10, 120, 90, 130), row_header=True),
        cell("2.00", 1, 1, (100, 120, 150, 130)),
    ]
    words = {1: line("2026", 100, 100) + line("Late fee", 10, 120) + line("2.00", 100, 120)}
    extracted, nodes, doubt = convert(made([], [table(cells, 2, 2)]), words)
    assert extracted.text == "\t2026\nLate fee\t2.00" and doubt == []
    found = [n for n in nodes if n["kind"] == "cell"]
    assert [(n["row"], n["column"], n["header"]) for n in found] == [
        (0, 0, None), (0, 1, True), (1, 0, True), (1, 1, False),
    ]  # fmt: skip
    assert of(nodes, extracted.text, "cell") == ["", "2026", "Late fee", "2.00"]


def test_a_spanned_cell_is_one_cell() -> None:
    wide = {**cell("Fees", 0, 0), "end_col_offset_idx": 2}
    document = made([], [table([wide, cell("a", 1, 0), cell("b", 1, 1)], 2, 2)])
    extracted, nodes, _ = convert(document, {1: []})
    assert extracted.text == "Fees\na\tb"
    assert [n["columns"] for n in nodes if n["kind"] == "cell"] == [2, 1, 1]


@pytest.mark.parametrize(
    ("cells", "why"),
    [
        ([cell("a", 0, 0), cell("b", 0, 0)], "two table cells are at one place"),
        ([cell("a", 0, 5)], "outside the grid"),
    ],
)
def test_a_wrong_table_is_an_error(cells: list[Any], why: str) -> None:
    with pytest.raises(ReadError, match=why):
        convert(made([], [table(cells, 2, 2)]), {1: []})


def test_list_items_are_in_one_list() -> None:
    of_list = {"parent": {"$ref": "#/groups/0"}}
    texts = [
        text("list_item", "One day", (50, 20, 200, 30), **of_list, marker="1."),
        text("list_item", "Two days", (50, 40, 200, 50), **of_list),
        text("text", "After", (50, 60, 200, 70)),
    ]
    texts[0]["orig"] = "1. One day"  # the page has the marker
    group = {"label": "list", "children": [{"$ref": "#/texts/0"}, {"$ref": "#/texts/1"}]}
    document = made(texts, groups=[group])
    document["body"]["children"].reverse()  # the list is first
    extracted, nodes, _ = convert(document, {1: []})
    assert extracted.text == "1. One day\n\nTwo days\n\nAfter"
    assert [n["kind"] for n in nodes] == ["list", "item", "item", "paragraph"]
    assert [n["parent"] for n in nodes] == [None, 0, 0, None]


def test_an_item_on_two_pages_gives_a_block_on_each_page() -> None:
    item = text("text", "The fee is five dollars", (50, 700, 200, 710))
    item["prov"] = [
        {"page_no": 1, "bbox": box(50, 700, 200, 710), "charspan": [0, 10]},
        {"page_no": 2, "bbox": box(50, 20, 200, 30), "charspan": [11, 23]},
    ]
    words = {1: line("The fee is", 50, 700), 2: line("five dollars", 50, 20)}
    extracted, _, doubt = convert(made([item], pages=2), words)
    assert extracted.text == "The fee is\n\ffive dollars" and doubt == []
    assert extracted.layout is not None
    assert [extracted.layout.page_at(n) for n in (0, 15)] == [1, 2]


def test_a_page_that_the_caller_did_not_ask_for_gives_no_text() -> None:
    item = text("text", "The fee is five dollars", (50, 700, 200, 710))
    item["prov"] = [
        {"page_no": 1, "bbox": box(50, 700, 200, 710), "charspan": [0, 10]},
        {"page_no": 2, "bbox": box(50, 20, 200, 30), "charspan": [11, 23]},
    ]
    last = text("text", "End", (50, 20, 200, 30), page=3)
    wrong = table([cell("a", 0, 0), cell("b", 0, 0)], 1, 1, page=2)
    words = {
        1: line("The fee is", 50, 700),
        2: line("five dollars", 50, 20),
        3: line("End", 50, 20),
    }
    document = made([item, last], [wrong], pages=3)
    extracted, _, doubt = convert(document, words, keep=[1, 3])
    assert extracted.text == "The fee is\n\fEnd" and doubt == []
    assert extracted.layout is not None
    assert [page.number for page in extracted.layout.pages] == [1, 3]
    extracted, _, _ = convert(made([item, last], pages=3), words, keep=[2])
    assert extracted.text == "five dollars"


def test_a_page_with_no_text_is_missing_with_its_reason() -> None:
    words = {1: line("Page one", 50, 20), 2: [], 3: line("lost", 50, 20), 4: [], 5: []}
    document = made([text("text", "Page one", (50, 20, 200, 30))], pages=5)
    for ocr, reason in ((False, "ocr_off"), (True, "ocr_no_text")):
        extracted, _, _ = convert(document, words, [2], [2, 5], ocr=ocr)
        assert extracted.completeness == {
            "status": "partial",
            "missing": [
                {"page": 2, "reason": reason},
                {"page": 3, "reason": "no_text_layer"},
                {"page": 5, "reason": "no_text_layer"},
            ],
        }


def test_hidden_content_is_not_in_the_text() -> None:
    document = made([text("text", "secret", (0, 0, 9, 9), content_layer="invisible")])
    extracted, nodes, _ = convert(document, {1: []})
    assert extracted.text == "" and nodes == []
    rect = {f"r_{a}{n}": v for n, (x, y) in enumerate([(0, 10), (20, 10), (20, 0), (0, 0)])
            for a, v in (("x", x), ("y", y))}  # fmt: skip
    seen = {"text": "seen", "rect": {**rect, "coord_origin": "BOTTOMLEFT"}, "from_ocr": False}
    hidden = {**seen, "text": "hidden", "rendering_mode": 3}
    engine = {**seen, "text": "engine", "from_ocr": True, "confidence": 0.5}
    page = {"word_cells": [seen, hidden], "textline_cells": [seen, engine]}
    assert page_words(page, 100) == [
        PageWord("seen", (0, 90, 20, 100)),
        PageWord("engine", (0, 90, 20, 100), 0.5),
    ]


@pytest.mark.parametrize("wrong", [{}, {"pages": {}, "body": {"children": [{"$ref": "x"}]}}])
def test_other_json_is_an_error(wrong: dict[str, Any]) -> None:
    with pytest.raises(ReadError, match="not a DoclingDocument"):
        convert(wrong, {})


def test_groups_that_go_round_end() -> None:
    ring = {"label": "list", "children": [{"$ref": "#/groups/0"}]}
    document = made([], groups=[ring])
    document["body"]["children"] = [{"$ref": "#/groups/0"}]
    assert convert(document, {1: []})[0].text == ""


# The object and the run


def obj(**option: Any) -> tuple[dict[str, Any], str]:
    model = {"name": "a/model.safetensors", "sha256": "sha256:" + "0" * 64}
    docling_option = {"pipeline": "standard", "ocr": False, "models": [model], **option}
    return {
        "format": "document@1", "source": key("source@1", b"pdf"), "text": key("text@1", b"x"),
        "reader": docling.reader("2.158.0", None), "nodes": [], "doubt": [],
        "options": {"pages": None, "docling": docling_option},
    }, "x"  # fmt: skip


def test_the_document_names_the_version_the_pipeline_and_the_models() -> None:
    good, words = obj()
    document = Document.from_dict(good, words)
    assert document.reader["version"].endswith("+docling.2.158.0")
    assert document.options["docling"]["models"][0]["name"] == "a/model.safetensors"
    assert docling.reader("2", "5.5.2")["version"].endswith("+docling.2+tesseract.5.5.2")


@pytest.mark.parametrize(
    "option",
    [{"ocr": 1}, {"pipeline": None}, {"models": None}, {"models": [{"name": "a"}]},
     {"models": [{"name": "a", "sha256": "0"}]}, {"more": 1}],
)  # fmt: skip
def test_a_wrong_docling_option_is_an_error(option: dict[str, Any]) -> None:
    with pytest.raises(DocumentError):
        Document.from_dict(*obj(**option))


def test_the_weights_have_their_digests(tmp_path: Path) -> None:
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "model.safetensors").write_bytes(b"weights")
    (tmp_path / "a.json").write_text(json.dumps({}))
    assert docling.weights(tmp_path) == [
        {"name": "b/model.safetensors",
         "sha256": "sha256:9a129038d9a00aed0cf6a7ea059ca50a813449061ab87848cf1a13eafdf33b2c"}
    ]  # fmt: skip


def test_extract_uses_the_tables_of_a_reading_of_the_child() -> None:
    """The process of the caller checks the reading of the child, so its tables are verified."""
    cells = [cell("2026", 0, 1, (100, 100, 150, 110), column_header=True),
             cell("Revenue", 1, 0, (10, 120, 90, 130), row_header=True),
             cell("5", 1, 1, (100, 120, 150, 130))]  # fmt: skip
    words = {1: line("2026", 100, 100) + line("Revenue", 10, 120) + line("5", 100, 120)}
    extracted, nodes, doubt = convert(made([], [table(cells, 2, 2)]), words)
    found, _ = obj()
    found |= {"text": key("text@1", extracted.text.encode()), "nodes": nodes, "doubt": doubt}
    assert extracted.layout is not None
    sent = {"text": extracted.text, "layout": extracted.layout.to_dict(), "warnings": [],
            "ocr": None, "completeness": extracted.completeness, "document": found}  # fmt: skip

    def load(source: bytes) -> Document:
        out = json.dumps(sent).encode()
        path = Path("a.pdf")
        return bound._load(path, "pdf", out, source, ocr=False, document=True, docling=True)[1]

    schema = Schema.from_dict(
        {"fields": {"revenue": {"type": "number", "aliases": ["Revenue"], "keys": ["2026"]}}}
    )
    (row,) = propose(extracted.text, load(b"pdf"), schema)
    assert (row["field"], row["key"], row["value"]) == ("revenue", "2026", "5")
    assert propose(extracted.text, Document.from_dict(found, extracted.text), schema) == []
    with pytest.raises(ReadError, match="document source"):
        load(b"another file")


def test_the_run_takes_only_a_pdf_and_a_model_folder(tmp_path: Path) -> None:
    with pytest.raises(ReadError, match="reads only PDF files"):
        read_docling(tmp_path / "a.docx", artifacts=tmp_path)
    with pytest.raises(ReadError, match="no folder with the models"):
        read_docling(tmp_path / "a.pdf", artifacts=tmp_path / "no", data=b"%PDF-1.4")
