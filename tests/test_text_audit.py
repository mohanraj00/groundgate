"""The audit of a PDF text layer with OCR of the page image (#879)."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from itertools import product
from pathlib import Path
from typing import Any

import pytest
from test_read_ocr import HEADER, _fake, _gray, _row
from text_audit_search import LINES, SMALL, gaps, given, numbers, placed, search, search_lines

from groundgate import PacketError, admit
from groundgate.canonical import jcs
from groundgate.cli import main
from groundgate.completeness import check_completeness, completeness_of
from groundgate.read import ReadError, read
from groundgate.read import ocr as ocr_module
from groundgate.read import pdf as pdf_module
from groundgate.read.document import Document, DocumentError, read_document
from groundgate.read.layout import Box
from groundgate.read.pdf import add_audit_doubt
from groundgate.read.text_audit import MOST, agreement, audit, audit_pages
from groundgate.store import FolderStore
from groundgate.store.packets import admit_packet, load_reading

from pdfgen import make_pdf, make_scan

NEEDS_TESSERACT = pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="the tesseract program is not installed"
)
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="the fake program is a shell script")
Found = tuple[str, Box]


def at(text: str, x0: float, x1: float, top: float = 100, height: float = 10) -> Found:
    return text, Box(1, x0, top, x1, top + height)


def reads(text: str) -> set[tuple[float, str | None]]:
    """Each value and unit that the gate admits for a number of ``text``, with nothing in doubt."""
    values = {n * sign for n in {*numbers(text), 0, 1, 5} for sign in (1, -1)}
    out: set[tuple[float, str | None]] = set()
    for found in re.finditer(r"[$(-]*([0-9][0-9.,]*)[)%]*", text):
        starts, ends = {found.start(), found.start(1)}, {found.end(), found.end(1), len(text)}
        spans = [[5 + len(text[:n].encode()) for n in span] for span in product(starts, ends)]
        for (start, end), value, unit in product(spans, values, (None, "USD", "%")):
            with_unit = {"unit": unit} if unit else {}
            field = {"type": "number", "aliases": ["Fee"], **with_unit}
            row = {"id": "c1", "field": "fee", "value": int(value) if value % 1 == 0 else value,
                   **with_unit, "evidence": [
                       {"source": "document", "role": "value", "start": start, "end": end},
                       {"source": "document", "role": "field", "start": 0, "end": 3}]}  # fmt: skip
            (decision,) = admit(f"Fee: {text}\n", {"fields": {"fee": field}}, [row]).decisions
            if decision.outcome == "admitted":
                out.add((value, unit))
    return out


def line(words: list[Found]) -> str:
    return "".join(gap + word for gap, (word, _) in zip(gaps(words), words, strict=True))


@pytest.mark.parametrize(
    ("words", "seen", "want"),
    [
        # the same words, with another case, quote, dash and end
        ([at("Fee", 0, 20)], [at("FEE", 1, 21)], [True]),
        ([at("lessor" + chr(0x2019) + "s", 0, 40)], [at("lessor's", 0, 40)], [True]),
        ([at("total,", 0, 30)], [at("total:", 0, 30)], [True]),
        ([at("A\u2013B", 0, 30)], [at("A-B", 0, 30)], [True]),
        # a mark between two letters counts: the gate reads a string value as it is
        ([at("ABCD", 0, 40)], [at("AB-CD", 0, 40)], [False]),
        ([at("AB-CD", 0, 40)], [at("ABCD", 0, 40)], [False]),
        ([at("AB.CD", 0, 40)], [at("AB CD", 0, 40)], [False]),
        ([at("1,180.", 0, 40)], [at("1,180", 0, 38)], [False]),
        # another digit, another separator and a lost sign
        ([at("1,180", 0, 40)], [at("1,130", 0, 40)], [False]),
        ([at("1,180", 0, 40)], [at("1.180", 0, 40)], [False]),
        ([at("-5", 0, 15)], [at("5", 8, 15)], [False]),
        ([at("(2,406)", 0, 50)], [at("2,406", 5, 45)], [False]),
        # the engine joins or divides the words
        ([at("$", 0, 8), at("95", 12, 30)], [at("$95", 0, 30)], [True, True]),
        ([at("$95", 0, 30)], [at("$", 0, 8), at("95", 12, 30)], [True]),
        # a gap inside a number gives another number, in each direction
        ([at("$12", 0, 20), at("345", 22, 40)], [at("$12345", 0, 40)], [False, False]),
        ([at("12345", 0, 40)], [at("12", 0, 18), at("345", 20, 40)], [False]),
        ([at("1,", 0, 10), at("234", 11, 30)], [at("1,234", 0, 30)], [False, False]),
        ([at("12", 0, 18), at("345", 20, 40)], [at("12", 0, 18), at("345", 20, 40)], [True, True]),
        ([at("$12 345", 0, 40)], [at("$12345", 0, 40)], [False]),
        ([at("-", 0, 4), at("$95", 6, 30)], [at("-$95", 0, 30)], [False, False]),
        ([at("(", 0, 4), at("95)", 6, 30)], [at("(95)", 0, 30)], [False, False]),
        ([at("(", 0, 4), at("note)", 6, 30)], [at("(note)", 0, 30)], [True, True]),
        # no OCR word at the place: beside, on another line, and no OCR word on the page
        ([at("95", 0, 20)], [at("95", 60, 80)], [False]),
        ([at("95", 0, 20)], [at("95", 0, 20, top=130)], [False]),
        ([at("95", 0, 20)], [], [False]),
        ([], [at("95", 0, 20)], []),
        # hidden text under a visible value: only the visible value agrees
        ([at("3,303.34", 0, 50), at("8,649.17", 0, 50)], [at("8,649.17", 0, 50)], [False, True]),
        # a small hidden digit in the box of a visible word
        ([at("1,180", 0, 40), at("7", 18, 19)], [at("1,180", 0, 40)], [True, False]),
        # an OCR word counts for one word, and no OCR word can be left at the place of a word
        ([at("111", 0, 30), at("111", 0, 30)], [at("111", 0, 30)], [True, False]),
        ([at("$1", 0, 60)], [at("$1", 0, 20), at("million", 25, 60)], [False]),
        ([at("95", 0, 30)], [at("95", 0, 20), at("%", 22, 30)], [False]),
        (
            [at("$1.", 0, 22), at("million", 25, 60)],
            [at("$1", 0, 20), at("million", 25, 60)],
            [False, True],
        ),
        # a leader dot or a bullet with no OCR word can be a hidden string value, and a sign too
        ([at(".", 0, 2), at("\u2022", 5, 9), at("\uf0a7", 9, 12)], [], [False, False, False]),
        # a row of leader dots that OCR reads with another count of dots
        ([at("........", 0, 40)], [at("......", 2, 38)], [True]),
        ([at("...", 0, 40)], [at("N/A", 2, 38)], [False]),
        ([at("-", 0, 2), at("$", 5, 9), at("(", 9, 12)], [], [False, False, False]),
        # a box with no width does not divide by zero
        ([at("x", 5, 5)], [at("x", 0, 10)], [True]),
    ],
)
def test_agreement(words: list[Found], seen: list[Found], want: list[bool]) -> None:
    assert agreement(words, seen) == want


@pytest.mark.parametrize(
    ("page", "other", "text"),
    [
        ("95", "95\u00b2", "{}"),  # a superscript, as of a footnote
        ("952", "95\u00b2", "{}"),
        ("-95", "\u00ad95", "{}"),  # a soft hyphen and each other dash is not a minus sign
        ("-95", "\u201095", "{}"),
        ("-95", "\u201395", "{}"),
        ("-95", "\u221295", "$1 {}"),  # "$1 -95" is a range, and "$1" with U+2212 and 95 is not
        ("$-", "$", "{}5"),
        ("million", "-million", "$1 {}"),  # the gate reads no scale in "$5 -million"
        ("USD", "USD.", "{} 5"),
        ("-95", "\u201495", "{}"),
        ("95-", "95", "{} 5"),  # a sign after the number
        ("95-", "95 -", "{}5"),
        ("1234", "1\u2009234", "{}"),  # a thin space
        ("$1 234", "$1\u2003234", "\t{}"),  # beside a tab, one is 1234 and the other is 1
        ("95%", "95", "{}"),
        ("1\u00bd", "11/2", "{}"),
        ("US$", "US\u20ac", "{} 5"),
        ("k%", "k", "$1 {}"),
        ("$1K", "$ 1K", "{}"),  # one is 1000, and the gate reads the other one as 1
        ("$1-$2", "$1\u2212$2", "{}"),  # a range, and a number with a sign
        ("$000", "$ 000", "{}"),  # a scale, and a number
        ("1\u65e5", "\u33e0", "{}"),  # one character that holds a number
        ("%", "\uff05", "$1 {}"),
        ("$95.", "$95", "{} million"),
    ],
)
def test_another_form_of_a_number_is_in_doubt(page: str, other: str, text: str) -> None:
    """``text`` is a place where the gate does not read the two forms in the same way."""
    assert reads(text.format(page)) != reads(text.format(other))
    for layer, seen in ((page, other), (other, page)):
        assert agreement([at(layer, 0, 40)], [at(seen, 0, 40)]) == [False]
    for same in (page, other):
        assert agreement([at(same, 0, 40)], [at(same, 0, 40)]) == [True]


@pytest.mark.parametrize(
    ("page", "other"), [("1.5", "1,5"), ("1,180.50", "1.180,50"), ("5m", "5M")]
)
def test_the_audit_is_stricter_than_the_gate(page: str, other: str) -> None:
    """These forms give an extra review. The gate reads them in the same way."""
    assert reads(page) == reads(other)
    assert agreement([at(page, 0, 40)], [at(other, 0, 40)]) == [False]


@pytest.mark.parametrize(
    ("one", "two", "value"),
    [
        ("$95", "$ 95", 95),
        ("$1 234", "$1\u00a0234", 1),
    ],
)
def test_the_gate_reads_the_same_number_in_a_permitted_form(one: str, two: str, value: int) -> None:
    assert agreement([at(one, 0, 40)], [at(two, 0, 40)]) == [True]
    schema = {"fields": {"fee": {"type": "number", "unit": "USD", "aliases": ["Fee"]}}}
    found = []
    for text in (one, two):
        row = {"id": "c1", "field": "fee", "value": value, "unit": "USD",
               "evidence": [{"text": text}, {"role": "field", "text": "Fee"}]}  # fmt: skip
        (decision,) = admit(f"Fee: {text}\n", schema, [row]).decisions
        found.append((decision.outcome, decision.codes))
    assert found[0] == found[1] == ("admitted", ())


def test_two_short_texts_that_agree_give_the_same_values() -> None:
    """The small form of the search. ``python tests/text_audit_search.py`` runs the full form."""
    count, groups, bad = search(SMALL)
    assert (count, bad) == (2294, [])
    assert groups == 12


def test_the_order_of_the_ocr_words_makes_no_difference() -> None:
    words = [at(str(n), n * 30, n * 30 + 10, top=(n % 4) * 20) for n in range(40)]
    assert agreement(words, words[::-1]) == [True] * 40


def test_completeness_takes_the_audited_pages() -> None:
    found = completeness_of("text", [(2, "ocr_off")], [3, 1])
    assert found == {"status": "partial", "missing": [{"page": 2, "reason": "ocr_off"}],
                     "audited": [1, 3]}  # fmt: skip
    assert check_completeness(found, "text") == found
    assert "audited" not in completeness_of("text")
    with pytest.raises(PacketError, match="page 2 is missing and audited"):
        check_completeness({**found, "audited": [2]}, "text")
    with pytest.raises(PacketError, match="must be a list"):
        check_completeness({**found, "audited": "1"}, "text")


# "Fee: $500" at the place where make_pdf writes it, and then one wrong digit. The numbers are
# pixels at 300 dpi.
RIGHT = (
    HEADER
    + _row(5, 1, 1, 1, 1, "300\t255\t105\t50", "96", "Fee:")
    + _row(5, 1, 1, 1, 2, "417\t255\t112\t50", "30", "$500")
)


def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tsv: str) -> Path:
    pytest.importorskip("pypdfium2")
    _fake(tmp_path, "tesseract 5.3.0", tsv)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    path = tmp_path / "fee.pdf"
    path.write_bytes(make_pdf([[(72, 720, "Fee: $500")]]))
    return path


@POSIX
def test_a_word_that_does_not_agree_is_doubt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = fake(tmp_path, monkeypatch, RIGHT)
    plain, before = read_document(path)
    extracted, document = read_document(path, audit=True)
    assert extracted.text == plain.text == "Fee: $500"
    # a low confidence of the engine is not a difference
    assert document.doubt == [] and extracted.warnings == ()
    assert extracted.completeness == {"status": "complete", "missing": [], "audited": [1]}
    assert document.options == {"pages": None, "ocr": False, "audit": True}
    assert document.reader["name"] == "groundgate.read+tesseract"
    assert before.options == {"pages": None} and before.reader["name"] == "groundgate.read"
    assert plain.completeness == {"status": "complete", "missing": []}

    fake(tmp_path, monkeypatch, RIGHT.replace("$500", "$600"))
    extracted, document = read_document(path, audit=True)
    assert document.doubt == [{"start": 5, "end": 9, "confidence": 0}]
    assert extracted.warnings == (
        "page 1: 1 of the words of the text layer do not agree with the page image",
    )


@POSIX
def test_the_audit_reads_each_character_of_the_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the gaps and the end that the reader gives the audit, with the words of the text layer, are
    # the text that the gate reads: before the first word, between the words, across an empty
    # page and a page break, in the cells of a table with empty cells, and after the last word
    path = fake(tmp_path, monkeypatch, RIGHT)
    table = [(300, 700, "Rate"), (400, 700, "Fee"), (72, 686, "Cash"), (300, 686, "1")]
    table += [(400, 686, "2"), (72, 672, "Debt"), (300, 672, "5")]
    path.write_bytes(make_pdf([table, [], [(72, 720, "Fee: $500")], table]))
    given: list[str] = []
    real = pdf_module.audit_pages

    def spy(pages: Any, end: str = "") -> list[list[bool]]:
        for words, between, _ in pages:
            given.extend(g + w for (w, _), g in zip(words, between, strict=True))
        given.append(end)
        return real(pages, end)

    monkeypatch.setattr(pdf_module, "audit_pages", spy)
    extracted, _ = read_document(path, audit=True)
    assert extracted.text.startswith("\tRate\tFee\n") and extracted.text.endswith("Debt\t5\t")
    assert "\n\f\n\f" in extracted.text  # the empty page
    assert "".join(given) == extracted.text
    assert given[-1] == "\t"  # the empty last cell


@POSIX
def test_a_loaded_audited_document_is_read_again_with_the_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = fake(tmp_path, monkeypatch, RIGHT)
    _, document = read_document(path, audit=True)
    obj, source = document.to_dict(), (path, path.read_bytes())

    def verified(**given: Any) -> bool:
        return Document.from_dict(obj, document.text, **given)._verified_reading is not None

    assert verified(source=source, ocr=True)
    assert not verified(source=source)  # the audit starts the OCR program
    for options in ({"pages": None, "audit": True}, {"pages": None, "ocr": False},
                    {"pages": None, "ocr": 1, "audit": True},
                    {"pages": None, "ocr": False, "audit": False}):  # fmt: skip
        with pytest.raises(DocumentError, match="option"):
            Document.from_dict({**obj, "options": options}, document.text)


@POSIX
def test_the_audit_and_ocr_share_the_page_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from groundgate.read.document import _read_document_here

    path = fake(tmp_path, monkeypatch, RIGHT)
    path.write_bytes(make_pdf([[(72, 720, "Fee: $500")], [(72, 720, "Fee: $500")]]))
    monkeypatch.setattr(ocr_module, "MAX_PAGES", 1)
    with pytest.raises(ReadError, match="page 2: OCR reads at most 1 pages"):
        _read_document_here(path, None, ocr=False, audit=True, data=None)


@POSIX
def test_a_scan_is_not_audited(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = fake(tmp_path, monkeypatch, RIGHT)
    path.write_bytes(make_scan([_gray()]))
    extracted, document = read_document(path, audit=True)
    assert extracted.completeness == {
        "status": "no_text", "missing": [{"page": 1, "reason": "ocr_off"}], "audited": [],
    }  # fmt: skip
    assert document.reader["name"] == "groundgate.read"  # no page went to the engine
    extracted, document = read_document(path, ocr=True, audit=True)
    assert extracted.completeness == {"status": "complete", "missing": [], "audited": []}
    assert [d["confidence"] for d in document.doubt] == [0.96, 0.3]  # of the engine


def test_the_audit_is_only_for_a_pdf(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_text("Fee: $500\n", encoding="utf-8")
    extracted, document = read_document(path, audit=True)
    assert document.options == {"pages": None}
    assert "audited" not in (extracted.completeness or {})


def test_a_box_with_too_many_ocr_words_is_in_doubt() -> None:
    words = [at("95", n * 10, n * 10 + 8, top=n * 10) for n in range(MOST + 1)]
    page = at(" ".join("95" for _ in words), 0, 1000, top=0, height=1000)
    assert agreement([page], words) == [False]
    page = at(" ".join("95" for _ in words[1:]), 0, 1000, top=0, height=1000)
    assert agreement([page], words[1:]) == [True]


@POSIX
def test_the_store_admit_takes_the_doubt_of_an_audited_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = fake(tmp_path, monkeypatch, RIGHT.replace("$500", "$600"))
    assert main(["read", "--audit", str(path)]) == 2
    assert "--audit needs --document" in capsys.readouterr().err
    store, text, model = (str(tmp_path / n) for n in ("store", "doc.txt", "doc.json"))
    command = ["read", "--audit", "--store", store, str(path), "-o", text, "--document", model]
    assert main(command) == 0
    reading = capsys.readouterr().out.strip()
    schema, candidates, out = (tmp_path / n for n in ("schema.json", "c.json", "receipt.json"))
    fee = {"type": "integer", "unit": "USD", "aliases": ["Fee"]}
    schema.write_text(json.dumps({"fields": {"fee": fee}}), encoding="utf-8")
    evidence = [{"text": "$500"}, {"role": "field", "text": "Fee"}]
    row = {"id": "c1", "field": "fee", "value": 500, "unit": "USD", "evidence": evidence}
    candidates.write_text(json.dumps([row]), encoding="utf-8")
    command = ["admit", "--store", store, "--reading", reading, text, str(schema),
               str(candidates), "-o", str(out)]  # fmt: skip
    assert main(command) == 0
    packet = capsys.readouterr().out.strip()
    receipt = json.loads(out.read_text(encoding="utf-8"))
    (decision,) = receipt["decisions"]
    assert (decision["outcome"], decision["codes"]) == ("needs_verification", ["READ_DOUBT"])
    assert receipt["completeness"] == {"status": "complete", "missing": [], "audited": [1]}
    assert receipt["document"]["doubt_sha256"] is not None
    given = tmp_path / "completeness.json"
    given.write_text(json.dumps(receipt["completeness"]), encoding="utf-8")
    assert main([*command, "--completeness", str(given)]) == 0
    assert capsys.readouterr().out.strip() == packet
    # the doubt of the caller cannot drop a span of the audit
    given.write_text("[]", encoding="utf-8")
    assert main([*command, "--doubt", str(given)]) == 2
    assert "each doubt span of the audited reading" in capsys.readouterr().err
    assert main([*command, "--doubt", model]) == 0
    assert capsys.readouterr().out.strip() == packet
    assert main(["verify", "--store", store, packet]) == 0
    assert main(["report", "--store", store, packet, "-o", str(tmp_path / "r.html")]) == 0
    page = (tmp_path / "r.html").read_text(encoding="utf-8")
    assert "text layer compared with OCR on 1 page" in page

    doc = Path(text).read_text(encoding="utf-8")
    schema_, rows = {"fields": {"fee": fee}}, [row]
    with FolderStore(Path(store)) as objects:  # the Python call has the same rule (#879)
        assert admit(doc, schema_, rows).decisions[0].outcome == "admitted"
        _, made = admit_packet(objects, doc, schema_, rows, reading=reading)
        assert made.decisions[0].codes == ("READ_DOUBT",)
        with pytest.raises(PacketError, match="each doubt span of the audited reading"):
            admit_packet(objects, doc, schema_, rows, reading=reading, doubt=[])
        with pytest.raises(PacketError, match="text"):
            admit_packet(objects, doc.encode(), schema_, rows, reading=reading)  # type: ignore[arg-type]
        unaudited = {"doubt": [], "options": {"pages": None}}
        for bad in ({"doubt": None}, {}, unaudited):  # a document model that another program wrote
            broken = json.loads(Path(model).read_text(encoding="utf-8"))
            del broken["doubt"]
            found = load_reading(objects, reading)
            found["document"] = objects.put("document@1", jcs({**broken, **bad}).encode())
            other = objects.put("reading@2", jcs(found).encode())
            with pytest.raises(PacketError, match="document model of the audited reading"):
                admit_packet(objects, doc, schema_, rows, reading=other)


@NEEDS_TESSERACT
def test_tesseract_agrees_with_a_right_text_layer_and_not_with_hidden_text(
    tmp_path: Path,
) -> None:
    pytest.importorskip("pypdfium2")
    lines = [(72, 720, "Rent of the garden shed: $1,180 per month"),
             (72, 690, "Deposit: $2,406.50")]  # fmt: skip
    path = tmp_path / "rent.pdf"
    path.write_bytes(make_pdf([lines]))
    assert read_document(path, audit=True)[1].doubt == []
    hidden = b"q BT /F1 12 Tf 3 Tr 300 690 Td ($9,999) Tj ET Q\n"
    path.write_bytes(make_pdf([lines], drawings=[hidden]))
    extracted, document = read_document(path, audit=True)
    assert "$9,999" in read(path).text
    data = extracted.text.encode("utf-8")
    assert [data[d["start"] : d["end"]] for d in document.doubt] == [b"$9,999"]
    schema = {"fields": {"deposit": {"type": "number", "unit": "USD", "aliases": ["Deposit"]}}}
    row = {"id": "c1", "field": "deposit", "value": 9999, "unit": "USD",
           "evidence": [{"text": "$9,999"}, {"role": "field", "text": "Deposit"}]}  # fmt: skip
    assert admit(extracted.text, schema, [row]).decisions[0].outcome == "admitted"
    (decision,) = admit(extracted.text, schema, [row], doubt=document.doubt).decisions
    assert decision.codes == ("READ_DOUBT",)


MARKS = [".", ",", ";", ":", "-", "\u2022", "\u00b7", "\u2026"]


@pytest.mark.parametrize(
    ("layer", "page"),
    [
        # a hidden mark between the words of a qualifier, and between a number and its scale word
        *((f"no more {mark} than $5", "no more than $5") for mark in MARKS),
        ("no more .... than $5", "no more than $5"),
        ("$5 . or less", "$5 or less"),
        ("$5 . million", "$5 million"),
        ("$5 • million", "$5 million"),
        # a mark that the page does not have in a word, at its end and before it
        ("no m.ore than $5", "no more than $5"),
        ("no more, than $5", "no more than $5"),
        ("no more; than $5", "no more than $5"),
        ("$5 m.illion", "$5 million"),
        ("$5 million", "$5 m.illion"),
        ("$5 -million", "$5 million"),
        # a hidden word, and a word that is another one on the page
        ("no more xx than $5", "no more than $5"),
        ("$5 xx million", "$5 million"),
        ("no more then $5", "no more than $5"),
    ],
)  # fmt: skip
def test_hidden_text_beside_a_value_does_not_admit_it(layer: str, page: str) -> None:
    """The gate admits a value from the layer only if it admits it from the page too."""
    seen = placed(page.split())
    words = _on(seen, layer.split())
    right = {value for _, value in given(seen, [True] * len(seen))}
    assert not {value for _, value in given(words, [True] * len(words))} <= right
    found = given(words, audit(words, gaps(words), seen))
    assert {value for _, value in found} <= right
    assert all(audit(words, gaps(words), words))


def _on(page: list[Found], layer: list[str]) -> list[Found]:
    """The words of the layer: each one at the place of the same word of the page, and a hidden one
    in the gap before the next word."""
    out, left = [], list(page)
    for word in layer:
        same = [w for w in left if _letters(w[0]) == _letters(word)]
        x = left[0][1].x0 if left else page[-1][1].x1 + 4
        out.append((word, same[0][1]) if same else at(word, x - 3, x - 1))
        left = left[left.index(same[0]) + 1 :] if same else left
    return out


def _letters(text: str) -> str:
    return "".join(c for c in text if c.isalnum() or c in "$%") or text


def test_one_hidden_word_never_gives_a_wrong_value() -> None:
    """The small form of the search. ``python tests/text_audit_search.py`` runs the full form."""
    count, wrong, missed = search_lines(LINES[1:10:2], [".", "xx"])
    assert missed == []
    assert (count, wrong) == (1147, 688)


@pytest.mark.parametrize(
    ("layer", "page", "ocr"),
    [
        ("no more xx than $5", "no more than $5", "no rnore than $5"),
        ("no more . than $5", "no more than $5", "no more tban $5"),
        ("$5 . million", "$5 million", "$5 mi11ion"),
    ],
)
def test_an_ocr_error_beside_hidden_text(layer: str, page: str, ocr: str) -> None:
    seen = placed(page.split())
    words = _on(seen, layer.split())
    read = [(text, box) for text, (_, box) in zip(ocr.split(), seen, strict=True)]
    assert given(words, [True] * len(words))
    assert given(words, audit(words, gaps(words), read)) == set()


def test_the_text_around_a_number_keeps_its_lines() -> None:
    page = [at("no", 0, 12), at("more", 16, 40), at("than", 44, 68), at("$5", 0, 12, top=130)]
    assert audit(page, ["\n\n", " ", " ", "\n"], page) == [True] * 4
    # a hidden word at the end of the first line, and a long hidden word before the value
    for word in ("\u2022", "x" * 60):
        layer = [*page[:3], at(word, 69, 70), page[3]]
        agrees = audit(layer, ["\n\n", " ", " ", " ", "\n"], page)
        assert agrees == [True, True, True, False, False]
    assert reads("no more than " + "x" * 60 + "\n$5") - reads("no more than\n$5")
    # a qualifier that only the page has, after the number and before it
    assert audit(page[3:], [""], [page[3], at("million", 16, 50, top=130)]) == [False]
    assert audit(
        [at("$5", 60, 72)], [""], [at("up", 0, 12), at("to", 16, 28), at("$5", 60, 72)]
    ) == [False]
    assert audit([at("$5", 60, 72)], [""], [at("Fee", 0, 18), at("$5", 60, 72)]) == [True]


def test_a_scale_word_on_the_next_page_is_read_with_the_number() -> None:
    one = [at("Fee:", 0, 30), at("$5", 34, 46)]
    dot, million = at(".", 0, 3), at("million", 6, 50)
    # the gate reads "$5" across the page break, and a hidden dot stops the scale word
    pages = [(one, ["", " "], one), ([dot, million], ["\n\f", " "], [million])]
    assert audit(*pages[0]) == [True, True]  # one page alone shows no difference
    assert audit_pages(pages) == [[True, False], [False, True]]  # the hidden dot is in doubt too
    shown = [(one, ["", " "], one), ([dot, million], ["\n\f", " "], [dot, million])]
    assert audit_pages(shown) == [[True, True], [True, True]]
    # a page with no audit keeps its words as they are
    assert audit_pages([(one, ["", " "], one), ([dot, million], ["\n\f", " "], None)]) == [
        [True, True],
        [True, True],
    ]


def test_a_minus_before_the_currency_sign_on_the_page_puts_the_amount_in_doubt() -> None:
    # signed_currency (SPEC §3.3): "-$ 5" on the page, "$ 5" in the text layer. OCR reads the
    # minus in the word of the currency sign, so the number itself must be in doubt too.
    layer = [at("Fee:", 0, 30), at("$", 40, 46), at("5", 52, 60)]
    page = [at("Fee:", 0, 30), at("-$", 34, 46), at("5", 52, 60)]
    assert audit(layer, ["", " ", " "], page) == [True, False, False]
    assert audit(page, ["", " ", " "], page) == [True, True, True]
    text = "Fee: $ 5"
    schema = {"fields": {"fee": {"type": "number", "unit": "USD"}}}
    candidate = {"id": "c", "field": "fee", "value": 5, "unit": "USD",
                 "evidence": [{"start": 7, "end": 8}]}  # fmt: skip
    policy = {"extra_checks": ["signed_currency"]}
    doubt = [{"start": 5, "end": 6, "confidence": 0}, {"start": 7, "end": 8, "confidence": 0}]
    decision = admit(text, schema, [candidate], policy, doubt=doubt).to_dict()["decisions"][0]
    assert decision["outcome"] == "needs_verification"


def test_a_tab_before_the_first_word_is_compared() -> None:
    # an empty first cell puts a tab at the start of the text. With signed_currency, the gate
    # reads "\t( 5 USD )" as negative and "( 5 USD )" as positive (SPEC §3.3)
    layer = [at("5", 10, 16), at("USD", 20, 40)]
    page = [at("(", 0, 6), *layer, at(")", 44, 50)]
    gaps = ["\t", " "]
    assert audit(layer, gaps, page) == [False, True]
    assert audit(layer, gaps, layer) == [True, True]
    schema = {"fields": {"fee": {"type": "number", "unit": "USD"}}}
    policy = {"extra_checks": ["signed_currency"]}
    outcomes = []
    for text in ("\t5 USD", "\t( 5 USD )"):
        start = text.index("5")
        candidate = {"id": "c", "field": "fee", "value": 5, "unit": "USD",
                     "evidence": [{"start": start, "end": start + 1}]}  # fmt: skip
        decision = admit(text, schema, [candidate], policy).to_dict()["decisions"][0]
        outcomes.append(decision["outcome"])
    assert outcomes[0] != outcomes[1]  # the gate reads the two texts in different ways


def test_a_tab_after_the_last_word_is_compared() -> None:
    # empty cells after the last word put a tab at the end of the text. With signed_currency,
    # the gate reads "( 5 USD )\t" as negative and "( 5 USD )" as positive (SPEC §3.3)
    layer = [at("5", 10, 16), at("USD", 20, 40)]
    page = [at("(", 0, 6), *layer, at(")", 44, 50)]
    assert audit(layer, ["", " "], page, "\t") == [False, True]
    assert audit(layer, ["", " "], layer, "\t") == [True, True]
    schema = {"fields": {"fee": {"type": "number", "unit": "USD"}}}
    policy = {"extra_checks": ["signed_currency"]}
    outcomes = []
    for text in ("5 USD\t", "( 5 USD )\t"):
        start = text.index("5")
        candidate = {"id": "c", "field": "fee", "value": 5, "unit": "USD",
                     "evidence": [{"start": start, "end": start + 1}]}  # fmt: skip
        decision = admit(text, schema, [candidate], policy).to_dict()["decisions"][0]
        outcomes.append(decision["outcome"])
    assert outcomes[0] != outcomes[1]  # the gate reads the two texts in different ways


def test_a_prefix_before_a_long_whitespace_run_is_compared() -> None:
    # the gate reads "Rs." before "5" across a run of 398 characters of page breaks
    gap = "\n\f" * 199
    words = [at("Fee:", 0, 30), at("Rs.", 34, 52), at("5", 0, 8, top=116)]
    gaps = ["", " ", gap + " "]
    assert audit(words, gaps, [words[0], words[2]]) == [True, False, False]
    assert audit(words, gaps, words) == [True, True, True]
    text = "Fee: Rs." + gap + " 5"
    schema = {"fields": {"fee": {"type": "number", "unit": "INR"}}}
    candidate = {"id": "c", "field": "fee", "value": 5, "unit": "INR",
                 "evidence": [{"start": len(text) - 1, "end": len(text)}]}  # fmt: skip
    doubt = [
        {"start": 5, "end": 8, "confidence": 0},
        {"start": len(text) - 1, "end": len(text), "confidence": 0},
    ]
    decision = admit(text, schema, [candidate], doubt=doubt).to_dict()["decisions"][0]
    assert decision["outcome"] == "needs_verification"


def test_a_between_far_before_a_number_in_its_sentence_is_compared() -> None:
    # the gate reads "between" six words before "5 and 10" with no limit of characters (SPEC
    # §4.2). Here the six words take 426 characters, and only the page shows "between".
    long = ["a" * 70] * 6
    page = [at("Between", 0, 40), *(at(w, 50 + 10 * i, 58 + 10 * i) for i, w in enumerate(long))]
    page += [at("5", 120, 126), at("and", 130, 150), at("10", 154, 166)]
    gaps = ["", *[" "] * 9]
    assert audit(page[1:], gaps[1:], page) == [True] * 6 + [False, True, False]
    assert audit(page, gaps, page) == [True] * 10
    text = " ".join(["Between", *long, "5", "and", "10"])
    schema = {"fields": {"fee": {"type": "number"}}}
    five = text.index(" 5 ") + 1
    candidate = {"id": "c", "field": "fee", "value": 5,
                 "evidence": [{"start": five, "end": five + 1}]}  # fmt: skip
    assert admit(text, schema, [candidate]).to_dict()["decisions"][0]["outcome"] != "admitted"


def test_a_unit_form_at_the_end_of_the_unit_search_is_compared() -> None:
    # the gate cuts its unit search after the window and the longest form, so "percent" of
    # "percentile" is a unit when the cut is directly after it. One more "x" on the page moves it.
    layer = [at("Fee:", 0, 30), at("5", 34, 40), at("x" * 22, 44, 150), at("percentile", 154, 200)]
    page = [*layer[:2], at("x", 44, 48), at("x" * 22, 52, 150), layer[3]]
    gaps = ["", " ", " ", " "]
    assert audit(layer, gaps, page) == [True, False, False, True]  # "x" is not one word on the page
    assert audit(layer, gaps, layer) == [True] * 4
    schema = {"fields": {"fee": {"type": "number", "unit": "%"}}}
    outcomes = []
    for text in ("Fee: 5 " + "x" * 22 + " percentile", "Fee: 5 x " + "x" * 22 + " percentile"):
        candidate = {"id": "c", "field": "fee", "value": 5, "unit": "%",
                     "evidence": [{"start": 5, "end": 6}]}  # fmt: skip
        outcomes.append(admit(text, schema, [candidate]).to_dict()["decisions"][0]["outcome"])
    assert outcomes[0] != outcomes[1]  # the gate reads the two texts in different ways


def test_the_audit_doubt_of_a_scanned_word_with_an_ocr_doubt_is_one_entry() -> None:
    # OCR read "$5" of a scanned page at 0.96; the audit across the page break doubts it too
    doubt = [
        {"start": 6, "end": 8, "confidence": 0.96},
        {"start": 20, "end": 23, "confidence": 0.5},
    ]
    add_audit_doubt(doubt, [(6, 8), (10, 17)])
    assert doubt == [
        {"start": 6, "end": 8, "confidence": 0},
        {"start": 10, "end": 17, "confidence": 0},
        {"start": 20, "end": 23, "confidence": 0.5},
    ]
    kept = [{"start": 1, "end": 2, "confidence": 0.9}]
    add_audit_doubt(kept, [])
    assert kept == [{"start": 1, "end": 2, "confidence": 0.9}]


def test_a_unit_after_a_long_word_is_compared_for_each_unit_window() -> None:
    # a policy can read a unit farther away than the default unit_window of 24 characters
    words = [at("5", 0, 8), at("x" * 30, 12, 200), at("USD", 204, 230)]
    assert audit(words, ["", " ", " "], words[:2]) == [False, True, False]
    assert audit(words, ["", " ", " "], words) == [True, True, True]


def test_a_unit_farther_than_the_audit_window_is_compared_in_its_sentence() -> None:
    # a policy can have a unit_window over 400: "USD" is 412 characters after the end of "5"
    words = [at("Fee:", 0, 30), at("5", 34, 42), at("x" * 410, 46, 400), at("USD", 404, 430)]
    gaps = ["", " ", " ", " "]
    assert audit(words, gaps, words[:3]) == [True, False, True, False]
    assert audit(words, gaps, words) == [True, True, True, True]
    text = "Fee: 5 " + "x" * 410 + " USD"
    schema = {"fields": {"fee": {"type": "number", "unit": "USD"}}}
    candidate = {"id": "c", "field": "fee", "value": 5, "unit": "USD",
                 "evidence": [{"start": 5, "end": 6}]}  # fmt: skip
    policy = {"unit_window": 500, "min_read_confidence": 1}
    doubt = [{"start": 5, "end": 6, "confidence": 0}, {"start": 418, "end": 421, "confidence": 0}]
    decision = admit(text, schema, [candidate], policy, doubt=doubt).to_dict()["decisions"][0]
    assert decision["outcome"] == "needs_verification"
    # the unit that starts exactly 400 characters after the number, at the edge of a near slice
    edge = [at("5", 0, 8), at("x" * 398, 12, 400), at("USD", 404, 430)]
    assert audit(edge, ["", " ", " "], edge[:2]) == [False, True, False]
    text = "5 " + "x" * 398 + " USD"
    candidate = {"id": "c", "field": "fee", "value": 5, "unit": "USD",
                 "evidence": [{"start": 0, "end": 1}]}  # fmt: skip
    doubt = [{"start": 0, "end": 1, "confidence": 0}, {"start": 401, "end": 404, "confidence": 0}]
    edge_policy = {"unit_window": 400, "min_read_confidence": 1}
    decision = admit(text, schema, [candidate], edge_policy, doubt=doubt).to_dict()["decisions"][0]
    assert decision["outcome"] == "needs_verification"
    # a far unit with a per-unit on the page only: USD in the text layer, USD/kg on the page
    per = [at("5", 0, 8), at("x" * 410, 12, 400), at("USD", 404, 430)]
    page = [*per, at("/kg", 432, 450)]
    assert audit(per, ["", " ", " "], page) == [False, True, True]
    assert audit(page, ["", " ", " ", ""], page) == [True, True, True, True]
    near = [at("5", 0, 8), at("USD", 12, 38), at("x" * 410, 42, 400), at("EUR", 404, 430)]
    assert audit(near, ["", " ", " ", " "], near[:3]) == [True, True, True, False]


@pytest.mark.parametrize(
    ("words", "seen"),
    [
        # the number of spaces in one word: "$5   million" has no scale word for the gate
        ([at("$5   million", 0, 60)], [at("$5", 0, 12), at("million", 18, 60)]),
        # a hidden currency sign, where the unit on the page is per kg
        (
            [at("$", 0, 1), at("5", 4, 10), at("USD", 14, 32), at("per", 36, 54), at("kg", 58, 70)],
            [at("5", 4, 10), at("USD", 14, 32), at("per", 36, 54), at("kg", 58, 70)],
        ),
        # another currency sign in the brackets on the page
        (
            [at("(", 0, 6), at("$5", 20, 32), at(")", 36, 42)],
            [at("(", 0, 6), at("\u20ac", 10, 16), at("$5", 20, 32), at(")", 36, 42)],
        ),
        # a wide word that covers a word that only the page has
        (
            [at("$5", 0, 12), at("note", 16, 90)],
            [at("$5", 0, 12), at("million", 16, 58), at("note", 62, 90)],
        ),
        # words that only the page has, on a line with no word: below the number, and above it
        ([at("$5", 0, 12)], [at("$5", 0, 12), at("million", 0, 42, top=116)]),
        ([at("$5", 0, 12, top=116)], [at("up", 0, 12), at("to", 16, 28), at("$5", 0, 12, top=116)]),
        # words that only the page has, with tops that are not the same
        ([at("$5", 40, 52)], [at("up", 0, 12, top=101), at("to", 16, 28), at("$5", 40, 52)]),
    ],
)
def test_a_difference_around_a_number_puts_it_in_doubt(
    words: list[Found], seen: list[Found]
) -> None:
    assert reads(line(words)) - reads(line(seen))
    number = next(i for i, (text, _) in enumerate(words) if "5" in text)
    assert not audit(words, gaps(words), seen)[number]
    assert audit(words, gaps(words), words) == [True] * len(words)
