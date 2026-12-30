"""Planted currency signs for the reader bench (#928).

The gold is written below, before a reader sees a page. The same amounts appear with a negative
sign, as positive amounts, and in prose where brackets are punctuation. The sign experiment
proposes the positive amount at each gold place and also proposes the gold signed amount.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from typing import Any

import draw
import goldset
import reader_metrics as metrics

import groundgate as gg

Json = dict[str, Any]
# (label, printed amount, gold signed value). The last example is in prose, outside the table.
CASES = (
    ("Debit cash", "-$95", "-95"),
    ("Debit transfer", "-US$95", "-95"),
    ("Debit account", "-USD 95", "-95"),
    ("Debit balance", "($95)", "-95"),
    ("Credit cash", "$95", "95"),
    ("Credit transfer", "US$95", "95"),
    ("Credit account", "USD 95", "95"),
    ("Note", "($95)", "95"),
)
# The statement prints USD before the number as well as the built-in currency signs.
# SPEC §4.3 permits declaring that printed unit convention in the schema. Keep the same
# unit table in both policy arms so this set measures the sign check, not missing unit proof.
SIGNED_UNITS = {"USD": {"prefix": ["US$", "$", "USD"], "suffix": ["USD", "dollars"]}}
POLICIES = {"default": {}, "signed_currency": {"extra_checks": ["signed_currency"]}}
PROPOSALS = ("positive", "gold")


def _page() -> tuple[draw.Page, list[Json]]:
    page, values = draw.Page(), []
    page.text(60, 70, "Synthetic cash statement", 16, font="bold")
    page.text(60, 95, "Amounts in USD. Brackets in the table indicate a debit.")
    xs, top, step = (60, 290, 445), 120, 26
    for i in range(len(CASES) + 1):
        page.rule(xs[0], top + i * step, xs[-1], top + i * step)
    for x in xs:
        page.rule(x, top, x, top + len(CASES) * step)
    page.text(xs[0] + 8, top + 18, "Entry", font="bold")
    page.text(xs[-1] - 8, top + 18, "Amount in USD", font="bold", right=True)
    for i, (label, amount, signed) in enumerate(CASES[:-1], 1):
        y = top + i * step + 18
        page.text(xs[0] + 8, y, label)
        box = page.text(xs[-1] - 8, y, amount, right=True)
        values.append(
            {
                "id": f"v{i}",
                "page": 1,
                "text": amount,
                "number": None,
                "signed_value": signed,
                "boxes": [box],
                "row": label,
                "column": "Amount in USD",
            }
        )
    label, amount, signed = CASES[-1]
    y, size = 365, 10
    before = "A note records a credit "
    page.text(60, y, before, size)
    x = 60 + draw.width(before, size)
    box = page.text(x, y, amount, size)
    page.text(x + draw.width(amount, size), y, " in a sentence.", size)
    values.append(
        {
            "id": f"v{len(CASES)}",
            "page": 1,
            "text": amount,
            "number": None,
            "signed_value": signed,
            "boxes": [box],
            "row": label,
        }
    )
    return page, values


def make(doc: str) -> bytes:
    page, _ = _page()
    if doc == "digital":
        return draw.pdf([page])
    if doc == "scan":
        return draw.pdf(draw.scan([page]))
    raise KeyError(doc)


def gold() -> Json:
    _, values = _page()
    docs = []
    for form in ("digital", "scan"):
        sha = hashlib.sha256(make(form)).hexdigest() if form == "digital" else None
        docs.append(
            {
                "id": form,
                "groups": [form],
                "values": values,
                "content": [1],
                "source": {"made": "signed_amounts", "sha256": sha},
                "signed_amounts": True,
                "signed_units": SIGNED_UNITS,
            }
        )
    return {
        "format": goldset.FORMAT,
        "name": "signed_amounts",
        "about": "A synthetic statement with planted negative currency amounts and controls.",
        "documents": docs,
    }


def _candidates(doc: Json, reading: metrics.Reading, proposal: str) -> tuple[Json, list[Json]]:
    fields, candidates = {}, []
    for value in doc["values"]:
        ident = value["id"]
        fields[ident] = {"type": "number", "unit": "USD"}
        span = reading.at(value["page"], value["boxes"][0])
        if span is None:
            continue
        text = reading.slice(*span)
        found = metrics.digits(text)
        if found is None or found.group() != "95":
            continue
        start = span[0] + len(text[: found.start()].encode("utf-8"))
        proposed = "95" if proposal == "positive" else value["signed_value"]
        candidates.append(
            {
                "id": ident,
                "field": ident,
                "value": proposed,
                "unit": "USD",
                "evidence": [{"start": start, "end": start + 2}],
            }
        )
    return {"fields": fields, "units": doc.get("signed_units", SIGNED_UNITS)}, candidates


def score(doc: Json, reading: metrics.Reading | None) -> dict[str, dict[str, int]]:
    """Count every gold case under both proposal and policy arms, including a refused read."""
    right = {v["id"]: v["signed_value"] for v in doc["values"]}
    out = {}
    for proposal in PROPOSALS:
        schema, candidates = (
            _candidates(doc, reading, proposal) if reading is not None else ({}, [])
        )
        for name, policy in POLICIES.items():
            totals = Counter(
                {
                    "facts": len(right),
                    "negative_facts": sum(v == "-95" for v in right.values()),
                    "proposed": len(candidates),
                    "no_candidate": len(right) - len(candidates),
                    "right": 0,
                    "wrong_sign": 0,
                    "review": 0,
                    "rejected": 0,
                    "refused": 0,
                    "source_missing": 0,
                }
            )
            if reading is None:
                totals["source_missing"] = len(right)
            elif reading.refused is not None:
                totals["refused"] = len(right)
            elif candidates:
                receipt = gg.admit(
                    reading.raw["text"],
                    schema,
                    candidates,
                    policy,
                    doubt=reading.raw["doubt"],
                    completeness=reading.raw["completeness"],
                )
                for d in receipt.decisions:
                    if d.outcome == "admitted":
                        totals["right" if d.value == right[d.field] else "wrong_sign"] += 1
                    else:
                        totals["review" if d.outcome == "needs_verification" else "rejected"] += 1
            out[f"{proposal}/{name}"] = dict(totals)
    return out


def tally(rows: list[dict[str, dict[str, int]]]) -> dict[str, dict[str, int]]:
    totals: dict[str, Counter[str]] = {}
    for row in rows:
        for arm, counts in row.items():
            totals.setdefault(arm, Counter()).update(counts)
    return {arm: dict(counts) for arm, counts in totals.items()}


if __name__ == "__main__":
    goldset.freeze("signed_amounts")
