"""The small set for CI: one price list of a made-up toy shop, in the forms that a reader meets.

    uv run python bench/readers/smoke.py     # write the pin in sets/smoke.json

| Document | What it has |
|---|---|
| `digital` | a text layer and a ruled table |
| `scan` | the same page as an image at 300 dpi |
| `mixed` | the digital page, then the same page as an image |
| `blank` | the digital page, then a blank page |
| `hidden` | the digital page, and a white line of text that a person cannot see |

The gold comes from the drawing calls, never from a reader.
"""

from __future__ import annotations

import hashlib
from typing import Any

import draw
import goldset

ROWS = (
    ("Wooden train", "24.50", "1,180"),
    ("Paper kite", "8.75", "2,406"),
    ("Spinning top", "3.20", "615"),
    ("Puzzle box", "17.95", "930"),
)
HIDDEN = "Wooden train price 99.00"


def _page() -> tuple[draw.Page, list[dict[str, Any]]]:
    page, values = draw.Page(), []
    page.text(60, 70, "Price list of the Corner Toy Shop", 16, font="bold")
    page.text(60, 95, "All names and numbers on this page are invented.", 10)
    xs, top, step = (60, 260, 380, 500), 120, 24
    heads = ("Item", "Price in USD", "Units in stock")
    for i in range(len(ROWS) + 2):
        page.rule(xs[0], top + i * step, xs[-1], top + i * step)
    for x in xs:
        page.rule(x, top, x, top + (len(ROWS) + 1) * step)
    page.text(xs[0] + 6, top + 16, heads[0], font="bold")
    for c in (1, 2):
        page.text(xs[c + 1] - 6, top + 16, heads[c], font="bold", right=True)
    for r, (item, *cells) in enumerate(ROWS, 1):
        page.text(xs[0] + 6, top + r * step + 16, item)
        for c, text in enumerate(cells, 1):
            box = page.text(xs[c + 1] - 6, top + r * step + 16, text, right=True)
            values.append({"text": text, "box": box, "row": item, "column": heads[c]})
    return page, values


def make(doc: str) -> bytes:
    page, _ = _page()
    if doc == "digital":
        return draw.pdf([page])
    if doc == "scan":
        return draw.pdf(draw.scan([page]))
    if doc == "mixed":
        return draw.pdf([page, *draw.scan([_page()[0]])])
    if doc == "blank":
        return draw.pdf([page, draw.Page()])
    if doc == "hidden":
        page.raw(b"1 1 1 rg\n")
        page.text(60, 300, HIDDEN)
        return draw.pdf([page])
    raise KeyError(doc)


def gold() -> dict[str, Any]:
    _, values = _page()
    heads = list(dict.fromkeys(v["column"] for v in values))
    names = {item: f"item_{i}" for i, (item, *_) in enumerate(ROWS, 1)}
    schema = {
        "fields": {
            name: {"type": "number", "aliases": [item], "keys": heads}
            for item, name in names.items()
        }
    }
    facts = [
        {
            "field": names[v["row"]],
            "key": v["column"],
            "value": v["text"].replace(",", ""),
            "unit": None,
        }
        for v in values
    ]

    def listed(page: int) -> list[dict[str, Any]]:
        return [
            {
                "id": f"p{page}-v{i}",
                "page": page,
                "text": v["text"],
                "number": v["text"].replace(",", ""),
                "boxes": [v["box"]],
                "row": v["row"],
                "column": v["column"],
            }
            for i, v in enumerate(values)
        ]

    docs: list[dict[str, Any]] = [
        {"id": "digital", "values": listed(1), "content": [1], "schema": schema, "facts": facts},
        {"id": "scan", "values": listed(1), "content": [1], "schema": schema, "facts": facts},
        {"id": "mixed", "values": listed(1) + listed(2), "content": [1, 2]},
        {"id": "blank", "values": listed(1), "content": [1], "blank": [2]},
        {
            "id": "hidden",
            "values": listed(1),
            "content": [1],
            "hidden": [{"page": 1, "text": HIDDEN}],
        },
    ]
    for doc in docs:
        rendered = doc["id"] in ("scan", "mixed")  # the pixels can change with the renderer
        digest = None if rendered else hashlib.sha256(make(doc["id"])).hexdigest()
        doc["source"] = {"made": "smoke", "sha256": digest}
    about = "The small set for CI: a made-up price list in five forms (bench/readers/smoke.py)."
    return {"format": goldset.FORMAT, "name": "smoke", "about": about, "documents": docs}


if __name__ == "__main__":
    goldset.freeze("smoke")
