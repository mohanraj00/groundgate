"""Check values in a table with a unit, a scale ("in thousands") and keyed rows.

The table is made up. The script reads it from HTML, admits five proposed values, and prints
each decision. It calls no model and uses no network.

    uv run python examples/table-units/run.py
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import groundgate as gg
from groundgate.read import read

HTML = """<html><body>
<p>Table 4. Road spending by county</p>
<p>(in thousands)</p>
<table>
<tr><th>County</th><th>2025</th><th>2024</th></tr>
<tr><td>Alder</td><td>$ 1,250</td><td>$ 1,180</td></tr>
<tr><td>Birch</td><td>3,410</td><td>3,295</td></tr>
<tr><td>Cedar</td><td>860</td><td>905</td></tr>
</table>
</body></html>"""

# One field for each county row. The keys are the column headings, as the table writes them.
SCHEMA = {
    "fields": {
        f"{county.lower()}_spending": {
            "type": "integer",
            "unit": "USD",
            "keys": ["2025", "2024"],
            "aliases": [county],
        }
        for county in ("Alder", "Birch", "Cedar")
    }
}
SCALE = "(in thousands)"
UNIT = "$"


def candidate(cid: str, row: str, key: str, value: str, quote: str, **parts: str) -> dict:
    """A candidate whose evidence names each part: the value, the scale, the unit, the row
    label and the column heading. ``parts`` replaces or removes (with "") a part."""
    quotes = {"value": quote, "scale": SCALE, "unit": UNIT, "field": row, "key": key} | parts
    return {
        "id": cid,
        "field": f"{row.lower()}_spending",
        "key": key,
        "value": value,
        "unit": "USD",
        "evidence": [
            {"source": "document", "role": role, "text": text}
            for role, text in quotes.items()
            if text
        ],
    }


CANDIDATES = [
    # Right: the cited number times the cited scale.
    candidate("alder-2025", "Alder", "2025", "1250000", "1,250"),
    candidate("birch-2024", "Birch", "2024", "3295000", "3,295"),
    # The extractor took the value from the other column.
    candidate("cedar-2025", "Cedar", "2025", "905000", "905"),
    # The extractor did not apply the scale.
    candidate("birch-2025", "Birch", "2025", "3410", "3,410", scale=""),
    # The extractor applied the scale, but cites no scale words.
    candidate("alder-2024", "Alder", "2024", "1180000", "1,180", scale=""),
]

EXPECTED = {
    "alder-2025": "admitted",
    "birch-2024": "admitted",
    "cedar-2025": "needs_verification",
    "birch-2025": "needs_verification",
    "alder-2024": "needs_verification",
}


def main() -> None:
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "spending.html"
        path.write_text(HTML, encoding="utf-8")
        text = read(path).text
    print("The text of `groundgate read`, with each tab as \\t:\n")
    print(text.replace("\t", "\\t"))
    receipt = gg.admit(text, SCHEMA, CANDIDATES)
    print("\nThe decisions:\n")
    order = [c["id"] for c in CANDIDATES]
    for d in sorted(receipt.decisions, key=lambda d: order.index(d.candidate_id)):
        missing = f"  missing: {', '.join(d.missing)}" if d.missing else ""
        print(f"{d.candidate_id:<11} {d.value:>8}  {d.outcome:<19} {' '.join(d.codes)}{missing}")
    got = {d.candidate_id: d.outcome for d in receipt.decisions}
    if got != EXPECTED:
        raise SystemExit(f"the outcomes differ from the README: {got}")
    check = gg.verify(receipt.to_dict(), text, SCHEMA, CANDIDATES)
    print(f"\nverify: {check.ok}")


if __name__ == "__main__":
    main()
