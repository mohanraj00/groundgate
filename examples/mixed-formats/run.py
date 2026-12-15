"""Read one made-up fee notice in five formats, and admit the same value from each.

The script writes an HTML file, a DOCX file, an XLSX file and a PDF with a text layer into a new
temporary folder, reads each one with ``groundgate.read.read``, and admits the annual fee. The
fifth format is a scanned page. OCR needs the ``tesseract`` program, so the script uses a
recorded OCR reading of the scan: its text and the confidence of each word. The script calls no
model and uses no network. The PDF reader needs ``pdfminer.six``, which ``uv sync`` installs.

    uv run python examples/mixed-formats/run.py
"""

from __future__ import annotations

import io
import tempfile
import zipfile
from pathlib import Path

import groundgate as gg
from groundgate.read import read

SCHEMA = {"fields": {"annual_fee": {"type": "integer", "unit": "USD", "aliases": ["annual fee"]}}}
LINE = "Annual fee: $500 per year."
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
X = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


def _zip(members: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def _rels(kind: str, target: str) -> str:
    return (
        f'<?xml version="1.0"?><Relationships xmlns="{PKG}">'
        f'<Relationship Id="rId1" Type="{R}/{kind}" Target="{target}"/></Relationships>'
    )


def html() -> bytes:
    return f"<html><body><h1>Fee notice</h1><p>{LINE}</p></body></html>".encode()


def docx() -> bytes:
    """The smallest DOCX file that the reader takes: one heading line and one paragraph."""
    paragraphs = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in ("Fee notice", LINE))
    return _zip(
        {
            "[Content_Types].xml": "<Types/>",
            "_rels/.rels": _rels("officeDocument", "word/document.xml"),
            "word/document.xml": f'<w:document xmlns:w="{W}"><w:body>{paragraphs}</w:body>'
            "</w:document>",
        }
    )


def xlsx() -> bytes:
    """A workbook with one sheet. The fee is a number cell. The sheet name gives the unit: the
    reader writes it as a heading line, and the gate takes a unit from that caption line."""
    rows = (
        '<row r="1"><c r="A1" t="inlineStr"><is><t>Item</t></is></c>'
        '<c r="B1" t="inlineStr"><is><t>Amount</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>Annual fee</t></is></c>'
        '<c r="B2"><v>500</v></c></row>'
    )
    return _zip(
        {
            "[Content_Types].xml": "<Types/>",
            "_rels/.rels": _rels("officeDocument", "xl/workbook.xml"),
            "xl/_rels/workbook.xml.rels": _rels("worksheet", "worksheets/sheet1.xml"),
            "xl/workbook.xml": f'<workbook xmlns="{X}" xmlns:r="{R}"><sheets>'
            '<sheet name="Fees (USD)" sheetId="1" r:id="rId1"/></sheets></workbook>',
            "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{X}"><sheetData>{rows}'
            "</sheetData></worksheet>",
        }
    )


def pdf() -> bytes:
    """A one-page PDF with a text layer: two lines in Helvetica."""
    text = b"BT /F1 14 Tf 72 720 Td (Fee notice) Tj ET\nBT /F1 12 Tf 72 690 Td (%s) Tj ET\n" % (
        LINE.encode("ascii")
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 3 0 R >> >> /Contents 5 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(text) + text + b"endstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


# A recorded OCR reading of a scan of the same notice: the text of tesseract and the confidence
# of each word, with UTF-8 byte offsets into the text. The word "$500" has a low confidence.
SCAN_TEXT = "Fee notice\n\nAnnual fee: $500 per year."
SCAN_DOUBT = [
    {"start": 0, "end": 3, "confidence": 0.96},
    {"start": 4, "end": 10, "confidence": 0.95},
    {"start": 12, "end": 18, "confidence": 0.96},
    {"start": 19, "end": 23, "confidence": 0.95},
    {"start": 24, "end": 28, "confidence": 0.41},
    {"start": 29, "end": 32, "confidence": 0.96},
    {"start": 33, "end": 38, "confidence": 0.96},
]


def candidate(value_quote: str, unit_quote: str | None) -> dict[str, object]:
    evidence = [
        {"source": "document", "role": "value", "text": value_quote},
        {"source": "document", "role": "field", "text": "Annual fee"},
    ]
    if unit_quote:
        evidence.append({"source": "document", "role": "unit", "text": unit_quote})
    return {"id": "fee", "field": "annual_fee", "value": "500", "unit": "USD", "evidence": evidence}


def show(name: str, receipt: gg.Receipt) -> str:
    (d,) = receipt.decisions
    print(f"{name:<6} {d.outcome:<19} {' '.join(d.codes)}".rstrip())
    return d.outcome


def main() -> None:
    files = {"html": html(), "docx": docx(), "xlsx": xlsx(), "pdf": pdf()}
    got = {}
    with tempfile.TemporaryDirectory() as work:
        for suffix, data in files.items():
            path = Path(work) / f"notice.{suffix}"
            path.write_bytes(data)
            text = read(path).text
            print(f"--- {path.name}: the text of read()\n{text.rstrip()}\n")
            # A sheet stores the number 500 with no "$", so the unit is in the sheet name.
            cand = candidate("500", "USD") if suffix == "xlsx" else candidate("$500", None)
            got[suffix] = gg.admit(text, SCHEMA, [cand])
    print("--- scan: the recorded OCR text\n" + SCAN_TEXT + "\n")
    scan = [candidate("$500", None)]
    # Without a limit, each value on OCR text gets READ_DOUBT. With this limit, only a value
    # that cites a word below 0.9 gets it. The limit is a choice of the app, not a measure.
    policy = {"min_read_confidence": 0.9, "extra_checks": ["doubt_beside_value"]}
    got["scan"] = gg.admit(SCAN_TEXT, SCHEMA, scan, policy, doubt=SCAN_DOUBT)
    print("The decisions:\n")
    outcomes = {name: show(name, receipt) for name, receipt in got.items()}
    expected = dict.fromkeys(files, "admitted") | {"scan": "needs_verification"}
    if outcomes != expected:
        raise SystemExit(f"the outcomes differ from the README: {outcomes}")


if __name__ == "__main__":
    main()
