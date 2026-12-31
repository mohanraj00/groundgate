"""Long synthetic statements with independent cell gold (#884).

One statement has 540 logical rows at 20 rows per page. The other has 603 at 3 rows per page,
so it crosses the OCR page cap. The last row of page 1 continues on page 2 in each statement.
The page totals come from the numeric inputs, never from a reading. Each grid cell, including
repeated headings and blank cells in the split row, is in the gold. The reading metrics score
all printed numeric cells and use the printed row and column labels as their keys.
"""

from __future__ import annotations

import hashlib
from typing import Any

import draw
import goldset

Json = dict[str, Any]
CONFIGS = {"dense": (540, 20), "limit": (603, 3)}
HEADS = ("Entry", "Deposits", "Withdrawals", "Balance")
DPI = 144


def _segments(rows: int, per_page: int) -> list[tuple[int, str, tuple[int | None, ...]]]:
    """One segment per logical row, except the row that breaks across the first page."""
    pieces = []
    balance = 10_000
    for i in range(1, rows + 1):
        deposit, withdrawal = 100 + i % 101, 10 + i % 53
        balance += deposit - withdrawal
        label = f"Entry {i:04d}"
        if i == per_page:
            pieces.extend(
                [
                    (i, label, (deposit, None, None)),
                    (i, label + " continued", (None, withdrawal, balance)),
                ]
            )
        else:
            pieces.append((i, label, (deposit, withdrawal, balance)))
    return pieces


def _build(kind: str) -> tuple[list[draw.Page], list[Json], list[Json]]:
    rows, per_page = CONFIGS[kind]
    pieces = _segments(rows, per_page)
    pages, values, cells = [], [], []
    xs, top, step = (50, 238, 348, 458, 562), 82, 24
    for offset in range(0, len(pieces), per_page):
        part = pieces[offset : offset + per_page]
        page_no = len(pages) + 1
        page = draw.Page(height=top + (per_page + 2) * step + 40)
        pages.append(page)
        page.text(50, 35, "Synthetic account statement", 14, font="bold")
        page.text(50, 55, f"Page {page_no}. Amounts are invented.")
        for r in range(len(part) + 3):
            page.rule(xs[0], top + r * step, xs[-1], top + r * step)
        for x in xs:
            page.rule(x, top, x, top + (len(part) + 2) * step)

        def cell(
            page: draw.Page,
            page_no: int,
            r: int,
            c: int,
            text: str,
            number: int | None,
            logical: int | None,
            label: str,
        ) -> None:
            right = c > 0
            if text:
                x = xs[c + 1] - 6 if right else xs[c] + 6
                box = page.text(
                    x, top + r * step + 17, text, font="bold" if r == 0 else "regular", right=right
                )
            else:
                box = [xs[c], top + r * step, xs[c + 1], top + (r + 1) * step]
            ident = f"p{page_no}-r{r}-c{c}"
            cells.append(
                {
                    "id": ident,
                    "page": page_no,
                    "row": r,
                    "column": c,
                    "logical_row": logical,
                    "text": text,
                    "box": box,
                }
            )
            if number is not None:
                values.append(
                    {
                        "id": ident,
                        "page": page_no,
                        "text": text,
                        "number": str(number),
                        "boxes": [box],
                        "row": label,
                        "column": HEADS[c],
                    }
                )

        for c, head in enumerate(HEADS):
            cell(page, page_no, 0, c, head, None, None, "")
        for r, (logical, label, amounts) in enumerate(part, 1):
            cell(page, page_no, r, 0, label, None, logical, label)
            for c, amount in enumerate(amounts, 1):
                cell(
                    page,
                    page_no,
                    r,
                    c,
                    "" if amount is None else f"{amount:,}",
                    amount,
                    logical,
                    label,
                )
        subtotal = len(part) + 1
        label = "Page subtotal"
        cell(page, page_no, subtotal, 0, label, None, None, label)
        for c in (1, 2):
            amount = sum(item[2][c - 1] or 0 for item in part)
            cell(page, page_no, subtotal, c, f"{amount:,}", amount, None, label)
        cell(page, page_no, subtotal, 3, "", None, None, label)
    return pages, values, cells


def make(doc: str) -> bytes:
    kind, form = doc.split("-")
    pages, _, _ = _build(kind)
    if form == "digital":
        return draw.pdf(pages)
    if form == "scan":
        return draw.pdf(draw.scan(pages, DPI))
    raise KeyError(doc)


def gold() -> Json:
    docs = []
    for kind in CONFIGS:
        pages, values, cells = _build(kind)
        sha = hashlib.sha256(draw.pdf(pages)).hexdigest()
        for form in ("digital", "scan"):
            docs.append(
                {
                    "id": f"{kind}-{form}",
                    "groups": [kind, form],
                    "source": {
                        "made": "long_statements",
                        "sha256": sha if form == "digital" else None,
                    },
                    "logical_rows": CONFIGS[kind][0],
                    "values": values,
                    "cells": cells,
                    "content": list(range(1, len(pages) + 1)),
                }
            )
    return {
        "format": goldset.FORMAT,
        "name": "long_statements",
        "about": "Long invented statements with repeated headings, subtotals and a split row.",
        "documents": docs,
    }


if __name__ == "__main__":
    goldset.freeze("long_statements")
