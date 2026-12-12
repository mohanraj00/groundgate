"""Check the admitted facts of a fee schedule again on its new edition with ``groundgate recheck``.

The script makes two made-up PDF editions of the schedule in a new temporary folder. It calls no
model and uses no network: the URL in each pin is a record, and nothing fetches it.

    uv run python examples/recheck/run.py
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
from pathlib import Path

from groundgate.cli import main

URL = "https://example.org/library/fees.pdf"
# The pages of the 2026 edition: each line is a heading or a fee
PAGES = [
    [
        ("Books", None),
        ("Late book", "2.00"),
        ("Lost book", "25.00"),
        ("Torn page", "1.50"),
        ("Book repair", "9.00"),
    ],
    [
        ("Cards", None),
        ("Lost card", "5.00"),
        ("Visitor card", "12.00"),
        ("Family card", "30.00"),
        ("Card photo", "3.00"),
    ],
    [("Rooms", None), ("Small room", "8.00"), ("Large room", "20.00"), ("Projector", "6.00")],
    [("Copies", None), ("Colour copy", "0.75")],
]
FEES = [(label, amount) for page in PAGES for label, amount in page if amount is not None]


def new_edition() -> list[list[tuple[str, str | None]]]:
    """The 2027 edition: one fee is higher, one fee is on page 4, and one line is not there."""
    pages: list[list[tuple[str, str | None]]] = [list(page) for page in PAGES]
    pages[0][1] = ("Late book", "2.50")
    pages[3].append(pages[1].pop(4))  # the card photo is now on the page of the copies
    del pages[2][3]  # no projector
    return pages


def pdf(pages: list[list[tuple[str, str | None]]]) -> bytes:
    """A small PDF with one line of text for each entry."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]  # fmt: skip
    kids = []
    for page in pages:
        lines = []
        for n, (label, amount) in enumerate(page):
            text = label if amount is None else f"{label}: ${amount} for each one."
            size = 18 if amount is None else 12
            lines.append(f"BT /F1 {size} Tf 72 {720 - 36 * n} Td ({text}) Tj ET")
        stream = "\n".join(lines)
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        kids.append(len(objects) + 1)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {len(objects)} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>"
        )
    objects[1] = (
        f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>"
    )
    out, offsets = "%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n"
    table = "".join(f"{at:010d} 00000 n \n" for at in offsets)
    size = len(objects) + 1
    out += f"xref\n0 {size}\n0000000000 65535 f \n{table}trailer\n<< /Size {size} /Root 1 0 R >>\n"
    return (out + f"startxref\n{out.index('xref')}\n%%EOF\n").encode("ascii")


def name(label: str) -> str:
    return label.lower().replace(" ", "_")


SCHEMA = {
    "fields": {name(label): {"type": "number", "unit": "USD", "aliases": [label]}
               for label, _ in FEES}
}  # fmt: skip
# The values that an extractor proposes for the 2026 edition, each with its quotes
CANDIDATES = [
    {"id": name(label), "field": name(label), "value": amount, "unit": "USD",
     "evidence": [{"text": f"${amount}"}, {"role": "field", "text": label}]}
    for label, amount in FEES
]  # fmt: skip


def run(*args: str, want: int = 0, show: bool = True) -> str:
    """Run one groundgate command, print it and its output, and return the output. Stop if the
    exit code is not ``want``."""
    print("$ groundgate " + " ".join(f'"{a}"' if " " in a else a for a in args))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(list(args))
    text = out.getvalue()
    print(text if show else "", end="")
    print(f"(exit {code})\n")
    if code != want:
        raise SystemExit(f"the command gave exit {code}, not {want}")
    return text.strip()


def capture(file: str, day: str, edition: str) -> str:
    """Pin a capture and read it. Return the key of the reading."""
    pin = run("store", "pin", "--store", "store", file, "--origin", "fetched", "--url", URL,
              "--retrieved", day, "--edition", edition, show=False)  # fmt: skip
    Path(f"{file}.pin.json").write_text(pin + "\n", encoding="utf-8")
    return run("read", "--store", "store", file, "--document", f"{file}.doc.json", "-o",
               f"{file}.txt")  # fmt: skip


def steps() -> None:
    Path("schema.json").write_text(json.dumps(SCHEMA), encoding="utf-8")
    Path("candidates.json").write_text(json.dumps(CANDIDATES), encoding="utf-8")
    Path("fees-2026.pdf").write_bytes(pdf([list(page) for page in PAGES]))
    Path("fees-2027.pdf").write_bytes(pdf(new_edition()))

    print("# 1. Admit the 12 fees of the 2026 edition.\n")
    reading = capture("fees-2026.pdf", "2026-11-02", "2026")
    packet = run("admit", "--store", "store", "--reading", reading, "--pin",
                 "fees-2026.pdf.pin.json", "--locate", "fees-2026.pdf.txt", "schema.json",
                 "candidates.json")  # fmt: skip

    print("# 2. The publisher puts a new edition at the same URL. Pin it and read it.\n")
    reading = capture("fees-2027.pdf", "2027-01-04", "2027")

    print("# 3. Check each admitted fee on the new edition.\n")
    run("recheck", "--store", "store", packet, reading, "--pin", "fees-2027.pdf.pin.json",
        "-o", "recheck.json", want=1)  # fmt: skip
    report = json.loads(Path("recheck.json").read_text(encoding="utf-8"))
    for fact in report["facts"]:
        if fact["outcome"] != "same":
            now = fact["new"]["place"]
            print(
                f"{fact['outcome']:6} {fact['field']:10} {fact['quote']:6} "
                f"old page {fact['old']['place']['page']}"
                + (f", new page {now['page']}" if now else "")
            )
    print(json.dumps(report["counts"]))
    if report["counts"] != {"not_checked": 0, "lost": 2, "ambiguous": 0, "changed_decision": 0,
                            "moved": 1, "same": 9}:  # fmt: skip
        raise SystemExit("the report does not have 9 same, 1 moved and 2 lost facts")
    print()
    run("verify", "--store", "store", report["new"]["packet"])


def main_() -> None:
    home = Path.cwd()
    with tempfile.TemporaryDirectory() as work:
        os.chdir(work)
        try:
            steps()
        finally:
            os.chdir(home)


if __name__ == "__main__":
    main_()
