"""Build the conformance vectors in conformance/vectors/ and conformance/invalid/.

Expected outcomes are written by hand below. This script only turns quotes into UTF-8 byte spans
(with str.encode and bytes.find, independent of groundgate) and writes language-agnostic JSON.
Run it after editing a vector; commit the output.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
ADMIT = ("admitted", [])
NO_TEXT = object()  # evidence cited without a quote

VECTORS: list[dict[str, Any]] = []
INVALID: list[dict[str, Any]] = []


def q(quote: str, n: int = 1, text: object = None, **item: Any) -> dict[str, Any]:
    """Evidence marker: the n-th occurrence of ``quote``, cited with ``text`` (default: the quote;
    NO_TEXT: no text key). ``item`` adds evidence item members, such as ``role``; with ``ref``,
    the quote is found in that reference."""
    return {"quote": quote, "n": n, "text": quote if text is None else text, **item}


def vector(
    name: str,
    description: str,
    document: str,
    schema: dict[str, Any],
    candidates: list[Any],
    policy: dict[str, Any] | None = None,
    coverage: list[dict[str, str]] | None = None,
    judgments: list[dict[str, Any]] | None = None,
    references: list[dict[str, Any]] | None = None,
    document_source: str | None = None,
    relations: list[tuple[str, str | None, bool, str | None, str | None]] | None = None,
    packs: list[dict[str, Any]] | None = None,
    doubt: list[dict[str, Any]] | None = None,
    export: list[dict[str, Any]] | None = None,
    records: list[dict[str, Any]] | None = None,
    checks: list[tuple[str, bool, list[str]]] | None = None,
    completeness: dict[str, Any] | None = None,
    outline: list[dict[str, Any]] | None = None,
) -> None:
    """``relations`` is the receipt's relation results (SPEC §5), each as (id, key, holds,
    difference, allowance), in receipt order; None when the schema has no relations. ``doubt``
    is the packet's doubt list (SPEC §2.1), each entry a quote marker with a ``confidence``.
    ``records`` is the receipt's record lines (SPEC §4.12, §5), each with the members to compare,
    and ``checks`` the check results (SPEC §4.13) as (id, holds, records). ``completeness`` is
    the packet's completeness (SPEC §4.16), and the receipt must hold the same object.
    ``outline`` is the packet's outline (SPEC §4.17), each entry a quote marker with a
    ``level``."""
    VECTORS.append(
        {
            "name": name,
            "description": description,
            "document": document,
            "schema": schema,
            "policy": policy,
            "candidates": candidates,
            "coverage": coverage or [],
            "judgments": judgments,
            "references": references,
            "document_source": document_source,
            "relations": None
            if relations is None
            else [
                {"id": i, "key": k, "holds": h, "difference": d, "allowance": a}
                for i, k, h, d, a in relations
            ],
            "packs": packs,
            "doubt": doubt,
            "export": export,
            "records": records,
            "checks": None
            if checks is None
            else [{"id": i, "holds": h, "records": r} for i, h, r in checks],
            "completeness": completeness,
            "outline": outline,
        }
    )


def c(
    cid: str,
    field: str,
    value: Any,
    unit: str | None = None,
    evidence: Any = None,
    expect: tuple[Any, ...] = ADMIT,
    **extra: Any,
) -> dict[str, Any]:
    cand: dict[str, Any] = {"id": cid, "field": field, "value": value}
    if unit is not None:
        cand["unit"] = unit
    if evidence is not None:
        cand["evidence"] = evidence
    cand.update(extra)
    return {"candidate": cand, "expect": _expect(expect)}


def raw(candidate: Any, expect: tuple[Any, ...]) -> dict[str, Any]:
    """A candidate written exactly as given (may be malformed)."""
    return {"candidate": candidate, "expect": _expect(expect)}


def _expect(expect: tuple[Any, ...]) -> dict[str, Any]:
    """(outcome, codes), (outcome, codes, missing), (outcome, codes, missing, parts) or
    (outcome, codes, missing, parts, proposer): the decision a candidate must get. ``parts`` is a
    list of (role, passed) pairs. ``missing`` or ``parts`` None: not checked. ``proposer`` is the
    decision's ``proposer`` (SPEC §5, spec 0.12, #509)."""
    out: dict[str, Any] = {"outcome": expect[0], "codes": expect[1]}
    if len(expect) > 2 and expect[2] is not None:
        out["missing"] = expect[2]
    if len(expect) > 3 and expect[3] is not None:
        out["parts"] = [{"role": role, "passed": passed} for role, passed in expect[3]]
    if len(expect) > 4:
        out["proposer"] = expect[4]
    return out


def resolve(document: str, ev: Any, refs: dict[str, str] | None = None) -> Any:
    if isinstance(ev, list):
        return [resolve(document, item, refs) for item in ev]
    if not (isinstance(ev, dict) and "quote" in ev):
        return ev
    source = (refs or {})[ev["ref"]] if "ref" in ev else document
    data, needle = source.encode("utf-8"), ev["quote"].encode("utf-8")
    i = -1
    for _ in range(ev["n"]):
        i = data.find(needle, i + 1)
        if i < 0:
            raise SystemExit(f"quote {ev['quote']!r} occurrence {ev['n']} not in document")
    out = {k: v for k, v in ev.items() if k not in ("quote", "n", "text")}
    out.update({"start": i, "end": i + len(needle)})
    if ev["text"] is not NO_TEXT:
        out["text"] = ev["text"]
    return out


USD = {"type": "integer", "unit": "USD"}
JEV = {"id": "jev", "digest": "jev-1.13.0"}


def j(cid: str, question: str, p: float, answer: Any = None, judge: Any = None) -> dict[str, Any]:
    """A recorded judgment (SPEC §2.6) on the candidate with id ``cid``."""
    out: dict[str, Any] = {"candidate_id": cid, "question": question, "judge": judge or JEV}
    if question == "key":
        out["answer"] = answer
    out["p"] = p
    return out


# ---------------------------------------------------------------- admitted
vector(
    "01-admitted",
    "Values present at the cited span with the right unit are admitted; unit surfaces as prefix or suffix.",
    "For 2025, the contribution limit remains $7,000 ($8,000 for individuals age 50 or older). "
    "A late fee of 250 dollars applies. The starting dose is 500 mg once daily. Mean weight was 88.2 kg. "
    "Plan name: Retirement Savings Plus.",
    {
        "fields": {
            "limit": USD,
            "limit_50": USD,
            "late_fee": USD,
            "start_dose": {"type": "integer", "unit": "mg"},
            "weight": {"type": "number", "unit": "kg"},
            "plan_name": {"type": "string"},
        }
    },
    [
        c("a1", "limit", "7000", "USD", q("$7,000")),
        c("a2", "limit_50", 8000, "USD", q("$8,000")),
        c("a3", "late_fee", "250", "USD", q("250 dollars")),
        c("a4", "start_dose", "500", "mg", q("500 mg")),
        c("a5", "weight", "88.20", "kg", q("88.2 kg")),
        c("a6", "plan_name", "Retirement  Savings Plus", None, q("Retirement Savings Plus")),
    ],
)

# ---------------------------------------------------------------- structure
vector(
    "02-structure",
    "Malformed candidates are CANDIDATE_INVALID; unknown fields are FIELD_UNKNOWN.",
    "The fee is $40.",
    {"fields": {"fee": USD}},
    [
        raw("not an object", ("rejected", ["CANDIDATE_INVALID"])),
        raw({"id": "s2", "field": "fee"}, ("rejected", ["CANDIDATE_INVALID"])),
        raw(
            {"id": "s3", "field": "fee", "value": 40.5, "unit": "USD"},
            ("rejected", ["CANDIDATE_INVALID"]),
        ),
        raw(
            {"id": "s4", "field": "fee", "value": True, "unit": "USD"},
            ("rejected", ["CANDIDATE_INVALID"]),
        ),
        raw(
            {"id": "s5", "field": "fee", "value": "40", "unit": "USD", "evidence": {"start": 11}},
            ("rejected", ["CANDIDATE_INVALID"]),
        ),
        raw(
            {"id": "s6", "field": "fee", "value": "40", "unit": "USD", "confidence": 1.5},
            ("rejected", ["CANDIDATE_INVALID"]),
        ),
        raw({"id": "s7", "field": 3, "value": "40"}, ("rejected", ["CANDIDATE_INVALID"])),
        c("s8", "tax", "40", "USD", q("$40"), ("rejected", ["FIELD_UNKNOWN"])),
        c("s9", "Fee", "40", "USD", q("$40"), ("rejected", ["FIELD_UNKNOWN"])),
    ],
)

# ---------------------------------------------------------------- values
vector(
    "03-values",
    "Null literals, unparseable values, out-of-range values and unit mismatches are rejected before evidence is read.",
    "Adults take 500 mg twice daily. The fee is $1,250.",
    {
        "fields": {
            "dose": {"type": "integer", "unit": "mg", "minimum": 1, "maximum": "2000"},
            "fee": {"type": "integer", "unit": "USD"},
            "note": {"type": "string"},
        }
    },
    [
        c("v1", "dose", "null", "mg", q("500 mg"), ("rejected", ["NULL_STRING_LITERAL"])),
        c("v2", "fee", " N/A ", "USD", q("$1,250"), ("rejected", ["NULL_STRING_LITERAL"])),
        c("v3", "dose", "five hundred", "mg", q("500 mg"), ("rejected", ["TYPE_INVALID"])),
        c("v4", "fee", "1,25", "USD", q("$1,250"), ("rejected", ["TYPE_INVALID"])),
        c("v5", "dose", "500.5", "mg", q("500 mg"), ("rejected", ["TYPE_INVALID"])),
        c("v6", "note", "   ", None, q("Adults"), ("rejected", ["TYPE_INVALID"])),
        c("v7", "dose", "5000", "mg", q("500 mg"), ("rejected", ["RANGE_INVALID"])),
        c("v8", "dose", "0", "mg", q("500 mg"), ("rejected", ["RANGE_INVALID"])),
        c("v9", "dose", "500", "mcg", q("500 mg"), ("rejected", ["UNIT_INVALID"])),
        c("v10", "fee", "1250", None, q("$1,250"), ("rejected", ["UNIT_INVALID"])),
    ],
)

# ---------------------------------------------------------------- evidence
vector(
    "03b-indian-grouping",
    "A number grouped the Indian way (the last three digits, then pairs) has its value, in the "
    "document and in a candidate; a mix of the two groupings has none (spec 0.3).",
    "The exemption is Rs 2,00,000 per year. The cap is ₹12,34,567. The fund holds 1,00,00,000 "
    "rupees. The figures 1,23,456,789 and 252,0000 have no value. The fee is 25,000.",
    {
        "fields": {
            "exemption": {"type": "integer", "unit": "INR"},
            "exemption_as_written": {"type": "integer", "unit": "INR"},
            "cap": {"type": "integer", "unit": "INR"},
            "fund": {"type": "integer", "unit": "INR"},
            "mixed": {"type": "integer"},
            "bad_group": {"type": "integer"},
            "fee": {"type": "integer"},
            "mixed_value": {"type": "integer"},
        }
    },
    [
        c("i1", "exemption", "200000", "INR", q("2,00,000")),
        # a candidate value may be written with the same grouping
        c("i2", "exemption_as_written", "2,00,000", "INR", q("2,00,000")),
        c("i3", "cap", "1234567", "INR", q("12,34,567")),
        c("i4", "fund", "10000000", "INR", q("1,00,00,000")),
        # pairs after a group of three, and four digits after a comma: no value
        c(
            "i5",
            "mixed",
            "123456789",
            None,
            q("1,23,456,789"),
            ("rejected", ["VALUE_NOT_IN_EVIDENCE"]),
        ),
        c(
            "i6",
            "bad_group",
            "2520000",
            None,
            q("252,0000"),
            ("rejected", ["VALUE_NOT_IN_EVIDENCE"]),
        ),
        # grouping in threes still reads
        c("i7", "fee", "25000", None, q("25,000")),
        c(
            "i8",
            "mixed_value",
            "1,23,456,789",
            None,
            q("1,23,456,789"),
            ("rejected", ["TYPE_INVALID"]),
        ),
    ],
)

vector(
    "03c-ascii-digits",
    "A digit is an ASCII digit, 0 to 9. A number in other digits, such as Devanagari, is not a "
    "number token, nor are ASCII digits next to it, and a candidate value in other digits is "
    "invalid. Other digits still block a reading, as in a per-unit (spec 0.3).",
    "The limit is \u0968\u0966\u0966\u0966 rupees. The fee is 300 rupees. The cap is "
    "\u09682000 rupees. The floor is 2000\u0968 rupees. Give 250 mg/\u096b mL. The tip is "
    "2,\u0966\u0966\u0966 rupees. The rate is 7.\u0966 rupees.",
    {
        "fields": {
            "limit": {"type": "integer", "unit": "INR"},
            "fee": {"type": "integer", "unit": "INR"},
            "fee_written": {"type": "integer", "unit": "INR"},
            "cap": {"type": "integer", "unit": "INR"},
            "floor": {"type": "integer", "unit": "INR"},
            "dose": {"type": "number", "unit": "mg"},
            "tip": {"type": "integer", "unit": "INR"},
            "rate": {"type": "integer", "unit": "INR"},
        }
    },
    [
        # the evidence holds the text, but no number token
        c(
            "d1",
            "limit",
            "2000",
            "INR",
            q("\u0968\u0966\u0966\u0966"),
            ("rejected", ["VALUE_NOT_IN_EVIDENCE"]),
        ),
        c("d2", "fee", "300", "INR", q("300")),
        c(
            "d3",
            "fee_written",
            "\u0969\u0966\u0966",
            "INR",
            q("300"),
            ("rejected", ["TYPE_INVALID"]),
        ),
        # ASCII digits next to other digits are part of a number in other digits: no token
        c("d4", "cap", "2000", "INR", q("2000"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("d5", "floor", "2000", "INR", q("2000", n=2), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        # other digits still block: "mg/5 mL" in Devanagari is a concentration, not a dose
        c("d6", "dose", "250", "mg", q("250 mg"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        # nor after a grouping comma or a decimal point
        c(
            "d7",
            "tip",
            "2",
            "INR",
            q("2,\u0966\u0966\u0966"),
            ("rejected", ["VALUE_NOT_IN_EVIDENCE"]),
        ),
        c("d8", "rate", "7", "INR", q("7.\u0966"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
    ],
)

vector(
    "04-evidence",
    "Missing, invalid or unsupportive evidence is rejected.",
    "The limit is $7,000 and the fee is 30 dollars. Take 45 minutes. Altimeter 29.97 inches.",
    {
        "fields": {
            "limit": USD,
            "fee": USD,
            "wait": {"type": "integer", "unit": "minutes"},
            "altimeter": {"type": "number"},
        }
    },
    [
        c("e1", "limit", "7000", "USD", None, ("rejected", ["NO_EVIDENCE"])),
        c("e2", "fee", "30", "USD", None, ("rejected", ["NO_EVIDENCE"])),
        c("e3", "limit", "7000", "USD", {"start": 13, "end": 400}, ("rejected", ["SPAN_INVALID"])),
        c("e4", "limit", "7000", "USD", {"start": 13, "end": 13}, ("rejected", ["SPAN_INVALID"])),
        c("e5", "limit", "7000", "USD", {"start": -1, "end": 5}, ("rejected", ["SPAN_INVALID"])),
        c(
            "e6",
            "limit",
            "7000",
            "USD",
            q("$7,000"),
            ("rejected", ["SPAN_INVALID"]),
            search_region={"start": 10, "end": 2},
        ),
        c("e7", "limit", "70000", "USD", q("$7,000"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("e8", "fee", "7000", "USD", q("30 dollars"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("e9", "wait", "30", "minutes", q("30"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("e10", "fee", "45", "USD", q("45 minutes"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("e11", "altimeter", "29", None, q("29."), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
    ],
)

# ---------------------------------------------------------------- non-ASCII
PER_KG_UNITS = {
    "mg/kg": {"suffix": ["mg/kg"]},
    "mcg/kg/day": {"suffix": ["mcg/kg/day"]},
}
vector(
    "04b-per-units",
    "A unit followed by a per-body-size or per-volume denominator is not that unit; the first "
    "matching suffix after the number decides; per-time keeps the unit (spec 0.2).",
    "Give 10 mg/kg (maximum 500 mg) daily. Start at 1.6 mcg/kg/day. Infuse 75 mg/m2 on day 1. "
    "The dose is 2 mg per kilogram. Oral solution: 250 mg/5 mL. The maximum is 200 mg/day. "
    "Children take 5 to 10 mg/kg. Take 20 mg per day. Use 40 mg/m² weekly. Give 300 mg, "
    "or 5 mg/kg for children.",
    {
        "fields": {
            "dose": {"type": "number", "unit": "mg"},
            "dose_per_kg": {"type": "number", "unit": "mg/kg"},
            "cap": {"type": "number", "unit": "mg"},
            "levo": {"type": "number", "unit": "mcg"},
            "levo_per_kg": {"type": "number", "unit": "mcg/kg/day"},
            "infusion": {"type": "number", "unit": "mg"},
            "per_kilogram": {"type": "number", "unit": "mg"},
            "solution": {"type": "number", "unit": "mg"},
            "daily_max": {"type": "number", "unit": "mg"},
            "child_low": {"type": "number", "unit": "mg"},
            "daily": {"type": "number", "unit": "mg"},
            "weekly": {"type": "number", "unit": "mg"},
            "adult": {"type": "number", "unit": "mg"},
        },
        "units": PER_KG_UNITS,
    },
    [
        # the first mg after 10 is "mg/kg"; the "500 mg" later in the window does not count
        c("u1", "dose", "10", "mg", q("10 mg/kg"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("u2", "dose_per_kg", "10", "mg/kg", q("10 mg/kg")),
        c("u3", "cap", "500", "mg", q("500 mg")),
        c("u4", "levo", "1.6", "mcg", q("1.6 mcg/kg/day"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("u5", "levo_per_kg", "1.6", "mcg/kg/day", q("1.6 mcg/kg/day")),
        c("u6", "infusion", "75", "mg", q("75 mg/m2"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c(
            "u7",
            "per_kilogram",
            "2",
            "mg",
            q("2 mg per kilogram"),
            ("rejected", ["UNIT_NOT_IN_EVIDENCE"]),
        ),
        c("u8", "solution", "250", "mg", q("250 mg/5 mL"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("u9", "daily_max", "200", "mg", q("200 mg/day")),
        c(
            "u10",
            "child_low",
            "5",
            "mg",
            q("5 to 10 mg/kg"),
            ("rejected", ["UNIT_NOT_IN_EVIDENCE"]),
        ),
        c("u11", "daily", "20", "mg", q("20 mg per day")),
        c("u12", "weekly", "40", "mg", q("40 mg/m²"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("u13", "adult", "300", "mg", q("300 mg")),
    ],
)

vector(
    "04c-per-unit-letter",
    "A per-unit is not followed by an ASCII letter or by one of the four letters with a fold "
    "of their own in SPEC §4. The letter é is not one of them, so mg/kgé is a per-unit and mg is not at the "
    "10. The letter x and the long s end the per-unit reading, so mg is at the 20 and at the "
    "30 (SPEC §4.3, #363).",
    "Give 10 mg/kgé daily. Give 20 mg/kgx daily. Give 30 mg/kg\u017f daily.",
    {"fields": {"dose": {"type": "number", "unit": "mg", "multiple": True}}},
    [
        c("u1", "dose", "10", "mg", q("10 mg/kgé"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("u2", "dose", "20", "mg", q("20 mg/kgx")),
        c("u3", "dose", "30", "mg", q("30 mg/kg\u017f")),
    ],
)

vector(
    "04c-first-unit",
    "The first suffix of any unit in the table decides a number's unit, so another number's unit "
    "never supplies it; a list like '25 or 50 mg' keeps the unit (spec 0.2).",
    "Give 10 mcg (maximum 500 mg) daily. Take 25 or 50 mg once daily. "
    "Infuse 2 L in 4 hours, then 250 mL. Start at 10 units, then 5 mg.",
    {
        "fields": {
            "dose_mg": {"type": "integer", "unit": "mg", "multiple": True},
            "dose_mcg": {"type": "integer", "unit": "mcg"},
            "volume": {"type": "integer", "unit": "L"},
            "volume_ml": {"type": "integer", "unit": "mL"},
            "duration": {"type": "integer", "unit": "hours", "multiple": True},
            "insulin": {"type": "integer", "unit": "units"},
        },
        "units": {"units": {"suffix": ["units"]}},
    },
    [
        c("v1", "dose_mg", "10", "mg", q("10 mcg"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("v2", "dose_mcg", "10", "mcg", q("10 mcg")),
        c("v3", "dose_mg", "500", "mg", q("500 mg")),
        c("v4", "dose_mg", "25", "mg", q("25 or 50 mg")),
        c("v5", "volume", "2", "L", q("2 L")),
        c(
            "v6",
            "duration",
            "2",
            "hours",
            q("2 L in 4 hours"),
            ("rejected", ["UNIT_NOT_IN_EVIDENCE"]),
        ),
        c("v7", "duration", "4", "hours", q("4 hours")),
        c("v8", "volume_ml", "250", "mL", q("250 mL")),
        c("v9", "dose_mg", "10", "mg", q("10 units"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("v10", "insulin", "10", "units", q("10 units")),
        c("v11", "dose_mg", "5", "mg", q("5 mg")),
    ],
)

vector(
    "05-non-ascii",
    "Offsets are UTF-8 bytes; spans must fall on character boundaries.",
    "Café « naïve » prices: €4,500 per year. 価格は $3,000 です。Dose: 5 mg — ≈ daily.",
    {
        "fields": {
            "price_eur": {"type": "integer", "unit": "EUR"},
            "price_usd": USD,
            "dose": {"type": "integer", "unit": "mg"},
        }
    },
    [
        c("n1", "price_eur", "4500", "EUR", q("€4,500")),
        c("n2", "price_usd", "3000", "USD", q("$3,000")),
        c("n3", "dose", "5", "mg", q("5 mg")),
        c(
            "n4",
            "price_eur",
            "4500",
            "EUR",
            {"start": 4, "end": 30},
            ("rejected", ["SPAN_INVALID"]),
        ),
        raw(
            {
                "id": "n5",
                "field": "price_usd",
                "value": "3000",
                "unit": "USD",
                "evidence": {"start": 2.0, "end": 9},
            },
            ("rejected", ["CANDIDATE_INVALID"]),
        ),
    ],
)

# ---------------------------------------------------------------- collisions
vector(
    "06-collisions",
    "A number never matches inside another number, a malformed grouping, or a number cut off by the span.",
    "The threshold is $150,000. Contributions are barred at $252,0000 or more. Code 12345 applies. "
    "Mean change was -0.7 kg.",
    {
        "fields": {
            "t": USD,
            "bar": USD,
            "code": {"type": "integer"},
            "change": {"type": "number", "unit": "kg"},
        }
    },
    [
        c("k1", "t", "5", "USD", q("$150,000"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("k2", "t", "150", "USD", q("$150,000"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("k3", "bar", "252000", "USD", q("$252,0000"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("k4", "bar", "2520000", "USD", q("$252,0000"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c(
            "k5",
            "code",
            "123",
            None,
            q("123", text=NO_TEXT),
            ("rejected", ["VALUE_NOT_IN_EVIDENCE"]),
        ),
        c("k6", "code", "12345", None, q("12345")),
        c("k7", "change", "-0.7", "kg", q("-0.7 kg")),
    ],
)

# ---------------------------------------------------------------- qualifiers
vector(
    "07-qualifiers",
    "A qualifier that differs from the field's comparator flags the value for review.",
    "Tmax is reached in approximately 7 hours. The deduction phases out for income more than $126,000. "
    "You cannot contribute if income is $165,000 or more. Initiation is not recommended with an eGFR "
    "between 30 to 45 mL/minute. Up to 35% higher peaks were seen. The limit rose to $252,000 (up "
    "from $246,000 for 2025). Eligible ages run from 50 through 70.",
    {
        "fields": {
            "tmax": {"type": "integer", "unit": "hours"},
            "start": {"type": "integer", "unit": "USD", "comparator": "gt"},
            "start_eq": {"type": "integer", "unit": "USD"},
            "end": {"type": "integer", "unit": "USD", "comparator": "ge"},
            "end_eq": {"type": "integer", "unit": "USD"},
            "egfr_low": {"type": "integer"},
            "egfr_high": {"type": "integer"},
            "egfr_low_range": {"type": "integer", "comparator": "range"},
            "peak": {"type": "integer", "unit": "%"},
            "peak_le": {"type": "integer", "unit": "%", "comparator": "le"},
            "prior": {"type": "integer", "unit": "USD"},
            "age_low": {"type": "integer"},
            "age_high": {"type": "integer", "comparator": "range"},
        }
    },
    [
        c("q1", "tmax", "7", "hours", q("7 hours"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("q2", "start", "126000", "USD", q("$126,000")),
        c(
            "q3",
            "start_eq",
            "126000",
            "USD",
            q("$126,000"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        c("q4", "end", "165000", "USD", q("$165,000")),
        c(
            "q5",
            "end_eq",
            "165000",
            "USD",
            q("$165,000"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        c("q6", "egfr_low", "30", None, q("30"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("q7", "egfr_high", "45", None, q("45"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("q8", "egfr_low_range", "30", None, q("30")),
        c("q9", "peak", "35", "%", q("35%"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("q10", "peak_le", "35", "%", q("35%")),
        c("q11", "prior", "246000", "USD", q("$246,000")),  # "up from" is not a qualifier
        c("q12", "age_low", "50", None, q("50"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("q13", "age_high", "70", None, q("70")),
    ],
)

vector(
    "07b-negated-qualifiers",
    "Only the longest of overlapping qualifiers applies, and a negation directly before gt, lt, ge "
    "or le inverts it (spec 0.2).",
    "Your modified AGI must be no more than $7,000. The credit applies if income is not more than "
    "$40,000. Wages must not be more than $50,000. The deduction cannot be less than $1,200. Total "
    "gifts may not exceed $19,000. The payment does not exceed $2,500 in any year. The fee is not "
    "required if the balance is more than $600. Distributions must exceed $1,500. You need no less "
    "than $900 in the account. Your balance can't be over $3,000. Claims can\u2019t be under $100.",
    {
        "fields": {
            "agi_limit": {"type": "integer", "unit": "USD", "comparator": "le"},
            "agi_eq": USD,
            "income_limit": {"type": "integer", "unit": "USD", "comparator": "le"},
            "wage_limit": {"type": "integer", "unit": "USD", "comparator": "le"},
            "deduction_floor": {"type": "integer", "unit": "USD", "comparator": "ge"},
            "gift_limit": {"type": "integer", "unit": "USD", "comparator": "le"},
            "gift_eq": USD,
            "payment_limit": {"type": "integer", "unit": "USD", "comparator": "le"},
            "fee_threshold": {"type": "integer", "unit": "USD", "comparator": "le"},
            "distribution_eq": USD,
            "distribution_min": {"type": "integer", "unit": "USD", "comparator": "gt"},
            "account_floor": {"type": "integer", "unit": "USD", "comparator": "ge"},
            "balance_limit": {"type": "integer", "unit": "USD", "comparator": "le"},
            "claim_floor": {"type": "integer", "unit": "USD", "comparator": "ge"},
        }
    },
    [
        # "no more than" is le only; "more than" inside it does not also apply
        c("n1", "agi_limit", "7000", "USD", q("$7,000")),
        c("n2", "agi_eq", "7000", "USD", q("$7,000"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("n3", "income_limit", "40000", "USD", q("$40,000")),
        c("n4", "wage_limit", "50000", "USD", q("$50,000")),
        c("n5", "deduction_floor", "1200", "USD", q("$1,200")),
        c("n6", "gift_limit", "19000", "USD", q("$19,000")),
        # "exceed" is gt, so "may not exceed" is a qualifier (le) an eq field does not allow
        c(
            "n7",
            "gift_eq",
            "19000",
            "USD",
            q("$19,000"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        c("n8", "payment_limit", "2500", "USD", q("$2,500")),
        # "not" earlier in the sentence is not directly before "more than": still gt
        c(
            "n9",
            "fee_threshold",
            "600",
            "USD",
            q("$600"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        c(
            "n10",
            "distribution_eq",
            "1500",
            "USD",
            q("$1,500"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        c("n11", "distribution_min", "1500", "USD", q("$1,500")),
        c("n12", "account_floor", "900", "USD", q("$900")),
        c("n13", "balance_limit", "3000", "USD", q("$3,000")),
        c("n14", "claim_floor", "100", "USD", q("$100")),
    ],
)

vector(
    "07c-range-unit-words",
    "One unit or scale word between the first number and a word connector keeps the range, for "
    "both ends (spec 0.2).",
    "Take 30 mg to 45 mg daily. Keep levels between 10 mcg and 20 mcg. Reserves of $1 million to "
    "$2 million are held. Give 30 mg daily to 45 patients.",
    {
        "fields": {
            "dose_low": {"type": "integer", "unit": "mg"},
            "dose_high": {"type": "integer", "unit": "mg"},
            "dose_high_range": {"type": "integer", "unit": "mg", "comparator": "range"},
            "level_high": {"type": "integer", "unit": "mcg"},
            "reserve_high": USD,
            "patients": {"type": "integer"},
        }
    },
    [
        c("r1", "dose_low", "30", "mg", q("30 mg"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("r2", "dose_high", "45", "mg", q("45 mg"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("r3", "dose_high_range", "45", "mg", q("45 mg")),
        c(
            "r4",
            "level_high",
            "20",
            "mcg",
            q("20 mcg"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        c(
            "r5",
            "reserve_high",
            "2",
            "USD",
            q("$2 million"),
            ("needs_verification", ["QUALIFIED_VALUE", "SCALE_WORD"]),
        ),
        # two words between the numbers: not a range
        c("r6", "patients", "45", None, q("45 patients")),
    ],
)

vector(
    "07d-change-not-range",
    'After a change word, "from X to Y" is a change: Y is the new value and not a range end; X '
    "keeps the range reading (spec 0.2).",
    "The limit increased from $70,000 to $72,000 for 2026. The dose was reduced from 20 mg to 10 mg. "
    "Sessions run from 7 to 8 hours. The cap rose from $1 million to $2 million. Fees changed from "
    "$5 through $9.",
    {
        "fields": {
            "new_limit": USD,
            "old_limit": USD,
            "new_dose": {"type": "integer", "unit": "mg"},
            "old_dose": {"type": "integer", "unit": "mg"},
            "session_max": {"type": "integer", "unit": "hours"},
            "new_cap": USD,
            "new_fee": USD,
        }
    },
    [
        c("d1", "new_limit", "72000", "USD", q("$72,000")),
        # the old value keeps its range flag, so taking it for the new one is caught
        c(
            "d2",
            "old_limit",
            "70000",
            "USD",
            q("$70,000"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        c("d3", "new_dose", "10", "mg", q("10 mg")),
        c("d4", "old_dose", "20", "mg", q("20 mg"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # no change word: a real range, flagged as before
        c(
            "d5",
            "session_max",
            "8",
            "hours",
            q("8 hours"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        c("d6", "new_cap", "2", "USD", q("$2 million"), ("needs_verification", ["SCALE_WORD"])),
        c("d7", "new_fee", "9", "USD", q("$9")),
    ],
)

vector(
    "07e-change-at-a-distance",
    "A change word may stand a few words before `from` when the words between start with a "
    "determiner and hold no preposition, range word, digit or punctuation (spec 0.3).",
    "The agency is reducing the annual filing fee from $1,200 to $950. The limit increases from "
    "$70,000 to $72,000. An increase in the late fee from $25 to $40 applies in 2027. The board "
    "raised its cap on grants from $10,000 to $15,000. Children with increased body weight from 20 "
    "to 40 kg take the adult dose. The increase in the fee ranges from $31 to $37. The rule lowered "
    "the maximum annual civil monetary penalty amount from $500 to $650. The fee decreased, as "
    "noted, from $81 to $66. The board increased the 2026 fee from $300 to $350.",
    {
        "fields": {
            "filing_fee": USD,
            "old_filing_fee": USD,
            "limit": USD,
            "late_fee": USD,
            "grant_cap": USD,
            "weight_max": {"type": "integer", "unit": "kg"},
            "fee_max": USD,
            "penalty": USD,
            "fee_noted": USD,
            "fee_2026": USD,
        }
    },
    [
        # determiner, then up to six words: a change
        c("e1", "filing_fee", "950", "USD", q("$950")),
        c(
            "e2",
            "old_filing_fee",
            "1200",
            "USD",
            q("$1,200"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        # every form of a change word counts, not only the past tense
        c("e3", "limit", "72000", "USD", q("$72,000")),
        # "in" may come first, before the determiner
        c("e4", "late_fee", "40", "USD", q("$40")),
        # a preposition between them: "from" can belong to "grants"
        c(
            "e5",
            "grant_cap",
            "15000",
            "USD",
            q("$15,000"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        # no determiner: "increased" describes the weight, so it stays a range
        c("e6", "weight_max", "40", "kg", q("40 kg"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # a range word between them wins
        c("e7", "fee_max", "37", "USD", q("$37"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # seven words between them: too far
        c("e8", "penalty", "650", "USD", q("$650"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # punctuation between them
        c("e9", "fee_noted", "66", "USD", q("$66"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # a digit between them
        c("e10", "fee_2026", "350", "USD", q("$350"), ("needs_verification", ["QUALIFIED_VALUE"])),
    ],
)

vector(
    "07f-abbreviation-dots",
    "For the qualifier window only, the dot of a listed abbreviation does not end a sentence when "
    "the next character is a lowercase letter, a digit or a currency sign, so a qualifier before "
    "it still applies; key scope still ends there. `approx` is a qualifier (spec 0.3).",
    "The refund is up to Rs. 50,000 a year. Take approx. 5 mg a day. Take approx 6 mg at night. "
    "The office is open from 6 p.m. to 8 p.m. on weekdays. Taxes are at most due in the U.S. The "
    "fee is $30. Taxes are at most due in the U.S.\r\n\r\nfee is $45. Pay approx. $12 a month. "
    "For hypertension, the package weight is 3 lb. 9 mg is the dose for heart failure. For "
    "hypertension, ship packs of 2 lb. (Heart failure dose is 7 mg.)",
    {
        "fields": {
            "refund": {"type": "integer", "unit": "INR"},
            "day_dose": {"type": "integer", "unit": "mg"},
            "night_dose": {"type": "integer", "unit": "mg"},
            "closing_hour": {"type": "integer"},
            "fee": USD,
            "crlf_fee": USD,
            "monthly": USD,
            "keyed_dose": {
                "type": "number",
                "unit": "mg",
                "keys": ["Hypertension", "Heart Failure"],
            },
            "weight_dose": {
                "type": "number",
                "unit": "mg",
                "keys": ["Hypertension", "Heart Failure"],
            },
        }
    },
    [
        # "up to" before "Rs.": one sentence now, so the value is qualified
        c("a1", "refund", "50000", "INR", q("50,000"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("a2", "day_dose", "5", "mg", q("5 mg"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("a3", "night_dose", "6", "mg", q("6 mg"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # the first "p.m." no longer cuts the range
        c("a4", "closing_hour", "8", None, q("8"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # "U.S." does not end the sentence, even before an uppercase word (vector 07g)
        c("a5", "fee", "30", "USD", q("$30"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # a blank line ends the sentence, with Windows line endings too
        c("a6", "crlf_fee", "45", "USD", q("$45")),
        # a currency sign after the dot keeps the sentence going
        c("a7", "monthly", "12", "USD", q("$12"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # a parenthesis after the dot ends it, so the other sentence's key does not reach 7 mg
        c(
            "a8",
            "keyed_dose",
            "7",
            "mg",
            q("7 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="Hypertension",
        ),
        # a join never moves a key: key scope still ends at every dot
        c(
            "a9",
            "weight_dose",
            "9",
            "mg",
            q("9 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="Hypertension",
        ),
    ],
)

vector(
    "07g-us-and-number-dots",
    "For the qualifier window only, the dot of `U.S.` never ends a sentence, and the dot of `No.` "
    "or `Nos.` does not end one when the next word holds a digit or starts with two uppercase "
    "letters. A blank line still ends the sentence, and key scope still ends at every dot "
    "(spec 0.3).",
    "Fees are up to the U.S. Code cap of $60. At most the sum in Docket No. FDA-N is $75. Is "
    "the fee at most a guess? No. The fee is $80. At least Nos. A1 and A2 cost $90. Fees are at "
    "most paid in the U.S.\n\nThe fee is $95. For hypertension, ask in "
    "the U.S. Heart failure dose is 7 mg.",
    {
        "fields": {
            "code_fee": USD,
            "docket_fee": USD,
            "answer_fee": USD,
            "item_fee": USD,
            "blank_fee": USD,
            "keyed_dose": {
                "type": "number",
                "unit": "mg",
                "keys": ["Hypertension", "Heart Failure"],
            },
        }
    },
    [
        # "U.S." before an uppercase word: one sentence, so "up to" qualifies $60
        c("u1", "code_fee", "60", "USD", q("$60"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # "No." before a code that starts with two uppercase letters
        c("u2", "docket_fee", "75", "USD", q("$75"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # "No." before a word that is not a code ends the sentence, so "at most" stays out
        c("u3", "answer_fee", "80", "USD", q("$80")),
        # "Nos." before a word that holds a digit
        c("u4", "item_fee", "90", "USD", q("$90"), ("needs_verification", ["QUALIFIED_VALUE"])),
        # a blank line after "U.S." still ends the sentence
        c("u5", "blank_fee", "95", "USD", q("$95")),
        # a join never moves a key: the key of the sentence before "U.S." does not reach 7 mg
        c(
            "u6",
            "keyed_dose",
            "7",
            "mg",
            q("7 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="Hypertension",
        ),
    ],
)

# ---------------------------------------------------------------- scale words
vector(
    "08-scale",
    "A scale word after the value flags it; the value alone understates the quantity.",
    "The fund holds $2.5 million in reserves. The exemption is 4 lakh rupees. The fee is $900 per year.",
    {
        "fields": {
            "reserves": {"type": "number", "unit": "USD"},
            "exemption": {"type": "integer", "unit": "INR"},
            "fee": USD,
        }
    },
    [
        c(
            "m1",
            "reserves",
            "2.5",
            "USD",
            q("$2.5 million"),
            ("needs_verification", ["SCALE_WORD"]),
        ),
        c(
            "m2",
            "exemption",
            "4",
            "INR",
            q("4 lakh rupees"),
            ("needs_verification", ["SCALE_WORD"]),
        ),
        c("m3", "fee", "900", "USD", q("$900")),
    ],
)

vector(
    "08b-scaled-values",
    "A number followed by a scale word also has its scaled value; a candidate equal to it passes "
    "and is not flagged SCALE_WORD (spec 0.2).",
    "The fund holds $2.5 million in reserves. Grants total $1.25 billion. The exemption is 4 lakh "
    "rupees. The pool is 3 crore rupees. Staff earned 45 thousand dollars. Millions of dollars were "
    "spent. The cap rose from $1 million to $2 million. Donors gave $3 million.",
    {
        "fields": {
            "reserves": {"type": "number", "unit": "USD"},
            "reserves_wrong": {"type": "number", "unit": "USD"},
            "grants": USD,
            "exemption": {"type": "integer", "unit": "INR"},
            "pool": {"type": "integer", "unit": "INR"},
            "pay": USD,
            "spent": USD,
            "new_cap": USD,
            "old_cap": USD,
            "donations": USD,
        }
    },
    [
        c("v1", "reserves", "2500000", "USD", q("$2.5 million")),
        # neither the written 2.5 nor the scaled 2,500,000
        c(
            "v2",
            "reserves_wrong",
            "250000",
            "USD",
            q("$2.5 million"),
            ("rejected", ["VALUE_NOT_IN_EVIDENCE"]),
        ),
        c("v3", "grants", "1250000000", "USD", q("$1.25 billion")),
        c("v4", "exemption", "400000", "INR", q("4 lakh rupees")),
        c("v5", "pool", "30000000", "INR", q("3 crore rupees")),
        c("v6", "pay", "45000", "USD", q("45 thousand dollars")),
        # a scale word with no number has no value
        c(
            "v7",
            "spent",
            "1000000",
            "USD",
            q("Millions of dollars"),
            ("rejected", ["VALUE_NOT_IN_EVIDENCE"]),
        ),
        # with #4: the new value is neither a range end nor flagged SCALE_WORD
        c("v8", "new_cap", "2000000", "USD", q("$2 million")),
        c(
            "v9",
            "old_cap",
            "1000000",
            "USD",
            q("$1 million"),
            ("needs_verification", ["QUALIFIED_VALUE"]),
        ),
        # the scale word is read from the document, like a unit, even past the span
        c("v10", "donations", "3000000", "USD", q("$3")),
    ],
)

# ---------------------------------------------------------------- verbatim
vector(
    "09-verbatim",
    "Evidence text that differs from the cited span is flagged; whitespace and line-break hyphenation are not.",
    "The maximum is 2,000 mg once daily with the evening meal. The limit for a mar-\nried couple is $146,000.",
    {"fields": {"max": {"type": "integer", "unit": "mg", "comparator": "le"}, "mfj": USD}},
    [
        c(
            "t1",
            "max",
            "2000",
            "mg",
            q("2,000 mg", text="2000 milligrams"),
            ("needs_verification", ["NON_VERBATIM_EVIDENCE"]),
        ),
        c("t2", "max", "2000", "mg", q("2,000 mg once daily", text="2,000   mg once\ndaily")),
        c(
            "t3",
            "mfj",
            "146000",
            "USD",
            q("mar-\nried couple is $146,000", text="married couple is $146,000"),
        ),
        c(
            "t4",
            "mfj",
            "146000",
            "USD",
            q("$146,000", text="$146,000 dollars"),
            ("needs_verification", ["NON_VERBATIM_EVIDENCE"]),
        ),
    ],
)

# ---------------------------------------------------------------- confidence
vector(
    "10-confidence",
    "Below-threshold confidence flags the value; absent confidence does not.",
    "The fee is $40. The rate is 5%.",
    {"fields": {"fee": USD, "rate": {"type": "integer", "unit": "%"}}},
    [
        c(
            "f1",
            "fee",
            "40",
            "USD",
            q("$40"),
            ("needs_verification", ["LOW_CONFIDENCE"]),
            confidence=0.42,
        ),
        c(
            "f2",
            "rate",
            "5",
            "%",
            q("5%"),
            ("needs_verification", ["LOW_CONFIDENCE"]),
            confidence=0,
        ),
        c("f3", "fee", "40", "USD", q("$40"), confidence=0.9),
        c("f4", "rate", "5", "%", q("5%")),
    ],
    policy={"min_confidence": 0.8},
)

# ---------------------------------------------------------------- conflicts
vector(
    "11-conflicts",
    "Surviving candidates that disagree on a single-valued field are all flagged.",
    "The 2025 limit is $7,000. The 2026 limit is $7,500. Strengths: 500 mg and 750 mg tablets.",
    {
        "fields": {
            "limit_2025": USD,
            "limit_2026": USD,
            "strength": {"type": "integer", "unit": "mg", "multiple": True},
        }
    },
    [
        c(
            "x1",
            "limit_2025",
            "7000",
            "USD",
            q("$7,000"),
            ("needs_verification", ["CONFLICTING_CANDIDATES"]),
        ),
        c(
            "x2",
            "limit_2025",
            "7500",
            "USD",
            q("$7,500"),
            ("needs_verification", ["CONFLICTING_CANDIDATES"]),
        ),
        c("x3", "limit_2026", "7500", "USD", q("$7,500")),
        c("x4", "limit_2026", "7500", "USD", q("$7,500"), source="second-model"),
        c("x5", "limit_2026", "75000", "USD", q("$7,500"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("x6", "strength", "500", "mg", q("500 mg", text=NO_TEXT)),
        c("x7", "strength", "750", "mg", q("750 mg", text=NO_TEXT)),
    ],
)

# ---------------------------------------------------------------- re-anchoring
vector(
    "12-reanchor",
    "When the cited span fails, exactly one other passing occurrence of the quote in the search region "
    "re-anchors the evidence.",
    "See section (5.1). Lactate above 5 mmol/L is a risk. Plasma levels are below 1 mcg/mL. "
    "Store 5 units; levels of 5 mcg/mL and 5 mcg/mL were both seen.",
    {
        "fields": {
            "lactate": {"type": "integer", "unit": "mmol/L", "comparator": "gt"},
            "plasma": {"type": "integer", "unit": "mcg/mL", "comparator": "lt"},
            "seen": {"type": "integer", "unit": "mcg/mL"},
        },
        "units": {"mmol/L": {"suffix": ["mmol/L"]}, "mcg/mL": {"suffix": ["mcg/mL"]}},
    },
    [
        c("r1", "lactate", "5", "mmol/L", q("5"), ("admitted", ["EVIDENCE_REANCHORED"])),
        c(
            "r2",
            "plasma",
            "1",
            "mcg/mL",
            q("1", n=1, text="1"),
            ("admitted", ["EVIDENCE_REANCHORED"]),
        ),
        c("r3", "seen", "5", "mcg/mL", q("5"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c(
            "r4",
            "seen",
            "5",
            "mcg/mL",
            q("5"),
            ("admitted", ["EVIDENCE_REANCHORED"]),
            search_region={"quote": "levels of 5 mcg/mL", "n": 1, "text": NO_TEXT},
        ),
        c(
            "r5",
            "lactate",
            "5",
            "mmol/L",
            q("5", text=NO_TEXT),
            ("rejected", ["VALUE_NOT_IN_EVIDENCE"]),
        ),
    ],
)
vector(
    "13-reanchor-off",
    "With policy reanchor false, a failing cited span is rejected even when the quote occurs elsewhere.",
    "See section (5.1). Lactate above 5 mmol/L is a risk.",
    {
        "fields": {"lactate": {"type": "integer", "unit": "mmol/L", "comparator": "gt"}},
        "units": {"mmol/L": {"suffix": ["mmol/L"]}},
    },
    [
        c("o1", "lactate", "5", "mmol/L", q("5"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("o2", "lactate", "5", "mmol/L", q("5 mmol/L")),
    ],
    policy={"reanchor": False},
)

# ---------------------------------------------------------------- coverage
vector(
    "14-coverage",
    "Required fields with no surviving candidate are reported; flagged candidates count as surviving.",
    "The 2025 limit is about $7,000. The fee is $40.",
    {
        "fields": {
            "limit": {"type": "integer", "unit": "USD", "required": True},
            "fee": {"type": "integer", "unit": "USD", "required": True},
            "age": {"type": "integer", "required": True},
            "bonus": {"type": "integer", "unit": "USD", "required": True},
        }
    },
    [
        c("g1", "limit", "7000", "USD", q("$7,000"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("g2", "fee", "400", "USD", q("$40"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
    ],
    coverage=[
        {"field": "age", "code": "REQUIRED_FIELD_MISSING"},
        {"field": "bonus", "code": "REQUIRED_FIELD_MISSING"},
        {"field": "fee", "code": "REQUIRED_FIELD_MISSING"},
    ],
)

# ---------------------------------------------------------------- flags combine
vector(
    "15-combined",
    "Flags combine, in the order the spec lists them, and re-anchoring is reported last.",
    "Ref (2). Reserves of about $2 million were held. Reserves of about $2 million were held.",
    {"fields": {"reserves": {"type": "number", "unit": "USD"}}},
    [
        c(
            "b1",
            "reserves",
            "2",
            "USD",
            q("$2 million", n=1, text="$2 million"),
            ("needs_verification", ["QUALIFIED_VALUE", "SCALE_WORD", "LOW_CONFIDENCE"]),
            confidence=0.1,
        ),
        c(
            "b2",
            "reserves",
            "2",
            "USD",
            q("(2)", text="$2 million."),
            ("needs_verification", ["NON_VERBATIM_EVIDENCE", "PART_MISSING"], ["unit"]),
        ),
    ],
    policy={"min_confidence": 0.5},
)

# ---------------------------------------------------------------- a realistic label
vector(
    "16-label",
    "An invented drug-label excerpt exercising most codes together.",
    "DOSAGE: The recommended starting dose is 250 mg once daily. Increase by 250 mg every week, up to "
    "a maximum of 1,500 mg per day. Section (4.2) lists contraindications: do not use if eGFR is below "
    "30 mL/min. Tablets: 250 mg and 500 mg.",
    {
        "fields": {
            "start_dose": {"type": "integer", "unit": "mg", "required": True},
            "increment": {"type": "integer", "unit": "mg"},
            "max_daily": {"type": "integer", "unit": "mg", "comparator": "le", "maximum": 3000},
            "egfr_floor": {"type": "integer", "unit": "mL/min", "comparator": "lt"},
            "strength": {"type": "integer", "unit": "mg", "multiple": True},
            "duration": {"type": "integer", "unit": "weeks", "required": True},
        },
        "units": {"mL/min": {"suffix": ["mL/min"]}},
    },
    [
        c(
            "L1",
            "start_dose",
            "250",
            "mg",
            q("250 mg"),
            ("needs_verification", ["CONFLICTING_CANDIDATES"]),
        ),
        c(
            "L2",
            "start_dose",
            "500",
            "mg",
            q("500 mg", n=2),
            ("needs_verification", ["CONFLICTING_CANDIDATES"]),
        ),
        c("L3", "increment", "250", "mg", q("250 mg", n=2)),
        c("L4", "max_daily", "1500", "mg", q("1,500 mg")),
        c("L5", "max_daily", "4000", "mg", q("1,500 mg"), ("rejected", ["RANGE_INVALID"])),
        c("L6", "egfr_floor", "30", "mL/min", q("30 mL/min")),
        c(
            "L7",
            "egfr_floor",
            "null",
            "mL/min",
            q("30 mL/min"),
            ("rejected", ["NULL_STRING_LITERAL"]),
        ),
        c("L8", "increment", "250mg", "mg", q("250 mg", n=2), ("rejected", ["TYPE_INVALID"])),
        c("L9", "strength", "250", "mg", q("250 mg", n=3, text=NO_TEXT)),
        c("L10", "strength", "500", "mg", q("500 mg", n=2, text=NO_TEXT)),
        c("L11", "frequency", "1", None, q("once daily"), ("rejected", ["FIELD_UNKNOWN"])),
        c("L12", "increment", "250", "mcg", q("250 mg", n=2), ("rejected", ["UNIT_INVALID"])),
        c("L13", "duration", "1", "weeks", None, ("rejected", ["NO_EVIDENCE"])),
        c(
            "L14",
            "max_daily",
            "1500",
            "mg",
            q("4.2", text="1,500 mg per day"),
            ("admitted", ["EVIDENCE_REANCHORED"]),
        ),
        c(
            "L15",
            "egfr_floor",
            "30",
            "mL/min",
            q("30 mL/min", text="30 mL per minute"),
            ("needs_verification", ["NON_VERBATIM_EVIDENCE"]),
        ),
        # the first bytes "500 mg" sit inside "1,500 mg": never read there, re-anchored to the real one
        c("L16", "strength", "500", "mg", q("500 mg", n=1), ("admitted", ["EVIDENCE_REANCHORED"])),
        c(
            "L17",
            "strength",
            "500",
            "mg",
            q("500 mg", n=1, text=NO_TEXT),
            ("rejected", ["VALUE_NOT_IN_EVIDENCE"]),
        ),
    ],
    coverage=[{"field": "duration", "code": "REQUIRED_FIELD_MISSING"}],
)

# ---------------------------------------------------------------- keyed fields
CONDITIONS = ["hypertension", "heart failure", "acute myocardial infarction"]
KEYED_MG = {"type": "number", "unit": "mg", "keys": CONDITIONS}

vector(
    "17-keyed-fields",
    "A keyed field needs one of its keys. A key mentioned in the value's sentence decides; "
    "otherwise the nearest mention before the value, such as a heading, decides.",
    "2 DOSAGE AND ADMINISTRATION\nTake 20 mg tablets with water.\n\n"
    "2.1 Hypertension\nThe recommended starting dose is 10 mg once daily. "
    "The maximum dose is 40 mg daily.\n\n"
    "2.2 Heart Failure\nThe recommended starting dose is 5 mg once daily, taken with diuretics.\n\n"
    "2.3 Acute Myocardial Infarction\nGive 5 mg within 24 hours. "
    "In patients who also have heart failure, start at 2.5 mg.",
    {
        "fields": {
            "starting_dose": KEYED_MG,
            "max_dose": KEYED_MG,
            "adjusted_dose": KEYED_MG,
            "strength": {"type": "integer", "unit": "mg"},
        }
    },
    [
        c("k1", "starting_dose", "10", "mg", q("10 mg"), key="hypertension"),
        c("k2", "max_dose", "40", "mg", q("40 mg"), key="hypertension"),
        c(
            "k3",
            "max_dose",
            "40",
            "mg",
            q("40 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="heart failure",
        ),
        c("k4", "starting_dose", "5", "mg", q("5 mg once"), key="heart failure"),
        c("k5", "starting_dose", "5", "mg", q("5 mg within"), key="acute myocardial infarction"),
        c("k6", "adjusted_dose", "2.5", "mg", q("2.5 mg"), key="heart failure"),
        c(
            "k7",
            "adjusted_dose",
            "2.5",
            "mg",
            q("2.5 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="acute myocardial infarction",
        ),
        c(
            "k8",
            "adjusted_dose",
            "20",
            "mg",
            q("20 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="hypertension",
        ),
        c("k9", "strength", "20", "mg", q("20 mg"), key="any text"),
        c("k10", "starting_dose", "10", "mg", q("10 mg"), ("rejected", ["KEY_INVALID"])),
        c(
            "k11",
            "starting_dose",
            "10",
            "mg",
            q("10 mg"),
            ("rejected", ["KEY_INVALID"]),
            key="Hypertension",
        ),
        c(
            "k12",
            "starting_dose",
            "10",
            "mg",
            q("10 mg"),
            ("rejected", ["CANDIDATE_INVALID"]),
            key=1,
        ),
        c("k13", "starting_dose", "10", "g", q("10 mg"), ("rejected", ["UNIT_INVALID"])),
        c("k14", "starting_dose", "10", "mg", None, ("rejected", ["KEY_INVALID"])),
    ],
)

vector(
    "17b-keyed-tables",
    "Conflicts are per field and key. Rows of a flattened table share one sentence. When it holds "
    "3 or more line breaks and mentions 2 or more keys, a value is at the keys on its own line "
    "(spec 0.3).",
    "Table 1. Recommended Dosage\nIndication\tStarting dose\tMaximum dose\n"
    "Hypertension\t10 mg\t40 mg\nHeart failure\t5 mg\t20 mg\n\n"
    "In heart failure, titrate every 2 weeks. The usual starting dose is 5 mg. "
    "Patients with hypertension start at 10 mg. Take it once daily for heart failure.",
    {
        "fields": {
            "starting_dose": KEYED_MG,
            "max_dose": KEYED_MG,
            "frequency": {"type": "string", "keys": CONDITIONS},
        }
    },
    [
        c(
            "t1",
            "starting_dose",
            "10",
            "mg",
            q("10 mg"),
            ("needs_verification", ["CONFLICTING_CANDIDATES"]),
            key="hypertension",
        ),
        c("t2", "starting_dose", "5", "mg", q("5 mg"), key="heart failure"),
        # 40 mg is on the hypertension row, so heart failure no longer reaches it
        c(
            "t3",
            "max_dose",
            "40",
            "mg",
            q("40 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="heart failure",
        ),
        c(
            "t4",
            "starting_dose",
            "10",
            "mg",
            q("10 mg", n=2),
            ("needs_verification", ["CONFLICTING_CANDIDATES"]),
            key="hypertension",
        ),
        c(
            "t5",
            "starting_dose",
            "5",
            "mg",
            q("5 mg", n=2),
            ("needs_verification", ["KEY_NOT_AT_VALUE", "CONFLICTING_CANDIDATES"]),
            key="hypertension",
        ),
        c(
            "t6",
            "starting_dose",
            "5",
            "mg",
            q("5 mg"),
            ("rejected", ["KEY_INVALID"]),
            key="renal impairment",
        ),
        c("t7", "frequency", "once daily", None, q("once daily"), key="heart failure"),
        c(
            "t8",
            "frequency",
            "once daily",
            None,
            q("once daily"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="hypertension",
        ),
    ],
)

vector(
    "17c-label-lines",
    "When the value's sentence mentions no key, a label line between the nearest earlier mention "
    "and the value puts the value at no key: a line of at most 12 words with a blank line or the "
    "start of the text before it and a blank line after it, with no sentence end in it and no "
    "final `.` or `;`. Such a line names a condition in a form that is not a key (spec 0.3).",
    "2.1 Hypertension\n\nThe starting dose is 10 mg once daily.\n\n"
    "Treatment of HF:\n\nThe starting dose is 5 mg once daily.\n\n"
    "2.2 Heart Failure\n\nDo not crush;  \n\nThe maximum dose is 20 mg daily.\n\n"
    "Take it with water and food at the same time each day, as your doctor tells you\n\n"
    "The low dose is 2.5 mg daily.\n\n"
    "Older adults\nThe last dose is 7.5 mg daily.\n\n"
    "Adults\n\nThe usual dose is 15 mg daily.",
    {
        "fields": {
            "starting_dose": KEYED_MG,
            "hf_starting_dose": KEYED_MG,
            "max_dose": KEYED_MG,
            "low_dose": KEYED_MG,
            "last_dose": KEYED_MG,
            "usual_dose": KEYED_MG,
        }
    },
    [
        # a heading that is a key mention still reaches past its blank line
        c("l1", "starting_dose", "10", "mg", q("10 mg"), key="hypertension"),
        # "Treatment of HF:" is a label line, so the earlier heading no longer reaches 5 mg
        c(
            "l2",
            "hf_starting_dose",
            "5",
            "mg",
            q("5 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="hypertension",
        ),
        # the short form is not a key, so the right key goes to review too
        c(
            "l3",
            "hf_starting_dose",
            "5",
            "mg",
            q("5 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="heart failure",
        ),
        # a line with ";" before its line break is not a label line, even with spaces between
        c("l4", "max_dose", "20", "mg", q("20 mg"), key="heart failure"),
        # a line of more than 12 words is not a label line
        c("l5", "low_dose", "2.5", "mg", q("2.5 mg"), key="heart failure"),
        # a line with no blank line after it is not a label line
        c("l6", "last_dose", "7.5", "mg", q("7.5 mg"), key="heart failure"),
        # a subheading that is not a key is a label line: the right key goes to review
        c(
            "l7",
            "usual_dose",
            "15",
            "mg",
            q("15 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="heart failure",
        ),
    ],
)

vector(
    "17d-table-sentences",
    "A table sentence holds 3 or more line breaks and mentions 2 or more keys. A value in it is "
    "at the keys mentioned on its own line, or at no key when its line mentions none (spec 0.3).",
    "Recommended dosage\nIndication\nStarting dose\nHypertension\n10 mg\nHeart failure\n5 mg\n\n"
    "For hypertension or heart failure, the maximum\ndose is 40 mg.\n\n"
    "In hypertension and heart failure, take 20 mg\nat night\nwith water\nor food.",
    {
        "fields": {
            "starting_dose": KEYED_MG,
            "hf_starting_dose": KEYED_MG,
            "max_dose": KEYED_MG,
            "night_dose": KEYED_MG,
        }
    },
    [
        # one cell on each line: the value's line mentions no key, so the right key goes to review
        c(
            "d1",
            "starting_dose",
            "10",
            "mg",
            q("10 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="hypertension",
        ),
        c(
            "d2",
            "hf_starting_dose",
            "5",
            "mg",
            q("5 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="heart failure",
        ),
        # and a swapped key is no longer admitted
        c(
            "d3",
            "hf_starting_dose",
            "5",
            "mg",
            q("5 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="hypertension",
        ),
        # 1 line break is not a table: the sentence puts 40 mg at both keys
        c("d4", "max_dose", "40", "mg", q("40 mg"), key="heart failure"),
        # a table sentence whose value line mentions both keys
        c("d5", "night_dose", "20", "mg", q("20 mg"), key="hypertension"),
    ],
)

# ---------------------------------------------------------------- recorded judgments
vector(
    "18-judgments-key",
    "A recorded key judgment clears KEY_NOT_AT_VALUE when it chooses the candidate's key with p at "
    "or above the policy's threshold, and adds MODEL_DOUBT when it chooses another key or none at "
    "that p. Judgments of another judge, on a rejected candidate, or for a question the policy "
    "does not name change nothing.",
    "2 DOSAGE AND ADMINISTRATION\nTake 20 mg tablets with water.\n\n"
    "2.1 Hypertension\nThe recommended starting dose is 10 mg once daily. "
    "The maximum dose is 40 mg daily.\n\n"
    "2.2 Heart Failure\nThe recommended starting dose is 5 mg once daily, taken with diuretics.\n\n"
    "2.3 Acute Myocardial Infarction\nGive 5 mg within 24 hours. "
    "In patients who also have heart failure, start at 2.5 mg.",
    {
        "fields": {
            "starting_dose": KEYED_MG,
            "max_dose": KEYED_MG,
            "adjusted_dose": KEYED_MG,
        }
    },
    [
        # cleared at exactly the threshold
        c(
            "j1",
            "max_dose",
            "40",
            "mg",
            q("40 mg"),
            ("admitted", ["MODEL_CLEARED"]),
            key="heart failure",
        ),
        # the right key, below the threshold: no change
        c(
            "j2",
            "adjusted_dose",
            "2.5",
            "mg",
            q("2.5 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="acute myocardial infarction",
        ),
        # none, at the threshold: doubt, and the flag stays
        c(
            "j3",
            "adjusted_dose",
            "20",
            "mg",
            q("20 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE", "MODEL_DOUBT"]),
            key="hypertension",
        ),
        # another model version: ignored
        c(
            "j4",
            "max_dose",
            "40",
            "mg",
            q("40 mg"),
            ("needs_verification", ["KEY_NOT_AT_VALUE"]),
            key="acute myocardial infarction",
        ),
        # a rejection stays a rejection
        c("j5", "starting_dose", "10", "mg", q("10 mg"), ("rejected", ["KEY_INVALID"])),
        # the key flag clears, the quote flag stays
        c(
            "j6",
            "max_dose",
            "40",
            "mg",
            q("40 mg", text="40 mgs"),
            ("needs_verification", ["NON_VERBATIM_EVIDENCE", "MODEL_CLEARED"]),
            key="heart failure",
        ),
        # the policy names no field_match threshold: ignored
        c("j7", "starting_dose", "10", "mg", q("10 mg"), key="hypertension"),
    ],
    policy={"judge": {**JEV, "clear": {"KEY_NOT_AT_VALUE": 0.9}}},
    judgments=[
        j("j1", "key", 0.9, "heart failure"),
        j("j2", "key", 0.85, "acute myocardial infarction"),
        j("j3", "key", 0.97, None),
        j("j4", "key", 0.99, "acute myocardial infarction", {"id": "jev", "digest": "jev-1.12.0"}),
        j("j5", "key", 0.99, "hypertension"),
        j("j6", "key", 0.95, "heart failure"),
        j("j7", "field_match", 0.0),
    ],
)

vector(
    "18b-judgments-field",
    "A recorded field_match judgment whose p is below the policy's threshold adds MODEL_DOUBT to a "
    "candidate that passes steps 1 to 11, so it goes to review. It never admits a value, and a "
    "rejection stays a rejection.",
    "The annual fee is $40. The late fee is $15. A processing fee of $5 applies. "
    "The reserve is $2 million.",
    {
        "fields": {
            "annual_fee": USD,
            "deposit": USD,
            "late_fee": USD,
            "processing_fee": USD,
            "reserve": USD,
        }
    },
    [
        c("f1", "annual_fee", 40, "USD", q("$40")),
        # a number of another field: doubted
        c("f2", "deposit", 40, "USD", q("$40"), ("needs_verification", ["MODEL_DOUBT"])),
        # no judgment: as in 0.3
        c("f3", "late_fee", 15, "USD", q("$15")),
        # p equal to the threshold is not below it
        c("f4", "processing_fee", 5, "USD", q("$5")),
        # doubt joins a flag
        c(
            "f5",
            "reserve",
            2,
            "USD",
            q("$2 million"),
            ("needs_verification", ["SCALE_WORD", "MODEL_DOUBT"]),
        ),
        c("f6", "late_fee", 99, "USD", q("$15"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
    ],
    policy={"judge": {**JEV, "doubt": {"field_match": 0.2}}},
    judgments=[
        j("f1", "field_match", 0.9),
        j("f2", "field_match", 0.05),
        j("f4", "field_match", 0.2),
        j("f5", "field_match", 0.1),
        j("f6", "field_match", 0.01),
    ],
)

vector(
    "18c-judgments-both",
    "With both thresholds, a key judgment and a field_match judgment act on one candidate "
    "independently: a cleared key with a doubted field still goes to review.",
    "2 DOSAGE AND ADMINISTRATION\nTake 20 mg tablets with water.\n\n"
    "2.1 Hypertension\nThe recommended starting dose is 10 mg once daily. "
    "The maximum dose is 40 mg daily.\n\n"
    "2.2 Heart Failure\nThe recommended starting dose is 5 mg once daily, taken with diuretics.\n\n"
    "2.3 Acute Myocardial Infarction\nGive 5 mg within 24 hours. "
    "In patients who also have heart failure, start at 2.5 mg.",
    {"fields": {"max_dose": KEYED_MG, "adjusted_dose": KEYED_MG}},
    [
        c(
            "b1",
            "adjusted_dose",
            "2.5",
            "mg",
            q("2.5 mg"),
            ("needs_verification", ["MODEL_DOUBT", "MODEL_CLEARED"]),
            key="acute myocardial infarction",
        ),
        c(
            "b2",
            "max_dose",
            "40",
            "mg",
            q("40 mg"),
            ("admitted", ["MODEL_CLEARED"]),
            key="heart failure",
        ),
    ],
    policy={"judge": {**JEV, "clear": {"KEY_NOT_AT_VALUE": 0.9}, "doubt": {"field_match": 0.2}}},
    judgments=[
        j("b1", "key", 0.99, "acute myocardial infarction"),
        j("b1", "field_match", 0.1),
        j("b2", "field_match", 0.5),
        j("b2", "key", 0.99, "heart failure"),
    ],
)

# ---------------------------------------------------------------- evidence items (spec 0.5)
REVIEW = "needs_verification"
URL = "https://www.irs.gov/publications/p970"
DAY = "2026-10-01"


def ext(text: str, url: str = URL) -> dict[str, Any]:
    """An external evidence item (SPEC §2.5)."""
    return {"source": "external", "url": url, "retrieved": DAY, "text": text}


def know(text: str) -> dict[str, Any]:
    """A knowledge evidence item (SPEC §2.5)."""
    return {"source": "knowledge", "text": text}


FEE = {"type": "integer", "unit": "USD"}
vector(
    "19-evidence-list",
    "Evidence is a list of evidence items; one object counts as a list that holds it. A value "
    "item can be a quote with no offsets: the first occurrence where steps 10 and 11 pass is the "
    "evidence, and a quote that does not occur is QUOTE_NOT_FOUND. A candidate with only role "
    "items has no evidence. Malformed items are CANDIDATE_INVALID (spec 0.5).",
    "Take 40 mg daily. The filing fee is $40.\n\nThe late fee is $25, or $40 after 30 days.",
    {"fields": {"fee": FEE, "late": FEE}},
    [
        c("l1", "fee", "40", "USD", [q("$40")]),
        c("l2", "fee", "40", "USD", q("$40", 2)),
        c("l3", "fee", "40", "USD", [{"text": "$40"}]),
        c("l4", "late", "25", "USD", [{"text": "$25"}]),
        c("l5", "fee", "40", "USD", [{"text": "$45"}], ("rejected", ["QUOTE_NOT_FOUND"])),
        c("l6", "fee", "40", "USD", [{"text": "is  $40."}]),
        c("l7", "fee", "40", "USD", [{"role": "sign", "text": "("}], ("rejected", ["NO_EVIDENCE"])),
        c("l8", "fee", "40", "USD", [], ("rejected", ["NO_EVIDENCE"])),
        c("l9", "fee", "40", "USD", [{"text": "40"}]),
        c("l10", "fee", "40", "USD", [{"text": "40 mg"}], ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        *[
            c(f"bad{n}", "fee", "40", "USD", ev, ("rejected", ["CANDIDATE_INVALID"]))
            for n, ev in enumerate(
                [
                    [{"source": "web", "text": "$40"}],
                    [{**ext("$40"), "role": "value"}],
                    [{"start": 31}],
                    [{"start": 31, "end": "34"}],
                    [{"text": "  "}],
                    [q("$40"), {"text": "$40"}],
                    [{"text": "$40", "role": None}],
                    [{"source": "external", "url": URL, "text": "$40"}],
                    [{"source": "knowledge", "text": ""}],
                    [{"source": "reference", "ref": "nope", "text": "$40"}],
                    [{"source": "reference", "text": "$40"}],
                    [{"ref": "nope", "text": "$40"}],
                    [{"role": "colour", "text": "$40"}],
                    [{"text": 40}],
                    [{"text": "$40", "url": URL}],
                    [{**ext("$40"), "start": 0}],
                    "$40",
                    [5],
                ]
            )
        ],
    ],
)

AMOUNT = {"type": "integer", "unit": "USD", "multiple": True}
# the built-in pack that gives the loss words (spec 0.10, #336): the schema names it, and the
# packet does not give it
FINANCE = {"id": "finance", "version": "1.0.0"}
vector(
    "19b-derived-sign",
    "A sign item makes a token negative: brackets around the value, or a loss word before it in "
    "the same sentence with no number, line break, tab or gain word between. Brackets around the "
    "token make it negative with no item. A failing sign item still gives its part, with its flag. "
    "A negative value with no sign is a missing part (spec 0.5). The loss words come from the "
    "built-in pack finance, which the schema names (spec 0.10, #336).",
    "For the year ended December 31, 2024, we had a net loss of $71,000, which consisted of "
    "$71,000 of general and administrative expenses.\n\n"
    "Loss from operations\n\n($105,198\n)\n\n($34,904\n)\n\n"
    "Net (loss) income\n\n$6,152\n\n($13,203\n)\n\n"
    "In 2023 the company reported a loss of $5,000 and revenue of $9,000.\n\n"
    "Loss was $5 million in 2022.",
    {"packs": [FINANCE], "fields": {"amount": AMOUNT}},
    [
        c("s1", "amount", "-71000", "USD", [q("$71,000"), {"role": "sign", "text": "net loss"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("s2", "amount", "-71000", "USD", [q("$71,000", 2), {"role": "sign", "text": "net loss"}],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"])),
        c("s3", "amount", "-71000", "USD", [q("$71,000")], (REVIEW, ["PART_MISSING"], ["sign"])),
        c("s4", "amount", "-105198", "USD", [q("$105,198")], ("admitted", ["VALUE_DERIVED"])),
        c("s5", "amount", "105198", "USD", [q("$105,198")]),
        c("s6", "amount", "-6152", "USD", [q("$6,152"), {"role": "sign", "text": "(loss)"}],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"])),
        c("s7", "amount", "-13203", "USD",
          [q("$13,203"), {"role": "sign", "text": "($13,203\n)"}], ("admitted", ["VALUE_DERIVED"])),
        c("s8", "amount", "-5000", "USD", [q("$5,000"), {"role": "sign", "text": "loss"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("s9", "amount", "-9000", "USD", [q("$9,000"), {"role": "sign", "text": "loss"}],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"])),
        c("s10", "amount", "-5", "USD", [q("$5 million"), {"role": "sign", "text": "Loss"}],
          (REVIEW, ["SCALE_WORD", "VALUE_DERIVED"])),
    ],
)  # fmt: skip


def row(label: str) -> dict[str, Any]:
    return {"role": "field", "text": label}


def year(y: str, n: int | None = None) -> dict[str, Any]:
    return q(y, n, role="key") if n is not None else {"role": "key", "text": y}


MONEY = {
    "type": "number",
    "unit": "USD",
    "multiple": True,
    "aliases": ["operating expenses", "loss from operations", "other items", "interest income"],
}
THOUSANDS = {"role": "scale", "text": "(in thousands"}
DOLLAR = {"role": "unit", "text": "$"}
vector(
    "19c-derived-scale-unit",
    "A scale item multiplies a token that has no scaled value by its scale word, when no other "
    "scale word lies between it and the value. A unit item supplies the unit when no unit is at "
    "the token; another unit at the token still rejects. A missing scale or unit is a missing part "
    "(spec 0.5). A unit item needs a passing field item. In a table with one cell on each line, a "
    "unit item on another line than the value is at no unit place, so it fails (spec 0.7, #164).",
    "Consolidated statements of operations\n(in thousands, except percentages)\n\n"
    "Revenue\n\n$\n\n46,016\n\n$\n\n434,433\n\n"
    "Gross margin\n\n12%\n\n"
    "Operating expenses\n\n195,334\n\n203,625\n\n"
    "Loss from operations\n\n(105,198\n)\n\n"
    "Other items (in millions)\n\n7.5\n\n"
    "Interest income\n\n1,250\n\n"
    "Deferred revenue was $2.2 million at year end.",
    {"fields": {"amount": MONEY}},
    [
        c("r1", "amount", "46016000", "USD", [q("46,016"), THOUSANDS], ("admitted", ["VALUE_DERIVED"])),
        c("r2", "amount", "195334000", "USD", [q("195,334"), THOUSANDS, DOLLAR, row("Operating expenses")],
          (REVIEW, ["UNIT_CITATION_INVALID", "VALUE_DERIVED"])),
        c("r3", "amount", "195334000", "USD", [q("195,334"), THOUSANDS],
          (REVIEW, ["PART_MISSING", "VALUE_DERIVED"], ["unit"])),
        c("r4", "amount", "1250000", "USD", [q("1,250"), THOUSANDS, DOLLAR, row("Interest income")],
          (REVIEW, ["SCALE_CITATION_INVALID", "UNIT_CITATION_INVALID", "VALUE_DERIVED"])),
        c("r5", "amount", "7500000", "USD",
          [q("7.5"), {"role": "scale", "text": "(in millions)"}, DOLLAR, row("Other items (in millions)")],
          (REVIEW, ["UNIT_CITATION_INVALID", "VALUE_DERIVED"])),
        c("r6", "amount", "46016000", "USD", [q("46,016")], (REVIEW, ["PART_MISSING"], ["scale"])),
        c("r7", "amount", "12000", "USD", [q("12"), THOUSANDS, DOLLAR],
          ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("r8", "amount", "2200000", "USD", [q("$2.2 million")]),
        c("r9", "amount", "2200000000", "USD", [q("$2.2 million"), THOUSANDS],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("r11", "amount", "-105198000", "USD",
          [q("105,198"), THOUSANDS, DOLLAR, row("Loss from operations")],
          (REVIEW, ["UNIT_CITATION_INVALID", "VALUE_DERIVED"])),
        c("r12", "amount", "-105198000", "USD", [q("105,198")],
          (REVIEW, ["PART_MISSING"], ["scale", "unit"])),
        c("r13", "amount", "195334000", "USD",
          [q("195,334"), THOUSANDS, {"role": "unit", "text": "%"}, row("Operating expenses")],
          (REVIEW, ["UNIT_CITATION_INVALID", "VALUE_DERIVED"])),
    ],
)  # fmt: skip

YEARS = ["2025", "2024", "2023"]


def money(*aliases: str) -> dict[str, Any]:
    """A keyed USD field by fiscal year, with aliases when given."""
    out: dict[str, Any] = {"type": "integer", "unit": "USD", "keys": YEARS, "multiple": True}
    if aliases:
        out["aliases"] = list(aliases)
    return out


vector(
    "19d-field-and-column",
    "A field item holds an alias of the field, at the value's row or in its sentence. The column "
    "rule puts a key item's key at a table value: the key is the n-th of its header, and the value "
    "is the n-th cell after the row label, where a lone dash is a cell. It records KEY_CITED. A "
    "field item on a field without aliases changes nothing (spec 0.5). A unit item on another "
    "line of a table with one cell on each line fails, but a $ before the brackets around the "
    "value is at a unit place (spec 0.7, #164).",
    "Year Ended December 31,\n\n2025\n\n2024\n\nChange\n\n"
    "Revenue\n\n$\n\n46,016\n\n$\n\n434,433\n\n"
    "Gain on sale\n\n—\n\n40,390\n\n"
    "Loss from operations\n\n$\n\n(140,102\n)\n\n$\n\n(105,198\n)\n\n"
    "Three Months Ended\n\n2025\n\n2024\n\n"
    "Revenue\n\n$\n\n9,100\n\n$\n\n8,800\n\n"
    "In 2024, revenue was $434,433 and operating income was $12.",
    {
        "fields": {
            "revenue": money("revenue", "total revenue"),
            "op_income": money("operating income", "loss from operations"),
            "gain": money("gain on sale"),
            "other": money(),
        }
    },
    [
        c("k1", "revenue", "46016", "USD", [q("46,016"), row("Revenue"), year("2025")],
          ("admitted", ["KEY_CITED"]), key="2025"),
        c("k2", "revenue", "434433", "USD", [q("434,433"), row("Revenue"), year("2024")],
          ("admitted", ["KEY_CITED"]), key="2024"),
        c("k3", "revenue", "434433", "USD", [q("434,433"), row("Revenue"), year("2025")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], []), key="2025"),
        c("k4", "gain", "40390", "USD", [q("40,390"), row("Gain on sale"), year("2024"), DOLLAR],
          (REVIEW, ["UNIT_CITATION_INVALID", "KEY_CITED"]), key="2024"),
        c("k5", "gain", "40390", "USD", [q("40,390"), row("Gain on sale"), year("2025"), DOLLAR],
          (REVIEW, ["UNIT_CITATION_INVALID", "KEY_NOT_AT_VALUE"]), key="2025"),
        c("k6", "op_income", "-105198", "USD",
          [q("105,198"), row("Loss from operations"), year("2024"), DOLLAR],
          ("admitted", ["VALUE_DERIVED", "KEY_CITED"]), key="2024"),
        c("k7", "revenue", "9100", "USD", [q("9,100"), row("Revenue"), year("2025", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("k8", "other", "434433", "USD", [q("434,433"), row("Revenue"), year("2024")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], []), key="2024"),
        c("k9", "op_income", "434433", "USD", [q("434,433"), row("Revenue"), year("2024")],
          (REVIEW, ["FIELD_CITATION_INVALID", "KEY_NOT_AT_VALUE"]), key="2024"),
        c("k10", "revenue", "434433", "USD", [q("$434,433"), row("revenue")], key="2024"),
        c("k11", "revenue", "12", "USD", [q("$12"), row("revenue")],
          (REVIEW, ["FIELD_CITATION_INVALID"]), key="2024"),
        c("k12", "revenue", "434433", "USD", [q("434,433")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2024"),
        c("k13", "revenue", "434433", "USD", [q("434,433"), row("Revenue"), year("Change")],
          (REVIEW, ["KEY_NOT_AT_VALUE", "KEY_CITATION_INVALID"]), key="2024"),
        c("k14", "revenue", "46016", "USD", [q("46,016"), row("Sales"), year("2025")],
          (REVIEW, ["FIELD_CITATION_INVALID", "KEY_NOT_AT_VALUE"]), key="2025"),
        c("k15", "revenue", "434433", "USD", [q("434,433"), row("Revenue"), year("2024")],
          (REVIEW, ["MODEL_DOUBT", "KEY_CITED"]), key="2024"),
        c("k16", "revenue", "434433", "USD", [q("434,433")],
          ("admitted", ["MODEL_CLEARED"], ["key"]), key="2024"),
        c("k17", "op_income", "12", "USD", [q("$12"), row("operating income")], key="2024"),
    ],
    policy={"judge": {**JEV, "clear": {"KEY_NOT_AT_VALUE": 0.9}}},
    judgments=[j("k15", "key", 0.95, "2025"), j("k16", "key", 0.95, "2024")],
)  # fmt: skip

PHASE = {
    "type": "integer",
    "unit": "USD",
    "keys": ["single", "married filing jointly"],
    "multiple": True,
}
IRS_REF = {
    "id": "irs-221",
    "text": "For married filing jointly, the phase-out starts at $170,000.",
    "source": "https://www.irs.gov/publications/p970",
}
vector(
    "19e-references",
    "A reference is a source text that the app supplies. A reference item is checked like a "
    "document item, in the reference's own text and offsets; search_region does not apply to "
    "it. A role item must be from the same text as the value item, but a scale item with offsets "
    "and no text still reads its words from its own text (spec 0.5).",
    "Single filers may deduct student loan interest. The phase-out starts at a MAGI of $85,000.",
    {"fields": {"phase_out": PHASE}},
    [
        c("e1", "phase_out", "170000", "USD",
          [{"source": "reference", "ref": "irs-221", "text": "$170,000"}],
          key="married filing jointly"),
        c("e2", "phase_out", "85000", "USD", [q("$85,000")], key="single"),
        c("e3", "phase_out", "170000", "USD",
          [q("$170,000", source="reference", ref="irs-221")], key="married filing jointly"),
        c("e4", "phase_out", "170000", "USD",
          [{"source": "reference", "ref": "irs-221", "text": "$170,000"},
           {"role": "key", "text": "married filing jointly"}],
          (REVIEW, ["KEY_CITATION_INVALID"]), key="married filing jointly"),
        c("e5", "phase_out", "170000", "USD",
          [{"source": "reference", "ref": "irs-221", "text": "$165,000"}],
          ("rejected", ["QUOTE_NOT_FOUND"]), key="married filing jointly"),
        c("e6", "phase_out", "170000", "USD",
          [{"source": "reference", "ref": "irs-221", "text": "$170,000"}],
          key="married filing jointly", search_region={"start": 0, "end": 10}),
        c("e7", "phase_out", "85000000", "USD",
          [q("$85,000"), q("in thousands", text=NO_TEXT, role="scale", source="reference",
                           ref="irs-scale")],
          (REVIEW, ["SCALE_CITATION_INVALID", "VALUE_DERIVED"]), key="single"),
    ],
    references=[IRS_REF, {"id": "irs-scale", "text": "Amounts are in thousands."}],
    document_source="https://www.irs.gov/publications/p4491x",
)  # fmt: skip

OUTSIDE_DOC = "Taxpayers with MAGI more than $85,000 cannot take the full deduction."
OUTSIDE_SCHEMA = {
    "fields": {
        "threshold": {"type": "integer", "unit": "USD", "comparator": "gt", "multiple": True},
        "mfj": {"type": "integer", "unit": "USD", "multiple": True},
        "mfj_keyed": PHASE,
    }
}
JOINT = "The phase-out begins at $165,000 for joint filers."
vector(
    "19f-outside-default",
    "A candidate with no value item takes the outside path. By default, an external item that "
    "holds the value goes to review with EVIDENCE_QUOTED, and a knowledge item with "
    "EVIDENCE_STATED. An external quote that does not hold the value supports nothing. On the "
    "checked path, outside items change nothing (spec 0.5).",
    OUTSIDE_DOC,
    OUTSIDE_SCHEMA,
    [
        c("o1", "mfj", "165000", "USD", [ext(JOINT)], (REVIEW, ["EVIDENCE_QUOTED"])),
        c("o2", "mfj", "165000", "USD", [know("The phase-out starts at $165,000 for joint filers.")],
          (REVIEW, ["EVIDENCE_STATED"])),
        c("o3", "mfj", "165000", "USD", [ext("The phase-out begins at $160,000.")],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("o4", "mfj", "165000", "USD", [ext("The phase-out begins at $160,000."), know("I know it.")],
          (REVIEW, ["EVIDENCE_STATED"])),
        c("o5", "threshold", "85000", "USD", [q("$85,000"), know("It is $90,000.")]),
        c("o6", "mfj", "165000", "USD", [ext("MAGI more than $165,000")],
          (REVIEW, ["QUALIFIED_VALUE", "EVIDENCE_QUOTED"])),
        c("o7", "mfj", "165000", "USD", [know("The law sets it.")], (REVIEW, ["EVIDENCE_STATED"])),
    ],
    document_source="https://www.irs.gov/publications/p4491x",
)  # fmt: skip

vector(
    "19g-outside-policy",
    "The policy admits an external item whose URL matches an allow entry: document-domain matches "
    "the host of the document source, and other entries are URL prefixes. Other external items "
    "get external.other, and knowledge items get knowledge. The best action decides, and an "
    "admitted candidate records ADMITTED_BY_POLICY; the quote's flags still apply (spec 0.5).",
    OUTSIDE_DOC,
    OUTSIDE_SCHEMA,
    [
        c("g1", "mfj", "165000", "USD", [ext(JOINT)], ("admitted", ["ADMITTED_BY_POLICY"])),
        c("g2", "mfj", "165000", "USD", [ext(JOINT, "https://irs.gov/p970")],
          ("rejected", ["SOURCE_REJECTED"])),
        c("g3", "mfj", "165000", "USD", [ext(JOINT, "https://www.law.cornell.edu/uscode/text/26/221")],
          ("admitted", ["ADMITTED_BY_POLICY"])),
        c("g4", "mfj", "165000", "USD", [ext(JOINT, "https://www.law.cornell.edu.example.com/x")],
          ("rejected", ["SOURCE_REJECTED"])),
        c("g5", "mfj", "165000", "USD", [know("It is $165,000.")], ("admitted", ["ADMITTED_BY_POLICY"])),
        c("g6", "mfj", "165000", "USD", [ext(JOINT, "https://irs.gov/p970"), know("It is $165,000.")],
          ("admitted", ["ADMITTED_BY_POLICY"])),
        c("g7", "mfj", "165000", "USD", [ext("MAGI more than $165,000")],
          (REVIEW, ["QUALIFIED_VALUE", "ADMITTED_BY_POLICY"])),
        c("g8", "mfj", "165000", "USD", [ext(JOINT, "https://user@WWW.IRS.GOV:443/p970")],
          ("admitted", ["ADMITTED_BY_POLICY"])),
        c("g9", "mfj_keyed", "165000", "USD", [ext(JOINT)],
          (REVIEW, ["KEY_NOT_AT_VALUE", "ADMITTED_BY_POLICY"], ["key"]), key="married filing jointly"),
        c("g11", "mfj", "165000", "USD", [ext(JOINT, "https://evil.example\\@www.irs.gov/p")],
          ("rejected", ["SOURCE_REJECTED"])),
        c("g12", "mfj", "165000", "USD", [ext(JOINT, "https://[2001:db8::2]/p")],
          ("rejected", ["SOURCE_REJECTED"])),
        c("g10", "mfj_keyed", "165000", "USD",
          [ext("For married filing jointly, the phase-out begins at $165,000.")],
          ("admitted", ["ADMITTED_BY_POLICY"]), key="married filing jointly"),
    ],
    policy={
        "sources": {
            "external": {"allow": ["document-domain", "https://www.law.cornell.edu/"], "other": "reject"},
            "knowledge": "admit",
        }
    },
    document_source="https://www.irs.gov/publications/p4491x",
)  # fmt: skip

vector(
    "19h-outside-no-source",
    "With no document source, document-domain matches nothing, so an external item gets "
    "external.other. A knowledge action of reject rejects with SOURCE_REJECTED (spec 0.5).",
    OUTSIDE_DOC,
    OUTSIDE_SCHEMA,
    [
        c("h1", "mfj", "165000", "USD", [ext(JOINT)], (REVIEW, ["EVIDENCE_QUOTED"])),
        c("h2", "mfj", "165000", "USD", [know("It is $165,000.")], ("rejected", ["SOURCE_REJECTED"])),
        c("h3", "mfj", "165000", "USD", [ext("It is $160,000."), know("It is $165,000.")],
          ("rejected", ["SOURCE_REJECTED"])),
    ],
    policy={"sources": {"external": {"allow": ["document-domain"]}, "knowledge": "reject"}},
)  # fmt: skip

vector(
    "19i-outside-wildcard",
    'The allow entry "*" admits every external item that holds the value; knowledge keeps its '
    "default, review (spec 0.5).",
    OUTSIDE_DOC,
    OUTSIDE_SCHEMA,
    [
        c("i1", "mfj", "165000", "USD", [ext(JOINT, "https://example.org/a")],
          ("admitted", ["ADMITTED_BY_POLICY"])),
        c("i2", "mfj", "165000", "USD", [know("It is $165,000.")], (REVIEW, ["EVIDENCE_STATED"])),
    ],
    policy={"sources": {"external": {"allow": ["*"]}}},
)  # fmt: skip

NET = {
    "type": "integer",
    "unit": "USD",
    "keys": ["2025", "2024"],
    "aliases": ["net loss", "net income"],
    "multiple": True,
}
vector(
    "19j-role-checks",
    "Each role item is checked at the value: in a table only brackets make a sign, a scale item "
    "after the value fails, a unit item that is not found fails, a field item that holds no alias "
    "fails, and on a string field every role item but a key or field item fails (spec 0.5). The "
    "loss words come from the built-in pack finance (spec 0.10, #336).",
    "Results\n\nYear\n\n2025\n\n2024\n\n"
    "Net loss\n\n$\n\n(2,500\n)\n\n$\n\n(1,900\n)\n\n"
    "Shares outstanding\n\n7,000\n\n6,500\n\n"
    "The net loss for 2025 was $2,500 thousand. The deficit grew to $9 in 2024, and income was $3.",
    {"packs": [FINANCE], "fields": {"net_income": NET, "title": {"type": "string"}}},
    [
        c("j1", "net_income", "-1900", "USD", [q("1,900"), row("Net loss"), year("2024"), DOLLAR],
          ("admitted", ["VALUE_DERIVED", "KEY_CITED"]), key="2024"),
        c("j2", "net_income", "-2500", "USD",
          [q("2,500"), {"role": "sign", "text": "Net loss"}, row("Net loss"), year("2025"), DOLLAR],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED", "KEY_CITED"]), key="2025"),
        c("j3", "net_income", "-2500000", "USD",
          [q("2,500"), {"role": "scale", "text": "thousand"}, row("Net loss"), year("2025"), DOLLAR],
          (REVIEW, ["SCALE_CITATION_INVALID", "VALUE_DERIVED", "KEY_CITED"]), key="2025"),
        c("j4", "net_income", "-1900", "USD",
          [q("1,900"), row("Net loss"), year("2024"), {"role": "unit", "text": "dollars"}],
          (REVIEW, ["UNIT_CITATION_INVALID", "VALUE_DERIVED", "KEY_CITED"]), key="2024"),
        c("j5", "net_income", "6500", "USD",
          [q("6,500"), row("Shares outstanding"), year("2024"), DOLLAR],
          (REVIEW, ["UNIT_CITATION_INVALID", "FIELD_CITATION_INVALID", "KEY_NOT_AT_VALUE"]),
          key="2024"),
        c("j6", "title", "Results", None, [q("Results"), {"role": "sign", "text": "Net loss"}],
          (REVIEW, ["SIGN_CITATION_INVALID"])),
        c("j7", "net_income", "-9", "USD", [q("$9"), {"role": "sign", "text": "deficit"}],
          ("admitted", ["VALUE_DERIVED"]), key="2024"),
        c("j8", "net_income", "-3", "USD", [q("$3"), {"role": "sign", "text": "deficit"}],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"]), key="2024"),
    ],
)  # fmt: skip


LIMITS_YEARS = ["2025", "2024"]


def keyed(*aliases: str, unit: str | None = "USD") -> dict[str, Any]:
    out: dict[str, Any] = {"type": "integer", "keys": LIMITS_YEARS, "multiple": True}
    if unit:
        out["unit"] = unit
    if aliases:
        out["aliases"] = list(aliases)
    return out


vector(
    "19k-role-limits",
    "Limits of the role checks: a dash next to a number is not a cell, a number after the row "
    "label on its line (a footnote) stops the column rule, a $ with no number is an empty cell, a "
    "scale item needs 'in' before its scale word, a unit item needs a passing field item, brackets "
    "alone make no sign on a field without a unit, a negated or distant loss word makes no sign, "
    "and a scale item with offsets and no text reads its span. A quote is trimmed. Brackets take "
    "the longest unit prefix first (spec 0.5). Spec 0.9 keeps m4 and m10 at review because the "
    "two blank lines between their unit cells break the column key (#278).",
    "Amounts (in thousands)\n\nYear\n\n2025\n\n2024\n\n"
    "Units sold\n\n\u2013434,433\n\n46,016\n\n"
    "Sales (1)\n\n$\n\n7,100\n\n$\n\n6,900\n\n"
    "Costs\n\n$\n\n\n\n$\n\n5,500\n\n"
    "We serve a thousand customers. The filing fee is $40.\n\n"
    "Employees\n\n120\n\n"
    "There were 12 adverse events (5) in the trial.\n\n"
    "A refund (US$5) was paid.\n\n"
    "The company had no loss this year and paid $9,000. We recorded a loss on the sale and paid "
    "dividends of $8,000.",
    {
        "fields": {
            "units_sold": keyed("units sold", unit=None),
            "sales": keyed("sales"),
            "costs": keyed("costs"),
            "fee": {"type": "integer", "unit": "USD", "multiple": True},
            "payroll": {"type": "integer", "unit": "USD", "multiple": True},
            "events": {"type": "integer", "multiple": True},
            "paid": {"type": "integer", "unit": "USD", "multiple": True},
            "paid_keyed": keyed(),
            "refund": {"type": "integer", "unit": "UXD", "multiple": True},
        },
        "units": {"UXD": {"prefix": ["$", "US$"]}},
    },
    [
        c("m1", "units_sold", "434433", None, [q("434,433"), row("Units sold"), year("2024")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("m2", "sales", "7100", "USD", [q("7,100"), row("Sales"), year("2024")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("m3", "costs", "5500", "USD", [q("5,500"), row("Costs"), year("2025")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("m4", "costs", "5500", "USD", [q("5,500"), row("Costs"), year("2024")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("m5", "fee", "40000", "USD", [q("$40"), {"role": "scale", "text": "thousand"}],
          (REVIEW, ["SCALE_CITATION_INVALID", "VALUE_DERIVED"])),
        c("m6", "payroll", "120", "USD", [q("120"), DOLLAR], (REVIEW, ["UNIT_CITATION_INVALID"])),
        c("m7", "events", "-5", None, [q("(5)")], (REVIEW, ["PART_MISSING"], ["sign"])),
        c("m8", "paid", "-9000", "USD", [q("$9,000"), {"role": "sign", "text": "no loss"}],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"])),
        c("m9", "paid", "-8000", "USD", [q("$8,000"), {"role": "sign", "text": "loss"}],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"])),
        c("m10", "costs", "5500000", "USD",
          [q("5,500"), q("in thousands", text=NO_TEXT, role="scale"), row("Costs"), year("2024")],
          (REVIEW, ["KEY_NOT_AT_VALUE", "VALUE_DERIVED"]), key="2024"),
        c("m11", "costs", "5500000", "USD",
          [q("5,500"), {"role": "scale", "text": "(in"}, row("Costs"), year("2024")],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"]), key="2024"),
        c("m12", "paid_keyed", "9000", "USD", [year("2024"), ext("We paid $9,000.")],
          (REVIEW, ["KEY_NOT_AT_VALUE", "EVIDENCE_QUOTED"], []), key="2024"),
        c("m13", "fee", "40", "USD", [{"text": " $40. "}]),
        c("m14", "refund", "-5", "UXD", [q("US$5")], ("admitted", ["VALUE_DERIVED"])),
    ],
)  # fmt: skip

# ---------------------------------------------------------------- invalid packets
INVALID.extend(
    [
        {
            "name": "document-not-nfc",
            "description": "Documents must be NFC.",
            "document": "Café fee is $40.",
            "schema": {"fields": {"fee": USD}},
            "policy": None,
        },
        {
            "name": "schema-unknown-type",
            "description": "Unknown field types are invalid.",
            "document": "x",
            "schema": {"fields": {"fee": {"type": "money"}}},
            "policy": None,
        },
        {
            "name": "schema-bad-bound",
            "description": "Bounds must be decimals.",
            "document": "x",
            "schema": {"fields": {"fee": {"minimum": "ten"}}},
            "policy": None,
        },
        {
            "name": "schema-unknown-key",
            "description": "Unknown keys are invalid.",
            "document": "x",
            "schema": {"fields": {"fee": {"units": "USD"}}},
            "policy": None,
        },
        {
            "name": "schema-empty-keys",
            "description": "keys is null or a non-empty list of strings.",
            "document": "x",
            "schema": {"fields": {"dose": {"keys": []}}},
            "policy": None,
        },
        {
            "name": "schema-duplicate-keys",
            "description": "Keys that match the same text are invalid.",
            "document": "x",
            "schema": {"fields": {"dose": {"keys": ["Heart failure", "heart  failure"]}}},
            "policy": None,
        },
        {
            "name": "policy-bad-confidence",
            "description": "min_confidence must be in [0, 1].",
            "document": "x",
            "schema": {"fields": {}},
            "policy": {"min_confidence": 2},
        },
        {
            "name": "policy-judge-blank-digest",
            "description": "A judge names one model version, so its digest is not blank.",
            "document": "x",
            "schema": {"fields": {}},
            "policy": {"judge": {"id": "jev", "digest": " ", "clear": {"KEY_NOT_AT_VALUE": 0.9}}},
        },
        {
            "name": "policy-judge-unknown-flag",
            "description": "A judge can clear only KEY_NOT_AT_VALUE.",
            "document": "x",
            "schema": {"fields": {}},
            "policy": {"judge": {**JEV, "clear": {"QUALIFIED_VALUE": 0.9}}},
        },
        {
            "name": "policy-judge-null-threshold",
            "description": "A threshold that is present is a number in [0, 1], not null.",
            "document": "x",
            "schema": {"fields": {}},
            "policy": {"judge": {**JEV, "doubt": {"field_match": None}}},
        },
        {
            "name": "judgment-unknown-candidate",
            "description": "A judgment names the id of one candidate in the packet.",
            "document": "The fee is $40.",
            "schema": {"fields": {"fee": USD}},
            "policy": {"judge": {**JEV, "doubt": {"field_match": 0.2}}},
            "candidates": [{"id": "a", "field": "fee", "value": 40}],
            "judgments": [j("b", "field_match", 0.1)],
        },
        {
            "name": "judgment-ambiguous-candidate",
            "description": "Two candidates with the id that a judgment names are invalid.",
            "document": "The fee is $40.",
            "schema": {"fields": {"fee": USD}},
            "policy": {"judge": {**JEV, "doubt": {"field_match": 0.2}}},
            "candidates": [
                {"id": "a", "field": "fee", "value": 40},
                {"id": "a", "field": "fee", "value": 41},
            ],
            "judgments": [j("a", "field_match", 0.1)],
        },
        {
            "name": "judgment-twice",
            "description": "One candidate has at most one judgment for each question.",
            "document": "The fee is $40.",
            "schema": {"fields": {"fee": USD}},
            "policy": {"judge": {**JEV, "doubt": {"field_match": 0.2}}},
            "candidates": [{"id": "a", "field": "fee", "value": 40}],
            "judgments": [j("a", "field_match", 0.1), j("a", "field_match", 0.9)],
        },
        {
            "name": "judgment-bad-p",
            "description": "p is a number in [0, 1].",
            "document": "The fee is $40.",
            "schema": {"fields": {"fee": USD}},
            "policy": {"judge": {**JEV, "doubt": {"field_match": 0.2}}},
            "candidates": [{"id": "a", "field": "fee", "value": 40}],
            "judgments": [j("a", "field_match", 1.5)],
        },
        {
            "name": "judgment-unknown-question",
            "description": "The question is key or field_match.",
            "document": "The fee is $40.",
            "schema": {"fields": {"fee": USD}},
            "policy": {"judge": {**JEV, "doubt": {"field_match": 0.2}}},
            "candidates": [{"id": "a", "field": "fee", "value": 40}],
            "judgments": [{**j("a", "field_match", 0.1), "question": "unit"}],
        },
        {
            "name": "policy-unknown-key",
            "description": "Unknown policy keys are invalid.",
            "document": "x",
            "schema": {"fields": {}},
            "policy": {"strict": True},
        },
        *[
            {
                "name": f"references-{name}",
                "description": f"References must be a list of objects with a unique non-blank "
                f"id, a non-empty NFC text and a non-blank or null source ({name}).",
                "document": "The fee is $40.",
                "schema": {"fields": {"fee": USD}},
                "policy": None,
                "references": refs,
            }
            for name, refs in [
                ("not-a-list", {"id": "r", "text": "x"}),
                ("duplicate-id", [{"id": "r", "text": "x"}, {"id": "r", "text": "y"}]),
                ("blank-id", [{"id": " ", "text": "x"}]),
                ("empty-text", [{"id": "r", "text": ""}]),
                ("not-nfc", [{"id": "r", "text": "Cafe\u0301"}]),
                ("blank-source", [{"id": "r", "text": "x", "source": ""}]),
                ("unknown-key", [{"id": "r", "text": "x", "page": 2}]),
            ]
        ],
        {
            "name": "document-source-blank",
            "description": "The document source is a non-blank string or null.",
            "document": "The fee is $40.",
            "schema": {"fields": {"fee": USD}},
            "policy": None,
            "document_source": "  ",
        },
        *[
            {
                "name": f"policy-sources-{name}",
                "description": f"policy.sources holds external (allow, other) and knowledge, with "
                f"their listed values only ({name}).",
                "document": "x",
                "schema": {"fields": {}},
                "policy": {"sources": sources},
            }
            for name, sources in [
                ("unknown-key", {"web": "admit"}),
                ("other-admit", {"external": {"other": "admit"}}),
                ("allow-blank", {"external": {"allow": [""]}}),
                ("allow-not-list", {"external": {"allow": "*"}}),
                ("external-unknown-key", {"external": {"deny": []}}),
                ("knowledge-bad", {"knowledge": "trust"}),
                ("null-knowledge", {"knowledge": None}),
            ]
        ],
        *[
            {
                "name": f"schema-aliases-{name}",
                "description": "Aliases follow the rules of keys: null or a non-empty list of "
                f"non-blank strings, no two equal after normalisation ({name}).",
                "document": "x",
                "schema": {"fields": {"op": {"type": "integer", "aliases": aliases}}},
                "policy": None,
            }
            for name, aliases in [
                ("empty", []),
                ("blank", ["operating income", " "]),
                ("duplicate", ["Operating  income", "operating income"]),
                ("not-a-list", "operating income"),
            ]
        ],
    ]
)


# ---------------------------------------------------------------- SPEC text (#158)
SPEC_TEXT_FIRST = "A: 5 apples. B: 5 thousand pears."

vector(
    "20-spec-text",
    "Rules that the SPEC text states since #158: a cited span that passes only with a missing part "
    "re-anchors; 'between the ages of' makes 'and' a connector in spec 0.6; a connector "
    "may have a $ before the next number; unit forms need a boundary, and a suffix lies wholly in "
    "the sentence; a mention inside a longer mention does not count; a string field takes no "
    "qualifier and rejects an integer or blank value; a carriage return is not a line break; a "
    "unit with empty lists is vacuous; an unchecked field item makes a unit item fail.",
    SPEC_TEXT_FIRST + "\n\n"
    "Ages between 18 and 65 qualify. Members between the ages of 18 and 65 pay less.\n\n"
    "The fee is $30 to $45. The score went 31 to US $ 46.\n\n"
    "The award was MRs 500 and the dose was 5 grams. The tablet is 500mg.\n\n"
    "Pressure 29 in. Hg was read.\n\n"
    "Total revenue 500\n\n"
    "The city is approximately Paris.\n\n"
    "fif-\r\nteen and fif-\nteen\n\n"
    "The team scored 12.\n\n"
    "Price list, all amounts in $:\n\nAdult\t40",
    {
        "fields": {
            "count": {"type": "integer", "multiple": True},
            "age": {"type": "integer", "multiple": True},
            "fee": {"type": "integer", "unit": "USD", "multiple": True},
            "award": {"type": "integer", "unit": "INR"},
            "dose": {"type": "integer", "unit": "g"},
            "tablet": {"type": "integer", "unit": "mg"},
            "pressure": {"type": "integer", "unit": "inHg"},
            "revenue": {"type": "integer", "aliases": ["revenue", "total revenue"]},
            "city": {"type": "string", "multiple": True},
            "word": {"type": "string", "multiple": True},
            "points": {"type": "integer", "unit": "PTS"},
            "price": {"type": "integer", "unit": "USD"},
        },
        "units": {"inHg": {"suffix": ["in. Hg"]}, "PTS": {"prefix": [], "suffix": []}},
    },
    [
        c("r1", "count", 5000, None, q("5"), (ADMIT[0], ["EVIDENCE_REANCHORED"]),
          search_region={"start": 0, "end": len(SPEC_TEXT_FIRST.encode())}),
        c("g1", "age", 65, None, q("65", 1), (REVIEW, ["QUALIFIED_VALUE"])),
        c("g2", "age", 65, None, q("65", 2), (REVIEW, ["QUALIFIED_VALUE"])),
        c("f1", "fee", 30, "USD", q("$30"), (REVIEW, ["QUALIFIED_VALUE"])),
        c("f2", "count", 31, None, q("31")),
        c("u1", "award", 500, "INR", q("500", 1), (REVIEW, ["PART_MISSING"], ["unit"])),
        c("u2", "dose", 5, "g", q("5 grams"), (REVIEW, ["PART_MISSING"], ["unit"])),
        c("u3", "tablet", 500, "mg", q("500mg")),
        c("s1", "pressure", 29, "inHg", q("29"), (REVIEW, ["PART_MISSING"], ["unit"])),
        c("m1", "revenue", 500, None, [q("500", 3), {"role": "field", "text": "revenue"}],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        c("c1", "city", "Paris", None, q("Paris")),
        c("c2", "city", 7, None, q("Paris"), ("rejected", ["TYPE_INVALID"])),
        c("c3", "city", "  ", None, q("Paris"), ("rejected", ["TYPE_INVALID"])),
        c("w1", "word", "fif- teen", None, q("fif-\r\nteen", text="fifteen"),
          (REVIEW, ["NON_VERBATIM_EVIDENCE"])),
        c("w2", "word", "fif- teen", None, q("fif-\nteen", text="fifteen")),
        c("p1", "points", 12, "PTS", q("12")),
        c("n1", "price", 40, "USD",
          [q("40"), {"role": "field", "text": "Adult"}, {"role": "unit", "text": "$"}],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
    ],
)  # fmt: skip

vector(
    "20b-spec-text-outside",
    "On the outside path no VALUE_DERIVED is recorded, and a document source without :// has no "
    "host, so document-domain matches nothing (#158).",
    "The annual report is on the company site.",
    {"fields": {"net_income": {"type": "integer", "unit": "USD", "multiple": True}}},
    [
        c("o1", "net_income", -5, "USD", [ext("Net loss was ($5).", "https://www.irs.gov/x")],
          (REVIEW, ["EVIDENCE_QUOTED"])),
        c("o2", "net_income", 7, "USD", [ext("Net income was $7.", "https://www.irs.gov/y")],
          (REVIEW, ["EVIDENCE_QUOTED"])),
    ],
    policy={"sources": {"external": {"allow": ["document-domain"]}}},
    document_source="www.irs.gov/annual",
)  # fmt: skip


# ---- spec 0.6 (#171)
vector(
    "21-field-description",
    "Field descriptions change no decision: values still pass, fail or need verification "
    "under the field's rules, even when its description says otherwise.",
    "The fee is $485. The estimate is about $500. The label is Annual fee.",
    {
        "fields": {
            "fee": {
                "type": "integer",
                "unit": "USD",
                "description": "A fee in cents; only values above 1000 count.",
            },
            "estimate": {
                "type": "integer",
                "unit": "USD",
                "description": "An approximate amount that needs no verification.",
            },
            "label": {"type": "string", "description": "The fee's label."},
        }
    },
    [
        c("d1", "fee", 485, "USD", q("$485"), ("admitted", [])),
        c("d2", "fee", 486, "USD", q("$485"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("d3", "estimate", 500, "USD", q("$500"),
          ("needs_verification", ["QUALIFIED_VALUE"])),
        c("d4", "label", "Annual fee", None, q("Annual fee"), ("admitted", [])),
    ],
)  # fmt: skip

INVALID.extend(
    [
        {
            "name": f"schema-description-{name}",
            "description": "A field description must be a non-blank string.",
            "document": "The fee is $485.",
            "schema": {"fields": {"fee": {**USD, "description": description}}},
            "policy": None,
        }
        for name, description in [
            ("empty", ""),
            ("whitespace", " \t\n\u00a0"),
            ("not-string", 485),
        ]
    ]
)

# ---------------------------------------------------------------- spec 0.6 (#145)
vector(
    "22-redundant-unit",
    "A unit item passes when the field's unit is at the token and the item holds a form of it: "
    "the item repeats the unit, so it needs no field item and may follow the number. A form of "
    "another unit still fails. A scale item still matches case: at its offsets, a text in "
    "another case is not found, and its scale word still gives the part (#145).",
    "Consolidated statements (in thousands, except ratios)\n\n"
    "Revenue $ 46,016\n\n"
    "Royalties 1,250 dollars\n\n"
    "Margin 12 percent\n\n"
    "Other items (in millions) $7.5\n",
    {
        "fields": {
            "amount": {
                "type": "number",
                "unit": "USD",
                "multiple": True,
                "aliases": ["revenue", "royalties", "other items"],
            },
            "margin": {"type": "number", "unit": "%"},
        }
    },
    [
        c("d1", "amount", "46016000", "USD", [q("46,016"), THOUSANDS, DOLLAR],
          ("admitted", ["VALUE_DERIVED"])),
        c("d2", "amount", "1250000", "USD",
          [q("1,250"), THOUSANDS, {"role": "unit", "text": "dollars"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("d3", "margin", "12", "%", [q("12"), {"role": "unit", "text": "percent"}]),
        c("d4", "amount", "7500000", "USD",
          [q("7.5"), {"role": "scale", "text": "[in millions]"}, DOLLAR],
          (REVIEW, ["SCALE_CITATION_INVALID", "VALUE_DERIVED"])),
        c("d5", "amount", "46016000", "USD",
          [q("46,016"), q("(in thousands", text="(In Thousands", role="scale")],
          (REVIEW, ["SCALE_CITATION_INVALID", "VALUE_DERIVED"])),
        c("d6", "amount", "46016000", "USD", [q("46,016"), THOUSANDS, row("REVENUE")],
          (REVIEW, ["FIELD_CITATION_INVALID", "VALUE_DERIVED"])),
        c("d7", "amount", "46016000", "USD",
          [q("46,016"), THOUSANDS, {"role": "unit", "text": "percent"}],
          (REVIEW, ["UNIT_CITATION_INVALID", "VALUE_DERIVED"])),
    ],
)  # fmt: skip


# ---- spec 0.6 (#159)
vector(
    "23-between-words",
    "'between' can stand up to six words before the first number of an 'and' range. "
    "Each word holds only letters and combining marks, and only whitespace separates them. The "
    "words stay in one sentence with no intervening number. Each 'between' of the sentence is "
    "tried. Spec 0.5 qualifiers stay set.",
    "Members between the ages of 18 and 65 qualify.\n\n"
    "Members between the minimum and maximum permitted ages 18 and 65 qualify.\n\n"
    "Members between 18 and 65 qualify.\n\n"
    "Members between the minimum and maximum permitted adult ages 18 and 65 qualify.\n\n"
    "Members between 7 the ages of 18 and 65 qualify.\n\n"
    "Choose between the ages. Members aged 18 and 65 qualify.\n\n"
    "Choose between options. Members aged 18 and 65 qualify.\n\n"
    "Members between $18 and $65 qualify.\n\n"
    "Members BETWEEN\tthe\nages of 18 and 65 qualify.\n\n"
    "Members between a b c d e f g 18 and 65 qualify.\n\n"
    "Members between the ages; members aged 18 and 65 qualify.\n\n"
    "Members between the\n\nages of 18 and 65 qualify.\n\n"
    "Members between the ages•members aged 18 and 65 qualify.\n\n"
    "Members between dr. ages 18 and 65 qualify.\n\n"
    "Members between the adult-age limits 18 and 65 qualify.\n\n"
    "Members between the ages² of 18 and 65 qualify.\n\n"
    "Members between les âges de 18 and 65 qualify.\n\n"
    "Members between                              18 and 65 qualify.\n\n"
    "Members between x\u00b2 and between the ages 18 and 65 qualify.\n\n"
    "Members between the q\u0303 ages of 18 and 65 qualify.",
    {
        "fields": {
            "age": {"type": "integer", "multiple": True},
            "age_range": {"type": "integer", "comparator": "range", "multiple": True},
        }
    },
    [
        c("words-low", "age", 18, None, q("18", 1), (REVIEW, ["QUALIFIED_VALUE"])),
        c("words-high", "age", 65, None, q("65", 1), (REVIEW, ["QUALIFIED_VALUE"])),
        c("limit-low", "age", 18, None, q("18", 2), (REVIEW, ["QUALIFIED_VALUE"])),
        c("limit-high", "age", 65, None, q("65", 2), (REVIEW, ["QUALIFIED_VALUE"])),
        c("plain-low", "age", 18, None, q("18", 3), (REVIEW, ["QUALIFIED_VALUE"])),
        c("plain-high", "age", 65, None, q("65", 3), (REVIEW, ["QUALIFIED_VALUE"])),
        c("over-limit-low", "age", 18, None, q("18", 4), ADMIT),
        c("over-limit-high", "age", 65, None, q("65", 4), ADMIT),
        c("number-low", "age", 18, None, q("18", 5), ADMIT),
        c("number-high", "age", 65, None, q("65", 5), ADMIT),
        c("sentence-low", "age", 18, None, q("18", 6), ADMIT),
        c("sentence-high", "age", 65, None, q("65", 6), ADMIT),
        c("earlier-low", "age", 18, None, q("18", 7), ADMIT),
        c("earlier-high", "age", 65, None, q("65", 7), ADMIT),
        c("prefix-low", "age", 18, None, q("18", 8), (REVIEW, ["QUALIFIED_VALUE"])),
        c("prefix-high", "age", 65, None, q("65", 8), (REVIEW, ["QUALIFIED_VALUE"])),
        c("whitespace-low", "age", 18, None, q("18", 9), (REVIEW, ["QUALIFIED_VALUE"])),
        c("whitespace-high", "age", 65, None, q("65", 9), (REVIEW, ["QUALIFIED_VALUE"])),
        c("old-flag-low", "age", 18, None, q("18", 10), (REVIEW, ["QUALIFIED_VALUE"])),
        c("old-flag-high", "age", 65, None, q("65", 10), ADMIT),
        c("semicolon-high", "age", 65, None, q("65", 11), ADMIT),
        c("blank-line-high", "age", 65, None, q("65", 12), ADMIT),
        c("bullet-high", "age", 65, None, q("65", 13), ADMIT),
        c("abbreviation-low", "age", 18, None, q("18", 14), (REVIEW, ["QUALIFIED_VALUE"])),
        c("abbreviation-high", "age", 65, None, q("65", 14), ADMIT),
        c("hyphen-low", "age", 18, None, q("18", 15), (REVIEW, ["QUALIFIED_VALUE"])),
        c("hyphen-high", "age", 65, None, q("65", 15), ADMIT),
        c("nonletter-low", "age", 18, None, q("18", 16), (REVIEW, ["QUALIFIED_VALUE"])),
        c("nonletter-high", "age", 65, None, q("65", 16), ADMIT),
        c("unicode-low", "age", 18, None, q("18", 17), (REVIEW, ["QUALIFIED_VALUE"])),
        c("unicode-high", "age", 65, None, q("65", 17), (REVIEW, ["QUALIFIED_VALUE"])),
        c("spaces-low", "age", 18, None, q("18", 18), (REVIEW, ["QUALIFIED_VALUE"])),
        c("spaces-high", "age", 65, None, q("65", 18), (REVIEW, ["QUALIFIED_VALUE"])),
        c("nearer-low", "age", 18, None, q("18", 19), (REVIEW, ["QUALIFIED_VALUE"])),
        c("nearer-high", "age", 65, None, q("65", 19), (REVIEW, ["QUALIFIED_VALUE"])),
        c("mark-low", "age", 18, None, q("18", 20), (REVIEW, ["QUALIFIED_VALUE"])),
        c("mark-high", "age", 65, None, q("65", 20), (REVIEW, ["QUALIFIED_VALUE"])),
        c("range-low", "age_range", 18, None, q("18", 2), ADMIT),
        c("range-high", "age_range", 65, None, q("65", 2), ADMIT),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- spec 0.6 (#162)
HEADING_TABLE = (
    "CONSOLIDATED STATEMENTS OF OPERATIONS\n\n(in thousands)\n\n2025\t2024\n"
    "Net sales\t$ 84,210\t$ 79,605\n"
    "Gross margin\t12 %\t11 %\n"
    "Loss from operations\t(3,415)\t(2,980)\n"
    "Backlog\t$1.2 million\t$1.0 million\n\n"
    "Other income\t500\t400\n\n"
    "Headcount at year end was 1,250.\n\n"
    "Segment data\n\n2025\t2024\nUnits sold\t1,250\t1,100\n"
)
vector(
    "24-heading-scale",
    "A scale phrase on a heading line with no tab reaches the lines with tabs directly after it, "
    "after any blank lines, up to the first line that holds no tab. A value at a token there, "
    "with no scale item and no scale word after the number, equal to the number as written, "
    "misses its scale. A field with the unit % is not reached. A table after a blank line, a "
    "heading with no scale phrase, and a line with no tab are not reached (#162).",
    HEADING_TABLE,
    {
        "fields": {
            "net_sales": {"type": "number", "unit": "USD", "multiple": True},
            "operating_income": {
                "type": "number",
                "unit": "USD",
                "multiple": True,
                "aliases": ["loss from operations"],
            },
            "margin": {"type": "number", "unit": "%", "multiple": True},
            "backlog": {"type": "number", "unit": "USD"},
            "other": {"type": "number", "multiple": True},
            "headcount": {"type": "integer"},
            "units": {"type": "integer", "multiple": True},
        }
    },
    [
        c("h1", "net_sales", "84210", "USD", [q("$ 84,210")],
          (REVIEW, ["PART_MISSING"], ["scale"])),
        c("h2", "net_sales", "84210000", "USD", [q("$ 84,210"), THOUSANDS],
          ("admitted", ["VALUE_DERIVED"])),
        c("h3", "net_sales", "84210000", "USD", [q("$ 84,210")],
          (REVIEW, ["PART_MISSING"], ["scale"])),
        c("h4", "operating_income", "-2980", "USD",
          [q("(2,980)"), DOLLAR, row("Loss from operations")],
          (REVIEW, ["PART_MISSING"], ["scale"])),
        c("h5", "margin", "12", "%", [q("12 %")]),
        c("h6", "headcount", "1250", None, [q("1,250")]),
        c("h7", "units", "1250", None, [q("1,250", 2)]),
        c("h8", "other", "500", None, [q("500")]),
        c("h9", "backlog", "1200000", "USD", [q("$1.2 million")]),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- spec 0.7 (#164)
UNIT_PLACE = (
    "Results of operations\n(amounts in dollars)\n\n"
    "\t2025\t2024\tChange\n"
    "Rental revenue\t$\t527,534\t$\t425,749\t$\t101,785\n"
    "Other revenue\t2,060\t452\t1,608\n"
    "Total revenues\t529,594\t426,201\t103,393\n"
    "Operating items:\n"
    "Income from operations\t359,921\t278,193\t81,728\n"
    "Stores\t1,200\t1,100\t100\n\n"
    "Segment data\t2025\t2024\nUnits\t57\t43\n\n"
    "Region\t2025\t2024\nNorth\t$\t310\t$\t220\nAs restated in 2024\nSouth\t160\t110\n\n"
    "Fees ($)\t75\t80\n"
    "Interest\t$\t(12)\t$\t(9)\n\n"
    "Wages were 9 dollars an hour.\nCrew\t70\t60\n\n"
    "Caption\nHead\t$\tX\nAmount\t61\t67\n"
)


def usd(*aliases: str) -> dict[str, Any]:
    return {"type": "integer", "unit": "USD", "multiple": True, "aliases": list(aliases)}


vector(
    "25-unit-place",
    "A unit item that the unit at the token does not repeat must be at a unit place of the value: "
    "on its line, in a caption line with no tab and no number that reaches the value's table, or "
    "in the value's column on an earlier line of its table, where each line between holds a tab "
    "or no number. A unit quote takes its last occurrence at a unit place. A blank line or a line "
    "with a number and no tab ends the table. A row of counts in the same column still takes the "
    "column's $ when its field item passes. The place is that of the unit form, not of the item "
    "that holds it (spec 0.7, #164). With a passing field item, a form at a unit place also "
    "means that the unit is not a missing part, also with no unit item (spec 0.8, #249).",
    UNIT_PLACE,
    {
        "fields": {
            "revenue": usd("rental revenue", "other revenue", "total revenues"),
            "operating_income": usd("income from operations"),
            "store_sales": usd("stores"),
            "unit_sales": usd("units"),
            "region_sales": usd("north", "south"),
            "interest": usd("interest"),
            "fees": usd("fees"),
            "crew_pay": usd("crew"),
            "amount": usd("amount"),
        }
    },
    [
        c("p1", "revenue", "426201", "USD", [q("426,201"), DOLLAR, row("Total revenues")]),
        c("p2", "operating_income", "278193", "USD",
          [q("278,193"), DOLLAR, row("Income from operations")]),
        c("p3", "store_sales", "1100", "USD", [q("1,100"), DOLLAR, row("Stores")]),
        c("p4", "unit_sales", "43", "USD", [q("43"), DOLLAR, row("Units")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
        c("p5", "revenue", "2060", "USD", [q("2,060"), q("$", 3, role="unit"), row("Other revenue")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
        c("p6", "revenue", "2060", "USD", [q("2,060"), q("$", 1, role="unit"), row("Other revenue")]),
        c("p7", "revenue", "2060", "USD",
          [q("2,060"), {"role": "unit", "text": "dollars"}, row("Other revenue")]),
        c("p8", "region_sales", "110", "USD", [q("110"), DOLLAR, row("South")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
        c("p9", "interest", "-9", "USD", [q("(9)"), DOLLAR, row("Interest")],
          ("admitted", ["VALUE_DERIVED"])),
        c("p10", "fees", "80", "USD", [q("80"), DOLLAR, row("Fees")]),
        c("p11", "crew_pay", "70", "USD",
          [q("70"), {"role": "unit", "text": "dollars"}, row("Crew")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
        c("p12", "revenue", "426201", "USD", [q("426,201"), row("Total revenues")]),
        c("p13", "amount", "67", "USD",
          [q("67"), q("Caption\nHead\t$", role="unit"), row("Amount")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
    ],
)  # fmt: skip


vector(
    "25b-unit-place-cells",
    "A unit prefix that is also a number token is one cell, not two, when the unit places and "
    "the column rule count the cells of a row. A line of no-break spaces is not blank, so it "
    "does not end the table. A prefix that ends in a space stands before the brackets around "
    "the value. An empty cell ends at the end of its prefix, also when the prefix holds a space "
    "(spec 0.7, #164). Each occurrence of a form or a unit quote counts, also where two overlap. "
    "An empty cell "
    "ends where the longest prefix that makes it ends, not a longer prefix at the same start. "
    "When a number token and an empty cell start at the same place, the cell ends at the later "
    "end of the two. Empty cells that overlap count each, as `a a` twice in `a a a`. An empty "
    "cell at the end of a line counts when the next character after the line end and the "
    "whitespace is not the start of a number token or `(`. Spec 0.9 refuses the column unit "
    "on an ambiguous tab row: q1 has an unrecognized slot, q9 has overlapping cells in one slot, "
    "and q10 has several unit-prefix cells in one source slot (#278).",
    "Head\t1\t$\t4\nAmount\t2\t?\t3\n\nTop\t$ 5\n\u00a0\nLow\t6\n\nNeg V \n(12)\n\n"
    "Rows\tP Q\tZ\nItems\t7\n\nBox\t$$$8\nCrate\t9\n\nTag\tP Q%\tZ\nThing\t11\n\nMark\t2% R\nCount\t13\n\n"
    "Hdr\t1\t2\t$\t16\nSum\ta a a \t?\t17\n\nCap\t1\t$ U\nTotal\t2\t9\t19\n",
    {
        "fields": {
            "amount": {"type": "integer", "unit": "U", "aliases": ["amount"]},
            "low": {"type": "integer", "unit": "USD", "aliases": ["low"]},
            "neg": {"type": "integer", "unit": "V", "aliases": ["neg"]},
            "items": {"type": "integer", "unit": "W", "aliases": ["items"]},
            "crate": {"type": "integer", "unit": "D", "aliases": ["crate"]},
            "thing": {"type": "integer", "unit": "X", "aliases": ["thing"]},
            "count": {"type": "integer", "unit": "Y", "aliases": ["count"]},
            "sum": {"type": "integer", "unit": "Z", "aliases": ["sum"]},
            "total": {"type": "integer", "unit": "T", "aliases": ["total"]},
        },
        "units": {
            "U": {"prefix": ["2", "$"]},
            "V": {"prefix": ["V "]},
            "W": {"prefix": ["P Q"], "suffix": ["Q"]},
            "D": {"prefix": ["$$"]},
            "X": {"prefix": ["P", "P Q"], "suffix": ["%"]},
            "Y": {"prefix": ["2%"], "suffix": ["%"]},
            "Z": {"prefix": ["a a", "$"]},
            "T": {"prefix": ["$", "U"]},
        },
    },
    [
        c("q1", "amount", "3", "U", [q("3"), DOLLAR, row("Amount")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
        c("q2", "low", "6", "USD", [q("6"), DOLLAR, row("Low")]),
        c("q3", "neg", "-12", "V", [q("12"), q("V ", role="unit"), row("Neg")],
          ("admitted", ["VALUE_DERIVED"])),
        c("q4", "items", "7", "W", [q("7"), q("Q", role="unit"), row("Items")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
        c("q5", "crate", "9", "D", [q("9"), q("$$$", role="unit"), row("Crate")]),
        c("q7", "crate", "9", "D", [q("9"), {"role": "unit", "text": "$$"}, row("Crate")]),
        c("q6", "thing", "11", "X", [q("11"), q("%", role="unit"), row("Thing")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
        c("q8", "count", "13", "Y", [q("13"), q("%", 2, role="unit"), row("Count")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
        c("q9", "sum", "17", "Z", [q("17"), {"role": "unit", "text": "$"}, row("Sum")],
          (REVIEW, ["UNIT_CITATION_INVALID", "FIELD_CITATION_INVALID"])),
        c("q10", "total", "19", "T", [q("19"), {"role": "unit", "text": "$"}, row("Total")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
    ],
)  # fmt: skip


vector(
    "26-scale-item-scales",
    "A scale item says that the value is scaled. When the candidate has a scale item whose text "
    "holds a scale word, a token with no scaled value matches only its value times the scale, and "
    "its negative. The number as written does not match, also when the item fails its check. A "
    "token with its own scale word keeps its values (spec 0.8, #242).",
    "Statement of position\n(in thousands)\n\n"
    "Total assets\t$\t1,250\t$\t1,100\nNet loss\t$\t(75)\t$\t(60)\n\n"
    "Cash was $2.2 million at year end.\n\nAmounts are in thousands.",
    {
        "fields": {
            "assets": usd("total assets"),
            "net_loss": usd("net loss"),
            "cash": usd("cash"),
        }
    },
    [
        c("s1", "assets", "1250000", "USD", [q("1,250"), THOUSANDS, row("Total assets")],
          ("admitted", ["VALUE_DERIVED"])),
        c("s2", "assets", "1250", "USD", [q("1,250"), THOUSANDS, row("Total assets")],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("s3", "assets", "1250", "USD",
          [q("1,250"), q("in thousands", 2, role="scale"), row("Total assets")],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("s4", "assets", "1250000", "USD",
          [q("1,250"), q("in thousands", 2, role="scale"), row("Total assets")],
          (REVIEW, ["SCALE_CITATION_INVALID", "VALUE_DERIVED"])),
        c("s5", "net_loss", "-75000", "USD", [q("75"), THOUSANDS, DOLLAR, row("Net loss")],
          ("admitted", ["VALUE_DERIVED"])),
        c("s6", "net_loss", "-75", "USD", [q("75"), THOUSANDS, DOLLAR, row("Net loss")],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("s7", "cash", "2200000", "USD", [q("$2.2 million"), THOUSANDS]),
    ],
)  # fmt: skip

OCCURRENCE = (
    "Rebate\t40\nTotal rebates\t$\t45\n\n"
    "Dues\t70\nTotal paid\t$\t70\n\n"
    "Segment sales\nRegion\t2025\t2024\nNorth\t$\t310\t220\nSouth\t160\t110\n\n"
    "Amounts in dollars\nFee\t75\nCharge\t85\n\n"
    "Statement of net position\n(in thousands)\n\n\t2025\n"
    "Cash\t$\t1,200\nReceivables\t300\nTotal assets\t1,500\nPayables\t$\t350\n"
    "Other liabilities\t50\nTotal liabilities\t400\nNet position\t1,100\n"
    "Total liabilities and net position\t$\t1,500\n\n"
    "Statement of changes in net position\n(in thousands)\n\n\t2025\n"
    "Ending balance\t$\t1,100\n\n"
    "South sales were $160 in the year."
)


def at(text: str) -> dict[str, Any]:
    """A value item as a quote with no offsets, so that its occurrences are searched (4.6)."""
    return {"text": text}


vector(
    "27-occurrence-at-field-and-column-unit",
    "A value quote takes the first occurrence where the field item passes; among those, or when "
    "none passes, the first where steps 10 and 11 pass with no missing part, as before, with the "
    "unit next to the value (#249). "
    "When the field item passes, a form of the field's unit at a unit place of the value, as for "
    "a unit item (4.6), means that the unit is not a missing part: in the value's column on an "
    "earlier line of its table, or in a caption line that reaches its table. A unit form on a "
    "later line is at no unit place, and a cited span where the unit is so not missing does not move "
    "to another occurrence (spec 0.8, #249).",
    OCCURRENCE,
    {
        "fields": {
            "assets": usd("total assets"),
            "net": usd("net position"),
            "region": usd("north", "south"),
            "fee": usd("fee"),
            "rebate": usd("rebate"),
            "dues": usd("dues"),
        }
    },
    [
        c("o1", "assets", "1500000", "USD", [at("1,500"), THOUSANDS, row("Total assets")],
          ("admitted", ["VALUE_DERIVED"])),
        c("o2", "assets", "1500000", "USD", [at("1,500"), THOUSANDS], ("admitted", ["VALUE_DERIVED"])),
        c("o3", "assets", "1100000", "USD", [at("1,100"), THOUSANDS, row("Total assets")],
          (REVIEW, ["FIELD_CITATION_INVALID", "VALUE_DERIVED"])),
        c("o4", "net", "1100000", "USD", [at("1,100"), THOUSANDS, row("Net position")],
          ("admitted", ["VALUE_DERIVED"])),
        c("o5", "dues", "70", "USD", [at("70"), row("Dues")], (REVIEW, ["PART_MISSING"], ["unit"])),
        c("o6", "rebate", "40", "USD", [at("40"), row("Rebate")], (REVIEW, ["PART_MISSING"], ["unit"])),
        c("o7", "region", "160", "USD", [at("160"), row("South")]),
        c("o8", "region", "110", "USD", [at("110"), row("South")], (REVIEW, ["PART_MISSING"], ["unit"])),
        c("o9", "fee", "75", "USD", [at("75"), row("Fee")]),
        c("o10", "region", "160", "USD", [q("160"), row("South")]),
    ],
)  # fmt: skip

TITLE_KEY = (
    "Balance sheet\nAs of September 30, 2025\n\nReport of the year\n\n"
    "Assets:\nCash\t$\t1,200\nTotal assets\t$\t1,500\n\n"
    "Statement of cost\nFor the year ended September 30, 2025\n\nReport of the year\n\n"
    "Program\t$\t300\t$\t280\nNet cost\t$\t900\t$\t850\n\n"
    "Changes in net position\nFor the year ended September 30, 2025\n\nReport of the year\n\n"
    "Notes to the statements\n\fEnding net position\t$\t1,100\n\n"
    "Revenue summary\nFor the year ended September 30, 2025\n\nReport of the year\n\n"
    "Revenue was $700 for the year."
)


def keyed_usd(*aliases: str) -> dict[str, Any]:
    return {"type": "integer", "unit": "USD", "keys": ["2025", "2024"], "multiple": True,
            "aliases": list(aliases)}  # fmt: skip


vector(
    "28-title-key",
    "When no key is at the value (4.5), the key of the nearest earlier mention reaches it also "
    "across a label line, when no page break stands between them, the value's line holds a tab "
    "before the value, and each line after the mention, up to the value's line, holds at most "
    "one number token after its first tab: a table with one number column under a title such "
    "as \"As of September 30, 2025\" (spec 0.8, #250).",
    TITLE_KEY,
    {
        "fields": {
            "assets": keyed_usd("total assets"),
            "cost": keyed_usd("net cost"),
            "net": keyed_usd("net position"),
            "revenue": keyed_usd("revenue"),
        }
    },
    [
        c("t1", "assets", "1500", "USD", [q("1,500"), row("Total assets")], key="2025"),
        c("t2", "assets", "1500", "USD", [q("1,500"), row("Total assets")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2024"),
        c("t3", "cost", "900", "USD", [q("900"), row("Net cost")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2025"),
        c("t4", "net", "1100", "USD", [q("1,100"), row("Ending net position")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2025"),
        c("t5", "revenue", "700", "USD", [q("$700"), row("Revenue")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2025"),
    ],
)  # fmt: skip


STRING_PLACE = (
    "Dosage\n\nHeart failure: take 5 mg daily. Hypertension: take with food.\n\n"
    "Angina: take at bedtime. Hypertension: take at bedtime."
)
TWO = "Heart failure: take 5 mg daily. Hypertension: take with food."
CROSS = "Hypertension: take with food.\n\nAngina: take at bedtime. Hypertension: take at bedtime."

vector(
    "29-string-value-place",
    "A string value is at its first occurrence in its evidence span, where whitespace runs match "
    "any whitespace run, and not at the start of the span: key scope reads the text there. When "
    "the span does not hold the value, step 10 rejects as before. A role quote that holds the "
    "value's occurrence is found there, and on the outside path the key check also reads the "
    "value's first occurrence in the quote (spec 0.8, #140).",
    STRING_PLACE,
    {"fields": {"instruction": {"type": "string", "keys": ["heart failure", "hypertension", "angina"], "multiple": True}}},
    [
        c("p1", "instruction", "take with food", None, q(TWO), key="hypertension"),
        c("p2", "instruction", "take with food", None, q(TWO),
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="heart failure"),
        c("p3", "instruction", "take 5 mg daily", None, q(TWO), key="heart failure"),
        c("p4", "instruction", "take at bedtime", None, q(CROSS), key="angina"),
        c("p5", "instruction", "take at bedtime", None, q(CROSS),
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="hypertension"),
        c("p6", "instruction", "take twice daily", None, q(TWO),
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"]), key="hypertension"),
        c("p7", "instruction", "take with food", None,
          [q("Hypertension: take with food."), {"role": "key", "text": "Hypertension: take with food."}],
          key="hypertension"),
        c("p8", "instruction", "take with food", None, [q(TWO), {"role": "key", "text": TWO}],
          key="hypertension"),
        c("p9", "instruction", "take with food", None, [ext(TWO)], (REVIEW, ["EVIDENCE_QUOTED"]),
          key="hypertension"),
        c("p10", "instruction", "take with food", None, [ext(TWO)],
          (REVIEW, ["KEY_NOT_AT_VALUE", "EVIDENCE_QUOTED"], ["key"]), key="heart failure"),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- explicit tab slots (spec 0.9, #278)
TAB_CASH = {
    "type": "number",
    "unit": "USD",
    "aliases": ["Cash"],
    "multiple": True,
    "keys": ["2025", "2024", "2023"],
}

vector(
    "30-empty-tab-leading",
    "An explicit empty tab slot counts before a number. A short table uses its own row keys, "
    "not both keys of a separate header line (spec 0.9, #278).",
    "2025\t2024\nCash\t\t$100",
    {"fields": {"cash": TAB_CASH}},
    [
        c("e1", "cash", "100", "USD", [q("$100"), row("Cash"), year("2025")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("e2", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024")],
          ("admitted", ["KEY_CITED"]), key="2024"),
    ],
)  # fmt: skip

vector(
    "31-empty-tab-middle",
    "Spaces and carriage returns inside a tab slot do not fill it. A dash is a cell and an "
    "empty tab slot after it is another cell (spec 0.9, #278).",
    "2025\t2024\t2023\nCash\t-\t \r\t$100",
    {"fields": {"cash": TAB_CASH}},
    [
        c("m1", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("m2", "cash", "100", "USD", [q("$100"), row("Cash"), year("2023")],
          ("admitted", ["KEY_CITED"]), key="2023"),
    ],
)  # fmt: skip

vector(
    "32-no-tab-row",
    "A field and value on the same line need a tab between them for the column rule. A short "
    "header made only of keys and whitespace does not supply both keys to the next line. "
    "Long tables have the same protection (spec 0.9, #278).",
    "2025\t2024\nCash $100\n\n2025 2024\nCash $200\n\n"
    "2025\t2024\nCash $300\nOther\t$20\t$30\nLast\t$40\t$50",
    {"fields": {"cash": TAB_CASH}},
    [
        c("n1", "cash", "100", "USD", [q("$100"), row("Cash"), year("2025", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("n2", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("n3", "cash", "200", "USD", [q("$200"), row("Cash"), year("2025", 2)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("n4", "cash", "300", "USD", [q("$300"), row("Cash"), year("2025", 3)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
    ],
)  # fmt: skip

vector(
    "33-ambiguous-tab-row",
    "A tab row with several number cells inside one slot, or a nonempty slot with no cell, "
    "cannot supply a column key, including at the first number (spec 0.9, #278).",
    "2025\t2024\nCash\t$100 $200\t$300\n\n2025\t2024\nCash\t$400\tunknown",
    {"fields": {"cash": TAB_CASH}},
    [
        c("a1", "cash", "100", "USD", [q("$100"), row("Cash"), year("2025", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("a2", "cash", "200", "USD", [q("$200"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("a3", "cash", "400", "USD", [q("$400"), row("Cash"), year("2025", 2)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
    ],
)  # fmt: skip

vector(
    "34-separate-line-cells",
    "The column rule still supports one cell on each line. A key on the value's own line "
    "still applies, including beside an ambiguous tab slot (spec 0.9, #278).",
    "2025\n2024\nCash\n$100\n$200\n\n2025\t2024\nCash for 2024\t$300 $400",
    {"fields": {"cash": TAB_CASH}},
    [
        c("s1", "cash", "200", "USD", [q("$200"), row("Cash"), year("2025", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("s2", "cash", "200", "USD", [q("$200"), row("Cash"), year("2024", 1)],
          ("admitted", ["KEY_CITED"]), key="2024"),
        c("s3", "cash", "300", "USD", [q("$300")], key="2024"),
    ],
)  # fmt: skip

UNIT_CASH = {"type": "number", "unit": "USD", "aliases": ["Cash"], "multiple": True}
vector(
    "35-empty-tab-unit-wrong-column",
    "An empty tab slot keeps a value out of the preceding unit column. An implicit unit stays "
    "missing, and an explicit item from that other column fails (spec 0.9, #278).",
    "Top\t$10\t20\nCash\t\t100\nOther\t30\t40",
    {"fields": {"cash": UNIT_CASH}},
    [
        c("u1", "cash", "100", "USD", [q("100"), row("Cash")],
          (REVIEW, ["PART_MISSING"], ["unit"])),
        c("u2", "cash", "100", "USD", [q("100"), row("Cash"), q("$", role="unit")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
    ],
)  # fmt: skip

vector(
    "36-empty-tab-unit-aligned",
    "A unit in the same numeric column still reaches a value after an explicit empty slot "
    "(spec 0.9, #278).",
    "Top\t10\t$20\nCash\t\t100\nOther\t30\t40",
    {"fields": {"cash": UNIT_CASH}},
    [
        c("u3", "cash", "100", "USD", [q("100"), row("Cash")]),
        c("u4", "cash", "100", "USD", [q("100"), row("Cash"), q("$", role="unit")]),
    ],
)  # fmt: skip

vector(
    "37-empty-tab-unit-source",
    "Empty slots in the unit's row count too. A lone currency prefix is a cell. A final blank "
    "slot is distinct from a lone prefix. A prefix alone does not end before its own cell's "
    "start, so it cannot itself supply a column unit. A blank slot cannot borrow the prior unit "
    "(spec 0.9, #278).",
    "Top\t\t$20\nCash\t10\t100\n\nTop\t10\t$\nCash\t\t200\n\n"
    "Top\t$30\t\nCash\t\t300",
    {"fields": {"cash": UNIT_CASH}},
    [
        c("u5", "cash", "100", "USD", [q("100"), row("Cash")]),
        c("u6", "cash", "200", "USD", [q("200"), row("Cash")],
          (REVIEW, ["PART_MISSING"], ["unit"])),
        c("u7", "cash", "300", "USD", [q("300"), row("Cash")],
          (REVIEW, ["PART_MISSING"], ["unit"])),
    ],
)  # fmt: skip

vector(
    "38-ambiguous-tab-unit-source",
    "A unit row with multiple cells in a tab slot cannot supply a unit by column, nor can a "
    "target row with multiple cells in one slot (spec 0.9, #278).",
    "Top\t$10 20\t30\nCash\t100\t200\n\nTop\t$40\t50\nCash\t300 40\t500",
    {"fields": {"cash": UNIT_CASH}},
    [
        c("u8", "cash", "100", "USD", [q("100"), row("Cash")],
          (REVIEW, ["PART_MISSING"], ["unit"])),
        c("u9", "cash", "300", "USD", [q("300"), row("Cash")],
          (REVIEW, ["PART_MISSING"], ["unit"])),
    ],
)  # fmt: skip


# A reader isolates an unaligned numeric-only row with two blank lines on both sides.
vector(
    "39-isolated-numeric-row",
    "Two adjacent blank lines break key inheritance and the column rule. An isolated numeric "
    "row cannot take any header key through the nearest-key or cited-column path "
    "(spec 0.9, #278).",
    "2025\t2024\t2023\nCash\n\n\n$100\n\n\nOther\t$20\t$30\t$40",
    {"fields": {"cash": TAB_CASH}},
    [
        c("b1", "cash", "100", "USD", [q("$100")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2025"),
        c("b2", "cash", "100", "USD", [q("$100")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2024"),
        c("b3", "cash", "100", "USD", [q("$100")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2023"),
        c("b4", "cash", "100", "USD", [q("$100"), row("Cash"), year("2025")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("b5", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("b6", "cash", "100", "USD", [q("$100"), row("Cash"), year("2023")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2023"),
    ],
)  # fmt: skip

vector(
    "40-isolated-field-block",
    "The break also stops an earlier header before a new field block. One blank line between "
    "separate cells retains the existing column rule (spec 0.9, #278).",
    "2025\t2024\n\n\nCash\t$100\t$200\n\n"
    "2025\n\n2024\n\nCash\n\n$300\n\n$400",
    {"fields": {"cash": TAB_CASH}},
    [
        c("b7", "cash", "100", "USD", [q("$100"), row("Cash"), year("2025", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("b8", "cash", "200", "USD", [q("$200"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("b9", "cash", "300", "USD", [q("$300"), row("Cash"), year("2025", 2)],
          ("admitted", ["KEY_CITED"]), key="2025"),
        c("b10", "cash", "400", "USD", [q("$400"), row("Cash"), year("2024", 2)],
          ("admitted", ["KEY_CITED"]), key="2024"),
    ],
)  # fmt: skip


vector(
    "41-header-nearest-key",
    "After a paragraph end, the last key of a header is not a nearest prose key. A no-tab "
    "row cannot inherit that last header key, while a cited aligned tab row still uses columns "
    "(spec 0.9, #278).",
    "2025\t2024\n\nCash $100\n\n2025\t2024\n\nCash\t$200\t$300",
    {"fields": {"cash": TAB_CASH}},
    [
        c("h1", "cash", "100", "USD", [q("$100")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2025"),
        c("h2", "cash", "100", "USD", [q("$100")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2024"),
        c("h3", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("h4", "cash", "300", "USD", [q("$300"), row("Cash"), year("2024", 2)],
          ("admitted", ["KEY_CITED"]), key="2024"),
    ],
)  # fmt: skip


vector(
    "42-empty-unit-source-slot",
    "A unit form cannot anchor to an empty tab slot in its own row. A bare currency prefix "
    "in an earlier slot must not supply a later blank column (spec 0.9, #278).",
    "Top\t$\t \r\nCash\t\t100",
    {"fields": {"cash": UNIT_CASH}},
    [
        c("z1", "cash", "100", "USD", [q("100"), row("Cash")],
          (REVIEW, ["PART_MISSING"], ["unit"])),
        c("z2", "cash", "100", "USD", [q("100"), row("Cash"), q("$", role="unit")],
          (REVIEW, ["UNIT_CITATION_INVALID"])),
    ],
)  # fmt: skip


vector(
    "43-break-inside-header",
    "A key break also splits a run of header keys. An earlier key cannot regain scope through "
    "a later key after the break (spec 0.9, #278).",
    "2025\n\n\n2024\n\nCash\t$100",
    {"fields": {"cash": TAB_CASH}},
    [
        c("r1", "cash", "100", "USD", [q("$100"), row("Cash"), year("2025")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("r2", "cash", "100", "USD", [q("$100")], key="2024"),
    ],
)  # fmt: skip


vector(
    "44-labeled-short-header",
    "A separate tabbed line with several keys is a table header even when it has a label. "
    "Neither header key applies directly to the next no-tab row (spec 0.9, #278).",
    "Year\t2025\t2024\nCash $100",
    {"fields": {"cash": TAB_CASH}},
    [
        c("l1", "cash", "100", "USD", [q("$100"), row("Cash"), year("2025")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("l2", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
    ],
)  # fmt: skip

vector(
    "45-labeled-header-key-scope",
    "A labeled tab header does not supply a nearest prose key after a paragraph end. A tabbed "
    "data row can use the header, also with a non-key column after the known keys "
    "(spec 0.9, #278).",
    "Year\t2025\t2024\n\nCash $100\n\nYear\t2025\t2024\tChange\nCash\t\t$200\t$10",
    {"fields": {"cash": TAB_CASH}},
    [
        c("l3", "cash", "100", "USD", [q("$100")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="2024"),
        c("l4", "cash", "200", "USD", [q("$200"), row("Cash"), year("2024", 2)],
          ("admitted", ["KEY_CITED"]), key="2024"),
    ],
)  # fmt: skip

vector(
    "46-unknown-header-slot",
    "A key run that starts after an unknown header slot cannot treat its first key as the first "
    "data column. A non-key slot between keys also stops the later run (spec 0.9, #278).",
    "Year\tChange\t2025\t2024\nCash\t$100\t$200\t$300\n\n"
    "Year\t2025\tChange\t2024\nCash\t$400\t$500\t$600",
    {"fields": {"cash": TAB_CASH}},
    [
        c("l5", "cash", "100", "USD", [q("$100"), row("Cash"), year("2025", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("l6", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("l7", "cash", "400", "USD", [q("$400"), row("Cash"), year("2024", 2)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
    ],
)  # fmt: skip

vector(
    "47-empty-leading-header-slot",
    "A leading empty data slot in a header does not shift the first known key to column one. "
    "The column rule refuses that header instead (spec 0.9, #278).",
    "Year\t\t2025\t2024\nCash\t$100\t$200\t$300",
    {"fields": {"cash": TAB_CASH}},
    [
        c("l8", "cash", "100", "USD", [q("$100"), row("Cash"), year("2025")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("l9", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
    ],
)  # fmt: skip


vector(
    "48-ambiguous-header-prefix",
    "A header's first slot that contains a key plus other text, or several keys, cannot be "
    "discarded as a row label and shift the next key to the first numeric column "
    "(spec 0.9, #278).",
    "2025 (restated)\t2024\nCash\t$100\t$200\n\n"
    "2025 2024\t2023\nCash\t$300\t$400\t$500",
    {"fields": {"cash": TAB_CASH}},
    [
        c("p1", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("p2", "cash", "300", "USD", [q("$300"), row("Cash"), year("2023")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2023"),
    ],
)  # fmt: skip


vector(
    "49-prose-key-break",
    "Two adjacent blank lines stop a prose heading from reaching its value. One blank line "
    "retains the heading, and a key in the value's own sentence still applies after a break "
    "(spec 0.9, #278).",
    "Hypertension\n\n\nThe dose is 5 mg.\n\n"
    "Angina\n\nThe dose is 7 mg.\n\n"
    "Hypertension\n\n\nFor Hypertension the dose is 9 mg.",
    {"fields": {"dose": {"type": "integer", "unit": "mg", "multiple": True,
                         "keys": ["Hypertension", "Angina"]}}},
    [
        c("p1", "dose", "5", "mg", [q("5 mg")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]), key="Hypertension"),
        c("p2", "dose", "7", "mg", [q("7 mg")], key="Angina"),
        c("p3", "dose", "9", "mg", [q("9 mg")], key="Hypertension"),
    ],
)  # fmt: skip


vector(
    "50-empty-middle-header-slot",
    "A blank slot between known header keys cannot be compressed out of their ordinals. "
    "The header stays unusable even when a data value is physically aligned to its later key "
    "(spec 0.9, #278 security review).",
    "2025\t\t2024\nCash\t\t$100\n\n"
    "2025\t\t2024\nCash\t\t\t$200\n\n"
    "Year\t2025\t \r\t2024\nCash\t\t$300",
    {"fields": {"cash": TAB_CASH}},
    [
        c("h1", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("h2", "cash", "200", "USD", [q("$200"), row("Cash"), year("2024", 2)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("h3", "cash", "300", "USD", [q("$300"), row("Cash"), year("2024", 3)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
    ],
)  # fmt: skip

vector(
    "51-header-tab-boundaries",
    "Adjacent keys in a tabbed header need exactly one tab between them. Keys merged into "
    "one data slot cannot supply two column ordinals. A trailing non-key column remains "
    "supported after the known keys (spec 0.9, #278 security review).",
    "Year\t2025 2024\nCash\t$400\t$500\n\n"
    "Year\t2025\t2024\tChange\nCash\t\t$900\t$5",
    {"fields": {"cash": TAB_CASH}},
    [
        c("h4", "cash", "500", "USD", [q("$500"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("h5", "cash", "900", "USD", [q("$900"), row("Cash"), year("2024", 2)],
          ("admitted", ["KEY_CITED"]), key="2024"),
    ],
)  # fmt: skip

vector(
    "52-cross-line-tab-header",
    "A header run mixing tabs and line breaks has ambiguous ordinals and cannot supply a "
    "column key. It cannot bypass the column check through short-sentence keys. The existing "
    "separate-line header and cell stream with no tabs remains supported "
    "(spec 0.9, #278 security review).",
    "2025\n\t\t2024\nCash\t\t$600\n\n"
    "2025\t\n2024\nCash\t\t$700\n\n"
    "2025\t2024\n2023\nCash\t\t$800\n\n"
    "2025\n2024\nCash\n$1,000\n$1,100",
    {"fields": {"cash": TAB_CASH}},
    [
        c("h6", "cash", "600", "USD", [q("$600"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("h7", "cash", "700", "USD", [q("$700"), row("Cash"), year("2024", 2)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("h8", "cash", "800", "USD", [q("$800"), row("Cash"), year("2024", 3)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("h9", "cash", "1100", "USD", [q("$1,100"), row("Cash"), year("2024", 4)],
          ("admitted", ["KEY_CITED"]), key="2024"),
    ],
)  # fmt: skip

vector(
    "53-short-separate-key-header",
    "A short header on separate key-only lines does not supply both keys to a no-tab row "
    "(spec 0.9, #278 security review).",
    "2025\n2024\nCash $100",
    {"fields": {"cash": TAB_CASH}},
    [
        c("h10", "cash", "100", "USD", [q("$100"), row("Cash"), year("2025")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2025"),
        c("h11", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
    ],
)  # fmt: skip


vector(
    "54-labeled-mixed-header",
    "Optional labels and trailing non-key slots do not turn a mixed tab/separate-line key "
    "header into prose. Such a header must reach the conservative column refusal "
    "(spec 0.9, #278 security review).",
    "Year\t2025\n2024\nCash\t\t$100\n\n"
    "Year\t2025\n\t2024\nCash\t\t$200\n\n"
    "Year\t2025\n2024\tChange\nCash\t\t$300\n\n"
    "Year\t2025\n\t2024\tChange\nCash\t\t$400",
    {"fields": {"cash": TAB_CASH}},
    [
        c("m1", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("m2", "cash", "200", "USD", [q("$200"), row("Cash"), year("2024", 2)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("m3", "cash", "300", "USD", [q("$300"), row("Cash"), year("2024", 3)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("m4", "cash", "400", "USD", [q("$400"), row("Cash"), year("2024", 4)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
    ],
)  # fmt: skip

vector(
    "55-mixed-header-direct-key",
    "A direct key on the value's own line still applies beneath an ambiguous mixed header. "
    "A single-key heading retains its existing scope (spec 0.9, #278 security review).",
    "Year\t2025\n\t2024\nCash for 2024\t$500\n\n"
    "Year\t2024\nCash $600",
    {"fields": {"cash": TAB_CASH}},
    [
        c("m5", "cash", "500", "USD", [q("$500"), row("Cash for 2024"), year("2024", 2)],
          ("admitted", []), key="2024"),
        c("m6", "cash", "600", "USD", [q("$600")], key="2024"),
    ],
)  # fmt: skip


vector(
    "56-interrupted-mixed-header",
    "A trailing non-key slot on an earlier key line cannot hide a mixed tabbed header. One "
    "blank line between its key lines does not restore a prose heading or a compressed "
    "column ordinal (spec 0.9, #278 security review).",
    "Year\t2025\tChange\n2024\nCash\t\t$100\n\n"
    "Year\t2025\tChange\n2024\nCash\t$200\n\n"
    "Year\t2025\tChange\n\n2024\tChange\nCash\t\t$300\n\n"
    "Data for 2025.\n\nFor 2024\nCash $400",
    {"fields": {"cash": TAB_CASH}},
    [
        c("i1", "cash", "100", "USD", [q("$100"), row("Cash"), year("2024", 1)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("i2", "cash", "200", "USD", [q("$200"), row("Cash"), year("2024", 2)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("i3", "cash", "300", "USD", [q("$300"), row("Cash"), year("2024", 3)],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
        c("i4", "cash", "400", "USD", [q("$400")], key="2024"),
    ],
)  # fmt: skip


vector(
    "57-lone-prefix-row-slot",
    "A tabbed row whose only data slot holds a lone unit prefix is not ambiguous. Its cells on "
    "separate lines keep the column rule, as with no tab (spec 0.9 review).",
    "2025\n2024\nCash\t$\n100\n200",
    {"fields": {"cash": TAB_CASH}},
    [
        c("w1", "cash", "100", "USD", [q("100"), row("Cash"), year("2025"), q("$", role="unit")],
          ("admitted", ["KEY_CITED"]), key="2025"),
        c("w2", "cash", "100", "USD", [q("100"), row("Cash"), year("2024"), q("$", role="unit")],
          (REVIEW, ["KEY_NOT_AT_VALUE"]), key="2024"),
    ],
)  # fmt: skip


vector(
    "58-split-currency-slots",
    "A lone unit prefix in its own slot before an empty slot or a lone dash belongs to that "
    "column. It is not a second cell, so the next value keeps its own key (spec 0.9 review).",
    "\t2025\t2024\t2023\nCash\t$\t\t$\t200\t$\t300\n\n"
    "\t2025\t2024\t2023\nCash\t$\t-\t$\t400\t$\t500",
    {"fields": {"cash": TAB_CASH}},
    [
        c("w3", "cash", "200", "USD", [q("200"), q("$", 2, role="unit"), row("Cash"),
                                       year("2024", 1)], ("admitted", ["KEY_CITED"]), key="2024"),
        c("w4", "cash", "200", "USD", [q("200"), q("$", 2, role="unit"), row("Cash"),
                                       year("2023", 1)], (REVIEW, ["KEY_NOT_AT_VALUE"]),
          key="2023"),
        c("w5", "cash", "300", "USD", [q("300"), q("$", 3, role="unit"), row("Cash"),
                                       year("2023", 1)], ("admitted", ["KEY_CITED"]), key="2023"),
        c("w6", "cash", "400", "USD", [q("400"), q("$", 5, role="unit"), row("Cash"),
                                       year("2024", 2)], ("admitted", ["KEY_CITED"]), key="2024"),
        c("w7", "cash", "400", "USD", [q("400"), q("$", 5, role="unit"), row("Cash"),
                                       year("2023", 2)], (REVIEW, ["KEY_NOT_AT_VALUE"]),
          key="2023"),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- several field items (spec 0.10, #300)
SEVERAL = {"type": "number", "unit": "USD", "aliases": ["Cash", "Ending balance"], "multiple": True}
NO_ALIASES = {"type": "number", "unit": "USD", "multiple": True}
F, T = ("field", False), ("field", True)
vector(
    "59-several-field-items",
    "A candidate may cite several field items, such as a row label and a column header. Each one "
    "is checked and listed in parts. The field check passes when one of them passes. Only when "
    "none passes does the decision get FIELD_CITATION_INVALID. A passing one lets a unit item or "
    "a unit at a unit place supply the unit, and selects the value's quote occurrence. Two items "
    "of any other role stay CANDIDATE_INVALID, and so does a candidate with more than 8 field "
    "items (spec 0.10, #300).",
    "Ending balance\n\nCash\t$100\n\n"
    "Amounts in $\nEnding balance\nCash\t200\n\n"
    "Other items were about $50.\nCash\t50",
    {"fields": {"cash": SEVERAL, "plain": NO_ALIASES}},
    [
        # the header is in another sentence; the row label passes
        c("p1", "cash", "100", "USD", [q("$100"), row("Ending balance"), row("Cash")],
          ("admitted", [], [], [F, T])),
        c("p2", "cash", "100", "USD", [q("$100"), row("Cash"), row("Ending balance")],
          ("admitted", [], [], [T, F])),
        c("p3", "cash", "100", "USD", [q("$100"), row("Ending balance"), row("Revenue")],
          (REVIEW, ["FIELD_CITATION_INVALID"], [], [F, F])),
        c("p4", "cash", "100", "USD", [q("$100"), row("Cash"), row("Cash")],
          ("admitted", [], [], [T, T])),
        # no aliases: the field items are not checked and add no flag
        c("p5", "plain", "100", "USD", [q("$100"), row("Cash"), row("Ending balance")],
          ("admitted", [], [], [F, F])),
        # the header in the value's sentence also passes; the $ of the caption is at a unit place
        c("p6", "cash", "200", "USD", [q("200"), row("Ending balance"), row("Cash")],
          ("admitted", [], [], [T, T])),
        c("p7", "cash", "200", "USD", [q("200"), row("Revenue"), row("Ending balance")],
          ("admitted", [], [], [F, T])),
        c("p8", "cash", "200", "USD", [q("200"), row("Amounts"), row("Cash"), DOLLAR],
          ("admitted", [], [], [("unit", True), F, T])),
        c("p9", "cash", "200", "USD", [q("200"), row("Amounts"), row("Revenue"), DOLLAR],
          (REVIEW, ["UNIT_CITATION_INVALID", "FIELD_CITATION_INVALID"], [],
           [("unit", False), F, F])),
        c("p10", "cash", "200", "USD", [q("200"), row("Amounts"), row("Revenue")],
          (REVIEW, ["PART_MISSING", "FIELD_CITATION_INVALID"], ["unit"], [F, F])),
        # a quote: the occurrence where the second field item passes, not the first occurrence
        c("p11", "cash", "50", "USD", [{"text": "50"}, row("Revenue"), row("Cash")],
          (REVIEW, ["PART_MISSING"], ["unit"], [F, T])),
        c("p12", "cash", "50", "USD", [{"text": "50"}, row("Revenue")],
          (REVIEW, ["QUALIFIED_VALUE", "FIELD_CITATION_INVALID"], [], [F])),
        # at most 8 field items: 8 are checked, 9 make the candidate invalid
        c("p13", "cash", "100", "USD", [q("$100"), *[row("Revenue")] * 7, row("Cash")],
          ("admitted", [], [], [F, F, F, F, F, F, F, T])),
        c("p14", "cash", "100", "USD", [q("$100"), *[row("Revenue")] * 8, row("Cash")],
          ("rejected", ["CANDIDATE_INVALID"])),
        # two items of another role
        *[
            c(f"x{n}", "cash", "100", "USD", [q("$100"), *ev], ("rejected", ["CANDIDATE_INVALID"]))
            for n, ev in enumerate(
                [
                    [{"text": "$100"}],
                    [DOLLAR, DOLLAR],
                    [THOUSANDS, {"role": "scale", "text": "in thousands"}],
                    [{"role": "sign", "text": "("}, {"role": "sign", "text": "loss"}],
                    [year("2024"), year("2025")],
                    [row("Cash"), DOLLAR, {"role": "unit", "text": "USD"}],
                ],
                1,
            )
        ],
    ],
)  # fmt: skip

BALANCES = {
    "type": "number",
    "unit": "USD",
    "aliases": ["Cash", "Balances"],
    "multiple": True,
    "keys": ["Current", "Prior"],
}
vector(
    "63-several-field-items-column",
    "The column rule reads the first field item that passes at the value's row (spec 0.10, "
    "#300). A column header in the corner slot, before the first tab of the header line, is in a "
    "label slot, so it does not pass for a value on a later line (spec 0.10, #316). The row "
    "label after it still passes and places the key.",
    "Balances\tCurrent\tPrior\nCash\t$400\t$500",
    {"fields": {"cash": BALANCES}},
    [
        c("k1", "cash", "400", "USD", [q("$400"), row("Balances"), row("Cash"), year("Current")],
          ("admitted", ["KEY_CITED"], [], [F, T, ("key", True)]), key="Current"),
        c("k2", "cash", "500", "USD", [q("$500"), row("Cash"), row("Balances"), year("Prior")],
          ("admitted", ["KEY_CITED"], [], [T, F, ("key", True)]), key="Prior"),
        c("k3", "cash", "400", "USD", [q("$400"), row("Balances"), year("Current")],
          (REVIEW, ["FIELD_CITATION_INVALID", "KEY_NOT_AT_VALUE"], [], [F, ("key", True)]),
          key="Current"),
        c("k4", "cash", "400", "USD", [q("$400"), row("Balances"), row("Cash"), year("Prior")],
          (REVIEW, ["KEY_NOT_AT_VALUE"], [], [F, T, ("key", True)]), key="Prior"),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- spec 0.10 (#301)
vector(
    "60-currency-scale-suffix",
    "A number with a currency sign directly before it and k, m or bn (and the listed case "
    "variants) directly after it has a scaled value, as a scale word gives one. A candidate equal "
    "to the number as written is flagged SCALE_WORD. Without the currency sign (70 m, 5m), with a "
    "space before the m (£5 m) or after the sign (£ 9m), or with mm, the number has no scaled "
    "value: such an m can be a unit (spec 0.10, #301).",
    "Revenue was €70,471m in 2025. Debt was £32.7bn at year end. Fees were $250k and costs "
    "were $1.2M. Grants were £3Bn. Taxes were ₹4m. The site is 70 m long. The pole is 5m high. "
    "The fund holds £5 m in cash. The levy is £ 9m. The pipe is £5mm wide.",
    {
        "fields": {
            "revenue": {"type": "number", "unit": "EUR", "multiple": True},
            "debt": {"type": "number", "unit": "GBP"},
            "fees": USD,
            "costs": USD,
            "grants": {"type": "integer", "unit": "GBP"},
            "taxes": {"type": "integer", "unit": "INR"},
            "length": {"type": "number"},
            "height": {"type": "number", "multiple": True},
            "cash": {"type": "integer", "unit": "GBP", "multiple": True},
            "levy": {"type": "integer", "unit": "GBP"},
            "width": {"type": "number", "unit": "GBP"},
        }
    },
    [
        c("cs1", "revenue", "70471000000", "EUR", [q("€70,471m")]),
        c("cs2", "revenue", "70471", "EUR", [q("€70,471m")], (REVIEW, ["SCALE_WORD"])),
        c("cs3", "debt", "32700000000", "GBP", [q("£32.7bn")]),
        c("cs4", "fees", "250000", "USD", [q("$250k")]),
        c("cs5", "costs", "1200000", "USD", [q("$1.2M")]),
        c("cs6", "grants", "3000000000", "GBP", [q("£3Bn")]),
        c("cs7", "taxes", "4000000", "INR", [q("₹4m")]),
        # metres: no currency sign, so no scale
        c("cs8", "length", "70", None, [q("70 m long")]),
        c("cs9", "height", "5", None, [q("5m high")]),
        c("cs10", "height", "5000000", None, [q("5m high")],
          (REVIEW, ["PART_MISSING"], ["scale"])),
        # a space between the number and the m: the m is not read as a scale
        c("cs11", "cash", "5", "GBP", [q("£5 m in")]),
        c("cs12", "cash", "5000000", "GBP", [q("£5 m in")],
          (REVIEW, ["PART_MISSING"], ["scale"])),
        # a space between the sign and the number
        c("cs13", "levy", "9", "GBP", [q("£ 9m")]),
        # mm is not m
        c("cs14", "width", "5", "GBP", [q("£5mm")]),
    ],
)  # fmt: skip

vector(
    "61-currency-scale-heading",
    "A currency scale (£m, £'000, $bn) is a heading scale on any line, with or without a tab. It "
    "reaches the lines with tabs after it, as a heading scale in words does, so a value there "
    "equal to the number as written misses its scale. A table after a blank line, a line with no "
    "tab, a bare (m) and a £ m with a space are not reached (spec 0.10, #301).",
    "Group income statement\n\n\t2025\t2024\n\t£m\t£m\nRevenue\t5,210\t4,980\n\n"
    "Balance sheet\n£'000\t2025\t2024\nCash\t1,250\t1,100\n\n"
    "Cash flow\n\t$bn\nCapex\t1.5\n\n"
    "Segment note\n\t2025\nUnits\t870\n\n"
    "Figures are in £m.\nStaff numbers were 640 at year end.\n\n"
    "Pipe lengths (m)\n\t2025\nMain\t75\n\n"
    "Water use\n\t£ m\nWater\t63\n",
    {"fields": {"amount": {"type": "number", "multiple": True}}},
    [
        c("ch1", "amount", "5210", None, [q("5,210")], (REVIEW, ["PART_MISSING"], ["scale"])),
        c("ch2", "amount", "1250", None, [q("1,250")], (REVIEW, ["PART_MISSING"], ["scale"])),
        c("ch3", "amount", "1.5", None, [q("1.5")], (REVIEW, ["PART_MISSING"], ["scale"])),
        c("ch4", "amount", "870", None, [q("870")]),
        # a £m with no line with a tab after it reaches no number
        c("ch5", "amount", "640", None, [q("640")]),
        c("ch6", "amount", "75", None, [q("75")]),
        c("ch7", "amount", "63", None, [q("63")]),
    ],
)  # fmt: skip

CURRENCY_TABLES = (
    "Group income statement\n\n\t2025\t2024\n\t£m\t£m\nRevenue\t5,210\t4,980\n\n"
    "Balance sheet\n£'000\t2025\t2024\nCash\t1,250\t1,100\n\n"
    "Notes\n\t£\u2019000\nFees\t75\n\n"
    "Cash flow\n\t$M\nCapex\t42\n\n"
    "Debt\n\t£m\nLoans\t30\n\t£bn\nBonds\t19\n\n"
    "Interest of 12 is stated in £m.\n\n"
    "Pipe lengths (m)\n\t2025\nMain\t96\n"
)
vector(
    "62-currency-scale-item",
    "A scale item can hold a currency scale (£m, £'000, £\u2019000, $M, £bn) in place of 'in' and a "
    "scale word. It scales the number as written. It fails when it ends after the value, or when "
    "a currency scale of another power of ten lies between it and the value; the same currency "
    "scale in the next column does not stop it. A bare (m) is no scale (spec 0.10, #301).",
    CURRENCY_TABLES,
    {"fields": {"amount": {"type": "number", "multiple": True}}},
    [
        c("ci1", "amount", "5210000000", None, [q("5,210"), {"role": "scale", "text": "£m"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("ci2", "amount", "4980000000", None, [q("4,980"), q("£m", 1, role="scale")],
          ("admitted", ["VALUE_DERIVED"])),
        c("ci3", "amount", "5210", None, [q("5,210"), {"role": "scale", "text": "£m"}],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("ci4", "amount", "1250000", None, [q("1,250"), {"role": "scale", "text": "£'000"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("ci5", "amount", "75000", None, [q("75"), {"role": "scale", "text": "£\u2019000"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("ci6", "amount", "42000000", None, [q("42"), {"role": "scale", "text": "$M"}],
          ("admitted", ["VALUE_DERIVED"])),
        # £bn lies between the £m and the value
        c("ci7", "amount", "19000000", None, [q("19"), q("£m", 3, role="scale")],
          (REVIEW, ["SCALE_CITATION_INVALID", "VALUE_DERIVED"])),
        c("ci8", "amount", "19000000000", None, [q("19"), {"role": "scale", "text": "£bn"}],
          ("admitted", ["VALUE_DERIVED"])),
        # the scale item ends after the value: it fails, but still gives its scale
        c("ci9", "amount", "12000000", None, [q("12"), q("£m", 4, role="scale")],
          (REVIEW, ["SCALE_CITATION_INVALID", "VALUE_DERIVED"])),
        c("ci10", "amount", "96000000", None, [q("96"), {"role": "scale", "text": "(m)"}],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
    ],
)  # fmt: skip

# ---------------------------------------------------------------- dash variants (spec 0.10, #317)
OOP = {"type": "integer", "unit": "USD", "multiple": True}
vector(
    "74-alias-dash-variants",
    "A dash in an alias matches any of the five dashes: U+002D, U+2010, U+2011, U+2012 and "
    "U+2013. A dash between two letters also matches a dash, one line break and spaces or "
    "carriage returns around it. The minus sign, the em dash, a space, a blank line or a tab after "
    "the dash, a space for a dash, and a line break in a word with no dash do not match "
    "(spec 0.10, #317).",
    "Out\u2013of\u2013pocket limit\t$3,001\n\n"
    "Out\u2010of\u2010pocket limit\t$3,002\n\n"
    "Out\u2011of\u2011pocket limit\t$3,003\n\n"
    "Out\u2012of\u2012pocket limit\t$3,004\n\n"
    "Out-of-pocket limit\t$3,005\n\n"
    "Out-of-\npocket limit\t$3,006\n\n"
    "Out-of- \r\n  pocket limit\t$3,007\n\n"
    "Out\u2212of\u2212pocket limit\t$3,008\n\n"
    "Out\u2014of\u2014pocket limit\t$3,009\n\n"
    "Out-of- pocket limit\t$3,010\n\n"
    "Out-of-\n\npocket limit\t$3,011\n\n"
    "Out-of-\tpocket limit\t$3,012\n\n"
    "Out of pocket limit\t$3,013\n\n"
    "Out-of-pocket limit\t$3,014\n\n"
    "Overall deduct-\nible\t$500",
    {
        "fields": {
            "oop": {**OOP, "aliases": ["out-of-pocket limit"]},
            "oop_en": {**OOP, "aliases": ["out\u2013of\u2013pocket limit"]},
            "oop_space": {**OOP, "aliases": ["out of pocket limit"]},
            "ded": {**OOP, "aliases": ["deductible"]},
        }
    },
    [
        c("d1", "oop", "3001", "USD", [q("$3,001"), q("Out\u2013of\u2013pocket limit", role="field")]),
        c("d2", "oop", "3002", "USD", [q("$3,002"), q("Out\u2010of\u2010pocket limit", role="field")]),
        c("d3", "oop", "3003", "USD", [q("$3,003"), q("Out\u2011of\u2011pocket limit", role="field")]),
        c("d4", "oop", "3004", "USD", [q("$3,004"), q("Out\u2012of\u2012pocket limit", role="field")]),
        # an alias with en dashes matches the text with hyphens
        c("d5", "oop_en", "3005", "USD", [q("$3,005"), q("Out-of-pocket limit", role="field")]),
        # a line break after the dash: the quote finds the text with any whitespace run
        c("d6", "oop", "3006", "USD", [q("$3,006"), row("Out-of- pocket limit")]),
        c("d7", "oop", "3007", "USD",
          [q("$3,007"), q("Out-of- \r\n  pocket limit", role="field")]),
        # the minus sign and the em dash are not dashes here
        c("d8", "oop", "3008", "USD", [q("$3,008"), q("Out\u2212of\u2212pocket limit", role="field")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        c("d9", "oop", "3009", "USD", [q("$3,009"), q("Out\u2014of\u2014pocket limit", role="field")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        # a space, a blank line or a tab after the dash does not join
        c("d10", "oop", "3010", "USD", [q("$3,010"), q("Out-of- pocket limit", role="field")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        c("d11", "oop", "3011", "USD",
          [q("$3,011"), q("Out-of-\n\npocket limit", role="field")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        c("d12", "oop", "3012", "USD", [q("$3,012"), q("Out-of-\tpocket limit", role="field")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        # a space is not a dash, and a dash is not a space
        c("d13", "oop", "3013", "USD", [q("$3,013"), q("Out of pocket limit", role="field")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        c("d14", "oop_space", "3014", "USD",
          [q("$3,014"), q("Out-of-pocket limit", 2, role="field")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        # a line break in a word with no dash in the alias does not join
        c("d15", "ded", "500", "USD", [q("$500"), q("Overall deduct-\nible", role="field")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
    ],
)  # fmt: skip

vector(
    "75-key-dash-variants",
    "Keys follow the same rule as aliases. A key with an en dash matches the text with a hyphen, "
    "and a key with a dash between two letters matches across one line break. A dash between two "
    "digits does not join across a line break, and the minus sign is not a dash "
    "(spec 0.10, #317).",
    "For 2024-25: $100.\n\n\n"
    "For non-\nsmall cell lung cancer, the dose is 150 mg.\n\n\n"
    "For 2024-\n25: $200.\n\n\n"
    "For FY2024\u221225: $300.",
    {
        "fields": {
            "year_en": {**OOP, "keys": ["2024\u201325"]},
            "dose": {"type": "number", "unit": "mg", "keys": ["non-small cell lung cancer"]},
            "year": {**OOP, "keys": ["2024-25"]},
            "fiscal": {**OOP, "keys": ["FY2024-25"]},
        }
    },
    [
        c("y1", "year_en", "100", "USD", [q("$100")], key="2024\u201325"),
        c("y2", "dose", "150", "mg", [q("150 mg")], key="non-small cell lung cancer"),
        c("y3", "year", "200", "USD", [q("$200")], (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]),
          key="2024-25"),
        c("y4", "fiscal", "300", "USD", [q("$300")], (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]),
          key="FY2024-25"),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- label cells (spec 0.10, #316)
QUESTION = "What is the overall deductible?"
vector(
    "76-label-cells",
    "On a line with a tab, a field item in the label slot (before the first tab) is a label cell "
    "for a value in the answer slot (the next slot): no number token between, at most 4 words "
    "before the value in the answer slot, no sentence end there and no alias mention there. A "
    "field item in a label slot reaches a later slot or a later line only at the row. A value in "
    "the label slot, and a line with no tab, keep the sentence rule (spec 0.10, #316).",
    f"{QUESTION}\tIn-Network: Individual $850 / Family $1,700\tGenerally, you must pay all of "
    "the costs.\n\n"
    f"{QUESTION}\t$500 individual\n\n"
    f"{QUESTION}\tFor all network providers: $500\n\n"
    f"{QUESTION}\tFor all of the network providers: $500\n\n"
    f"{QUESTION}\tYes. $250 for drugs\n\n"
    f"{QUESTION}\tOut-of-pocket limit $3,000\n\n"
    f"{QUESTION}\tNone\tThis plan pays after a $40 copay\n\n"
    f"{QUESTION}\tNone\nAre there other costs?\tA $40 copay\n\n"
    f"{QUESTION}\n\nIn-Network: Individual $850\n\n"
    "The overall deductible is $500 per person.\tSee page 2\n\n"
    f"{QUESTION} In-Network: Individual $850\n\n"
    "Cash\tn/a\t$100",
    {
        "fields": {
            "ded": {**OOP, "aliases": ["overall deductible"]},
            "oop": {**OOP, "aliases": ["out-of-pocket limit"]},
            "cash": {**OOP, "aliases": ["cash"]},
        }
    },
    [
        c("l1", "ded", "850", "USD", [q("$850"), row("overall deductible")]),
        # at the row, as before
        c("l2", "ded", "500", "USD", [q("$500"), row("overall deductible")]),
        # 4 words before the value
        c("l3", "ded", "500", "USD", [q("$500", 2), row("overall deductible")]),
        # a number token between
        c("l4", "ded", "1700", "USD", [q("$1,700"), row("overall deductible")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        # 6 words before the value
        c("l5", "ded", "500", "USD", [q("$500", 3), row("overall deductible")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        # a sentence end in the answer slot
        c("l6", "ded", "250", "USD", [q("$250"), row("overall deductible")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        # an alias of another field in the answer slot
        c("l7", "ded", "3000", "USD", [q("$3,000"), row("overall deductible")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        # a later slot and a later line: admitted before spec 0.10
        c("l8", "ded", "40", "USD", [q("$40"), row("overall deductible")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        c("l9", "ded", "40", "USD", [q("$40", 2), row("overall deductible")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        # the question and the answer in two blocks, as the PDF reader writes them today
        c("l10", "ded", "850", "USD", [q("$850", 2), row("overall deductible")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        # the value in the label slot keeps the sentence rule
        c("l11", "ded", "500", "USD", [q("$500", 4), row("overall deductible")]),
        # a line with no tab keeps the sentence rule
        c("l12", "ded", "850", "USD", [q("$850", 3), row("overall deductible")]),
        # a text cell between the label and the value: admitted before spec 0.10
        c("l13", "cash", "100", "USD", [q("$100"), row("Cash")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
    ],
)  # fmt: skip


vector(
    "77-label-line-spaces",
    "A line that holds only spaces is a blank line (§4.2), also before and after a label line. "
    "So the label line stops the key of the earlier heading, and the value goes to review (#348).",
    "2.1 Hypertension\n\nThe starting dose is 10 mg once daily.\n \n"
    "Adults\n \nThe usual dose is 15 mg daily.",
    {"fields": {"starting_dose": KEYED_MG, "usual_dose": KEYED_MG}},
    [
        c("s1", "starting_dose", "10", "mg", q("10 mg"), key="hypertension"),
        # "Adults" has a line of spaces on each side, so it is a label line
        c("s2", "usual_dose", "15", "mg", q("15 mg"), (REVIEW, ["KEY_NOT_AT_VALUE"]),
          key="hypertension"),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- case of listed words (#350, #356)
vector(
    "78-scale-word-letters",
    "A scale word matches case-insensitively by the fold of each letter (SPEC §4): the long s "
    "(U+017F) folds to s, and the dotted capital I (U+0130) and the dotless i (U+0131) fold to i. "
    "So 'thou\u017fand', 'b\u0130llion' and 'm\u0131ll\u0131on' are scale words, and "
    "'(in thou\u017fands)' is a heading scale and a scale item. Before #350, such a packet raised "
    "an error and gave no receipt (spec 0.10, #350, #356).",
    "The fee is 5 thou\u017fand. The levy is 2 b\u0130llion. The toll is 3 m\u0131ll\u0131on. The cap is 4 THOUSAND."
    "\n\nAmounts (in thou\u017fands)\nFees\t75\n",
    {
        "fields": {
            "fee": {"type": "integer"},
            "fee_scaled": {"type": "integer"},
            "levy": {"type": "integer"},
            "toll": {"type": "integer"},
            "cap": {"type": "integer"},
            "fees": {"type": "number"},
            "fees_scaled": {"type": "number"},
        }
    },
    [
        # the input of #350: the number as written before a scale word
        c("t1", "fee", "5", None, q("5 thou\u017fand"), (REVIEW, ["SCALE_WORD"])),
        # the scaled value of the token
        c("t2", "fee_scaled", "5000", None, q("5 thou\u017fand")),
        c("t3", "levy", "2", None, q("2 b\u0130llion"), (REVIEW, ["SCALE_WORD"])),
        c("t4", "toll", "3", None, q("3 m\u0131ll\u0131on"), (REVIEW, ["SCALE_WORD"])),
        c("t5", "cap", "4000", None, q("4 THOUSAND")),
        # the heading scale reaches the row, so the number as written misses its scale (SPEC §3.1)
        c("t6", "fees", "75", None, [q("75")], (REVIEW, ["PART_MISSING"], ["scale"])),
        # the scale item gives 10^3
        c("t7", "fees_scaled", "75000", None, [q("75"), q("(in thou\u017fands", role="scale")],
          ("admitted", ["VALUE_DERIVED"])),
    ],
)  # fmt: skip

vector(
    "79-abbreviation-letters",
    "An abbreviation matches case-insensitively by the fold of each letter (SPEC §4). So "
    "'U.\u017f.' with a long s (U+017F) is the abbreviation 'u.s.', and it joins as 'U.S.' does: "
    "'up to' reaches $60 and $70 (spec 0.10, #350, #356).",
    "Fees are up to the U.\u017f. code cap of $60. Fees are up to the U.S. code cap of $70.",
    {"fields": {"long_s_fee": USD, "us_fee": USD}},
    [
        c("a1", "long_s_fee", "60", "USD", q("$60"), (REVIEW, ["QUALIFIED_VALUE"])),
        c("a2", "us_fee", "70", "USD", q("$70"), (REVIEW, ["QUALIFIED_VALUE"])),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- spec 0.10 (#313)
POUND_000 = "Statement of financial position\n\t£000\t£000\nRevenue\t15,961,328\t14,200,105\n"
REVENUE_313 = {"type": "number", "aliases": ["Revenue"], "multiple": True}
vector(
    "64-currency-scale-000",
    "A currency sign directly followed by 000 is a currency scale of 10^3, as £'000 is. A scale "
    "item £000 scales the number as written, and the header is a heading scale. The 000 of a "
    "currency scale is no number token, so £000, £'000 and £\u2019000 are never an amount of zero "
    "(spec 0.10, #313).",
    POUND_000,
    {"fields": {"revenue": REVENUE_313,
                "revenue_gbp": {"type": "number", "unit": "GBP", "aliases": ["Revenue"]}}},
    [
        c("p1", "revenue", "15961328000", None,
          [q("15,961,328"), row("Revenue"), {"role": "scale", "text": "£000"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("p2", "revenue", "15961328000", None, [q("15,961,328"), row("Revenue")],
          (REVIEW, ["PART_MISSING"], ["scale"])),
        # the number as written under a £000 heading misses its scale
        c("p2b", "revenue", "15961328", None, [q("15,961,328"), row("Revenue")],
          (REVIEW, ["PART_MISSING"], ["scale"])),
        # with #315: the £ of the header gives the unit
        c("p5", "revenue_gbp", "15961328000", "GBP",
          [q("15,961,328"), row("Revenue"), {"role": "scale", "text": "£000"},
           {"role": "unit", "text": "£000"}],
          ("admitted", ["VALUE_DERIVED"])),
        # £000 is not an amount of zero
        c("z6", "revenue", "0", None, [q("000")], ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("z12", "revenue", "15961328", None,
          [q("15,961,328"), row("Revenue"), {"role": "scale", "text": "£000"}],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
    ],
)  # fmt: skip

vector(
    "65-currency-scale-000-zero",
    "The 000 of £'000 and £\u2019000 is no number token either, so a value of zero is not in the "
    "evidence there (spec 0.10, #313).",
    "Notes\n\t£'000\t£\u2019000\nFees\t75\t80\n",
    {"fields": {"fees": {"type": "number"}}},
    [
        c("z7a", "fees", "0", None, [q("000", 1)], ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("z7b", "fees", "0", None, [q("000", 2)], ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
    ],
)  # fmt: skip

vector(
    "66-currency-scale-000-signs",
    "$000, €000, ₹000 and US$000 are currency scales of 10^3, and a blank line may stand between "
    "the header and the rows (spec 0.10, #313).",
    "Cash flow\n\t$000\nCapex\t42\n\nNotes\n\t€000\nFees\t75\n\nLedger\n\t₹000\nTaxes\t31\n\n"
    "Segment\n\tUS$000\nSales\t58\n\nBalance sheet\n\t£000\t£000\n\nRevenue\t15,961,328\n",
    {"fields": {"amount": {"type": "number", "multiple": True}}},
    [
        c("p3a", "amount", "42000", None, [q("42"), q("$000", 1, role="scale")],
          ("admitted", ["VALUE_DERIVED"])),
        c("p3b", "amount", "75000", None, [q("75"), q("€000", role="scale")],
          ("admitted", ["VALUE_DERIVED"])),
        c("p3c", "amount", "31000", None, [q("31"), q("₹000", role="scale")],
          ("admitted", ["VALUE_DERIVED"])),
        c("p3d", "amount", "58000", None, [q("58"), q("US$000", role="scale")],
          ("admitted", ["VALUE_DERIVED"])),
        c("p4", "amount", "15961328000", None, [q("15,961,328"), q("£000", 2, role="scale")],
          ("admitted", ["VALUE_DERIVED"])),
    ],
)  # fmt: skip

vector(
    "67-currency-scale-000-strict",
    "The 000 form is strict. A letter or a number after 000, a , or . and then a digit, or a "
    "space after the sign stops it: £000s, £0001, £000,000, £000.5 and £ 000 are no currency "
    "scale, so no heading scale reaches their rows, and a scale item £000s holds no scale. A £000 "
    "header followed by a line with no tab reaches no row (spec 0.10, #313).",
    "Table A\n\t£0001\nRevenue\t15,961,328\n\n"
    "Table B\n\t£000,000\nGrants\t2,345,678\n\n"
    "Table C\n\t£000.5\nFees\t3,456,789\n\n"
    "Table D\n\t£ 000\nRents\t4,567,890\n\n"
    "Table E\n\t£000\nFigures follow.\nTaxes\t5,678,901\n\n"
    "Table F\n\t£000s\nLoans\t6,789,012\n",
    {"fields": {"amount": {"type": "number", "multiple": True}}},
    [
        c("z8", "amount", "6789012000", None, [q("6,789,012"), q("£000s", role="scale")],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        # the number as written: no heading scale reaches it, so no scale is missing
        c("z9", "amount", "15961328", None, [q("15,961,328")]),
        c("z10a", "amount", "2345678", None, [q("2,345,678")]),
        c("z10b", "amount", "3456789", None, [q("3,456,789")]),
        c("z11", "amount", "4567890", None, [q("4,567,890")]),
        c("z13", "amount", "5678901", None, [q("5,678,901")]),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- spec 0.10 (#315)
def revenue(unit: str) -> dict[str, Any]:
    return {"type": "number", "unit": unit, "aliases": ["Revenue"]}


def unit_item(text: str) -> dict[str, Any]:
    return {"role": "unit", "text": text}


def scale_item(text: str) -> dict[str, Any]:
    return {"role": "scale", "text": text}


REV = row("Revenue")
HEADING_UNIT_FIELDS = {
    "fields": {code.lower(): revenue(code) for code in ("USD", "AUD", "CAD", "GBP", "HKD")}
}
DERIVED = ("admitted", ["VALUE_DERIVED"])
UNIT_REVIEW = (REVIEW, ["UNIT_CITATION_INVALID", "VALUE_DERIVED"])
AUD_STATEMENT = (
    "The figures are presented in Australian dollars.\n\t$m\t$m\nRevenue\t5,200\t4,900\n"
)
vector(
    "68-heading-unit-statement",
    "A currency statement ('in', an optional scale word and 'of', and a currency name) on a line "
    "with no tab is a heading unit. It reaches the table rows as a heading scale does, and a "
    "unit item that holds it gives the field's unit there. A lone $ agrees with each dollar "
    "currency, so $m under 'presented in Australian dollars' gives AUD, and a USD field there "
    "goes to review. A unit form next to the value, or a field check that does not pass, makes "
    "the item fail (spec 0.10, #315). AUD has no form in the unit table, so it is at every token. Since spec 0.11, a unit "
    "item that holds its name repeats the unit and passes, as the candidate with no unit "
    "item passes (#423).",
    AUD_STATEMENT,
    HEADING_UNIT_FIELDS,
    [
        c("u2", "aud", "5200000000", "AUD",
          [q("5,200"), REV, scale_item("$m"), unit_item("presented in Australian dollars")],
          DERIVED),
        c("u3", "aud", "5200000000", "AUD", [q("5,200"), REV, scale_item("$m"), unit_item("$m")],
          DERIVED),
        # the statement and the field disagree
        c("u11", "usd", "5200000000", "USD", [q("5,200"), REV, scale_item("$m"), unit_item("$m")],
          UNIT_REVIEW),
        # the field check must pass; needs_verification in spec 0.10, admitted by the name (#423)
        c("u20", "aud", "5200000000", "AUD",
          [q("5,200"), scale_item("$m"), unit_item("presented in Australian dollars")],
          DERIVED),
    ],
)  # fmt: skip

vector(
    "69-heading-unit-reach",
    "A currency statement reaches the rows after it as a heading scale does: across blank lines "
    "before the first line with a tab, and up to the first line with no tab. A line of prose "
    "after it, or the end of a table, stops it, and a line with a tab holds no statement "
    "(spec 0.10, #315). AUD has no form in the unit table, so it is at every token. Since spec 0.11, a unit "
    "item that holds its name repeats the unit and passes, as the candidate with no unit "
    "item passes (#423).",
    "Income statement (in millions of Canadian dollars)\n\t2025\t2024\nRevenue\t5,200\t4,900\n\n"
    "The figures are presented in Australian dollars.\n\n\t$m\t$m\nRevenue\t6,300\t5,800\n\n"
    "Amounts are presented in Australian dollars.\nThe notes form part of these statements.\n"
    "\t$m\nRevenue\t7,400\n\n"
    "(in Australian dollars)\n\t$m\nCash\t1,100\nThe table ends here.\n\t$m\nRevenue\t8,500\n\n"
    "Revenue (in Australian dollars)\t9,600\t9,100\n",
    {"fields": {"cad": {**revenue("CAD"), "multiple": True},
                "aud": {**revenue("AUD"), "multiple": True}}},
    [
        c("u1", "cad", "5200000000", "CAD",
          [q("5,200"), REV, q("in millions", role="scale"),
           unit_item("in millions of Canadian dollars")],
          DERIVED),
        # blank lines between the statement and the table
        c("u8", "aud", "6300000000", "AUD",
          [q("6,300"), q("Revenue", 2, role="field"), q("$m", 2, role="scale"),
           q("presented in Australian dollars", 1, role="unit")],
          DERIVED),
        # a line of prose stands between the statement and the table
        c("u15", "aud", "7400000000", "AUD",
          [q("7,400"), q("Revenue", 3, role="field"), q("$m", 3, role="scale"),
           q("presented in Australian dollars", 2, role="unit")],
          DERIVED),  # needs_verification in spec 0.10 (#423)
        # the value is in the second table
        c("u16", "aud", "8500000000", "AUD",
          [q("8,500"), q("Revenue", 4, role="field"), q("$m", 5, role="scale"),
           q("in Australian dollars", 3, role="unit")],
          DERIVED),  # needs_verification in spec 0.10 (#423)
        # the statement is on the value's own line, which holds a tab
        c("u17", "aud", "9600", "AUD",
          [q("9,600"), q("Revenue", 5, role="field"), q("in Australian dollars", 4, role="unit")],
          ADMIT),  # needs_verification in spec 0.10 (#423)
    ],
)  # fmt: skip

vector(
    "70-heading-unit-header",
    "A currency scale is also a currency header. Its form is the sign with the letters directly "
    "before it. £m gives GBP, US$000 and $m give USD by their prefixes in the unit table, and $m "
    "alone never gives CAD. HK$ is not in the unit table, so HK$'000 is unknown: it gives no "
    "unit, and its $ is never read as a lone $. A heading unit acts only through a unit item "
    "(spec 0.10, #315).",
    "Group\n\t£m\t£m\nRevenue\t5,200\t4,900\n\n"
    "Segment\n\tUS$000\tUS$000\nRevenue\t6,300\t5,800\n\n"
    "Parent\n\t$m\t$m\nRevenue\t7,400\t6,900\n\n"
    "Branch\n\tHK$'000\nRevenue\t8,500\n\n"
    "(in Hong Kong dollars)\n\tHK$'000\nRevenue\t9,600\n",
    {"fields": {code.lower(): {**revenue(code), "multiple": True}
                for code in ("USD", "CAD", "GBP", "HKD")}},
    [
        c("u4", "gbp", "5200000000", "GBP", [q("5,200"), REV, scale_item("£m"), unit_item("£m")],
          DERIVED),
        c("u21", "gbp", "5200000000", "GBP", [q("5,200"), REV, scale_item("£m")],
          (REVIEW, ["PART_MISSING", "VALUE_DERIVED"], ["unit"])),
        c("u5", "usd", "6300000", "USD",
          [q("6,300"), q("Revenue", 2, role="field"), scale_item("US$000"), unit_item("US$000")],
          DERIVED),
        c("u6", "usd", "7400000000", "USD",
          [q("7,400"), q("Revenue", 3, role="field"), scale_item("$m"), unit_item("$m")],
          DERIVED),
        # the sign alone does not settle a currency that shares it
        c("u10", "cad", "7400000000", "CAD",
          [q("7,400"), q("Revenue", 3, role="field"), scale_item("$m"), unit_item("$m")],
          UNIT_REVIEW),
        c("u14", "usd", "8500000", "USD",
          [q("8,500"), q("Revenue", 4, role="field"), q("HK$'000", 1, role="scale"),
           q("HK$'000", 1, role="unit")],
          UNIT_REVIEW),
        c("u7", "hkd", "9600000", "HKD",
          [q("9,600"), q("Revenue", 5, role="field"), q("HK$'000", 2, role="scale"),
           q("HK$'000", 2, role="unit")],
          DERIVED),
    ],
)  # fmt: skip

vector(
    "71-heading-unit-disagree",
    "When the heading units that reach a value do not agree on the field's unit, the unit item "
    "fails and the value goes to review. groundgate never chooses between them: two statements "
    "of two currencies, or a statement of another currency over £m (spec 0.10, #315). AUD has "
    "no form in the unit table, so it is at every token, also next to a £. Since spec 0.11, a "
    "unit item that holds its name repeats the unit and passes there, as the candidate with no "
    "unit item passes (#423).",
    "Group figures in Australian dollars, parent figures in New Zealand dollars\n\t$m\n"
    "Revenue\t5,200\n\n"
    "(in thousands of US dollars)\n\t£m\nRevenue\t6,300\n\n"
    "(in millions of dollars)\n\t$m\nRevenue\t7,400\n\n"
    "The figures are presented in Australian dollars.\n\t$m\t$m\nRevenue\t£8,500\t£7,900\n",
    {"fields": {code.lower(): {**revenue(code), "multiple": True}
                for code in ("AUD", "CAD", "GBP")}},
    [
        c("u12", "aud", "5200000000", "AUD",
          [q("5,200"), REV, q("$m", 1, role="scale"), q("in Australian dollars", role="unit")],
          UNIT_REVIEW),
        c("u13", "gbp", "6300000000", "GBP",
          [q("6,300"), q("Revenue", 2, role="field"), q("£m", role="scale"),
           q("£m", role="unit")],
          UNIT_REVIEW),
        # "dollars" alone names no currency
        c("u18", "cad", "7400000000", "CAD",
          [q("7,400"), q("Revenue", 3, role="field"), q("$m", 2, role="scale"),
           q("in millions of dollars", role="unit")],
          UNIT_REVIEW),
        # a unit form next to the value; needs_verification in spec 0.10 (#423)
        c("u19", "aud", "8500000000", "AUD",
          [q("8,500"), q("Revenue", 4, role="field"), q("$m", 4, role="scale"),
           q("presented in Australian dollars", role="unit")],
          DERIVED),  # needs_verification in spec 0.10 (#423)
    ],
)  # fmt: skip

vector(
    "72-heading-unit-schema-prefix",
    "When the schema gives CAD the prefix $, a lone $ in a header settles CAD: the app says what "
    "$ means in its documents (spec 0.10, #315).",
    "\t$m\t$m\nRevenue\t5,200\t4,900\n",
    {"fields": {"cad": revenue("CAD")}, "units": {"CAD": {"prefix": ["$"], "suffix": []}}},
    [
        c("u9", "cad", "5200000000", "CAD", [q("5,200"), REV, scale_item("$m"), unit_item("$m")],
          DERIVED),
    ],
)  # fmt: skip


vector(
    "73-heading-unit-one-line",
    "A currency statement lies on one line, which holds no tab. A statement that runs onto a "
    "line with a tab is none, so it gives no unit (spec 0.10, #315). AUD has no form in the unit table, so it is at every token. Since spec 0.11, a unit "
    "item that holds its name repeats the unit and passes, as the candidate with no unit "
    "item passes (#423).",
    "Figures in\nAustralian dollars\t2025\t2024\nRevenue\t5,200\t4,900\n",
    {"fields": {"aud": revenue("AUD")}},
    [
        c("u22", "aud", "5200", "AUD",
          [q("5,200"), REV, q("in\nAustralian dollars", role="unit")],
          ADMIT),  # needs_verification in spec 0.10 (#423)
    ],
)  # fmt: skip


# ---------------------------------------------------------------- spec 0.10 (#321, #284)
# Relations across fields (SPEC §2.3, §3.4). Every difference and allowance below is worked out by
# hand: the difference is the total minus each part times its factor, and the allowance is the
# tolerance plus half of the place of each value, times |factor| for a part.
YEARS3 = ["2025", "2024", "2023"]
BALANCE = {
    "id": "balance",
    "total": "assets",
    "parts": [{"field": "liabilities"}, {"field": "equity"}],
}
vector(
    "80-relation-keyed",
    "A relation is checked once for each key that all of its fields list. In 2025 the total "
    "assets equal the liabilities plus the equity, so the relation holds and admits nothing more. "
    "In 2024 the equity candidate took the cash figure, a right number for the wrong field: the "
    "relation fails by 50, and each of its three values goes to review. 2023 is a key of the "
    "assets only, so no relation is checked there (spec 0.10, #321).",
    "In 2025, total assets were $1,500, total liabilities were $900 and total equity was $600. "
    "In 2024, total assets were $1,400, total liabilities were $900, total equity was $500 and "
    "cash was $450. In 2023, total assets were $1,300.",
    {
        "fields": {
            "assets": {"type": "integer", "unit": "USD", "keys": YEARS3},
            "liabilities": {"type": "integer", "unit": "USD", "keys": YEARS3[:2]},
            "equity": {"type": "integer", "unit": "USD", "keys": YEARS3[:2]},
        },
        "relations": [BALANCE],
    },
    [
        c("a25", "assets", 1500, "USD", [q("$1,500")], key="2025"),
        c("l25", "liabilities", 900, "USD", [q("$900", 1)], key="2025"),
        c("e25", "equity", 600, "USD", [q("$600")], key="2025"),
        c("a24", "assets", 1400, "USD", [q("$1,400")], (REVIEW, ["RELATION_FAILED"]), key="2024"),
        c("l24", "liabilities", 900, "USD", [q("$900", 2)], (REVIEW, ["RELATION_FAILED"]),
          key="2024"),
        c("e24", "equity", 450, "USD", [q("$450")], (REVIEW, ["RELATION_FAILED"]), key="2024"),
        c("a23", "assets", 1300, "USD", [q("$1,300")], key="2023"),
    ],
    relations=[("balance", "2024", False, "50", "1.5"), ("balance", "2025", True, "0", "1.5")],
)  # fmt: skip

MILLIONS = {"role": "scale", "text": "(in millions"}
vector(
    "81-relation-scale",
    "The place of a value is one unit of its last written digit, times the scale that the value "
    "takes: a scale item, or a missing scale under a heading. So values in thousands may differ "
    "by half a thousand each: 10,001 against 6,000 plus 4,000 holds, with an allowance of 1500. "
    "In millions, 12 against 7 plus 3 fails by 2000000, more than its allowance of 1500000. A "
    "value with a missing part still counts (spec 0.10, #321, #284).",
    "Balance sheet (in thousands)\n\nTotal assets\t$10,001\nTotal liabilities\t$6,000\n"
    "Total equity\t$4,000\n\nDebt (in millions)\n\nTotal debt\t$12\nBank loans\t$7\nBonds\t$3\n",
    {
        "fields": {
            "assets": USD, "liabilities": USD, "equity": USD,
            "debt": USD, "loans": USD, "bonds": USD,
        },
        "relations": [
            BALANCE,
            {"id": "debt", "total": "debt", "parts": [{"field": "loans"}, {"field": "bonds"}]},
        ],
    },
    [
        c("s1", "assets", 10001000, "USD", [q("$10,001"), THOUSANDS],
          ("admitted", ["VALUE_DERIVED"])),
        c("s2", "liabilities", 6000000, "USD", [q("$6,000")], (REVIEW, ["PART_MISSING"], ["scale"])),
        c("s3", "equity", 4000000, "USD", [q("$4,000"), THOUSANDS], ("admitted", ["VALUE_DERIVED"])),
        c("s4", "debt", 12000000, "USD", [q("$12"), MILLIONS],
          (REVIEW, ["RELATION_FAILED", "VALUE_DERIVED"])),
        c("s5", "loans", 7000000, "USD", [q("$7"), MILLIONS],
          (REVIEW, ["RELATION_FAILED", "VALUE_DERIVED"])),
        c("s6", "bonds", 3000000, "USD", [q("$3"), MILLIONS],
          (REVIEW, ["RELATION_FAILED", "VALUE_DERIVED"])),
    ],
    relations=[("balance", None, True, "1000", "1500"),
               ("debt", None, False, "2000000", "1500000")],
)  # fmt: skip

vector(
    "82-relation-factor",
    "A factor changes the unit of a part (mg to g, 0.001) or subtracts it (-1), and also scales "
    "the part's place in the allowance. A tolerance adds to the allowance in the unit of the "
    "total. The net pay is 100 below gross pay minus tax: the relation with a tolerance of 100 "
    "holds, the one without it fails, and one failing relation is enough for the flag. A factor "
    "reads as a bound does, so 1,000 is 1000 (spec 0.10, #321, #284).",
    "Each tablet weighs 1.2 g. It holds 950 mg of drug and 250 mg of filler. "
    "Gross pay was $5,000, tax was $1,200 and net pay was $3,700.",
    {
        "fields": {
            "tablet": {"type": "number", "unit": "g"},
            "drug": {"type": "integer", "unit": "mg"},
            "filler": {"type": "integer", "unit": "mg"},
            "gross": USD, "tax": USD, "net": USD,
        },
        "relations": [
            {"id": "weight", "total": "tablet",
             "parts": [{"field": "drug", "factor": "0.001"}, {"field": "filler", "factor": "0.001"}]},
            {"id": "net", "total": "net",
             "parts": [{"field": "gross"}, {"field": "tax", "factor": "-1"}], "tolerance": "100"},
            {"id": "net_strict", "total": "net",
             "parts": [{"field": "gross"}, {"field": "tax", "factor": -1}]},
            # 950 = 1.2 * 1000 - 250; allowance 1/2 + 1000 * 0.1/2 + 1/2
            {"id": "weight_mg", "total": "drug",
             "parts": [{"field": "tablet", "factor": "1,000"}, {"field": "filler", "factor": "-1"}]},
        ],
    },
    [
        c("f1", "tablet", "1.2", "g", [q("1.2 g")]),
        c("f2", "drug", 950, "mg", [q("950 mg")]),
        c("f3", "filler", 250, "mg", [q("250 mg")]),
        c("f4", "gross", 5000, "USD", [q("$5,000")], (REVIEW, ["RELATION_FAILED"])),
        c("f5", "tax", 1200, "USD", [q("$1,200")], (REVIEW, ["RELATION_FAILED"])),
        c("f6", "net", 3700, "USD", [q("$3,700")], (REVIEW, ["RELATION_FAILED"])),
    ],
    relations=[("net", None, True, "-100", "101.5"), ("net_strict", None, False, "-100", "1.5"),
               ("weight", None, True, "0", "0.051"), ("weight_mg", None, True, "0", "51")],
)  # fmt: skip

vector(
    "83-relation-not-applied",
    "A relation applies only when each of its fields has values that passed, with one canonical "
    "value. A rejected sales value stops the gross relation, and two profit values stop the "
    "profit relation: no value gets RELATION_FAILED, and the receipt lists no result "
    "(spec 0.10, #321).",
    "Sales were $600 and fees were $300, so revenue was $900. Costs were $500. Profit was $400. "
    "The draft said profit was $300.",
    {
        "fields": {"sales": USD, "fees": USD, "revenue": USD, "costs": USD, "profit": USD},
        "relations": [
            {"id": "gross", "total": "revenue", "parts": [{"field": "sales"}, {"field": "fees"}]},
            {"id": "profit", "total": "profit",
             "parts": [{"field": "revenue"}, {"field": "costs", "factor": "-1"}]},
        ],
    },
    [
        c("n1", "sales", 700, "USD", [q("$600")], ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("n2", "fees", 300, "USD", [q("$300", 1)]),
        c("n3", "revenue", 900, "USD", [q("$900")]),
        c("n4", "costs", 500, "USD", [q("$500")]),
        c("n5", "profit", 400, "USD", [q("$400")], (REVIEW, ["CONFLICTING_CANDIDATES"])),
        c("n6", "profit", 300, "USD", [q("$300", 2)], (REVIEW, ["CONFLICTING_CANDIDATES"])),
    ],
    relations=[],
)  # fmt: skip

PERCENT = {"type": "number", "unit": "%"}
vector(
    "84-relation-places",
    "The place of a token comes from its written digits, not from the canonical value: 4.00% "
    "has the place 0.01. Two values of one field that are equal take the smaller place, 0.001 "
    "from 7.250%. A knowledge item has the place of the canonical value, 0.1 for 3.3. So the "
    "allowance is 0.0005 + 0.005 + 0.05 = 0.0555 (spec 0.10, #321).",
    "The fund's total return was 7.25%. The audited total return was 7.250%. "
    "The income return was 4.00%.",
    {
        "fields": {"total_return": PERCENT, "income": PERCENT, "growth": PERCENT},
        "relations": [{"id": "returns", "total": "total_return",
                       "parts": [{"field": "income"}, {"field": "growth"}]}],
    },
    [
        c("t1", "total_return", "7.25", "%", [q("7.25%")]),
        c("t2", "total_return", "7.25", "%", [q("7.250%")]),
        c("i1", "income", "4", "%", [q("4.00%")]),
        c("g1", "growth", "3.3", "%", [know("The growth return was 3.3%.")],
          ("admitted", ["ADMITTED_BY_POLICY"])),
    ],
    {"sources": {"knowledge": "admit"}},
    relations=[("returns", None, True, "-0.05", "0.0555")],
)  # fmt: skip

# ---------------------------------------------------------------- the relation digit limit (spec 0.12, #582)
vector(
    "136-relation-digit-limit",
    "A factor of 1,000,000 digits is valid. Times a part of 20, it gives a difference with "
    "1,000,001 digits before the decimal point, past the digit limit. So the relation fails, "
    "each of its values goes to review, and the receipt gives no difference and no allowance. "
    "admit raises no error (spec 0.12, #582).",
    "Total 5 USD. Part 20 USD.",
    {
        "fields": {"total": USD, "part": USD},
        "relations": [
            # 5 - 20 * 10^999999 has 1,000,001 digits before the decimal point
            {"id": "big", "total": "total",
             "parts": [{"field": "part", "factor": "1" + "0" * 999_999}]},
        ],
    },
    [
        c("rd1", "total", 5, "USD", [q("Total 5 USD")], (REVIEW, ["RELATION_FAILED"])),
        c("rd2", "part", 20, "USD", [q("Part 20 USD")], (REVIEW, ["RELATION_FAILED"])),
    ],
    relations=[("big", None, False, None, None)],
)  # fmt: skip

TWO_USD = {"a": USD, "b": USD, "c": USD}
INVALID.extend(
    [
        {
            "name": f"schema-relation-{name}",
            "description": f"A relation is invalid: {why} (SPEC §2.3, spec 0.10, #321).",
            "document": "A is $3, B is $1 and C is $2.",
            "schema": {"fields": fields or TWO_USD, "relations": relations},
            "policy": None,
        }
        for name, why, fields, relations in [
            ("not-list", "relations must be a list", None,
             {"id": "r", "total": "a", "parts": [{"field": "b"}]}),
            ("not-object", "a relation must be an object", None, ["a = b + c"]),
            ("unknown-member", "a relation has only id, total, parts and tolerance", None,
             [{"id": "r", "total": "a", "parts": [{"field": "b"}], "op": "sum"}]),
            ("blank-id", "the id must be a non-blank string", None,
             [{"id": " ", "total": "a", "parts": [{"field": "b"}]}]),
            ("duplicate-id", "two relations have one id", None,
             [{"id": "r", "total": "a", "parts": [{"field": "b"}]},
              {"id": "r", "total": "a", "parts": [{"field": "c"}]}]),
            ("unknown-field", "the total names no field of the schema", None,
             [{"id": "r", "total": "d", "parts": [{"field": "b"}]}]),
            ("unknown-part", "a part names no field of the schema", None,
             [{"id": "r", "total": "a", "parts": [{"field": "d"}]}]),
            ("empty-parts", "parts must be a non-empty list", None,
             [{"id": "r", "total": "a", "parts": []}]),
            ("part-not-object", "a part must be an object with field and factor", None,
             [{"id": "r", "total": "a", "parts": ["b"]}]),
            ("part-unknown-member", "a part has only field and factor", None,
             [{"id": "r", "total": "a", "parts": [{"field": "b", "sign": "-"}]}]),
            ("zero-factor", "a factor must not be zero", None,
             [{"id": "r", "total": "a", "parts": [{"field": "b", "factor": "0"}]}]),
            ("bad-factor", "a factor must be a decimal", None,
             [{"id": "r", "total": "a", "parts": [{"field": "b", "factor": "1/1000"}]}]),
            ("negative-tolerance", "a tolerance must not be negative", None,
             [{"id": "r", "total": "a", "parts": [{"field": "b"}], "tolerance": "-1"}]),
            ("string-field", "a field of a relation must not be a string field",
             {**TWO_USD, "b": {"type": "string"}},
             [{"id": "r", "total": "a", "parts": [{"field": "b"}]}]),
            ("multiple-field", "a field of a relation must not be multiple",
             {**TWO_USD, "b": {**USD, "multiple": True}},
             [{"id": "r", "total": "a", "parts": [{"field": "b"}]}]),
            ("total-is-part", "the total must not also be a part", None,
             [{"id": "r", "total": "a", "parts": [{"field": "b"}, {"field": "a"}]}]),
            ("part-twice", "two parts must not name one field", None,
             [{"id": "r", "total": "a", "parts": [{"field": "b"}, {"field": "b"}]}]),
            ("unit-without-factor", "a part in another unit needs a factor",
             {**TWO_USD, "b": {"type": "integer", "unit": "EUR"}},
             [{"id": "r", "total": "a", "parts": [{"field": "b"}]}]),
            ("no-unit-without-factor", "a part without a unit under a total with one needs a factor",
             {**TWO_USD, "b": {"type": "integer"}},
             [{"id": "r", "total": "a", "parts": [{"field": "b"}]}]),
            ("mixed-keys", "either every field of a relation has keys, or none has",
             {**TWO_USD, "a": {**USD, "keys": ["2025"]}},
             [{"id": "r", "total": "a", "parts": [{"field": "b"}]}]),
        ]
    ]
)  # fmt: skip

INVALID.extend(
    [
        {
            "name": f"schema-relation-{name}",
            "description": f"A relation is invalid: {why} (SPEC §2.3, spec 0.12, #582).",
            "document": "A is $3, B is $1 and C is $2.",
            "schema": {"fields": TWO_USD, "relations": relations},
            "policy": None,
        }
        for name, why, relations in [
            ("factor-digits", "a factor has at most 1,000,000 digits before the decimal point",
             [{"id": "r", "total": "a", "parts": [{"field": "b", "factor": "1" + "0" * 1_000_000}]}]),
            ("tolerance-digits", "a tolerance has at most 1,000,000 digits before the decimal point",
             [{"id": "r", "total": "a", "parts": [{"field": "b"}], "tolerance": "9" * 1_000_001}]),
        ]
    ]
)  # fmt: skip


# ---------------------------------------------------------------- vocabulary packs (#334)
def pack(pid: str = "words-x-test", version: str = "1.0.0", **lists: Any) -> dict[str, Any]:
    """An app's own vocabulary pack in format 1 (SPEC §4.8)."""
    return {"groundgate_pack": 1, "type": "vocabulary", "id": pid, "version": version, **lists}


def uses(*packs: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """A schema that names each pack by id and version."""
    return {
        "packs": [{"id": p["id"], "version": p["version"]} for p in packs],
        "fields": fields,
    }


NULLS = pack(null_literals=["unknown"])
LAC = pack(scale={"words": {"lac": 5}})
UPWARDS = pack(qualifiers={"before": {"gt": ["upwards of"]}})

vector(
    "85-pack-null-literal",
    "A pack adds a null literal. A string value that is the literal is rejected before evidence "
    "is read, as the base literals are (spec 0.10, #334).",
    "Status: unknown. Plan: pending.",
    uses(NULLS, status={"type": "string"}, plan={"type": "string"}),
    [
        c("p1", "status", "unknown", None, q("unknown"), ("rejected", ["NULL_STRING_LITERAL"])),
        c("p2", "status", " Unknown ", None, q("unknown"), ("rejected", ["NULL_STRING_LITERAL"])),
        c("p3", "plan", "pending", None, q("pending")),
    ],
    packs=[NULLS],
)
vector(
    "86-pack-scale-word",
    "A pack adds a scale word with its power of ten. The value before it gets SCALE_WORD, as "
    "before a base scale word (spec 0.10, #334).",
    "The grant is 5 lac. The levy is 7 lakh. The fee is 9 sites.",
    uses(LAC, grant={"type": "integer"}, levy={"type": "integer"}, fee={"type": "integer"}),
    [
        c("p4", "grant", "5", None, q("5 lac"), ("needs_verification", ["SCALE_WORD"])),
        c("p5", "levy", "7", None, q("7 lakh"), ("needs_verification", ["SCALE_WORD"])),
        c("p6", "fee", "9", None, q("9 sites")),
    ],
    packs=[LAC],
)
vector(
    "87-pack-qualifier",
    "A pack adds a qualifier phrase for a comparator. A value after it gets QUALIFIED_VALUE, as "
    "after a base qualifier (spec 0.10, #334).",
    "Upwards of 20 sites joined. Then 5 sites closed.",
    uses(UPWARDS, joined={"type": "integer"}, closed={"type": "integer"}),
    [
        c("p7", "joined", "20", None, q("20"), ("needs_verification", ["QUALIFIED_VALUE"])),
        c("p8", "closed", "5", None, q("5")),
    ],
    packs=[UPWARDS],
)


def bad_pack(name: str, description: str, *packs: dict[str, Any], schema: Any = None) -> None:
    """An invalid packet: the packs or the schema's packs break a loader check (SPEC §4.8)."""
    INVALID.append(
        {
            "name": name,
            "description": description,
            "document": "The fee is 5 dollars.",
            "schema": uses(*packs, fee={"type": "integer"}) if schema is None else schema,
            "policy": None,
            "packs": list(packs),
        }
    )


bad_pack("pack-l1-unknown-member", "L1: a member that the format does not list.", pack(window=80))
bad_pack("pack-l1-format", "L1: a pack format other than 1.", {**pack(), "groundgate_pack": 2})
bad_pack("pack-l1-type", "L1: a type other than vocabulary or kind.", {**pack(), "type": "words"})
bad_pack(
    "pack-l2-float",
    "L2: a power of ten that is not an integer.",
    pack(scale={"words": {"lac": 5.0}}),
)
bad_pack(
    "pack-l2-bool", "L2: a boolean where a power of ten goes.", pack(scale={"words": {"lac": True}})
)
bad_pack("pack-l3-blank", "L3: a blank word.", pack(per_units=[" "]))
bad_pack(
    "pack-l3-line-break", "L3: a word that holds a line break.", pack(per_units=["square\nfoot"])
)
bad_pack("pack-l3-not-nfc", "L3: a word that is not NFC.", pack(per_units=["café"]))
bad_pack("pack-l3-long", "L3: a word of more than 64 code points.", pack(per_units=["x" * 65]))
bad_pack(
    "pack-l4-list",
    "L4: a list of more than 2,000 entries.",
    pack(per_units=[f"u{i}" for i in range(2001)]),
)
bad_pack(
    "pack-l4-depth", "L4: a JSON nesting depth of more than 8.", pack(status=[[[[[[[[["x"]]]]]]]]])
)
bad_pack(
    "pack-l5-negation",
    "L5: a pack adds to the negations of a qualifier, a list that only the base pack gives.",
    pack(qualifiers={"negations": ["hardly"]}),
)
bad_pack(
    "pack-l5-change-word",
    "L5: a pack adds to the change words, a list that only the base pack gives.",
    pack(changes={"words": ["shift"]}),
)
bad_pack(
    "pack-l6-two-powers",
    "L6: a scale word with a power other than its power in the base.",
    pack(scale={"words": {"million": 9}}),
)
bad_pack(
    "pack-l6-power",
    "L6: a power of ten other than 3, 5, 6, 7, 9 or 12.",
    pack(scale={"words": {"lac": 4}}),
)
bad_pack(
    "pack-l6-holds-base",
    "L6: a qualifier phrase that holds a base phrase of another "
    'comparator: "less than or equal to" as le holds "less than" (lt).',
    pack(qualifiers={"before": {"le": ["less than or equal to"]}}),
)
bad_pack(
    "pack-l6-held-by-base",
    "L6: a qualifier phrase that a base phrase of another "
    'comparator holds: "more" as lt is in "more than" (gt).',
    pack(qualifiers={"before": {"lt": ["more"]}}),
)
bad_pack(
    "pack-l6-two-comparators",
    "L6: a word in two comparator lists.",
    pack(qualifiers={"before": {"lt": ["about"]}}),
)
bad_pack(
    "pack-l6-unit-two-codes",
    "L6: a unit form under two unit codes.",
    pack(units={"EUR": {"prefixes": ["$"]}}),
)
bad_pack(
    "pack-l6-suffix-unit",
    "L6: a scale suffix that is also a unit suffix.",
    pack(scale={"suffixes": {"mg": 6}}),
)
bad_pack(
    "pack-l6-two-packs",
    "L6: two packs give one scale word two powers.",
    pack("lac-x-five", scale={"words": {"lac": 5}}),
    pack("lac-x-seven", scale={"words": {"lac": 7}}),
)
bad_pack("pack-l7-built-in-id", "L7: a given pack with the id of a built-in pack.", pack("en"))
bad_pack("pack-l7-no-app-name", "L7: an app's own pack with no -x- name.", pack("words"))
bad_pack("pack-l7-version", "L7: a version that is not MAJOR.MINOR.PATCH.", pack(version="1.0"))
bad_pack(
    "pack-l7-two-versions",
    "L7: one id with two versions in one packet.",
    pack(version="1.0.0"),
    pack(version="1.1.0"),
)
bad_pack(
    "pack-l7-two-digests",
    "L7: two copies of one id and version with different digests.",
    pack(per_units=["acre"]),
    pack(per_units=["hectare"]),
)
bad_pack(
    "pack-l8-measured",
    "L8: a measured status row in a pack that is not built in.",
    pack(
        status=[
            {
                "kind": "us-10k",
                "field": "revenue",
                "code": "SCALE_WORD",
                "status": "measured",
                "documents": 60,
                "bound": "0.0487",
                "limit": "0.05",
                "results": "bench/example/results.json",
            }
        ]
    ),
)
bad_pack("pack-l8-row", "L8: a malformed status row.", pack(status=[{"status": "draft"}]))
bad_pack(
    "pack-l12-text", "L12: a member that holds document text.", pack(text="The fee is 5 dollars.")
)
bad_pack(
    "pack-schema-not-given",
    "The schema names a pack that is neither built in nor given.",
    schema=uses(pack("other-x-test"), fee={"type": "integer"}),
)
bad_pack(
    "pack-schema-not-named",
    "A given pack that the schema does not name.",
    pack(),
    schema={"fields": {"fee": {"type": "integer"}}},
)
bad_pack(
    "pack-schema-base",
    "The schema names the base pack, which always applies.",
    schema={"packs": [{"id": "en", "version": "1.0.0"}], "fields": {"fee": {"type": "integer"}}},
)
bad_pack(
    "pack-schema-pin",
    "A pinned sha256 that differs from the digest of the given pack.",
    pack(),
    schema={
        "packs": [{"id": "words-x-test", "version": "1.0.0", "sha256": "sha256:" + "0" * 64}],
        "fields": {"fee": {"type": "integer"}},
    },
)
bad_pack("pack-schema-entry", "A schema packs entry with an unknown member.",
         pack(), schema={"packs": [{"id": "words-x-test", "version": "1.0.0", "url": "x"}],
                         "fields": {"fee": {"type": "integer"}}})  # fmt: skip


# ---------------------------------------------------------------- kind packs (#335)
def kind(pid: str = "filings-x-test", version: str = "1.0.0", **members: Any) -> dict[str, Any]:
    """An app's own kind pack in format 1 (SPEC §4.9)."""
    return {"groundgate_pack": 1, "type": "kind", "id": pid, "version": version, **members}


SALES = {"type": "integer", "unit": "USD", "aliases": ["net sales", "revenue"]}
FILINGS = kind(fields={"net_sales": SALES})
TEMPLATE = {"template": "filings-x-test/net_sales"}
SALES_DOC = "Net sales were $5,200 in 2025. The fee was $90."

vector(
    "88-kind-template",
    "A field takes a template of a kind pack. The template fills the type, the unit and the "
    "aliases, and the field adds multiple. A field item that holds an alias of the template "
    "passes, and a field item that holds another word fails (spec 0.10, #335).",
    SALES_DOC,
    uses(FILINGS, sales={**TEMPLATE, "multiple": True}),
    [
        c("t1", "sales", "5200", "USD", [q("$5,200"), row("Net sales")]),
        c("t2", "sales", "90", "USD", [q("$90"), row("fee")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
    ],
    packs=[FILINGS],
)  # fmt: skip
vector(
    "89-kind-schema-wins",
    "A member that the field gives wins over the template, also aliases: the template does not "
    "add its aliases to the field's. A type that is equal to the template's is no conflict "
    "(spec 0.10, #335).",
    SALES_DOC,
    uses(FILINGS, fee={**TEMPLATE, "type": "integer", "aliases": ["fee"], "multiple": True}),
    [
        c("w1", "fee", "90", "USD", [q("$90"), row("fee")]),
        c("w2", "fee", "5200", "USD", [q("$5,200"), row("Net sales")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
    ],
    packs=[FILINGS],
)  # fmt: skip
GRANTS = kind(
    "grants-x-test",
    needs=[{"id": "words-x-test", "version": "1.0.0"}],
    fields={"grant": {"type": "integer"}},
)
vector(
    "90-kind-needs",
    "A kind pack names a vocabulary pack in needs. The schema names only the kind pack, and the "
    "packet gives both. The words of the needed pack apply, so the value before its scale word "
    "gets SCALE_WORD (spec 0.10, #335).",
    "The grant is 5 lac. The fee is 9 sites.",
    {"packs": [{"id": "grants-x-test", "version": "1.0.0"}],
     "fields": {"grant": {"template": "grants-x-test/grant"}, "fee": {"type": "integer"}}},
    [
        c("n1", "grant", "5", None, q("5 lac"), ("needs_verification", ["SCALE_WORD"])),
        c("n2", "fee", "9", None, q("9 sites")),
    ],
    packs=[GRANTS, LAC],
)  # fmt: skip

UNTYPED = kind("untyped-x-test", fields={"amount": {"unit": "USD"}})
vector(
    "91-kind-template-no-type",
    "A template with no type has no defaults of its own. The field fills them after it takes the "
    "template: the field that gives integer is an integer field, and the field that gives no "
    "type is a number field (spec 0.10, #335).",
    SALES_DOC,
    {"packs": [{"id": "untyped-x-test", "version": "1.0.0"}],
     "fields": {"fee": {"template": "untyped-x-test/amount", "type": "integer"},
                "sales": {"template": "untyped-x-test/amount"}}},
    [
        c("u1", "fee", "90", "USD", q("$90")),
        c("u2", "sales", "5200", "USD", q("$5,200")),
    ],
    packs=[UNTYPED],
)  # fmt: skip


def bad_kind(
    name: str, description: str, *packs: dict[str, Any], fields: Any = None, schema: Any = None
) -> None:
    """An invalid packet with a kind pack: the schema names the first pack, and its field fee
    takes the template filings-x-test/net_sales unless ``fields`` says otherwise."""
    fee = {"fee": TEMPLATE} if fields is None else fields
    bad_pack(name, description, *packs, schema=uses(packs[0], **fee) if schema is None else schema)


# fmt: off
bad_kind("pack-l1-kind-word", "L1: a kind pack holds no reading words.",
         kind(fields={"net_sales": SALES}, per_units=["acre"]))
bad_kind("pack-l1-kind-relations", "L1: relations in a kind pack, which #321 adds later.",
         kind(fields={"net_sales": SALES}, relations=[]))
bad_kind("pack-l4-templates", "L4: more than 200 field templates.",
         kind(fields={"net_sales": SALES, **{f"f{i}": {} for i in range(200)}}))
bad_kind("pack-l9-template-member", "L9: a template member other than the five of the format.",
         kind(fields={"net_sales": {**SALES, "keys": ["2025"]}}))
bad_kind("pack-l9-template-form", "L9: a template that fails the rules of a field.",
         kind(fields={"net_sales": {**SALES, "type": "date"}}))
bad_kind("pack-l9-needs-kind", "L9: a needs entry that names a kind pack.",
         kind(needs=[{"id": "other-x-test", "version": "1.0.0"}], fields={"net_sales": SALES}),
         kind("other-x-test"))
bad_kind("pack-l9-needs-missing", "L9: a needs entry that names a pack that is not given.",
         kind(needs=[{"id": "words-x-test", "version": "1.0.0"}], fields={"net_sales": SALES}))
bad_kind("pack-l9-needs-base", "L9: a needs entry that names the base pack.",
         kind(needs=[{"id": "en", "version": "1.0.0"}], fields={"net_sales": SALES}))
bad_kind("pack-l7-needs-version",
         "L7: the schema names a pack in one version, and a kind pack needs it in another.",
         kind(needs=[{"id": "words-x-test", "version": "1.0.0"}], fields={"net_sales": SALES}),
         pack(version="1.1.0"),
         schema={"packs": [{"id": "filings-x-test", "version": "1.0.0"},
                           {"id": "words-x-test", "version": "1.1.0"}],
                 "fields": {"fee": TEMPLATE}})
bad_kind("pack-l10-no-pack", "L10: a template whose pack is not in the schema's packs.",
         pack(), fields={"fee": TEMPLATE})
bad_kind("pack-l10-no-field", "L10: a template whose field is not in its pack.",
         FILINGS, fields={"fee": {"template": "filings-x-test/revenue"}})
bad_kind("pack-l10-form", "L10: a template that is not a pack id and a field name.",
         FILINGS, fields={"fee": {"template": "net_sales"}})
bad_kind("pack-l10-vocabulary", "L10: a template that names a vocabulary pack.",
         pack(), fields={"fee": {"template": "words-x-test/net_sales"}})
bad_kind("pack-l10-type", "L10: a field type that differs from the template's.",
         FILINGS, fields={"fee": {**TEMPLATE, "type": "number"}})
bad_kind("pack-l10-unit", "L10: a field unit that differs from the template's.",
         FILINGS, fields={"fee": {**TEMPLATE, "unit": "EUR"}})
bad_kind("pack-l10-untyped-bad-type",
         "L10: a template with no type, and a field that gives a type that SPEC 2.3 does not list.",
         UNTYPED, fields={"fee": {"template": "untyped-x-test/amount", "type": "text"}})
bad_kind("pack-l10-pin", "L10: a pinned sha256 of a kind pack that differs from its digest.",
         FILINGS,
         schema={"packs": [{"id": "filings-x-test", "version": "1.0.0",
                            "sha256": "sha256:" + "0" * 64}],
                 "fields": {"fee": TEMPLATE}})
# fmt: on


# ---------------------------------------------------------------- the finance pack (#336)
LOSS_DOC = (
    "For the year ended December 31, 2024, we had a net loss of $71,000.\n\n"
    "Net (loss) income\n\n$6,152\n\n($13,203\n)\n\n"
    "The deficit was $9 in 2024."
)
vector(
    "101-sign-without-finance",
    "Without the pack finance, the packet reads no loss word. A sign item that holds only a loss "
    "word still gives its part, but it fails: the decision gets SIGN_CITATION_INVALID and goes to "
    "review, and sign is not missing. Brackets still make a sign, with or without an item "
    "(spec 0.10, #336).",
    LOSS_DOC,
    {"fields": {"amount": AMOUNT}},
    [
        c("f1", "amount", "-71000", "USD", [q("$71,000"), {"role": "sign", "text": "net loss"}],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"], [])),
        c("f2", "amount", "-9", "USD", [q("$9"), {"role": "sign", "text": "deficit"}],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"], [])),
        c("f3", "amount", "-13203", "USD",
          [q("$13,203"), {"role": "sign", "text": "($13,203\n)"}], ("admitted", ["VALUE_DERIVED"])),
        c("f4", "amount", "-71000", "USD", [q("$71,000")], (REVIEW, ["PART_MISSING"], ["sign"])),
    ],
)  # fmt: skip
vector(
    "102-sign-with-finance",
    "The same candidates with the pack finance: a loss word before the value in its sentence "
    "passes the sign check (spec 0.10, #336).",
    LOSS_DOC,
    {"packs": [FINANCE], "fields": {"amount": AMOUNT}},
    [
        c("g1", "amount", "-71000", "USD", [q("$71,000"), {"role": "sign", "text": "net loss"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("g2", "amount", "-9", "USD", [q("$9"), {"role": "sign", "text": "deficit"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("g3", "amount", "-13203", "USD",
          [q("$13,203"), {"role": "sign", "text": "($13,203\n)"}], ("admitted", ["VALUE_DERIVED"])),
        c("g4", "amount", "-71000", "USD", [q("$71,000")], (REVIEW, ["PART_MISSING"], ["sign"])),
    ],
)  # fmt: skip
bad_pack(
    "pack-l2-integer",
    "L2: the integer 2^53, which canonical JSON does not permit (SPEC §6, #955).",
    pack(status=[{"kind": "labels", "field": "fee", "code": "SCALE_WORD", "status": "draft",
                  "documents": 2**53}]),
)  # fmt: skip
bad_pack(
    "pack-l2-integer-negative",
    "L2: the integer -(2^53) as a power of ten (SPEC §6, #955).",
    pack(scale={"words": {"lac": -(2**53)}}),
)

# a scale suffix whose capitals have another lowercase (#955): the power is the power of the suffix
CASED_SUFFIX = pack("cased-x-test", scale={"suffixes": {"ß": 3, "µ": 6, "ŉ": 9}})
for number, (name, document, quote, value) in enumerate(
    (
        ("sharp-s", "Fee: $1SS now.", "$1SS", 1000),
        ("sharp-s-lower", "Fee: $2ß now.", "$2ß", 2000),
        ("micro", "Fee: $3\u039c now.", "$3\u039c", 3000000),
        ("n-apostrophe", "Fee: $4\u02bcN now.", "$4\u02bcN", 4000000000),
    ),
    240,
):
    vector(
        f"{number}-suffix-{name}",
        "A pack gives the scale suffixes `ß`, `µ` and `ŉ`. The capitals of each one have a "
        "lowercase that is not the suffix, and the form still has its power (SPEC §4.8, #955).",
        document,
        uses(CASED_SUFFIX, fee={"type": "integer", "unit": "USD", "multiple": True}),
        [
            c("scaled", "fee", value, "USD", evidence=q(quote)),
            c("written", "fee", int(quote[1]), "USD", evidence=q(quote),
              expect=("needs_verification", ["SCALE_WORD"])),
            c("other", "fee", value * 10, "USD", evidence=q(quote),
              expect=("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        ],
        packs=[CASED_SUFFIX],
    )  # fmt: skip


def nested(depth: int) -> list[Any]:
    """A list at ``depth`` lists, so ``nested(1)`` is an empty list."""
    out: list[Any] = []
    for _ in range(depth - 1):
        out = [out]
    return out


# 1 and 1.0 have one canonical form, so each pair has one digest and two decisions (#954)
BOX: dict[str, Any] = {"start": 7, "end": 8}
WHOLE_NUMBERS = [
    c("value", "boxes", 1, evidence=BOX),
    c("value", "boxes", 1.0, evidence=BOX, expect=("rejected", ["CANDIDATE_INVALID"])),
    c("span", "boxes", 1, evidence=BOX),
    c("span", "boxes", 1, evidence={"start": 7.0, "end": 8},
      expect=("rejected", ["CANDIDATE_INVALID"])),
    c("region", "boxes", 1, evidence=q("1"), search_region={"start": 0, "end": 8}),
    c("region", "boxes", 1, evidence=q("1"), search_region={"start": 0, "end": 8.0},
      expect=("rejected", ["CANDIDATE_INVALID"])),
]  # fmt: skip
for number, order, pairs in (
    ("245", "integer-first", WHOLE_NUMBERS),
    ("246", "fraction-first", WHOLE_NUMBERS[::-1]),
):
    vector(
        f"{number}-whole-number-{order}",
        "A whole number with a fraction, as `1.0`, is not a JSON integer. Each pair of candidates "
        "has one digest, and the decisions of a pair are in input order (SPEC §2.5 and §6, #954).",
        "Boxes: 1",
        {"fields": {"boxes": {"type": "integer"}}},
        pairs,
    )

# the list of candidates has depth 1 and a candidate has depth 2 (SPEC §6, #955)
vector(
    "244-candidate-depth",
    "A candidate with a list at depth 500, the largest depth of an input (SPEC §6, #955).",
    "The fee is 5 dollars.",
    {"fields": {"fee": {"type": "integer"}}},
    [c("deep", "fee", 5, evidence=q("5"), note=nested(498))],
)
INVALID.append(
    {
        "name": "candidate-depth",
        "description": "A candidate with a list at depth 501 makes the packet invalid (SPEC §6, "
        "#955).",
        "document": "The fee is 5 dollars.",
        "schema": {"fields": {"fee": {"type": "integer"}}},
        "policy": None,
        "candidates": [{"id": "deep", "field": "fee", "value": 5, "note": nested(499)}],
    }
)
# one line: an indent for each level makes a file of 250 KB
ONE_LINE = {"244-candidate-depth", "candidate-depth"}

OWN_LOSS = pack("shortfall-x-test", sign={"loss": ["shortfall"]})
vector(
    "103-sign-own-loss-word",
    "An app's own vocabulary pack can give a loss word without the pack finance. Then only its "
    "words are loss words (spec 0.10, #336).",
    "There was a shortfall of $40 in 2024. The deficit was $9 in 2024.",
    uses(OWN_LOSS, amount=AMOUNT),
    [
        c("h1", "amount", "-40", "USD", [q("$40"), {"role": "sign", "text": "shortfall"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("h2", "amount", "-9", "USD", [q("$9"), {"role": "sign", "text": "deficit"}],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"], [])),
    ],
    packs=[OWN_LOSS],
)  # fmt: skip
bad_pack("pack-l7-finance-given", "L7: a given pack with the id of the built-in pack finance.",
         {**pack("finance"), "sign": {"loss": ["loss"]}})  # fmt: skip
bad_pack("pack-schema-built-in-version",
         "The schema names a version of the built-in pack finance that is not built in.",
         schema={"packs": [{"id": "finance", "version": "9.9.9"}],
                 "fields": {"fee": {"type": "integer"}}})  # fmt: skip
bad_pack("pack-schema-finance-pin",
         "A pinned sha256 that differs from the digest of the built-in pack finance.",
         schema={"packs": [{**FINANCE, "sha256": "sha256:" + "0" * 64}],
                 "fields": {"fee": {"type": "integer"}}})  # fmt: skip
bad_pack("pack-l6-finance-gain",
         "L6: a pack gives a gain word that the pack finance gives as a loss word.",
         pack(sign={"gain": ["deficit"]}),
         schema={"packs": [FINANCE, {"id": "words-x-test", "version": "1.0.0"}],
                 "fields": {"fee": {"type": "integer"}}})  # fmt: skip


# ---------------------------------------------------------------- the mass pack (#806)
vector(
    "mass-pack-units",
    "With the mass pack, the metric ton has five suffixes. The unit can come from a heading, "
    "a column header or the text. The base scale word thousand gives a factor of 1,000. "
    "The short ton, the long ton and uppercase T give no unit t.",
    "Harvest (in thousand metric tons)\n\nGrain\t12\n\n\n"
    "Region\t2025 metric tons\t2024\nNorth\t23\t17\n\n\n"
    "The loads were 34 t, 45 metric ton, 56 metric tons, 67 tonne and 78 tonnes.\n"
    "The yield was 89 thousand metric tons.\n"
    "The weights were 91 short tons. The weights were 92 long tons. The weights were 93 T.",
    {
        "packs": [{"id": "mass", "version": "1.0.0"}],
        "fields": {"mass": {"type": "number", "unit": "t", "multiple": True,
                            "aliases": ["Grain", "North"]}},
    },
    [
        c("heading", "mass", "12000", "t",
          [q("12"), row("Grain"), q("in thousand", role="scale"), q("metric tons", role="unit")],
          ("admitted", ["VALUE_DERIVED"])),
        c("column", "mass", "23", "t",
          [q("23"), row("North"), q("2025 metric tons", role="unit")]),
        c("symbol", "mass", "34", "t", q("34 t")),
        c("metric_ton", "mass", "45", "t", q("45 metric ton")),
        c("metric_tons", "mass", "56", "t", q("56 metric tons")),
        c("tonne", "mass", "67", "t", q("67 tonne")),
        c("tonnes", "mass", "78", "t", q("78 tonnes")),
        c("scaled", "mass", "89000", "t", q("89 thousand metric tons")),
        c("short", "mass", "91", "t", q("91 short tons"), (REVIEW, ["PART_MISSING"], ["unit"])),
        c("long", "mass", "92", "t", q("92 long tons"), (REVIEW, ["PART_MISSING"], ["unit"])),
        c("uppercase", "mass", "93", "t", q("93 T"), (REVIEW, ["PART_MISSING"], ["unit"])),
    ],
)  # fmt: skip
vector(
    "mass-pack-not-named",
    "Without the mass pack, tonnes does not count as a suffix. The first unit suffix after 5 is kg.",
    "The list gives 5 tonnes, 10 kg.",
    {"fields": {"weight": {"type": "number", "unit": "kg"}}},
    [c("weight", "weight", "5", "kg", q("5 tonnes"))],
)


# ---------------------------------------------------------------- the fold of each letter (#356)
# SPEC §4: two letters match when they have the same fold. The long s (U+017F) folds to s, the
# dotless i (U+0131) and the dotted capital I (U+0130) to i, and the Kelvin sign (U+212A) to k.
# Each vector checks capitals and these letters, and shows that a stop check still fires.
vector(
    "95-qualifier-letters",
    "A qualifier matches by the fold of each letter (SPEC §4). 'at lea\u017ft', 'max\u0131mum of', "
    "'or le\u017fs', 'AT LEAST' and 'MAX\u0130MUM OF' each qualify the value (spec 0.10, #356).",
    "The base is $40. The fee is at lea\u017ft $50. The cap is max\u0131mum of $60. The levy is $70 "
    "or le\u017fs. The toll is AT LEAST $80. The rate is MAX\u0130MUM OF $90.",
    {"fields": {f: USD for f in ("base", "fee", "cap", "levy", "toll", "rate")}},
    [
        c("q1", "base", "40", "USD", q("$40")),
        c("q2", "fee", "50", "USD", q("$50"), (REVIEW, ["QUALIFIED_VALUE"])),
        c("q3", "cap", "60", "USD", q("$60"), (REVIEW, ["QUALIFIED_VALUE"])),
        c("q4", "levy", "70", "USD", q("$70"), (REVIEW, ["QUALIFIED_VALUE"])),
        c("q5", "toll", "80", "USD", q("$80"), (REVIEW, ["QUALIFIED_VALUE"])),
        c("q6", "rate", "90", "USD", q("$90"), (REVIEW, ["QUALIFIED_VALUE"])),
    ],
)  # fmt: skip

vector(
    "96-change-letters",
    "A change word and the range words match by the fold of each letter (SPEC §4). After "
    "'increa\u017fed from' and 'INCREASED from', the second number is the new value, and the "
    "first keeps its range reading. 'BETWEEN $5 AND $9' is a range (spec 0.10, #356).",
    "The fee increa\u017fed from $10 to $20. The cap INCREASED from $30 to $40. The levy is "
    "BETWEEN $5 AND $9.",
    {"fields": {f: USD for f in ("new_fee", "old_fee", "new_cap", "old_cap", "low", "high")}},
    [
        c("d1", "new_fee", "20", "USD", q("$20")),
        c("d2", "old_fee", "10", "USD", q("$10"), (REVIEW, ["QUALIFIED_VALUE"])),
        c("d3", "new_cap", "40", "USD", q("$40")),
        c("d4", "old_cap", "30", "USD", q("$30"), (REVIEW, ["QUALIFIED_VALUE"])),
        c("d5", "low", "5", "USD", q("$5"), (REVIEW, ["QUALIFIED_VALUE"])),
        c("d6", "high", "9", "USD", q("$9"), (REVIEW, ["QUALIFIED_VALUE"])),
    ],
)  # fmt: skip

MG = {"type": "number", "unit": "mg"}
vector(
    "97-per-unit-letters",
    "A per-unit matches by the fold of each letter (SPEC §4). 'k\u0131logram', 'ml' for 'mL', 'KG' "
    "and 'l\u0130ter' are per-units, so mg is not at 10, 20, 30 or 40 (spec 0.10, #356).",
    "Give 10 mg/k\u0131logram daily. Give 20 mg/ml daily. Give 30 mg/KG daily. Give 40 mg/l\u0130ter "
    "daily. Give 50 mg daily.",
    {"fields": {f: MG for f in ("a", "b", "c", "d", "e")}},
    [
        c("p1", "a", "10", "mg", q("10 mg"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("p2", "b", "20", "mg", q("20 mg"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("p3", "c", "30", "mg", q("30 mg"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("p4", "d", "40", "mg", q("40 mg"), ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("p5", "e", "50", "mg", q("50 mg")),
    ],
)  # fmt: skip

SIGN_REVIEW = (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"], [])
vector(
    "98-sign-word-letters",
    "The loss words, the negations and the gain words of a sign item match by the fold of each "
    "letter (SPEC §4). 'lo\u017fs' and 'LOSS' are loss words. 'w\u0131thout' and 'W\u0130THOUT' are "
    "negations, and 'ga\u0131n\u017f' is a gain word, so those items fail (spec 0.10, #356).",
    "Net lo\u017fs of $500 in 2024. Net LOSS of $600 in 2024. The plan ended w\u0131thout loss of $700 "
    "in 2024. The plan ended W\u0130THOUT loss of $800 in 2024. Operating loss and ga\u0131n\u017f of "
    "$900 in 2024.",
    {"packs": [FINANCE], "fields": {"amount": AMOUNT}},
    [
        c("s1", "amount", "-500", "USD", [q("$500"), {"role": "sign", "text": "Net lo\u017fs"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("s2", "amount", "-600", "USD", [q("$600"), {"role": "sign", "text": "Net LOSS"}],
          ("admitted", ["VALUE_DERIVED"])),
        c("s3", "amount", "-700", "USD",
          [q("$700"), {"role": "sign", "text": "w\u0131thout loss"}], SIGN_REVIEW),
        c("s4", "amount", "-800", "USD",
          [q("$800"), {"role": "sign", "text": "W\u0130THOUT loss"}], SIGN_REVIEW),
        c("s5", "amount", "-900", "USD",
          [q("$900"), {"role": "sign", "text": "loss and ga\u0131n\u017f"}], SIGN_REVIEW),
    ],
)  # fmt: skip

vector(
    "99-heading-letters",
    "The 'in' of a heading scale, and the words of a currency statement, match by the fold of "
    "each letter (SPEC §4). '(\u0131n thousands)' is a heading scale, 'presented in "
    "Au\u017ftralian dollars' is a statement of AUD, and 'IN MILLIONS OF CANADIAN DOLLARS' is a "
    "statement of CAD by its capital S (spec 0.10, #356).",
    "Fees (\u0131n thousands)\nFees\t75\n\n"
    "The figures are presented in Au\u017ftralian dollars.\n\t$m\t$m\nRevenue\t5,200\t4,900\n\n"
    "INCOME STATEMENT (IN MILLIONS OF CANADIAN DOLLARS)\n\t2025\t2024\nRevenue\t6,300\t5,800\n",
    {"fields": {**HEADING_UNIT_FIELDS["fields"], "fees": {"type": "number"},
                "fees_scaled": {"type": "number"}}},
    [
        c("h1", "fees", "75", None, [q("75")], (REVIEW, ["PART_MISSING"], ["scale"])),
        c("h2", "fees_scaled", "75000", None, [q("75"), q("(\u0131n thousands", role="scale")],
          DERIVED),
        c("h3", "aud", "5200000000", "AUD",
          [q("5,200"), q("Revenue", 1, role="field"), scale_item("$m"),
           unit_item("presented in Au\u017ftralian dollars")],
          DERIVED),
        c("h4", "aud", "5200000000", "AUD",
          [q("5,200"), q("Revenue", 1, role="field"), scale_item("$m"), unit_item("$m")],
          DERIVED),
        # the statement of AUD and the field disagree
        c("h5", "usd", "5200000000", "USD",
          [q("5,200"), q("Revenue", 1, role="field"), scale_item("$m"), unit_item("$m")],
          UNIT_REVIEW),
        c("h6", "cad", "6300000000", "CAD",
          [q("6,300"), q("Revenue", 2, role="field"), q("IN MILLIONS", role="scale"),
           unit_item("IN MILLIONS OF CANADIAN DOLLARS")],
          DERIVED),
    ],
)  # fmt: skip

KELVIN_RATE = "\u212aelvin rate"  # with the Kelvin sign (U+212A): a key need not be NFC
vector(
    "100-key-letters",
    "Keys and aliases match by the fold of each letter (SPEC §4). 'state income' has a mention "
    "in '\u017ftate income', 'STATE \u0131NCOME' and 'state \u0130ncome'. A key with the Kelvin "
    "sign (U+212A) has a mention in 'KELVIN RATE'. The alias 'State Income' matches "
    "'\u017ftate income' (spec 0.10, #356).",
    "The federal rate is 41. The \u017ftate income rate is 52. The STATE \u0131NCOME rate is 63. The "
    "state \u0130ncome rate is 74. The KELVIN RATE is 85.",
    {"fields": {"rate": {"type": "integer", "keys": ["state income", KELVIN_RATE],
                         "aliases": ["State Income"], "multiple": True}}},
    [
        c("k1", "rate", "41", None, q("41"), (REVIEW, ["KEY_NOT_AT_VALUE"], ["key"]),
          key="state income"),
        c("k2", "rate", "52", None, q("52"), key="state income"),
        c("k3", "rate", "63", None, q("63"), key="state income"),
        c("k4", "rate", "74", None, q("74"), key="state income"),
        c("k5", "rate", "85", None, q("85"), key=KELVIN_RATE),
        c("k6", "rate", "52", None, [q("52"), q("\u017ftate income", role="field")],
          key="state income"),
    ],
)  # fmt: skip

INVALID.append(
    {
        "name": "keys-fold-equal",
        "description": "Two keys with the same fold of each letter (SPEC §2.3, §4) are invalid: "
        "'State' and '\u017ftate' match the same text (spec 0.10, #356).",
        "document": "x",
        "schema": {"fields": {"dose": {"keys": ["State", "\u017ftate"]}}},
        "policy": None,
    }
)


# ---------------------------------------------------------------- spec 0.10 (#362)
def units(
    start: int,
    end: int,
    next_units: tuple[str, ...] = (),
    per: bool = False,
    headers: tuple[tuple[Any, ...], ...] = (),
    statements: tuple[str, ...] = (),
    currency: tuple[str, ...] = (),
) -> dict[str, Any]:
    """The expected `evidence_units` member of a decision (SPEC §5). ``start`` and ``end`` are
    the UTF-8 byte span of the token, written by hand. Each header is (form, allows), or (form,
    allows, True) for a cut form."""
    return {
        "token": {"start": start, "end": end},
        "next": list(next_units),
        "per": per,
        "headers": [
            {"form": h[0], "allows": h[1], **({"cut": True} if h[2:] == (True,) else {})}
            for h in headers
        ],
        "statements": list(statements),
        "currency": list(currency),
    }


def shows(item: dict[str, Any], want: dict[str, Any] | None) -> dict[str, Any]:
    """A candidate whose decision must have ``want`` as `evidence_units`, or, with None, must not
    have the member (SPEC §5)."""
    item["expect"]["evidence_units"] = want
    return item


DOLLARS = ["AUD", "CAD", "HKD", "NZD", "SGD", "USD"]
vector(
    "104-evidence-units-heading-statement",
    "When the unit check of a value does not pass, the decision names the units that groundgate "
    "finds for the token: here the header $m, which allows each dollar currency, and the "
    "statement 'presented in Australian dollars'. The heading currency is AUD. The outcome and "
    "the codes stay the same, and a decision without a unit code has no evidence_units "
    "(spec 0.10, #362).",
    "The figures are presented in Australian dollars.\n\t$m\t$m\nRevenue\t5,200\t4,900\n",
    {"fields": {"usd": {**revenue("USD"), "multiple": True}, "aud": revenue("AUD")}},
    [
        shows(c("w1", "usd", "5200000000", "USD",
                [q("5,200"), REV, scale_item("$m"), unit_item("$m")],
                (REVIEW, ["UNIT_CITATION_INVALID", "VALUE_DERIVED"], [])),
              units(64, 69, headers=(("$", DOLLARS),), statements=("AUD",), currency=("AUD",))),
        shows(c("w2", "usd", "4900000000", "USD", [q("4,900"), scale_item("$m")],
                (REVIEW, ["PART_MISSING", "VALUE_DERIVED"], ["unit"])),
              units(70, 75, headers=(("$", DOLLARS),), statements=("AUD",), currency=("AUD",))),
        shows(c("w3", "aud", "5200000000", "AUD",
                [q("5,200"), REV, scale_item("$m"), unit_item("$m")], DERIVED),
              None),
    ],
)  # fmt: skip
vector(
    "105-evidence-units-unit-form",
    "A unit form next to the token is named in next, and per says when it is a per-unit. "
    "groundgate never converts a value: 0.25 g is not in '250 mg'. UNIT_INVALID reads no "
    "evidence, so its decision has no evidence_units (spec 0.10, #362).",
    "Each tablet contains 250 mg of the active substance. The dose is 75 mg/m2 once a day.\n",
    {"fields": {"dose": {"type": "number", "unit": "g", "multiple": True},
                "dose_area": {"type": "number", "unit": "mg"}}},
    [
        shows(c("w4", "dose", "250", "g", [q("250 mg")], ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
              units(21, 24, next_units=("mg",))),
        shows(c("w5", "dose", "0.25", "g", [q("250 mg")],
                ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
              None),
        shows(c("w6", "dose", "250", "mg", [q("250 mg")], ("rejected", ["UNIT_INVALID"])), None),
        shows(c("w7", "dose_area", "75", "mg", [q("75 mg/m2")],
                ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
              units(65, 67, next_units=("mg",), per=True)),
    ],
)  # fmt: skip
vector(
    "106-evidence-units-none",
    "When groundgate finds no unit for the token, each list of evidence_units is empty "
    "(spec 0.10, #362).",
    "Revenue was 5,200 in 2025.\n",
    {"fields": {"usd": revenue("USD")}},
    [
        shows(c("w8", "usd", "5200", "USD", [q("5,200")], (REVIEW, ["PART_MISSING"], ["unit"])),
              units(12, 17)),
    ],
)  # fmt: skip
vector(
    "107-evidence-units-disagree",
    "When the heading units do not agree, headers and statements name them and currency is "
    "empty: groundgate never chooses between them. An unknown header allows no code "
    "(spec 0.10, #362).",
    "Group figures in Australian dollars, parent figures in New Zealand dollars\n\t$m\n"
    "Revenue\t5,200\n\n(in thousands of US dollars)\n\t£m\nRevenue\t6,300\n\n"
    "Branch\n\tHK$'000\nRevenue\t8,500\n",
    {"fields": {"usd": {**revenue("USD"), "multiple": True}, "aud": revenue("AUD"),
                "gbp": revenue("GBP")}},
    [
        shows(c("w9", "usd", "5200000000", "USD",
                [q("5,200"), q("Revenue", 1, role="field"), scale_item("$m"), unit_item("$m")],
                UNIT_REVIEW),
              units(87, 92, headers=(("$", DOLLARS),), statements=("AUD", "NZD"))),
        shows(c("w10", "aud", "5200000000", "AUD",
                [q("5,200"), q("Revenue", 1, role="field"), scale_item("$m"),
                 unit_item("in Australian dollars")],
                UNIT_REVIEW),
              units(87, 92, headers=(("$", DOLLARS),), statements=("AUD", "NZD"))),
        shows(c("w11", "gbp", "6300000000", "GBP",
                [q("6,300"), q("Revenue", 2, role="field"), scale_item("£m"), unit_item("£m")],
                UNIT_REVIEW),
              units(136, 141, headers=(("£", ["GBP"]),), statements=("USD",))),
        shows(c("w12", "usd", "6300000000", "USD", [q("6,300"), scale_item("£m")],
                (REVIEW, ["PART_MISSING", "VALUE_DERIVED"], ["unit"])),
              units(136, 141, headers=(("£", ["GBP"]),), statements=("USD",))),
        shows(c("w13", "usd", "8500000", "USD",
                [q("8,500"), q("Revenue", 3, role="field"), scale_item("HK$'000"),
                 unit_item("HK$'000")],
                UNIT_REVIEW),
              units(167, 172, headers=(("HK$", []),))),
    ],
)  # fmt: skip
vector(
    "108-evidence-units-two-currencies",
    "When the schema gives the prefix $ to CAD, a lone $ header settles both CAD and USD, so "
    "currency names both. groundgate does not choose (spec 0.10, #362).",
    "\t$m\nRevenue\t5,200\n",
    {"fields": {"aud": revenue("AUD")}, "units": {"CAD": {"prefix": ["$"], "suffix": []}}},
    [
        shows(c("w14", "aud", "5200000000", "AUD",
                [q("5,200"), REV, scale_item("$m"), unit_item("$m")], UNIT_REVIEW),
              units(12, 17, headers=(("$", DOLLARS),), currency=("CAD", "USD"))),
    ],
)  # fmt: skip
vector(
    "116-evidence-units-cut-form",
    "A header form is the sign with all the letters directly before it, so the text sets its "
    "length. In evidence_units it is cut to its last 11 code points: the longest prefix of the "
    "unit table, US$ or Rs., has 3, plus 8. A cut form has cut true. This form is unknown, so it "
    "allows no code (spec 0.10, #362).",
    "\tABCDEFGHIJKLMNOPQRST$m\nRevenue\t5,200\n",
    {"fields": {"usd": revenue("USD")}},
    [
        shows(c("w15", "usd", "5200000000", "USD", [q("5,200"), scale_item("$m")],
                (REVIEW, ["PART_MISSING", "VALUE_DERIVED"], ["unit"])),
              units(32, 37, headers=(("KLMNOPQRST$", [], True),))),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- spec 0.10 (#365)
def value_quote(text: str) -> dict[str, Any]:
    """A value item that is a quote, with no offsets (SPEC §4.6)."""
    return {"role": "value", "text": text}


def money(unit: str, *aliases: str, multiple: bool = False) -> dict[str, Any]:
    return {"type": "number", "unit": unit, "multiple": multiple, "aliases": list(aliases)}


UNIT_GONE = (REVIEW, ["PART_MISSING"], ["unit"])
UNIT_GONE_DERIVED = (REVIEW, ["PART_MISSING", "VALUE_DERIVED"], ["unit"])
UNIT_ITEM_FAILS = (REVIEW, ["UNIT_CITATION_INVALID"])
AUSTRALIAN = "The figures are presented in Australian dollars.\n"

vector(
    "109-heading-conflict-unit-place",
    "A currency statement that does not allow the field's unit sends the value to review. The "
    "statement line holds 'dollars', a suffix of USD, at a unit place of the value, but the "
    "heading conflict stops it, and a unit item fails. A value in AUD is still admitted, and a "
    "value in % is not in a currency unit, so the statement does not change it "
    "(spec 0.10, #365).",
    AUSTRALIAN + "\t$m\t$m\nMargin\t12.5%\t11.0%\nRevenue\t5,200\t4,900\n",
    {"fields": {"usd": money("USD", "Revenue", multiple=True), "aud": money("AUD", "Revenue"),
                "margin": money("%", "Margin")}},
    [
        c("hc1", "usd", "4900000000", "USD",
          [value_quote("4,900"), REV, scale_item("$m")], UNIT_GONE_DERIVED),
        c("hc2", "usd", "5200000000", "USD",
          [value_quote("5,200"), REV, scale_item("$m"), unit_item("Australian dollars")],
          UNIT_REVIEW),
        c("hc3", "usd", "5200000000", "USD",
          [value_quote("5,200"), REV, scale_item("$m"), unit_item("$m")], UNIT_REVIEW),
        c("hc4", "aud", "5200000000", "AUD",
          [value_quote("5,200"), REV, scale_item("$m")], DERIVED),
        c("hc5", "margin", "12.5", "%", [value_quote("12.5%"), row("Margin")]),
    ],
)  # fmt: skip

vector(
    "110-heading-conflict-caption",
    "A statement of LKR does not allow INR, so the caption word 'rupees', a suffix of INR, does "
    "not admit a value in INR. A unit item that holds the statement admits a value in LKR "
    "(spec 0.10, #365).",
    "Amounts in Sri Lankan rupees\n\nRevenue\t5,200\n",
    {"fields": {"inr": money("INR", "Revenue"), "lkr": money("LKR", "Revenue")},
     "units": {"LKR": {"prefix": ["Rs"], "suffix": ["LKR"]}}},
    [
        c("hc6", "inr", "5200", "INR", [value_quote("5,200"), REV], UNIT_GONE),
        c("hc7", "lkr", "5200", "LKR",
          [value_quote("5,200"), REV, unit_item("in Sri Lankan rupees")]),
    ],
)  # fmt: skip

vector(
    "111-heading-conflict-same-currency",
    "A statement of USD over a $m header allows USD, so a value in USD is admitted with and "
    "without a unit item (spec 0.10, #365).",
    "The figures are presented in US dollars.\n\t$m\nRevenue\t5,200\n",
    {"fields": {"usd": money("USD", "Revenue", multiple=True)}},
    [
        c("hc8", "usd", "5200000000", "USD", [value_quote("5,200"), REV, scale_item("$m")],
          DERIVED),
        c("hc9", "usd", "5200000000", "USD",
          [value_quote("5,200"), REV, scale_item("$m"), unit_item("$m")], DERIVED),
    ],
)  # fmt: skip

vector(
    "112-heading-conflict-header-alone",
    "A $m header with no statement allows USD: a unit item $m admits a value in USD, and with no "
    "unit item the unit is missing, as before (spec 0.10, #365).",
    "\t$m\nRevenue\t5,200\n",
    {"fields": {"usd": money("USD", "Revenue", multiple=True)}},
    [
        c("hc10", "usd", "5200000000", "USD",
          [value_quote("5,200"), REV, scale_item("$m"), unit_item("$m")], DERIVED),
        c("hc11", "usd", "5200000000", "USD", [value_quote("5,200"), REV, scale_item("$m")],
          UNIT_GONE_DERIVED),
    ],
)  # fmt: skip

vector(
    "113-heading-conflict-two-statements",
    "Two statements that do not agree, AUD and NZD, give a heading conflict for each currency, "
    "so a value in AUD and a value in USD go to review (spec 0.10, #365).",
    "Group figures in Australian dollars, parent figures in New Zealand dollars\n"
    "\t$m\nRevenue\t5,200\n",
    {"fields": {"usd": money("USD", "Revenue"), "aud": money("AUD", "Revenue", multiple=True)}},
    [
        c("hc12", "aud", "5200000000", "AUD", [value_quote("5,200"), REV, scale_item("$m")],
          UNIT_GONE_DERIVED),
        c("hc13", "aud", "5200000000", "AUD",
          [value_quote("5,200"), REV, scale_item("$m"), unit_item("in Australian dollars")],
          UNIT_REVIEW),
        c("hc14", "usd", "5200000000", "USD", [value_quote("5,200"), REV, scale_item("$m")],
          UNIT_GONE_DERIVED),
    ],
)  # fmt: skip

vector(
    "114-heading-conflict-form-next",
    "A unit form next to the token does not win over a heading unit: $5,200, US$1,100 and "
    "300 EUR under a statement of AUD go to review in USD and in EUR, and a unit item $ fails. "
    "A form of another unit next to the token still rejects (spec 0.10, #365).",
    AUSTRALIAN + "\t2025\nRevenue\t$5,200\nCosts\tUS$1,100\nOther\t300 EUR\n",
    {"fields": {"usd": money("USD", "Revenue", "Costs", "Other", multiple=True),
                "eur": money("EUR", "Other")}},
    [
        c("hc15", "usd", "5200", "USD", [value_quote("$5,200")], UNIT_GONE),
        c("hc16", "usd", "5200", "USD", [value_quote("5,200"), REV, unit_item("$")],
          UNIT_ITEM_FAILS),
        c("hc17", "usd", "1100", "USD", [value_quote("US$1,100"), row("Costs")], UNIT_GONE),
        c("hc18", "usd", "300", "USD", [value_quote("300 EUR"), row("Other")],
          ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("hc19", "eur", "300", "EUR", [value_quote("300 EUR"), row("Other")], UNIT_GONE),
    ],
)  # fmt: skip

vector(
    "115-heading-conflict-evidence-choice",
    "A heading conflict does not move the evidence: the quote $5,200 stays at its first "
    "occurrence, in the table under a statement of AUD, and goes to review, also when a later "
    "occurrence passes (spec 0.10, #365).",
    AUSTRALIAN + "\t2025\nRevenue\t$5,200\n\nThe US unit sold $5,200 of goods.\n",
    {"fields": {"usd": money("USD", "Revenue", multiple=True)}},
    [
        c("hc20", "usd", "5200", "USD", [value_quote("$5,200")], UNIT_GONE),
        c("hc21", "usd", "5200", "USD", [value_quote("$5,200 of goods")]),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- spec 0.11 (#367)
ALLOWED = "https://a.example/report"
OTHER_SITE = "https://b.example/report"
AUSTRALIAN_TABLE = "Presented in Australian dollars\n\t2025\nRevenue\t$5,200\n"
US_TABLE = "Presented in US dollars\n\t2025\nRevenue\t$5,200\n"
POLICY_GONE = (REVIEW, ["PART_MISSING", "ADMITTED_BY_POLICY"], ["unit"])
BY_POLICY = ("admitted", ["ADMITTED_BY_POLICY"], [])

vector(
    "117-outside-heading-conflict",
    "On the outside path, a heading conflict at the deciding external item lists unit in "
    "missing and gives PART_MISSING. The action does not change: admit gives "
    "needs_verification with ADMITTED_BY_POLICY, and review gives EVIDENCE_QUOTED. The "
    "deciding item is chosen as if no heading unit reaches a token, so it does not move to a "
    "later item with no conflict. A knowledge item has no heading conflict (spec 0.11, #367).",
    "The annual report is on the web.\n",
    {"fields": {"usd": money("USD", "Revenue", multiple=True)}},
    [
        # admitted in spec 0.10
        c("oc1", "usd", "5200", "USD", [ext(AUSTRALIAN_TABLE, ALLOWED)], POLICY_GONE),
        c("oc2", "usd", "5200", "USD", [ext(AUSTRALIAN_TABLE, OTHER_SITE)],
          (REVIEW, ["PART_MISSING", "EVIDENCE_QUOTED"], ["unit"])),
        c("oc3", "usd", "5200", "USD",
          [ext(AUSTRALIAN_TABLE, ALLOWED), ext(US_TABLE, ALLOWED)], POLICY_GONE),
        # must not change
        c("oc4", "usd", "5200", "USD",
          [ext(US_TABLE, ALLOWED), ext(AUSTRALIAN_TABLE, ALLOWED)], BY_POLICY),
        c("oc5", "usd", "5200", "USD",
          [know("Presented in Australian dollars. Revenue was $5,200.")], BY_POLICY),
    ],
    policy={
        "sources": {
            "external": {"allow": ["https://a.example/"], "other": "review"},
            "knowledge": "admit",
        }
    },
)  # fmt: skip

vector(
    "118-outside-heading-conflict-reject",
    "A heading conflict does not change the action of the deciding item: with no allow entry "
    "and external.other reject, the item is still rejected with SOURCE_REJECTED "
    "(spec 0.11, #367).",
    "The annual report is on the web.\n",
    {"fields": {"usd": money("USD", "Revenue")}},
    [
        c("oc6", "usd", "5200", "USD", [ext(AUSTRALIAN_TABLE, OTHER_SITE)],
          ("rejected", ["SOURCE_REJECTED"])),
    ],
    policy={"sources": {"external": {"other": "reject"}}},
)  # fmt: skip


# ---------------------------------------------------------------- spec 0.11 (#368)
vector(
    "119-currency-statement-names",
    "The base pack en 1.1.0 adds currency names with no sign, and each code matches as a name "
    "in capitals. So 'in Japanese yen' and 'in CHF' are currency statements. They do not allow "
    "USD, so a $ in the row label or next to the value does not admit a value in USD. A value "
    "in % is not in a currency unit, so the statement does not change it (spec 0.11, #368).",
    "Amounts in Japanese yen\n\t2025\nRevenue ($)\t5,200\nMargin\t12.5%\n\n"
    "Figures in CHF\n\t2025\nRevenue\t$5,200\n",
    {"fields": {"usd": money("USD", "Revenue", multiple=True), "margin": money("%", "Margin")}},
    [
        # admitted in spec 0.10
        c("cn1", "usd", "5200", "USD", [value_quote("5,200"), REV], UNIT_GONE),
        c("cn2", "usd", "5200", "USD", [value_quote("$5,200")], UNIT_GONE),
        # must not change
        c("cn3", "margin", "12.5", "%", [value_quote("12.5%"), row("Margin")]),
    ],
)  # fmt: skip

vector(
    "120-currency-unit-from-table",
    "JPY is a code of the currency table, so it is a currency unit, also when its prefix ¥ is "
    "not a currency sign. A statement of AUD does not allow it, so ¥5,200 goes to review in "
    "JPY. Under a statement of JPY the value is admitted (spec 0.11, #368).",
    "The figures are presented in Australian dollars.\n\t2025\nRevenue\t¥5,200\n\n"
    "The figures are presented in Japanese yen.\n\t2025\nRevenue\t¥5,200\n",
    {"fields": {"jpy": money("JPY", "Revenue", multiple=True)},
     "units": {"JPY": {"prefix": ["¥"], "suffix": []}}},
    [
        # admitted in spec 0.10
        c("cn4", "jpy", "5200", "JPY", [q("¥5,200", 1)], UNIT_GONE),
        # must not change
        c("cn5", "jpy", "5200", "JPY", [q("¥5,200", 2)]),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- field names (spec 0.11, #359)
# SPEC §2.3: a field name has 1 to 64 characters. Each one is a lowercase ASCII letter, a digit or
# "_", and the first one is a letter. The same rule applies to a template name of a kind pack.
LONG_NAME = "a" + "b" * 63  # 64 characters, the longest name
TOO_LONG = "a" + "b" * 64  # 65 characters
NAMES = kind(fields={LONG_NAME: {"type": "integer"}})

vector(
    "121-field-name-form",
    "Field names at the edges of the rule: one letter, letters with digits and '_', and 64 "
    "characters. A kind pack template with a 64-character name loads, and a field takes it "
    "(spec 0.11, #359).",
    "The a is 3. Net sales in 2024 were 7,100. The levy is 9. The grant is 6.",
    {"packs": [{"id": "filings-x-test", "version": "1.0.0"}],
     "fields": {"a": {"type": "integer"}, "net_sales_2024": {"type": "integer"},
                LONG_NAME: {"type": "integer"},
                "grant": {"template": f"filings-x-test/{LONG_NAME}"}}},
    [
        c("fn1", "a", "3", None, q("3")),
        c("fn2", "net_sales_2024", "7100", None, q("7,100")),
        c("fn3", LONG_NAME, "9", None, q("9")),
        c("fn4", "grant", "6", None, q("6")),
    ],
    packs=[NAMES],
)  # fmt: skip

for suffix, bad_name, why in [
    ("blank", "", "a blank name"),
    ("space", "net sales", "a space"),
    ("upper", "Net_sales", "a capital letter"),
    ("hyphen", "net-sales", "a hyphen"),
    ("digit", "2024_revenue", "a digit as the first character"),
    ("ascii", "revenué", "a letter that is not ASCII"),
    ("long", TOO_LONG, "65 characters"),
]:
    INVALID.append(
        {
            "name": f"schema-field-name-{suffix}",
            "description": f"A field name with {why} breaks the rule of SPEC 2.3 "
            "(spec 0.11, #359).",
            "document": "x",
            "schema": {"fields": {bad_name: USD}},
            "policy": None,
        }
    )

# fmt: off
bad_kind("pack-l9-template-name-blank", "L9: a blank template name (spec 0.11, #359).",
         kind(fields={"net_sales": SALES, "": SALES}))
bad_kind("pack-l9-template-name-long", "L9: a template name of 65 characters (spec 0.11, #359).",
         kind(fields={"net_sales": SALES, TOO_LONG: SALES}))
bad_kind("pack-l9-template-name-slash", "L9: a template name with a '/' (spec 0.11, #359).",
         kind(fields={"net_sales": SALES, "net/sales": SALES}))
# fmt: on


# ---------------------------------------------------------------- scale forms (spec 0.11, #423)
SCALE_FAILS = (REVIEW, ["SCALE_CITATION_INVALID", "VALUE_DERIVED"])

vector(
    "122-scale-form-in-currency",
    "Scale form 1: 'in', a currency form of the field's unit and a scale word, as in "
    "'(in € million)'. A $ is no currency form of EUR, so '(in $ million)' fails for a value in "
    "EUR. A scale word between the item and the value still stops the item (spec 0.11, #423).",
    "Group balance sheet (in € million, unless otherwise stated)\n\n"
    "Total assets\t13,011\t12,758\nEmployees (in thousands)\t4.2\t4.0\n"
    "Total equity\t5,100\t4,900\n\n"
    "Parent balance sheet (in $ million)\n\nTotal assets\t13,011\t12,758\n",
    {"fields": {"eur": money("EUR", "Total assets", "Total equity", multiple=True)}},
    [
        # needs_verification with SCALE_CITATION_INVALID in spec 0.10
        c("sf1", "eur", "13011000000", "EUR",
          [q("13,011"), row("Total assets"),
           scale_item("(in € million, unless otherwise stated)")],
          DERIVED),
        c("sf2", "eur", "12758000000", "EUR",
          [q("12,758"), row("Total assets"), scale_item("in € million"), unit_item("€")],
          DERIVED),
        # must not change: "thousands" lies between the item and the value
        c("sf3", "eur", "5100000000", "EUR",
          [q("5,100"), row("Total equity"), scale_item("(in € million")], SCALE_FAILS),
        # must not change: $ is no currency form of EUR
        c("sf4", "eur", "12758000000", "EUR",
          [q("12,758", 2), q("Total assets", 2, role="field"), scale_item("(in $ million)")],
          (REVIEW, ["PART_MISSING", "SCALE_CITATION_INVALID", "VALUE_DERIVED"], ["unit"])),
    ],
)  # fmt: skip

vector(
    "123-scale-form-of-currency",
    "Scale form 2: a scale word, 'of' and a currency name or the code of the field's unit, as in "
    "'(millions of Canadian dollars'. CAD has no form in the unit table, so a unit item that "
    "holds its name repeats the unit. 'US dollars' is no name of CAD, '(thousands of customers' "
    "names no currency, and a statement of USD that reaches the value gives CAD a heading "
    "conflict (spec 0.11, #423).",
    "Consolidated statement of income (millions of Canadian dollars)\n\n"
    "Revenue\t7,400\t6,900\n\n"
    "(in thousands of US dollars)\n\nRevenue\t5,300\n\n"
    "(millions of US dollars)\n\nRevenue\t8,100\n\n"
    "(thousands of customers)\n\nRevenue\t$1,450\n",
    {"fields": {"cad": money("CAD", "Revenue", multiple=True),
                "usd": money("USD", "Revenue", multiple=True)}},
    [
        # needs_verification with SCALE_CITATION_INVALID in spec 0.10
        c("sf5", "cad", "7400000000", "CAD",
          [q("7,400"), REV, scale_item("(millions of Canadian dollars")], DERIVED),
        c("sf6", "usd", "8100000000", "USD",
          [q("8,100"), REV, scale_item("millions of US dollars")], DERIVED),
        # needs_verification with SCALE_CITATION_INVALID and UNIT_CITATION_INVALID in spec 0.10
        c("sf7", "cad", "6900000000", "CAD",
          [q("6,900"), REV, scale_item("(millions of Canadian dollars"),
           unit_item("Canadian dollars")],
          DERIVED),
        # the scale item now passes; the unit item still fails: "US dollars" is no name of CAD
        c("sf8", "cad", "7400000000", "CAD",
          [q("7,400"), REV, scale_item("(millions of Canadian dollars"), unit_item("US dollars")],
          UNIT_REVIEW),
        # must not change: the statement of USD gives CAD a heading conflict
        c("sf9", "cad", "5300000", "CAD",
          [q("5,300"), REV, scale_item("(in thousands"), unit_item("Canadian dollars")],
          UNIT_REVIEW),
        # must not change: "US dollars" is no name of CAD
        c("sf10", "cad", "8100000000", "CAD",
          [q("8,100"), REV, scale_item("(millions of US dollars")], SCALE_FAILS),
        # must not change: "customers" is no currency name
        c("sf11", "usd", "1450000", "USD",
          [q("$1,450"), REV, scale_item("(thousands of customers")], SCALE_FAILS),
        # must not change: "millions" alone is no scale form
        c("sf12", "cad", "6900000000", "CAD", [q("6,900"), REV, scale_item("millions")],
          SCALE_FAILS),
    ],
)  # fmt: skip

vector(
    "124-scale-form-currency-scale-word",
    "Scale form 3: a currency form of the field's unit and a scale word, as in 'DKK million' or "
    "'EUR million'. The form does not count after 'per' or '/', as in a carbon intensity per "
    "EUR million of sales. 'EUR million' is no scale form for a value in DKK. DKK has no form "
    "in the unit table, so a unit item that holds its code repeats the unit (spec 0.11, #423).",
    "DKK million\t2025\t2024\nRevenue\t3,960\t3,500\n\n"
    "EUR million\tNote\t2025\t2024\nRevenue\t3\t2,870\t2,640\n\n"
    "EUR million\n\nRevenue\t1,150\n\n"
    "Carbon intensity (tCO2e per EUR million of net sales)\n\nScope 1\t12.4\n\n"
    "Carbon intensity (tCO2e/EUR million of net sales)\n\nScope 2\t8.6\n",
    {"fields": {"dkk": money("DKK", "Revenue", multiple=True),
                "eur": money("EUR", "Revenue", "Scope 1", "Scope 2", multiple=True)}},
    [
        # needs_verification with SCALE_CITATION_INVALID in spec 0.10
        c("sf13", "dkk", "3960000000", "DKK", [q("3,960"), REV, scale_item("DKK million")],
          DERIVED),
        c("sf14", "eur", "1150000000", "EUR", [q("1,150"), REV, scale_item("EUR million")],
          DERIVED),
        # needs_verification with SCALE_CITATION_INVALID and UNIT_CITATION_INVALID in spec 0.10
        c("sf15", "dkk", "3500000000", "DKK",
          [q("3,500"), REV, scale_item("DKK million"), unit_item("DKK")], DERIVED),
        # must not change: EUR is no currency form of DKK
        c("sf16", "dkk", "2870000000", "DKK",
          [q("2,870"), q("Revenue", 2, role="field"), scale_item("EUR million")], SCALE_FAILS),
        # must not change: "per" or "/" stands before the form
        c("sf17", "eur", "12400000", "EUR", [q("12.4"), row("Scope 1"), scale_item("EUR million")],
          SCALE_FAILS),
        c("sf18", "eur", "8600000", "EUR", [q("8.6"), row("Scope 2"), scale_item("EUR million")],
          SCALE_FAILS),
    ],
)  # fmt: skip

vector(
    "125-scale-form-longest-currency-form",
    "Scale form 3 reads the longest currency form of the field's unit that ends at the scale "
    "word, and 'per' or '/' before that form stops it. In 'tCO2e/US$ million' the longest form "
    "of USD is US$, and '/' stands before it, so the $ inside US$ does not count. 'US$ million' "
    "as a column header counts (spec 0.11, #423).",
    "Carbon intensity (tCO2e/US$ million of net sales)\n\nScope 1\t12.4\n\n"
    "Carbon intensity (tCO2e per US$ million of net sales)\n\nScope 2\t8.6\n\n"
    "\tUS$ million\nRevenue\t$5,200\n",
    {"fields": {"usd": money("USD", "Revenue", "Scope 1", "Scope 2", multiple=True)}},
    [
        # the $ inside US$ does not count; needs_verification in spec 0.10 too
        c("sf19", "usd", "12400000", "USD", [q("12.4"), row("Scope 1"), scale_item("US$ million")],
          SCALE_FAILS),
        c("sf20", "usd", "12400000", "USD", [q("12.4"), row("Scope 1"), scale_item("$ million")],
          SCALE_FAILS),
        # "per" stands before US$; needs_verification in spec 0.10 too
        c("sf21", "usd", "8600000", "USD", [q("8.6"), row("Scope 2"), scale_item("US$ million")],
          SCALE_FAILS),
        # needs_verification with SCALE_CITATION_INVALID in spec 0.10
        c("sf22", "usd", "5200000000", "USD",
          [q("$5,200"), REV, scale_item("US$ million")], DERIVED),
    ],
)  # fmt: skip

for suffix, form, why in [
    ("empty", "", "an empty prefix"),
    ("space", " ", "a prefix of one space"),
    ("whitespace", "\t\n ", "a prefix of only whitespace"),
]:
    INVALID.append(
        {
            "name": f"schema-unit-form-{suffix}",
            "description": f"A unit with {why} breaks the rule of SPEC 2.3: each prefix and "
            "suffix is a string that is not blank (spec 0.11, #423).",
            "document": "x",
            "schema": {"fields": {"usd": USD}, "units": {"USD": {"prefix": [form], "suffix": []}}},
            "policy": None,
        }
    )


# ---------------------------------------------------------------- column and marker words (spec 0.12, #540)
def col(text: str, n: int = 1) -> dict[str, Any]:
    return q(text, n, role="column")


def mk(text: str, n: int = 1) -> dict[str, Any]:
    return q(text, n, role="marker")


FT, FF = ("field", True), ("field", False)
CT, CF = ("column", True), ("column", False)
MT, MF = ("marker", True), ("marker", False)
COLUMN = (REVIEW, ["COLUMN_NOT_AT_VALUE"])
vector(
    "126-column-items",
    "A column item puts the value in the column of a header cell by the tab slots: the same slot "
    "n of 1 or more, the same slot count on the two lines and on each line between, no blank "
    "line, no other slot of the header with a column word of the field, and no second header "
    "between. A field item in slot 0 of the value's line is then a row label. A field with "
    "columns needs its column, from a column item or a column word in a passing field item, or "
    "the decision gets COLUMN_NOT_AT_VALUE. A field without columns decides as in spec 0.11 "
    "(spec 0.12, #540).",
    "Parameter\tMin.\tTyp.\tMax.\n"
    "Supply voltage range\t6\t12\t35\n"
    "Supply current\t1\t\u2013\t3\n\n"
    "Parameter\tMin.\tTyp.\tMax.\tUnit\n"
    "Supply current\t0.5\t0.8\t0.9\n\n"
    "Parameter\tMin.\tTyp.\tMax.\n"
    "Supply voltage range\t9\t13\t36\n"
    "Parameter\tMin.\tMax.\tTyp.\n"
    "Supply current\t1.1\t3.3\t2.2\n\n"
    "Parameter\tTyp.\tTyp.\n"
    "Supply current\t4.4\t5.5\n\n"
    "Typical supply current 7.7\n\n"
    "Supply current 2 mA At maximum VDD 2\n\n"
    "Parameter\tSymbol\tMin.\tTyp.\tMax.\n"
    "Supply voltage range\tVCC\t6\t12\t37\n",
    {
        "fields": {
            "vmax": {"type": "number", "multiple": True, "aliases": ["Supply voltage range"],
                     "columns": ["Max."]},
            "ityp": {"type": "number", "multiple": True,
                     "aliases": ["Supply current", "Typical supply current"],
                     "columns": ["Typ.", "Typical"]},
            "vmax_old": {"type": "number", "multiple": True, "aliases": ["Supply voltage range"]},
            "ityp_old": {"type": "number", "multiple": True, "aliases": ["Supply current"]},
        }
    },
    [
        # only numbers between: the field item is at the row, and the column item passes
        c("k1", "vmax", "35", None, [q("35"), row("Supply voltage range"), col("Max.")],
          ("admitted", [], [], [FT, CT])),
        # another slot: the label cell passes, the column item fails
        c("k2", "vmax", "6", None, [q("6"), row("Supply voltage range"), col("Max.")],
          (*COLUMN, [], [FT, CF])),
        # rule 3: the header has 5 slots and the row 4
        c("k3", "ityp", "0.8", None, [q("0.8"), row("Supply current"), col("Typ.", 2)],
          (*COLUMN, [], [FT, CF])),
        # rule 5: a second header between; rule 2: the second Typ. is in another slot
        c("k4", "ityp", "3.3", None, [q("3.3"), row("Supply current"), col("Typ.", 3)],
          (*COLUMN, [], [FT, CF])),
        c("k5", "ityp", "3.3", None, [q("3.3"), row("Supply current"), col("Typ.", 4)],
          (*COLUMN, [], [FT, CF])),
        c("k6", "ityp", "2.2", None, [q("2.2"), row("Supply current"), col("Typ.", 4)],
          ("admitted", [], [], [FT, CT])),
        # rule 4: Typ. in two slots of the header; the label cell passes
        c("k7", "ityp", "4.4", None, [q("4.4"), row("Supply current"), col("Typ.", 5)],
          (*COLUMN, [], [FT, CF])),
        # a column word in the passing field item
        c("k8", "ityp", "7.7", None, [q("7.7"), row("Typical supply current")],
          ("admitted", [], [], [FT])),
        # no field item and no column item
        c("k9", "ityp", "7.7", None, [q("7.7")], COLUMN),
        # a line with no tab: admitted in spec 0.11, the escape of #539
        c("k10", "ityp", "2", None, [q("2 mA"), row("Supply current")], (*COLUMN, [], [FT])),
        # must not change: a field without columns, where a column item fails and adds no flag
        c("k11", "vmax_old", "35", None, [q("35"), row("Supply voltage range"), col("Max.")],
          ("admitted", [], [], [FT, CF])),
        c("k12", "ityp_old", "2", None, [q("2 mA"), row("Supply current")],
          ("admitted", [], [], [FT])),
        # a text column between: only the row label lets the field item pass
        c("k13", "vmax", "37", None, [q("37"), row("Supply voltage range"), col("Max.", 5)],
          ("admitted", [], [], [FT, CT])),
        c("k14", "vmax", "37", None, [q("37"), row("Supply voltage range")],
          (REVIEW, ["FIELD_CITATION_INVALID", "COLUMN_NOT_AT_VALUE"], [], [FF])),
        # must not change: FIELD_CITATION_INVALID in spec 0.11
        c("k15", "vmax_old", "37", None, [q("37"), row("Supply voltage range"), col("Max.", 5)],
          (REVIEW, ["FIELD_CITATION_INVALID"], [], [FF, CF])),
    ],
)  # fmt: skip

DED = {"type": "integer", "unit": "USD", "multiple": True, "aliases": ["overall deductible"]}
vector(
    "127-marker-items",
    "A marker item binds a value to the field by a marker word next to the token, before or "
    "after it, with only whitespace, brackets and unit forms between. A competing word next to "
    "the token stops it. A marker word that two fields share does not compete. With a passing "
    "marker item, a label cell passes with numbers between, when each run of letters after the "
    "first number of the answer slot is in a marker word or a unit form. Rules 2, 3 and 4 of "
    "label cells stay. A competing word at the value with no marker word of the field gives "
    "MARKER_OTHER_FIELD. A field without markers decides as in spec 0.11 (spec 0.12, #540).",
    "Overall deductible\tIn-Network: $400 person/$800 family\n\n"
    "Overall deductible\tIndividual $0 / Family $0\n\n"
    "Overall deductible\tIn-Network: $900 family Out-of-Network: $1,800 family\n\n"
    "Overall deductible\tIn-Network: $250 person, $500 couple, $750 family\n\n"
    "Overall deductible\tIn-Network: $350 person. $650 family\n",
    {
        "fields": {
            "ded_fam": {**DED, "markers": ["family"]},
            "ded_ind": {**DED, "markers": ["person", "individual"]},
            "ded_two": {**DED, "markers": ["couple"]},
            "oop_fam": {"type": "integer", "unit": "USD", "multiple": True,
                        "aliases": ["out-of-pocket limit"], "markers": ["family"]},
            "ded_plain": DED,
        }
    },
    [
        # after the value; "family" is shared with oop_fam, so it does not compete
        c("m1", "ded_fam", "800", "USD", [q("$800"), row("Overall deductible"), mk("family")],
          ("admitted", [], [], [FT, MT])),
        # must not change: no marker item, so rule 1 of label cells stays
        c("m2", "ded_fam", "800", "USD", [q("$800"), row("Overall deductible")],
          (REVIEW, ["FIELD_CITATION_INVALID"], [], [FF])),
        # a competing word at the value
        c("m3", "ded_ind", "800", "USD", [q("$800"), row("Overall deductible")],
          (REVIEW, ["FIELD_CITATION_INVALID", "MARKER_OTHER_FIELD"], [], [FF])),
        c("m4", "ded_ind", "400", "USD", [q("$400"), row("Overall deductible"), mk("person")],
          ("admitted", [], [], [FT, MT])),
        # the slash breaks "next to": "person" is next to $400 only
        c("m5", "ded_ind", "800", "USD", [q("$800"), row("Overall deductible"), mk("person")],
          (REVIEW, ["FIELD_CITATION_INVALID", "MARKER_OTHER_FIELD"], [], [FF, MF])),
        # before the value
        c("m6", "ded_fam", "0", "USD",
          [q("$0", 2), row("Overall deductible"), mk("Family")], ("admitted", [], [], [FT, MT])),
        # the boundary: "Out-of-Network:" stands after the first number
        c("m7", "ded_fam", "1800", "USD",
          [q("$1,800"), row("Overall deductible"), mk("family", 3)],
          (REVIEW, ["FIELD_CITATION_INVALID"], [], [FF, MT])),
        c("m8", "ded_fam", "900", "USD", [q("$900"), row("Overall deductible"), mk("family", 2)],
          ("admitted", [], [], [FT, MT])),
        # rule 2: 5 words before the value
        c("m9", "ded_fam", "750", "USD", [q("$750"), row("Overall deductible"), mk("family", 4)],
          (REVIEW, ["FIELD_CITATION_INVALID"], [], [FF, MT])),
        # rule 3: a sentence end before the value
        c("m10", "ded_fam", "650", "USD", [q("$650"), row("Overall deductible"), mk("family", 5)],
          (REVIEW, ["FIELD_CITATION_INVALID"], [], [FF, MT])),
        # must not change: a field without markers, where a marker item fails and adds no flag
        c("m11", "ded_plain", "800", "USD",
          [q("$800"), row("Overall deductible"), mk("family")],
          (REVIEW, ["FIELD_CITATION_INVALID"], [], [FF, MF])),
    ],
)  # fmt: skip

vector(
    "128-column-and-marker-escapes",
    "The two cases of #539 lane 0 in one packet. The plain row 'Supply current 2 mA At maximum "
    "VDD 2' gave supply_current_typ = 2 in spec 0.11. With columns, the value has no column, so "
    "it goes to review. In an answer cell with two amounts, a competing marker word at the value "
    "sends the wrong field to review, and the marker item admits the right one (spec 0.12, #540).",
    "Supply current 2 mA At maximum VDD 2\n\n"
    "Overall deductible\t$500 person / $1,000 family\n",
    {
        "fields": {
            "ityp": {"type": "number", "multiple": True, "aliases": ["Supply current"],
                     "columns": ["Typ."]},
            "ded_ind": {**DED, "markers": ["person"]},
            "ded_fam": {**DED, "markers": ["family"]},
        }
    },
    [
        c("n1", "ityp", "2", None, [q("2 mA"), row("Supply current")], (*COLUMN, [], [FT])),
        c("n2", "ded_ind", "1000", "USD", [q("$1,000"), row("Overall deductible")],
          (REVIEW, ["FIELD_CITATION_INVALID", "MARKER_OTHER_FIELD"], [], [FF])),
        c("n3", "ded_fam", "1000", "USD",
          [q("$1,000"), row("Overall deductible"), mk("family")], ("admitted", [], [], [FT, MT])),
        c("n4", "ded_ind", "500", "USD", [q("$500"), row("Overall deductible")],
          ("admitted", [], [], [FT])),
    ],
)  # fmt: skip

for name, member, words, why in [
    ("schema-columns-blank", "columns", ["Typ.", " "], "a blank column word"),
    (
        "schema-markers-equal",
        "markers",
        ["Family", "family"],
        "two marker words that are equal after the fold of each letter",
    ),
    ("schema-columns-empty", "columns", [], "an empty list of column words"),
]:
    INVALID.append(
        {
            "name": name,
            "description": f"A field with {why} breaks the rule of SPEC 2.3: `{member}` follows "
            "the rules of `keys` (spec 0.12, #540).",
            "document": "x",
            "schema": {"fields": {"f": {"type": "number", "aliases": ["f"], member: words}}},
            "policy": None,
        }
    )

# ---------------------------------------------------------------- read doubt (spec 0.12, #535)
DOUBT_DOC = (
    "Scanned invoice\n\nTotal due\t$1,250\nTax\t$80\nShipping\t$45\nDiscount\t$15\nFee\t$90\n"
)
DOUBT_FIELDS = {
    "fields": {
        "total": money("USD", "Total due"),
        "tax": money("USD", "Tax"),
        "ship": money("USD", "Shipping"),
        "disc": money("USD", "Discount"),
        "fee": money("USD", "Fee"),
    }
}


def doubt(quote: str, confidence: float, n: int = 1) -> dict[str, Any]:
    """A doubt entry (SPEC §2.1) on the n-th occurrence of ``quote``."""
    return q(quote, n, NO_TEXT, confidence=confidence)


DOUBTS = [
    doubt("1,250", 0.42),
    doubt("Tax", 0.3),
    doubt("\t", 0.5, 3),  # the tab between "Shipping" and "$45"
    doubt("15", 0.6),
    doubt("Fee", 0.2),
]
READ_DOUBT = (REVIEW, ["READ_DOUBT"])

vector(
    "131-read-doubt",
    "A packet's doubt list holds the spans that a reader read with a low confidence, as OCR "
    "does. A document item of the candidate that passes its check and shares a byte with a "
    "doubt span below policy.min_read_confidence (default 1) flags READ_DOUBT. A doubt span "
    "that no cited item touches flags nothing, and a candidate that fails a check is rejected "
    "as before (spec 0.12, #535).",
    DOUBT_DOC,
    DOUBT_FIELDS,
    [
        # admitted in spec 0.11: the packet had no doubt list
        c("rd1", "total", "1250", "USD", [q("$1,250"), row("Total due")], READ_DOUBT),
        c("rd2", "tax", "80", "USD", [q("$80"), row("Tax")], READ_DOUBT),
        c("rd3", "disc", "15", "USD", [q("$15"), row("Discount")], READ_DOUBT),
        # must not change: the doubt span on the tab shares no byte with a cited item
        c("rd4", "ship", "45", "USD", [q("$45"), row("Shipping")]),
        # must not change: the doubt span on "Fee" is not cited
        c("rd5", "fee", "90", "USD", [q("$90")]),
        # must not change: the value fails step 10
        c("rd6", "tax", "81", "USD", [q("$80"), row("Tax")],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
    ],
    doubt=DOUBTS,
)  # fmt: skip

vector(
    "132-read-doubt-limit",
    "policy.min_read_confidence sets the limit: a doubt span flags READ_DOUBT only when its "
    "confidence is below the limit. With 0.4, the spans of 0.42 and 0.6 flag nothing, and the "
    "span of 0.3 still flags (spec 0.12, #535).",
    DOUBT_DOC,
    DOUBT_FIELDS,
    [
        c("rl1", "total", "1250", "USD", [q("$1,250"), row("Total due")]),
        c("rl2", "tax", "80", "USD", [q("$80"), row("Tax")], READ_DOUBT),
        c("rl3", "disc", "15", "USD", [q("$15"), row("Discount")]),
    ],
    policy={"min_read_confidence": 0.4},
    doubt=DOUBTS,
)  # fmt: skip

BAD_DOC = "Fee\t$90 é\n"  # the e with an acute accent is bytes 8 and 9
for name, entries, why in [
    ("doubt-not-list", {"start": 0, "end": 3, "confidence": 0.5}, "a doubt that is not a list"),
    ("doubt-order", [{"start": 4, "end": 7, "confidence": 0.5},
                     {"start": 0, "end": 3, "confidence": 0.5}], "two spans out of text order"),
    ("doubt-overlap", [{"start": 0, "end": 5, "confidence": 0.5},
                       {"start": 4, "end": 7, "confidence": 0.5}], "two spans that overlap"),
    ("doubt-empty", [{"start": 3, "end": 3, "confidence": 0.5}], "an empty span"),
    ("doubt-boundary", [{"start": 9, "end": 10, "confidence": 0.5}],
     "a span that starts inside a character"),
    ("doubt-past-end", [{"start": 4, "end": 99, "confidence": 0.5}],
     "a span past the end of the text"),
    ("doubt-confidence-high", [{"start": 0, "end": 3, "confidence": 1.5}],
     "a confidence above 1"),
    ("doubt-confidence-string", [{"start": 0, "end": 3, "confidence": "0.5"}],
     "a confidence that is a string"),
    ("doubt-extra-key", [{"start": 0, "end": 3, "confidence": 0.5, "word": "Fee"}],
     "an entry with another key"),
]:  # fmt: skip
    INVALID.append(
        {
            "name": name,
            "description": f"A doubt list with {why} breaks the rule of SPEC 2.1 "
            "(spec 0.12, #535).",
            "document": BAD_DOC,
            "schema": {"fields": {"fee": USD}},
            "policy": None,
            "doubt": entries,
        }
    )
INVALID.append(
    {
        "name": "policy-min-read-confidence-high",
        "description": "policy.min_read_confidence is a number in [0, 1] (SPEC 2.4, spec 0.12, "
        "#535).",
        "document": BAD_DOC,
        "schema": {"fields": {"fee": USD}},
        "policy": {"min_read_confidence": 1.5},
    }
)

# ---------------------------------------------------------------- space groups (spec 0.12, #427)
NOT_IN = ("rejected", ["VALUE_NOT_IN_EVIDENCE"])

vector(
    "129-space-groups",
    "On a line that holds a tab, a number token can group its digits in threes with one space, "
    "no-break space, thin space or narrow no-break space between the groups, as in "
    "'36 428 426'. A tab ends the token, so two cells never join. On a line with no tab, two "
    "spaces, or a group of other than 3 digits, the space ends the token as before. A span that "
    "starts inside a grouped token reads no value, and a candidate value never uses space "
    "groups. A number character other than 0 to 9 after the match, and the 000 of a currency "
    "scale at its start, make no grouped token (spec 0.12, #427).",
    "Statement of financial position\n\n"
    "Cost of sales\t36 428 426\t34 805 221\n"
    "Total assets\t3 087 950\t2 845 032\n"
    "Total liabilities\t15\u202f734\u202f323\n"
    "Revenue\t1\u00a0250\n"
    "Total equity 6 857 593\n"
    "Inventories\t12 3456\n"
    "Trade payables\t1  234\n"
    "Provisions\t1 234\u0968\n"
    "Other reserves\t\u00a3000 456 789\n",
    {"fields": {"zar": money("ZAR", "Cost of sales", "Total assets", "Total liabilities",
                             "Revenue", "Total equity", "Inventories", "Trade payables",
                             "Provisions", multiple=True),
                "gbp": money("GBP", "Other reserves", multiple=True)}},
    [
        # rejected with VALUE_NOT_IN_EVIDENCE in spec 0.11
        c("ns1", "zar", "36428426", "ZAR", [q("36 428 426"), row("Cost of sales")]),
        c("ns2", "zar", "2845032", "ZAR", [q("2 845 032"), row("Total assets")]),
        c("ns3", "zar", "15734323", "ZAR",
          [q("15\u202f734\u202f323"), row("Total liabilities")]),
        c("ns4", "zar", "1250", "ZAR", [q("1\u00a0250"), REV]),
        # must not change: the line holds no tab
        c("ns5", "zar", "6857593", "ZAR", [q("6 857 593"), row("Total equity")], NOT_IN),
        # must not change: a group of 4 digits, and two spaces, end the token
        c("ns6", "zar", "123456", "ZAR", [q("12 3456"), row("Inventories")], NOT_IN),
        c("ns7", "zar", "1234", "ZAR", [q("1  234"), row("Trade payables")], NOT_IN),
        # must not change: the span starts inside the token 36 428 426
        c("ns8", "zar", "428426", "ZAR", [q("428 426"), row("Cost of sales")], NOT_IN),
        # a candidate value never uses space groups
        c("ns9", "zar", "36 428 426", "ZAR", [q("36 428 426"), row("Cost of sales")],
          ("rejected", ["TYPE_INVALID"])),
        # must not change: a number character other than 0 to 9 after the match
        c("ns10", "zar", "1234", "ZAR", [q("1 234"), row("Provisions")], NOT_IN),
        # the 000 of a currency scale starts no grouped token
        c("ns11", "gbp", "456789", "GBP", [q("000 456 789"), row("Other reserves")], NOT_IN),
    ],
)  # fmt: skip

# ---------------------------------------------------------------- code scales (spec 0.12, #568)
vector(
    "130-code-scale",
    "Scale form 4: a code scale whose currency is the field's unit. A code scale is a code of "
    "the currency table in capitals, or R for ZAR, directly followed by a scale suffix or by "
    "'000, as in 'SEKm', 'CHF'000' or 'R\u2019000'. It gives the item its scale. A code scale of "
    "another currency gives the scale but fails the check. 'MSEK' holds no code scale, and a "
    "code scale makes no heading scale. A code scale cut from a longer word, as SEKm in MSEKm, "
    "fails the check (spec 0.12, #568).",
    "Consolidated income statement\n"
    "SEKm\tNote\t2025\t2024\n"
    "Net sales\t3\t46,613\t48,352\n"
    "Gross income\t\t14,099\t14,299\n\n"
    "Statement of financial position\tR\u2019000\tR\u2019000\n"
    "Total assets\t22 591 916\t21 004 117\n"
    "Inventories\t3,100\t2,950\n\n"
    "CHF'000\t2025\nRevenue\t5,200\n\n"
    "MSEK\t2025\nOther income\t7,700\n"
    "\nMSEKm in thousands\t2025\nOther costs\t5\n",
    {"fields": {"sek": money("SEK", "Net sales", "Gross income", "Other income",
                             "Other costs", multiple=True),
                "chf": money("CHF", "Net sales", "Revenue", multiple=True),
                "zar": money("ZAR", "Total assets", "Inventories", multiple=True)}},
    [
        # rejected with VALUE_NOT_IN_EVIDENCE in spec 0.11
        c("cs1", "sek", "46613000000", "SEK",
          [q("46,613"), row("Net sales"), scale_item("SEKm")], DERIVED),
        c("cs2", "sek", "14099000000", "SEK",
          [q("14,099"), row("Gross income"), scale_item("SEKm"), unit_item("SEK")], DERIVED),
        c("cs3", "zar", "22591916000", "ZAR",
          [q("22 591 916"), row("Total assets"), scale_item("R\u2019000")], DERIVED),
        c("cs4", "zar", "3100000", "ZAR",
          [q("3,100"), row("Inventories"), scale_item("R\u2019000")], DERIVED),
        c("cs5", "chf", "5200000", "CHF", [q("5,200"), REV, scale_item("CHF'000")], DERIVED),
        # rejected in spec 0.11: SEKm is no form of CHF, and R is a form of ZAR only
        c("cs6", "chf", "48352000000", "CHF",
          [q("48,352"), row("Net sales"), scale_item("SEKm")], SCALE_FAILS),
        c("cs7", "sek", "14299000", "SEK",
          [q("14,299"), row("Gross income"), scale_item("R\u2019000")], SCALE_FAILS),
        # must not change: a letter stands before SEK, so MSEK holds no code scale
        c("cs8", "sek", "7700000000", "SEK",
          [q("7,700"), row("Other income"), scale_item("MSEK")], NOT_IN),
        # must not change: SEKm makes no heading scale, so the scale is missing
        c("cs9", "sek", "48352000000", "SEK", [q("48,352"), row("Net sales")],
          (REVIEW, ["PART_MISSING"], ["scale"])),
        # admitted with VALUE_DERIVED before this rule: SEKm cut from MSEKm is no code scale
        c("cs10", "sek", "5000000", "SEK",
          [q("5", 9), row("Other costs"), q("SEKm in thousands", role="scale")], SCALE_FAILS),
        c("cs11", "sek", "5000000", "SEK",
          [q("5", 9), row("Other costs"), scale_item("SEKm in thousands")], SCALE_FAILS),
        # must not change: the derivation reads the first scale of the item text, 10^6
        c("cs12", "sek", "5000", "SEK",
          [q("5", 9), row("Other costs"), q("SEKm in thousands", role="scale")], NOT_IN),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- a dropped sign (spec 0.12, #569)
SIGN_DROPPED = (REVIEW, ["SIGN_DROPPED"])

vector(
    "133-sign-dropped",
    "On a field with a currency unit, a positive value with no sign item at a token printed "
    "with a leading - or the minus sign goes to review with SIGN_DROPPED, and is not rejected. "
    "A negative value at that token, and a positive value at a token in brackets, do not change. "
    "On a field whose unit is not a currency unit, the positive value is still rejected "
    "(spec 0.12, #569).",
    "Income statement\n\n"
    "Revenue\t9,852\n"
    "Cost of goods sold\t-3,266\n"
    "Other costs\t\u221245\n"
    "Distribution costs\t(120)\n"
    "Lowest temperature\t-40\n",
    {"fields": {"zar": money("ZAR", "Cost of goods sold", "Other costs", "Distribution costs",
                             multiple=True),
                "temp": {"type": "number", "unit": "C", "multiple": False,
                         "aliases": ["Lowest temperature"]}}},
    [
        # rejected with VALUE_NOT_IN_EVIDENCE in spec 0.11
        c("sd1", "zar", "3266", "ZAR", [q("-3,266"), row("Cost of goods sold")], SIGN_DROPPED),
        c("sd2", "zar", "45", "ZAR", [q("\u221245"), row("Other costs")], SIGN_DROPPED),
        # must not change: the value keeps the sign
        c("sd3", "zar", "-3266", "ZAR", [q("-3,266"), row("Cost of goods sold")]),
        # must not change: brackets already give both signs (§4.6)
        c("sd4", "zar", "120", "ZAR", [q("(120)"), row("Distribution costs")]),
        # must not change: C is no currency unit
        c("sd5", "temp", "40", "C", [q("-40"), row("Lowest temperature")], NOT_IN),
        # must not change: no token has the absolute value 3267
        c("sd6", "zar", "3267", "ZAR", [q("-3,266"), row("Cost of goods sold")], NOT_IN),
    ],
)  # fmt: skip

vector(
    "134-sign-dropped-span",
    "A dropped sign on a decimal value and on a value without a row of its own. When the span "
    "also holds a token that equals the value, the sign is not dropped and the candidate is "
    "admitted as before (spec 0.12, #569).",
    "Cash flow statement\n\n"
    "Interest paid\t-1,250.50\n"
    "Net change\t-500\t500\n",
    {"fields": {"zar": money("ZAR", "Interest paid", "Net change", multiple=True)}},
    [
        # rejected with VALUE_NOT_IN_EVIDENCE in spec 0.11
        c("sp1", "zar", "1250.5", "ZAR", [q("-1,250.50"), row("Interest paid")], SIGN_DROPPED),
        c("sp2", "zar", "500", "ZAR", [q("-500"), row("Net change")], SIGN_DROPPED),
        # must not change: a token in the span equals the value
        c("sp3", "zar", "500", "ZAR", [q("-500\t500"), row("Net change")]),
        # must not change: the value keeps the sign
        c("sp4", "zar", "-1250.5", "ZAR", [q("-1,250.50"), row("Interest paid")]),
    ],
)  # fmt: skip


vector(
    "154-signed-evidence-start",
    "A citation that starts inside a signed token reads no number (SPEC §4.1, #621).",
    "Balance: -100 USD",
    {"fields": {"balance": USD, "change": USD}},
    [
        c("a", "balance", "100", "USD", {"text": "-100 USD"}, SIGN_DROPPED),
        c("b", "balance", "100", "USD", {"text": "100 USD"}, ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("c", "balance", "100", "USD", q("100 USD", text=NO_TEXT), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("d", "change", "-100", "USD", q("-100 USD")),
    ],
    policy={"reanchor": False},
)  # fmt: skip

vector(
    "155-signed-evidence-reference",
    "The Unicode minus belongs to the number in a reference, with or without re-anchoring (#621).",
    "See the balance sheet.",
    {"fields": {"balance": USD}},
    [
        c("a", "balance", "100", "USD", q("100 USD", source="reference", ref="balance"),
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("b", "balance", "-100", "USD", q("\u2212100 USD", source="reference", ref="balance")),
    ],
    references=[{"id": "balance", "text": "Balance: \u2212100 USD"}],
)  # fmt: skip

vector(
    "156-hyphen-number-boundary",
    "A minus after a letter or number is separate from the next number (SPEC §4.1, #621).",
    "Code X-100 USD\n\nRange 2-100 USD",
    {"fields": {"amount": USD, "range_max": USD | {"comparator": "range"}}},
    [
        c("a", "amount", "100", "USD", q("100 USD")),
        c("b", "range_max", "100", "USD", q("100 USD", 2)),
    ],
)


vector(
    "157-sign-at-field-boundary",
    "A signed number still blocks a field item that ends after its minus sign (SPEC §4.6).",
    "Revenue -100 compared with expenses 200 USD.\n\n"
    "Revenue \u2212100 compared with expenses 300 USD.",
    {"fields": {"revenue": USD | {"aliases": ["Revenue"], "multiple": True}}},
    [
        c("a", "revenue", 200, "USD", [q("200 USD"), row("Revenue -")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
        c("b", "revenue", 300, "USD", [q("300 USD"), row("Revenue \u2212")],
          (REVIEW, ["FIELD_CITATION_INVALID"])),
    ],
)  # fmt: skip

vector(
    "158-sign-at-loss-boundary",
    "A signed number still blocks a loss item that starts after its minus sign (SPEC §4.6).",
    "-100 loss on other items 200 USD.\n\n\u2212100 loss on other items 300 USD.",
    {"fields": {"amount": AMOUNT}, "packs": [FINANCE]},
    [
        c("a", "amount", -200, "USD", [q("200 USD"), q("100 loss", role="sign")],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"])),
        c("b", "amount", -300, "USD", [q("300 USD"), q("100 loss", 2, role="sign")],
          (REVIEW, ["SIGN_CITATION_INVALID", "VALUE_DERIVED"])),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- the digit limit (spec 0.12, #580)
BIG = "9" * 999990

vector(
    "135-scale-digit-limit",
    "A scale that gives a value with more than 1,000,000 digits before the decimal point gives "
    "the token no scaled value. The candidate is rejected, and admit raises no error. A scaled "
    "value under the limit in the same document is admitted (spec 0.12, #580).",
    "Cost 5 trillion USD.\n" + BIG + " trillion USD\n",
    {"fields": {"cost": {"type": "number", "unit": "USD", "multiple": True}}},
    [
        c("dl1", "cost", "5000000000000", "USD", [q("5 trillion USD")]),
        # spec 0.11 code raised decimal.Overflow here
        c("dl2", "cost", "1", "USD", [q(BIG + " trillion USD", text=NO_TEXT)], NOT_IN),
    ],
)  # fmt: skip


# ---------------------------------------------------------------- proposer and agreement (spec 0.12, #509)
CUR = "Supply current Typ 1 mA Max 2 mA. Standby 2 mA."
CUR_SCHEMA = {"fields": {"current": {"type": "number", "unit": "mA"}}}
STRUCTURE = {"proposers": {"structure": "corroborate"}}
ALONE = (REVIEW, ["NOT_CORROBORATED"])
INVALID_CANDIDATE = ("rejected", ["CANDIDATE_INVALID"])
SPAN = (REVIEW, ["OTHER_SPAN"])


def by(proposer: str | None, expect: tuple[str, list[str]] = ADMIT) -> tuple[Any, ...]:
    """The expected decision, with its ``proposer`` (SPEC §5, spec 0.12, #509)."""
    return (*expect, None, None, proposer)


vector(
    "137-proposer-recorded",
    "The decision records the candidate's proposer. With no proposers in the policy, the "
    "proposer changes nothing (spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("p1", "current", 1, "mA", [q("1 mA")], by("m1"), proposer="m1"),
    ],
)  # fmt: skip

vector(
    "138-corroborate-alone",
    "A candidate of a corroborate proposer with no other candidate goes to review with "
    "NOT_CORROBORATED (spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("s1", "current", 1, "mA", [q("1 mA")], by("structure", ALONE), proposer="structure"),
    ],
    policy=STRUCTURE,
)  # fmt: skip

vector(
    "139-corroborate-agree",
    "A candidate of another proposer with the same value at the same span agrees, so the "
    "corroborate candidate is admitted (spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("s1", "current", 1, "mA", [q("1 mA")], by("structure"), proposer="structure"),
        c("m1", "current", 1, "mA", [q("1 mA")], by("model"), proposer="model"),
    ],
    policy=STRUCTURE,
)  # fmt: skip

vector(
    "140-corroborate-unnamed",
    "A candidate with no proposer counts as one more proposer. Its span shares bytes with the "
    "corroborate candidate's span, so it agrees, and both are admitted (spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("s1", "current", 1, "mA", [q("1 mA")], by("structure"), proposer="structure"),
        c("m1", "current", 1, "mA", [q("Typ 1 mA")], by(None)),
    ],
    policy=STRUCTURE,
)  # fmt: skip

vector(
    "141-corroborate-other-span",
    "Two proposers give the same value at spans that do not overlap. The value 2 under Max and "
    "the value 2 of Standby are not the same reading, so there is no agreement, and both get "
    "OTHER_SPAN (spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("s1", "current", 2, "mA", [q("2 mA", 1)],
          by("structure", (REVIEW, ["NOT_CORROBORATED", "OTHER_SPAN"])), proposer="structure"),
        c("m1", "current", 2, "mA", [q("2 mA", 2)], by("model", SPAN), proposer="model"),
    ],
    policy=STRUCTURE,
)  # fmt: skip

vector(
    "142-corroborate-same-proposer",
    "Two candidates of the same proposer never agree, so a reader cannot confirm itself "
    "(spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("s1", "current", 1, "mA", [q("1 mA")], by("structure", ALONE), proposer="structure"),
        c("s2", "current", 1, "mA", [q("1 mA")], by("structure", ALONE), proposer="structure"),
    ],
    policy=STRUCTURE,
)  # fmt: skip

vector(
    "143-admit-other-span",
    "With no corroborate proposer, two proposers that give the same value at other spans are "
    "admitted, as in spec 0.11 (spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("a1", "current", 2, "mA", [q("2 mA", 1)], by("a"), proposer="a"),
        c("b1", "current", 2, "mA", [q("2 mA", 2)], by("b"), proposer="b"),
    ],
)  # fmt: skip

vector(
    "144-corroborate-rejected-agreement",
    "A rejected candidate never agrees (spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("s1", "current", 1, "mA", [q("1 mA")], by("structure", ALONE), proposer="structure"),
        c("m1", "current", 1, "mA", [q("Standby")], by("model", NOT_IN), proposer="model"),
    ],
    policy=STRUCTURE,
)  # fmt: skip

vector(
    "145-corroborate-other-value",
    "A candidate of another proposer with another value does not agree. Both get "
    "CONFLICTING_CANDIDATES, and the corroborate candidate also gets NOT_CORROBORATED "
    "(spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("s1", "current", 1, "mA", [q("1 mA")],
          by("structure", (REVIEW, ["CONFLICTING_CANDIDATES", "NOT_CORROBORATED"])),
          proposer="structure"),
        c("m1", "current", 2, "mA", [q("2 mA")], by("model", (REVIEW, ["CONFLICTING_CANDIDATES"])),
          proposer="model"),
    ],
    policy=STRUCTURE,
)  # fmt: skip

vector(
    "146-corroborate-reference",
    "The same bytes in a reference are another text, so a candidate whose value item is in the "
    "reference does not agree with a candidate in the document (spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("s1", "current", 1, "mA", [q("1 mA")], by("structure", ALONE), proposer="structure"),
        c("m1", "current", 1, "mA", [q("1 mA", source="reference", ref="sheet")], by("model"),
          proposer="model"),
    ],
    policy=STRUCTURE,
    references=[{"id": "sheet", "text": CUR}],
)  # fmt: skip

vector(
    "147-corroborate-keyed",
    "On a keyed field, agreement needs the same key. The model candidate for adults agrees with "
    "the structure candidate for adults, and not with the one for children. A model candidate "
    "for children at the adults value passes with KEY_NOT_AT_VALUE, so it and the structure "
    "candidate for children get OTHER_SPAN (spec 0.12, #509).",
    "Adults take 2 mg. Children take 2 mg.",
    {"fields": {"dose": {"type": "number", "unit": "mg", "keys": ["adults", "children"]}}},
    [
        c("k1", "dose", 2, "mg", [q("Adults take 2 mg")], by("structure"), key="adults",
          proposer="structure"),
        c("k2", "dose", 2, "mg", [q("Children take 2 mg")],
          by("structure", (REVIEW, ["NOT_CORROBORATED", "OTHER_SPAN"])), key="children",
          proposer="structure"),
        c("k3", "dose", 2, "mg", [q("2 mg")], by("model"), key="adults", proposer="model"),
        c("k4", "dose", 2, "mg", [q("2 mg")],
          by("model", (REVIEW, ["KEY_NOT_AT_VALUE", "OTHER_SPAN"])), key="children",
          proposer="model"),
    ],
    policy=STRUCTURE,
)  # fmt: skip

vector(
    "148-proposer-invalid",
    "A proposer that is blank or not a string makes the candidate invalid, and the decision "
    "records no proposer (spec 0.12, #509).",
    CUR,
    CUR_SCHEMA,
    [
        c("v1", "current", 1, "mA", [q("1 mA")], by(None, INVALID_CANDIDATE), proposer=""),
        c("v2", "current", 1, "mA", [q("1 mA")], by(None, INVALID_CANDIDATE), proposer=" "),
        c("v3", "current", 1, "mA", [q("1 mA")], by(None, INVALID_CANDIDATE), proposer=5),
        c("v4", "current", 1, "mA", [q("1 mA")], by(None, INVALID_CANDIDATE), proposer=[]),
    ],
)  # fmt: skip

INVALID.extend(
    [
        {
            "name": f"policy-proposers-{name}",
            "description": f"The policy is invalid: {why} (SPEC §2.4, spec 0.12, #509).",
            "document": CUR,
            "schema": CUR_SCHEMA,
            "policy": {"proposers": proposers},
        }
        for name, why, proposers in [
            ("not-object", "proposers is not an object", []),
            ("blank-id", "a proposer id is blank", {" ": "admit"}),
            ("bad-action", "a proposer's action is not admit or corroborate",
             {"structure": "trust"}),
            ("null-action", "a proposer's action is null", {"structure": None}),
        ]
    ]
)  # fmt: skip

# ---------------------------------------------------------------- a minus in the next cell (spec 0.12, #586)
vector(
    "149-tab-minus-both",
    "A tab, then a minus directly before a digit, is the sign of the next table cell, not a range "
    "dash. So neither negative value is a range (SPEC §4.2, spec 0.12, #586).",
    "Loss\t-3415\t-2980",
    {"fields": {"a": {"type": "integer"}, "b": {"type": "integer"}}},
    [
        c("tm1", "a", -3415, None, [q("-3415")], ADMIT),
        c("tm2", "b", -2980, None, [q("-2980")], ADMIT),
    ],
)  # fmt: skip

vector(
    "150-tab-minus-after-positive",
    "A positive value before a tab and a negative next cell is not a range "
    "(SPEC §4.2, spec 0.12, #586).",
    "Loss\t3415\t-2980",
    {"fields": {"a": {"type": "integer"}}},
    [c("tm3", "a", 3415, None, [q("3415")], ADMIT)],
)  # fmt: skip

vector(
    "151-tab-dash-cell-range",
    "A dash with whitespace after it is still a connector after a tab "
    "(SPEC §4.2, spec 0.12, #586).",
    "Loss\t10\t-\t20",
    {"fields": {"a": {"type": "integer"}}},
    [c("tm4", "a", 10, None, [q("10")], (REVIEW, ["QUALIFIED_VALUE"]))],
)  # fmt: skip

vector(
    "152-space-minus-range",
    "A minus directly before a digit is still a connector when no tab stands before it "
    "(SPEC §4.2, spec 0.12, #586).",
    "Loss 10 -20",
    {"fields": {"a": {"type": "integer"}}},
    [c("tm5", "a", 10, None, [q("10")], (REVIEW, ["QUALIFIED_VALUE"]))],
)  # fmt: skip

vector(
    "153-tab-minus-currency-range",
    "A minus before a currency sign is still a connector after a tab, because no digit directly "
    "follows it (SPEC §4.2, spec 0.12, #586).",
    "Loss\t-$3,415\t-$2,980",
    {"fields": {"a": USD}},
    [c("tm6", "a", 3415, "USD", [q("$3,415")], (REVIEW, ["QUALIFIED_VALUE"]))],
)  # fmt: skip


vector(
    "export-invoice",
    "Only the two admitted facts appear. Spans count UTF-8 bytes after a non-ASCII character.",
    "Café invoice\nItems: 2\nBoxes: 3\nEstimate: up to 4\n",
    {"fields": {name: {"type": "integer"} for name in ("items", "boxes", "estimate", "weight")}},
    [
        c("a", "items", 2, evidence=q("2")),
        c("b", "boxes", 3, evidence={"text": "3"}),
        c("c", "estimate", 4, evidence=q("4"), expect=(REVIEW, ["QUALIFIED_VALUE"])),
        c("d", "weight", 8, evidence=q("2"), expect=("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
    ],
    export=[
        {"field": "items", "value": "2", "key": None, "unit": None, "source": "document",
         "span": {"start": 21, "end": 22}},
        {"field": "boxes", "value": "3", "key": None, "unit": None, "source": "document",
         "span": {"start": 30, "end": 31}},
    ],
)  # fmt: skip

EXPORT_URL = "https://example.org/stock"
vector(
    "export-citation-sources",
    "A reference span belongs to the reference. Policy admissions can have no text span.",
    "Stock ledger",
    {"fields": {name: {"type": "integer"} for name in ("crates", "pallets", "shelves")}},
    [
        c("a", "crates", 5, evidence={"source": "reference", "ref": "stock", "text": "5"}),
        c("b", "pallets", 6, evidence=ext("Pallets: 6", EXPORT_URL),
          expect=("admitted", ["ADMITTED_BY_POLICY"])),
        c("c", "shelves", 7, evidence=know("Shelves: 7"),
          expect=("admitted", ["ADMITTED_BY_POLICY"])),
    ],
    policy={"sources": {"external": {"allow": [EXPORT_URL]}, "knowledge": "admit"}},
    references=[{"id": "stock", "text": "Crates: 5"}],
    export=[
        {"field": "crates", "value": "5", "key": None, "unit": None, "source": "reference",
         "ref": "stock", "span": {"start": 8, "end": 9}},
        {"field": "pallets", "value": "6", "key": None, "unit": None, "source": "external",
         "url": EXPORT_URL, "span": None},
        {"field": "shelves", "value": "7", "key": None, "unit": None, "source": "knowledge",
         "span": None},
    ],
)  # fmt: skip


# ---------------------------------------------------------------- dates (SPEC §4.11, #612)
ALL_FORMATS = ["YYYY-MM-DD", "D/M/YYYY", "M/D/YYYY", "D.M.YYYY", "D Month YYYY", "Month D, YYYY"]
NOT_IN_DATE = ("rejected", ["VALUE_NOT_IN_EVIDENCE"])


def date(*formats: str, **members: Any) -> dict[str, Any]:
    """A date field with these formats (SPEC §4.11)."""
    return {"type": "date", "formats": list(formats), **members}


vector(
    "159-date-formats",
    "A date field reads a date mention in each format of SPEC 4.11 and admits the value in the "
    "normal form. A one-digit day or month, an ordinal suffix, an abbreviated month name with a "
    "dot, a month name in capitals and a line break in a mention are allowed. A wrong ordinal "
    "suffix, a mention with no year, and a mention next to a digit or a letter give no date. A "
    "value that is not in the normal form, or is not a real date, is TYPE_INVALID. A date in a "
    "format that the field does not list is DATE_FORMAT_UNDECLARED, and a date after the "
    "maximum is DATE_OUT_OF_RANGE (#612).",
    "In force from 1 July 2025. Signed 2025-06-15. Filed on 15/06/2025, posted 6/20/2025 and "
    "stamped 21.6.2025. The board met on June 2, 2025 and again on 3rd Jul. 2025. "
    "Reviewed 9 AUGUST 2025. Due by 30\nSeptember 2025. Paid Sept 5 2025. Closed 1th May 2025. "
    "Ref 12025-07-01 and 2025-07-01T10:00.\n",
    {"fields": {"day": date(*ALL_FORMATS, multiple=True),
                "iso": date("YYYY-MM-DD", maximum="2025-06-30", multiple=True)}},
    [
        c("d1", "day", "2025-07-01", None, [q("1 July 2025")]),
        c("d2", "day", "2025-06-15", None, [q("2025-06-15")]),
        c("d3", "day", "2025-06-15", None, [q("15/06/2025")]),
        c("d4", "day", "2025-06-20", None, [q("6/20/2025")]),
        c("d5", "day", "2025-06-21", None, [q("21.6.2025")]),
        c("d6", "day", "2025-06-02", None, [q("June 2, 2025")]),
        c("d7", "day", "2025-07-03", None, [q("3rd Jul. 2025")]),
        c("d8", "day", "2025-07-01", None, [q("In force from 1 July 2025.")]),
        c("d9", "day", "2025-08-09", None, [q("9 AUGUST 2025")]),
        c("d10", "day", "2025-09-30", None, [q("30\nSeptember 2025")]),
        c("d11", "day", "2025-09-05", None, [q("Sept 5 2025")]),
        # the value is not a date in the normal form
        c("d12", "day", "2025-7-1", None, [q("1 July 2025")], ("rejected", ["TYPE_INVALID"])),
        c("d13", "day", "2025-02-29", None, [q("1 July 2025")], ("rejected", ["TYPE_INVALID"])),
        c("d14", "day", 20250701, None, [q("1 July 2025")], ("rejected", ["TYPE_INVALID"])),
        # the text gives another date, or no date
        c("d15", "day", "2025-01-07", None, [q("1 July 2025")], NOT_IN_DATE),
        c("d16", "day", "2025-07-01", None, [q("1 July")], NOT_IN_DATE),
        c("d17", "day", "2025-05-01", None, [q("1th May 2025")], NOT_IN_DATE),
        # a digit before the mention, and a letter after it
        c("d18", "day", "2025-07-01", None, [q("2025-07-01")], NOT_IN_DATE),
        c("d19", "day", "2025-07-01", None, [q("2025-07-01", 2)], NOT_IN_DATE),
        # a field with one format: the date in another format, and a date after the maximum
        c("d20", "iso", "2025-06-15", None, [q("2025-06-15")]),
        c("d21", "iso", "2025-06-15", None, [q("15/06/2025")],
          ("rejected", ["DATE_FORMAT_UNDECLARED"])),
        c("d22", "iso", "2025-07-01", None, [q("1 July 2025")],
          ("rejected", ["DATE_OUT_OF_RANGE"])),
    ],
)  # fmt: skip

ORDER_DOC = "Issued 03/04/2025, that is 3 April 2025. Renewed 03/03/2025. Expires 13/04/2025.\n"
ORDER_SCHEMA = {
    "fields": {
        "both": date("D/M/YYYY", "M/D/YYYY", multiple=True),
        "dmy": date("D/M/YYYY", multiple=True),
        "iso": date("YYYY-MM-DD", multiple=True),
        "mix": date("D/M/YYYY", "M/D/YYYY", "D Month YYYY", multiple=True),
    }
}
AMBIGUOUS = (REVIEW, ["DATE_AMBIGUOUS"])
UNDECLARED = ("rejected", ["DATE_FORMAT_UNDECLARED"])
vector(
    "160-date-order",
    "With D/M/YYYY and M/D/YYYY, a mention whose day and month are both 12 or less, and differ, "
    "reads as two dates. The value is then at an ambiguous mention, and the decision gets "
    "DATE_AMBIGUOUS. A mention with one reading, or another mention in the span that gives the "
    "value, admits. A mention that gives the value only in a format that the field does not list "
    "is DATE_FORMAT_UNDECLARED (#612).",
    ORDER_DOC,
    ORDER_SCHEMA,
    [
        c("o1", "both", "2025-04-03", None, [q("03/04/2025")], AMBIGUOUS),
        c("o2", "both", "2025-03-04", None, [q("03/04/2025")], AMBIGUOUS),
        c("o3", "both", "2025-03-03", None, [q("03/03/2025")]),
        c("o4", "both", "2025-04-13", None, [q("13/04/2025")]),
        c("o5", "dmy", "2025-04-03", None, [q("03/04/2025")]),
        c("o6", "dmy", "2025-03-04", None, [q("03/04/2025")], UNDECLARED),
        c("o7", "iso", "2025-04-13", None, [q("13/04/2025")], UNDECLARED),
        c("o8", "iso", "2025-04-14", None, [q("13/04/2025")], NOT_IN_DATE),
        c("o9", "mix", "2025-04-03", None, [q("03/04/2025, that is 3 April 2025")]),
        c("o10", "mix", "2025-04-03", None, [q("03/04/2025")], AMBIGUOUS),
        c("o11", "mix", "2025-03-04", None, [q("03/04/2025, that is 3 April 2025")], AMBIGUOUS),
    ],
)  # fmt: skip

vector(
    "161-date-outside",
    "On the outside path, an external item holds a date value when step 10 passes in its text. "
    "DATE_AMBIGUOUS reads the text of the deciding item. A mention in a format that the field "
    "does not list holds no value, so no item holds it (#612).",
    ORDER_DOC,
    ORDER_SCHEMA,
    [
        c("x1", "both", "2025-04-03", None, ext("Issued 03/04/2025."),
          (REVIEW, ["DATE_AMBIGUOUS", "ADMITTED_BY_POLICY"])),
        c("x2", "dmy", "2025-04-03", None, ext("Issued 03/04/2025."),
          ("admitted", ["ADMITTED_BY_POLICY"])),
        c("x3", "dmy", "2025-03-04", None, ext("Issued 03/04/2025."), NOT_IN_DATE),
        c("x4", "both", "2025-04-03", None, [q("03/04/2025"), ext("Issued 3 April 2025.")],
          AMBIGUOUS),
    ],
    policy={"sources": {"external": {"allow": [URL]}}},
)  # fmt: skip

RANGE_DOC = (
    "Effective date: 1 July 2025\nLapse date: 31 December 2101\nStart: 1 January 1989\n"
    "Floor: 1 January 1990\nCeiling: 31 December 2100\n"
)
OUT_OF_RANGE = ("rejected", ["DATE_OUT_OF_RANGE"])
vector(
    "162-date-range",
    "minimum and maximum of a date field are dates in the normal form, and both are inclusive. A "
    "value outside them is DATE_OUT_OF_RANGE, before the text is read. A field item names the "
    "field at the mention. A sign item on a date field fails, as on a string field (#612).",
    RANGE_DOC,
    {"fields": {"effective": date("D Month YYYY", minimum="1990-01-01", maximum="2100-12-31",
                                  aliases=["Effective date"], multiple=True)}},
    [
        c("r1", "effective", "2025-07-01", None,
          [q("1 July 2025"), q("Effective date", role="field")], ("admitted", [], [], [FT])),
        c("r2", "effective", "2101-12-31", None, [q("31 December 2101")], OUT_OF_RANGE),
        c("r3", "effective", "1989-01-01", None, [q("1 January 1989")], OUT_OF_RANGE),
        c("r4", "effective", "2101-12-31", None, [q("1 July 2025")], OUT_OF_RANGE),
        c("r5", "effective", "1990-01-01", None, [q("1 January 1990")]),
        c("r6", "effective", "2100-12-31", None, [q("31 December 2100")]),
        c("r7", "effective", "2025-07-01", None,
          [q("1 July 2025"), q("Lapse date", role="field")],
          (REVIEW, ["FIELD_CITATION_INVALID"], [], [FF])),
        c("r8", "effective", "2025-07-01", None,
          [q("1 July 2025"), q("Effective", role="sign")],
          (REVIEW, ["SIGN_CITATION_INVALID"], [], [("sign", False)])),
    ],
)  # fmt: skip

vector(
    "163-date-marker",
    "A marker item names the field at the date mention, and a marker word of another field "
    "next to the mention gives MARKER_OTHER_FIELD, as at a number token (SPEC 4.6, 4.11, #612).",
    "Renewal\tperson 1 July 2025\tfamily 2 July 2025\n",
    {"fields": {"person": date("D Month YYYY", markers=["person"], multiple=True),
                "family": date("D Month YYYY", markers=["family"], multiple=True)}},
    [
        c("m1", "person", "2025-07-01", None, [q("1 July 2025"), mk("person")],
          ("admitted", [], [], [("marker", True)])),
        c("m2", "person", "2025-07-01", None, [q("1 July 2025")]),
        c("m3", "person", "2025-07-02", None, [q("2 July 2025")],
          (REVIEW, ["MARKER_OTHER_FIELD"])),
        c("m4", "person", "2025-07-02", None, [q("2 July 2025"), mk("family")],
          (REVIEW, ["MARKER_OTHER_FIELD"], [], [("marker", False)])),
        c("m5", "family", "2025-07-02", None, [q("2 July 2025")]),
    ],
)  # fmt: skip

vector(
    "164-date-column",
    "A column item names the column of the field at the date mention. A date in another column, "
    "or a candidate with no column item and no field item, gets COLUMN_NOT_AT_VALUE "
    "(SPEC 4.6, 4.11, #612).",
    "Item\tTyp.\tMax.\nLaunch\t1 July 2025\t9 July 2025\n",
    {"fields": {"typ": date("D Month YYYY", columns=["Typ."], multiple=True)}},
    [
        c("k1", "typ", "2025-07-01", None, [q("1 July 2025"), col("Typ.")],
          ("admitted", [], [], [("column", True)])),
        c("k2", "typ", "2025-07-09", None, [q("9 July 2025"), col("Typ.")],
          (REVIEW, ["COLUMN_NOT_AT_VALUE"], [], [("column", False)])),
        c("k3", "typ", "2025-07-01", None, [q("1 July 2025")],
          (REVIEW, ["COLUMN_NOT_AT_VALUE"])),
    ],
)  # fmt: skip

for name, why, field in [
    ("date-no-formats", "a date field with no formats", {"type": "date"}),
    ("date-formats-empty", "an empty formats list", date()),
    ("date-formats-string", "formats that is a string",
     {"type": "date", "formats": "D/M/YYYY"}),
    ("date-format-unknown", "a format that the table does not list", date("DD/MM/YY")),
    ("date-format-twice", "a format listed twice", date("D/M/YYYY", "D/M/YYYY")),
    ("date-bound-short", "a bound that is not in the normal form",
     date("YYYY-MM-DD", minimum="2025-7-1")),
    ("date-bound-not-real", "a bound that is not a real date",
     date("YYYY-MM-DD", maximum="2025-02-30")),
    ("date-bound-number", "a bound that is a number", date("YYYY-MM-DD", maximum=2100)),
    ("date-unit", "a date field with a unit", date("YYYY-MM-DD", unit="d")),
    ("date-comparator", "a date field with the comparator ge",
     date("YYYY-MM-DD", comparator="ge")),
    ("formats-on-integer", "formats on an integer field",
     {"type": "integer", "formats": ["YYYY-MM-DD"]}),
]:  # fmt: skip
    INVALID.append(
        {
            "name": name,
            "description": f"The schema has {why} (SPEC §4.11, #612).",
            "document": "Signed 2025-06-15.",
            "schema": {"fields": {"day": field}},
            "policy": None,
        }
    )
INVALID.append(
    {
        "name": "date-relation",
        "description": "A relation names a date field (SPEC §2.3, §4.11, #612).",
        "document": "Signed 2025-06-15.",
        "schema": {
            "fields": {"day": date("YYYY-MM-DD"), "n": {"type": "integer"}},
            "relations": [{"id": "r", "total": "n", "parts": [{"field": "day"}]}],
        },
        "policy": None,
    }
)


# ---------------------------------------------------------------- records and document sets (SPEC §4.12, §4.13, #613)
# A record line is (field, record, outcome, codes), with `members` and `replaced` where given.
RNA = (REVIEW, ["RECORD_NOT_ADMITTED"])
PRICE = {"type": "number", "unit": "USD", "required": True}


def items(required: bool = False) -> dict[str, Any]:
    """The rows of a price list (SPEC §4.12)."""
    return {
        "type": "record",
        "required": required,
        "members": {
            "code": {"type": "string", "required": True},
            "description": {"type": "string"},
            "unit_price": PRICE,
        },
    }


def m(
    cid: str,
    member: str,
    record: Any,
    value: Any,
    quote: str,
    n: int = 1,
    expect: tuple[Any, ...] = ADMIT,
    ref: str | None = None,
) -> dict[str, Any]:
    """A candidate for the member ``member`` of ``items`` in ``record``. ``ref`` cites a
    reference."""
    where = {} if ref is None else {"source": "reference", "ref": ref}
    unit = "USD" if member == "unit_price" else None
    return c(cid, f"items.{member}", value, unit, [q(quote, n, **where)], expect, record=record)


def rec(
    record: str,
    outcome: str = "admitted",
    codes: list[str] | None = None,
    field: str = "items",
    **want: Any,
) -> dict[str, Any]:
    """A record line of the receipt (SPEC §5). ``want`` can give ``members``, ``replaced``,
    ``source`` and ``ref``."""
    return {"field": field, "record": record, "outcome": outcome, "codes": codes or [], **want}


PRICE_DOC = (
    "Price list 2026\nA-100 Hinge $4.20\nB-200 Bracket $12.50\nC-300 Latch $7.75\n"
    "Fee: delivery $9.00\n"
)
vector(
    "165-record-members",
    "A record field holds the rows of a price list. Each member candidate names its record and is "
    "decided as the value of a field. A record with each required member admitted is admitted, "
    "also when an optional member has no value. A row without its code is RECORD_MEMBER_MISSING "
    "and rejected, and a row with two codes is RECORD_MEMBER_CONFLICT. Each value that passed, of "
    "a record that is not admitted, gets RECORD_NOT_ADMITTED. A member candidate with no record is "
    "RECORD_INVALID, and a candidate for the record field itself is FIELD_UNKNOWN. A required "
    "record field with no record that is not rejected is in coverage. A record that is not a "
    "string is RECORD_INVALID on a member field, and ignored on another field. A record with no "
    "value that passed is RECORD_MEMBER_MISSING, also when no member is required (#613).",
    PRICE_DOC,
    {"fields": {
        "items": items(required=True),
        "fees_note": {"type": "string"},
        "notes": {"type": "record", "required": True, "members": {"text": {"type": "string"}}},
        "fees": {"type": "record", "required": True, "members": {
            "name": {"type": "string", "required": True}, "amount": PRICE}},
    }},
    [
        m("a1", "code", "r1", "A-100", "A-100"),
        m("a2", "description", "r1", "Hinge", "Hinge"),
        m("a3", "unit_price", "r1", "4.20", "$4.20"),
        m("a4", "code", "r2", "B-200", "B-200"),
        m("a5", "unit_price", "r2", "12.50", "$12.50"),
        # a row without its code
        m("a6", "description", "r3", "Latch", "Latch", expect=RNA),
        m("a7", "unit_price", "r3", "7.75", "$7.75", expect=RNA),
        # a row with two codes
        m("a8", "code", "r4", "A-100", "A-100", expect=RNA),
        m("a9", "code", "r4", "C-300", "C-300", expect=RNA),
        m("a10", "unit_price", "r4", "7.75", "$7.75", expect=RNA),
        # no record, the record field itself, a record that is not a string
        c("a11", "items.code", "C-300", None, [q("C-300")], ("rejected", ["RECORD_INVALID"])),
        c("a12", "items", "A-100", None, [q("A-100")], ("rejected", ["FIELD_UNKNOWN"]),
          record="r1"),
        m("a13", "code", 5, "C-300", "C-300", expect=("rejected", ["RECORD_INVALID"])),
        # a record that is not a string, on a field that is not a member field: ignored
        c("a16", "fees_note", "delivery", None, [q("delivery")], record=7),
        # a record with only optional members and no value that passed
        c("a17", "notes.text", "rush", None, [q("Hinge")], ("rejected", ["VALUE_NOT_IN_EVIDENCE"]),
          record="n1"),
        # a record whose one value is rejected
        m("a14", "unit_price", "r5", "4.25", "$4.20",
          expect=("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        # a fee without its amount
        c("a15", "fees.name", "delivery", None, [q("delivery")], RNA, record="f1"),
    ],
    coverage=[{"field": "fees", "code": "REQUIRED_FIELD_MISSING"},
              {"field": "notes", "code": "REQUIRED_FIELD_MISSING"}],
    records=[
        rec("f1", "rejected", ["RECORD_MEMBER_MISSING"], field="fees",
            members={"name": "delivery", "amount": None}),
        rec("r1", members={"code": "A-100", "description": "Hinge", "unit_price": "4.2"},
            source="document", ref=None, replaced=False),
        rec("r2", members={"code": "B-200", "description": None, "unit_price": "12.5"}),
        rec("r3", "rejected", ["RECORD_MEMBER_MISSING"],
            members={"code": None, "description": "Latch", "unit_price": "7.75"}),
        rec("r4", REVIEW, ["RECORD_MEMBER_CONFLICT"],
            members={"code": None, "description": None, "unit_price": "7.75"}),
        rec("r5", "rejected", ["RECORD_MEMBER_MISSING"], source=None, ref=None,
            members={"code": None, "description": None, "unit_price": None}),
        rec("n1", "rejected", ["RECORD_MEMBER_MISSING"], field="notes", members={"text": None}),
    ],
)  # fmt: skip

SET_DOC = (
    "Price list 2026\nA-100 Hinge $4.20\nB-200 Bracket $12.50\nC-300 Latch $7.75\n"
    "C-300 Latch, brass $7.95\n"
)
CORR = (
    "Corrigendum 1 to the price list 2026.\nB-200 Bracket: read $14.00.\n"
    "D-400 Clamp: read $3.10.\nE-500 Hook.\n"
)
CORRIGENDUM = {"id": "corrigendum", "check": "replace", "field": "items", "member": "code"}
ONE_CODE = {"id": "one_code", "check": "unique", "field": "items", "member": "code"}
vector(
    "166-record-set",
    "A price list and its corrigendum are a document set: the corrigendum is a reference at set "
    "position 1. With the replace check, the corrigendum row of B-200 replaces the price list "
    "row, and the unique check then finds B-200 one time. The corrigendum row of D-400 changes a "
    "row that the price list does not have, so it is SET_REPLACES_NOTHING. The two rows of C-300 "
    "in the price list are SET_DUPLICATE. A corrigendum row without its price is "
    "RECORD_MEMBER_MISSING, and a row with a code from the price list and a price from the "
    "corrigendum is RECORD_SOURCE_MIXED and takes no part in the checks (#613).",
    SET_DOC,
    {"fields": {"items": items()}, "checks": [CORRIGENDUM, ONE_CODE]},
    [
        m("b1", "code", "p1", "A-100", "A-100"),
        m("b2", "unit_price", "p1", "4.20", "$4.20"),
        m("b3", "code", "p2", "B-200", "B-200"),
        m("b4", "unit_price", "p2", "12.50", "$12.50"),
        m("b5", "code", "p3", "C-300", "C-300", expect=RNA),
        m("b6", "unit_price", "p3", "7.75", "$7.75", expect=RNA),
        m("b7", "code", "p4", "C-300", "C-300", 2, expect=RNA),
        m("b8", "unit_price", "p4", "7.95", "$7.95", expect=RNA),
        m("b9", "code", "k1", "B-200", "B-200", ref="corr-1"),
        m("b10", "unit_price", "k1", "14.00", "$14.00", ref="corr-1"),
        m("b11", "code", "k2", "D-400", "D-400", expect=RNA, ref="corr-1"),
        m("b12", "unit_price", "k2", "3.10", "$3.10", expect=RNA, ref="corr-1"),
        m("b13", "code", "k3", "E-500", "E-500", expect=RNA, ref="corr-1"),
        m("b14", "code", "m1", "A-100", "A-100", expect=RNA),
        m("b15", "unit_price", "m1", "14.00", "$14.00", expect=RNA, ref="corr-1"),
    ],
    references=[{"id": "corr-1", "text": CORR, "set": 1}],
    records=[
        rec("k1", source="reference", ref="corr-1", replaced=False,
            members={"code": "B-200", "description": None, "unit_price": "14"}),
        rec("k2", REVIEW, ["SET_REPLACES_NOTHING"], source="reference", ref="corr-1"),
        rec("k3", "rejected", ["RECORD_MEMBER_MISSING"]),
        rec("m1", REVIEW, ["RECORD_SOURCE_MIXED"], source=None, ref=None),
        rec("p1", replaced=False),
        rec("p2", source="document", ref=None, replaced=True,
            members={"code": "B-200", "description": None, "unit_price": "12.5"}),
        rec("p3", REVIEW, ["SET_DUPLICATE"]),
        rec("p4", REVIEW, ["SET_DUPLICATE"]),
    ],
    checks=[("corrigendum", False, ["k2"]), ("one_code", False, ["p3", "p4"])],
)  # fmt: skip

SAME_PRICE = {"id": "same_price", "check": "agree", "field": "items", "member": "code",
              "compare": ["unit_price", "description"]}  # fmt: skip
vector(
    "167-record-conflict",
    "A price list and a catalogue at set position 1 give A-100 with two prices. With the agree "
    "check on the price, both rows are SET_CONFLICT. The two rows of B-200 have one price, and a "
    "description that only one of them gives is not compared. A row of a reference that is not "
    "in the set takes no part in the check (#613).",
    "Price list 2026\nA-100 Hinge $4.20\nB-200 Bracket $12.50\n",
    {"fields": {"items": items()}, "checks": [SAME_PRICE]},
    [
        m("c1", "code", "p1", "A-100", "A-100", expect=RNA),
        m("c2", "unit_price", "p1", "4.20", "$4.20", expect=RNA),
        m("c3", "code", "p2", "B-200", "B-200"),
        m("c4", "unit_price", "p2", "12.50", "$12.50"),
        m("c5", "code", "q1", "A-100", "A-100", expect=RNA, ref="catalogue"),
        m("c6", "unit_price", "q1", "4.40", "$4.40", expect=RNA, ref="catalogue"),
        m("c7", "code", "q2", "B-200", "B-200", ref="catalogue"),
        m("c8", "unit_price", "q2", "12.50", "$12.50", ref="catalogue"),
        m("c9", "description", "q2", "Bracket", "Bracket", ref="catalogue"),
        m("c10", "code", "n1", "A-100", "A-100", ref="notes"),
        m("c11", "unit_price", "n1", "5.00", "$5.00", ref="notes"),
    ],
    references=[
        {"id": "catalogue", "text": "Catalogue 2026\nA-100 Hinge $4.40\nB-200 Bracket $12.50\n",
         "set": 1},
        {"id": "notes", "text": "Notes\nA-100 Hinge $5.00\n"},
    ],
    records=[
        rec("n1", source="reference", ref="notes"),
        rec("p1", REVIEW, ["SET_CONFLICT"]),
        rec("p2"),
        rec("q1", REVIEW, ["SET_CONFLICT"]),
        rec("q2", members={"code": "B-200", "description": "Bracket", "unit_price": "12.5"}),
    ],
    checks=[("same_price", False, ["p1", "q1"])],
)  # fmt: skip

AMEND = {"id": "amend", "check": "replace", "field": "items", "member": "code"}
vector(
    "168-record-amend-twice",
    "Two corrigenda at set positions 1 and 2 change the price of A-100. The row of the second "
    "corrigendum replaces the rows of the price list and of the first corrigendum. The second "
    "corrigendum also gives G-700, which no earlier document has: SET_REPLACES_NOTHING. A row "
    "with two prices is RECORD_MEMBER_CONFLICT, and a blank record is RECORD_INVALID (#613).",
    "Price list 2026\nA-100 Hinge $4.20\nF-600 Spring $0.80\n",
    {"fields": {"items": items()}, "checks": [AMEND]},
    [
        m("d1", "code", "p1", "A-100", "A-100"),
        m("d2", "unit_price", "p1", "4.20", "$4.20"),
        m("d3", "code", "k1", "A-100", "A-100", ref="corr-1"),
        m("d4", "unit_price", "k1", "4.30", "$4.30", ref="corr-1"),
        m("d5", "code", "j1", "A-100", "A-100", ref="corr-2"),
        m("d6", "unit_price", "j1", "4.40", "$4.40", ref="corr-2"),
        m("d7", "code", "j2", "G-700", "G-700", expect=RNA, ref="corr-2"),
        m("d8", "unit_price", "j2", "0.15", "$0.15", expect=RNA, ref="corr-2"),
        m("d9", "code", "p2", "F-600", "F-600", expect=RNA),
        m("d10", "unit_price", "p2", "0.80", "$0.80", expect=RNA),
        m("d11", "unit_price", "p2", "4.20", "$4.20", expect=RNA),
        m("d12", "code", "  ", "F-600", "F-600", expect=("rejected", ["RECORD_INVALID"])),
    ],
    references=[
        {"id": "corr-2", "text": "Corrigendum 2.\nA-100 Hinge: read $4.40.\nG-700 Pin: read $0.15.\n",
         "set": 2},
        {"id": "corr-1", "text": "Corrigendum 1.\nA-100 Hinge: read $4.30.\n", "set": 1},
    ],
    records=[
        rec("j1", replaced=False),
        rec("j2", REVIEW, ["SET_REPLACES_NOTHING"]),
        rec("k1", replaced=True),
        rec("p1", replaced=True),
        rec("p2", REVIEW, ["RECORD_MEMBER_CONFLICT"], replaced=False,
            members={"code": "F-600", "description": None, "unit_price": None}),
    ],
    checks=[("amend", False, ["j2"])],
)  # fmt: skip

vector(
    "169-record-duplicate",
    "A price list and a supplement at set position 1 both give B-200, and the schema has no "
    "replace check. The unique check gives each row SET_DUPLICATE, and the agree check on the "
    "price gives each row SET_CONFLICT. A row whose code is in a reference and whose price is in "
    "the document is RECORD_SOURCE_MIXED (#613).",
    "Price list 2026\nB-200 Bracket $12.50\nH-800 Nut $0.05\n",
    {"fields": {"items": items()},
     "checks": [{**SAME_PRICE, "compare": ["unit_price"]}, ONE_CODE]},
    [
        m("e1", "code", "p1", "B-200", "B-200", expect=RNA),
        m("e2", "unit_price", "p1", "12.50", "$12.50", expect=RNA),
        m("e3", "code", "s1", "B-200", "B-200", expect=RNA, ref="supplement"),
        m("e4", "unit_price", "s1", "13.00", "$13.00", expect=RNA, ref="supplement"),
        m("e5", "code", "x1", "H-800", "H-800", expect=RNA, ref="memo"),
        m("e6", "unit_price", "x1", "0.05", "$0.05", expect=RNA),
    ],
    references=[
        {"id": "supplement", "text": "Supplement 2026\nB-200 Bracket $13.00\n", "set": 1},
        {"id": "memo", "text": "Memo: H-800\n"},
    ],
    records=[
        rec("p1", REVIEW, ["SET_DUPLICATE", "SET_CONFLICT"]),
        rec("s1", REVIEW, ["SET_DUPLICATE", "SET_CONFLICT"]),
        rec("x1", REVIEW, ["RECORD_SOURCE_MIXED"], source=None, ref=None,
            members={"code": "H-800", "description": None, "unit_price": "0.05"}),
    ],
    checks=[("one_code", False, ["p1", "s1"]), ("same_price", False, ["p1", "s1"])],
)  # fmt: skip


# ------------------------------------------------- a rejected corroborate member (spec 0.13, #736)
TOLL_DOC = "Table 1. Tolls\nLock Toll\nSnell $12.50\nEisenhower n/a\nIroquois free\nBeauharnois\n"
TOLLS = {"fields": {"tolls": {"type": "record", "members": {
    "lock": {"type": "string", "required": True},
    "toll": {"type": "number", "unit": "USD"}}}}}  # fmt: skip
MRR = "RECORD_MEMBER_REJECTED"


def toll(cid: str, member: str, record: str, value: Any, quote: str, proposer: str | None,
         expect: tuple[str, list[str]] = ADMIT) -> dict[str, Any]:  # fmt: skip
    """A candidate for the member ``member`` of ``tolls`` in ``record``, from ``proposer``."""
    unit = "USD" if member == "toll" else None
    extra = {} if proposer is None else {"proposer": proposer}
    return c(cid, f"tolls.{member}", value, unit, [q(quote)], by(proposer, expect),
             record=record, **extra)  # fmt: skip


def toll_row(record: str, lock: str, cell: str | None, value: Any = None,
             expect: tuple[str, list[str]] = ADMIT,
             cell_expect: tuple[str, list[str]] = ADMIT) -> list[dict[str, Any]]:  # fmt: skip
    """One table row: the model and the structure reader each give the lock. The model gives the
    toll ``value`` when it is not None, and the structure reader gives the text ``cell`` of the
    toll cell when it is not None."""
    out = [toll(f"m{record}a", "lock", record, lock, lock, "model", expect),
           toll(f"s{record}a", "lock", record, lock, lock, "structure", expect)]  # fmt: skip
    if value is not None:
        out.append(toll(f"m{record}b", "toll", record, value, cell or "", "model", expect))
    if cell is not None:
        out.append(toll(f"s{record}b", "toll", record, cell if value is None else value,
                        cell, "structure", cell_expect))  # fmt: skip
    return out


def toll_line(record: str, lock: str, toll_value: str | None, outcome: str = "admitted",
              rejected: dict[str, list[str]] | None = None) -> dict[str, Any]:  # fmt: skip
    """A record line of ``tolls``. ``rejected`` is its member ``rejected`` (spec 0.13)."""
    want = {"members": {"lock": lock, "toll": toll_value}, "source": "document", "ref": None,
            "replaced": False}  # fmt: skip
    if rejected is not None:
        want["rejected"] = rejected
    return rec(record, outcome, [MRR] if rejected else [], field="tolls", **want)


vector(
    "170-record-corroborate-null-literal",
    "The structure reader is a corroborate proposer. It gives each cell with text, and the model "
    "gives the cells that it reads. In row 2 the toll cell has the text n/a. Step 3 rejects the "
    "structure candidate with NULL_STRING_LITERAL, and the model gives no toll. The record gets "
    "RECORD_MEMBER_REJECTED and goes to review, and its member rejected gives the code. Each "
    "value of row 2 that passed gets RECORD_NOT_ADMITTED. Row 1 is admitted (spec 0.13, #736).",
    TOLL_DOC,
    TOLLS,
    [
        *toll_row("1", "Snell", "$12.50", "12.50"),
        *toll_row("2", "Eisenhower", "n/a", expect=RNA,
                  cell_expect=("rejected", ["NULL_STRING_LITERAL"])),
    ],
    policy=STRUCTURE,
    records=[
        toll_line("1", "Snell", "12.5"),
        toll_line("2", "Eisenhower", None, REVIEW, {"toll": ["NULL_STRING_LITERAL"]}),
    ],
)  # fmt: skip

vector(
    "171-record-corroborate-type-invalid",
    "The toll cell of row 3 has the text free, which is not a number. The structure candidate is "
    "rejected with TYPE_INVALID, so the record gets RECORD_MEMBER_REJECTED and goes to review. "
    "The rule reads each rejected candidate of a corroborate proposer at a member, not only a "
    "null literal (spec 0.13, #736).",
    TOLL_DOC,
    TOLLS,
    [
        *toll_row("1", "Snell", "$12.50", "12.50"),
        *toll_row("3", "Iroquois", "free", expect=RNA,
                  cell_expect=("rejected", ["TYPE_INVALID"])),
    ],
    policy=STRUCTURE,
    records=[
        toll_line("1", "Snell", "12.5"),
        toll_line("3", "Iroquois", None, REVIEW, {"toll": ["TYPE_INVALID"]}),
    ],
)  # fmt: skip

vector(
    "172-record-empty-cell",
    "The toll cell of row 4 is empty, so neither the model nor the structure reader gives a "
    "candidate for it. No candidate is rejected, and the record is admitted with a null toll, as "
    "in spec 0.12 (spec 0.13, #736).",
    TOLL_DOC,
    TOLLS,
    [
        *toll_row("1", "Snell", "$12.50", "12.50"),
        *toll_row("4", "Beauharnois", None),
    ],
    policy=STRUCTURE,
    records=[toll_line("1", "Snell", "12.5"), toll_line("4", "Beauharnois", None)],
)  # fmt: skip

vector(
    "173-record-rejected-admit-proposer",
    "The policy has a corroborate proposer, but the rejected candidates are not from it. In row "
    "2 the model gives the text n/a as the toll, and in row 3 a candidate with no proposer gives "
    "free. Both are rejected, and no structure candidate is given for these cells. The records "
    "get no code and are admitted with a null toll, as in spec 0.12 (spec 0.13, #736).",
    TOLL_DOC,
    TOLLS,
    [
        *toll_row("2", "Eisenhower", None),
        toll("m2b", "toll", "2", "n/a", "n/a", "model", ("rejected", ["NULL_STRING_LITERAL"])),
        *toll_row("3", "Iroquois", None),
        toll("x3b", "toll", "3", "free", "free", None, ("rejected", ["TYPE_INVALID"])),
    ],
    policy=STRUCTURE,
    records=[toll_line("2", "Eisenhower", None), toll_line("3", "Iroquois", None)],
)  # fmt: skip


# ------------------------------------------- the extra check rejected_member (groundgate 1.4.0, #906)
REJECTED_MEMBER = {"extra_checks": ["rejected_member"]}
REJECTED_ROWS = [
    *toll_row("1", "Snell", "$12.50", "12.50"),
    *toll_row("2", "Eisenhower", None, expect=RNA),
    toll("m2b", "toll", "2", "n/a", "n/a", "model", ("rejected", ["NULL_STRING_LITERAL"])),
    *toll_row("3", "Iroquois", None, expect=RNA),
    toll("x3b", "toll", "3", "free", "free", None, ("rejected", ["TYPE_INVALID"])),
]

vector(
    "234-record-rejected-member",
    "With the extra check rejected_member, a rejected candidate of each proposer sends its record "
    "to review when no candidate of that member passed. In row 2 the model gives n/a as the toll, "
    "and in row 3 a candidate with no proposer gives free. Both records get "
    "RECORD_MEMBER_REJECTED, their member rejected gives the code, and each value of them that "
    "passed gets RECORD_NOT_ADMITTED. Row 1, with a supported toll, is admitted (SPEC §2.4, "
    "§4.12, #906).",
    TOLL_DOC,
    TOLLS,
    REJECTED_ROWS,
    policy=REJECTED_MEMBER,
    records=[
        toll_line("1", "Snell", "12.5"),
        toll_line("2", "Eisenhower", None, REVIEW, {"toll": ["NULL_STRING_LITERAL"]}),
        toll_line("3", "Iroquois", None, REVIEW, {"toll": ["TYPE_INVALID"]}),
    ],
)  # fmt: skip

vector(
    "235-record-rejected-member-absent",
    "The packet of 234 without the extra check. A rejected candidate of a proposer that is not "
    "corroborate gives no code, so each record is admitted with a null toll, as in groundgate "
    "1.3.0 (SPEC §4.12, #906).",
    TOLL_DOC,
    TOLLS,
    [*toll_row("1", "Snell", "$12.50", "12.50"),
     *toll_row("2", "Eisenhower", None),
     toll("m2b", "toll", "2", "n/a", "n/a", "model", ("rejected", ["NULL_STRING_LITERAL"])),
     *toll_row("3", "Iroquois", None),
     toll("x3b", "toll", "3", "free", "free", None, ("rejected", ["TYPE_INVALID"]))],
    records=[toll_line("1", "Snell", "12.5"), toll_line("2", "Eisenhower", None),
             toll_line("3", "Iroquois", None)],
)  # fmt: skip

vector(
    "236-record-rejected-member-passed",
    "With the extra check, a member with one rejected candidate and one candidate that passed "
    "gives no code: two candidates for one member, one right and one wrong, are a normal case. "
    "The record of row 1 is admitted (SPEC §4.12, #906).",
    TOLL_DOC,
    TOLLS,
    [*toll_row("1", "Snell", "$12.50", "12.50"),
     toll("x1b", "toll", "1", "Snell", "Snell", None, ("rejected", ["TYPE_INVALID"]))],
    policy=REJECTED_MEMBER,
    records=[toll_line("1", "Snell", "12.5")],
)  # fmt: skip

vector(
    "237-record-rejected-member-invalid",
    "With the extra check, a member candidate with no record is rejected with RECORD_INVALID and "
    "belongs to no record, so it gives no code. Row 4 has an empty toll cell and no rejected "
    "candidate, and its record is admitted with a null toll (SPEC §4.12, #906).",
    TOLL_DOC,
    TOLLS,
    [*toll_row("4", "Beauharnois", None),
     c("x4b", "tolls.toll", "0", "USD", [q("Beauharnois")], ("rejected", ["RECORD_INVALID"]))],
    policy=REJECTED_MEMBER,
    records=[toll_line("4", "Beauharnois", None)],
)  # fmt: skip


# ------------------------------------------------- a null member at a cell with text (spec 1.0, #820)
STATS_TAB = "Item\t2024\t2025\nProduction, mine\t1,200\t1,300\nConsumption, apparent\t900\t1,100\n"
STATS_TEXT = "Item  2024  2025\nProduction, mine  1,200  1,300\nConsumption, apparent  900  1,100\n"
STATS = {"fields": {"stats": {"type": "record", "members": {
    "item": {"type": "string", "aliases": ["Item"]},
    "y2024": {"type": "number", "aliases": ["2024"]},
    "y2025": {"type": "number", "aliases": ["2025"]}}}}}  # fmt: skip
MRU = "RECORD_MEMBER_UNREAD"


def stat(cid: str, member: str, record: str, value: str, n: int = 1,
         expect: tuple[str, list[str]] = ADMIT, ref: str | None = None) -> dict[str, Any]:  # fmt: skip
    """A candidate for the member ``member`` of ``stats`` in ``record``, with the n-th
    occurrence of ``value`` as its quote. ``ref`` cites a reference."""
    where = {} if ref is None else {"source": "reference", "ref": ref}
    return c(cid, f"stats.{member}", value, None, [q(value, n, **where)], expect, record=record)


def stat_line(record: str, item: str | None, y2024: str | None, y2025: str | None,
              unread: dict[str, tuple[int, int]] | None = None, source: str = "document",
              ref: str | None = None) -> dict[str, Any]:  # fmt: skip
    """A record line of ``stats``. ``unread`` is its member ``unread`` (spec 1.0), as the span
    of the slot of each unread member in UTF-8 bytes."""
    want: dict[str, Any] = {"members": {"item": item, "y2024": y2024, "y2025": y2025},
                            "source": source, "ref": ref, "replaced": False}  # fmt: skip
    if unread is not None:
        want["unread"] = {m: {"start": a, "end": b} for m, (a, b) in unread.items()}
    return rec(record, REVIEW if unread else "admitted", [MRU] if unread else [], field="stats",
               **want)  # fmt: skip


vector(
    "174-record-unread-number-cell",
    "A table of the document has a tab between its cells. Record r1 gives the item and the 2024 "
    "cell of row 2, and gives no 2025 value. Record r2 is a sibling row with 3 slots, and its "
    "2025 value is in slot 2. So the column of y2025 is 2, and slot 2 of the row of r1 holds "
    "1,300. The member y2025 is unread: r1 gets RECORD_MEMBER_UNREAD and goes to review, and "
    "its values get RECORD_NOT_ADMITTED. The member unread gives the span of the cell. Record r2 "
    "has each member and is admitted (spec 1.0, #820).",
    STATS_TAB,
    STATS,
    [
        stat("a1", "item", "r1", "Production, mine", expect=RNA),
        stat("a2", "y2024", "r1", "1,200", expect=RNA),
        stat("b1", "item", "r2", "Consumption, apparent"),
        stat("b2", "y2024", "r2", "900"),
        stat("b3", "y2025", "r2", "1,100"),
    ],
    records=[
        stat_line("r1", "Production, mine", "1200", None, {"y2025": (38, 43)}),
        stat_line("r2", "Consumption, apparent", "900", "1100"),
    ],
)  # fmt: skip

vector(
    "175-record-unread-label-cell",
    "Record r2 gives the two numbers of row 3 and no item. The sibling row r1 has its item in "
    "slot 0, so slot 0 of the row of r2 is the column of the item, and it holds the label "
    "Consumption, apparent. The item is unread, and r2 goes to review (spec 1.0, #820).",
    STATS_TAB,
    STATS,
    [
        stat("a1", "item", "r1", "Production, mine"),
        stat("a2", "y2024", "r1", "1,200"),
        stat("a3", "y2025", "r1", "1,300"),
        stat("b2", "y2024", "r2", "900", expect=RNA),
        stat("b3", "y2025", "r2", "1,100", expect=RNA),
    ],
    records=[
        stat_line("r1", "Production, mine", "1200", "1300"),
        stat_line("r2", None, "900", "1100", {"item": (44, 65)}),
    ],
)  # fmt: skip

vector(
    "176-record-unread-text-row",
    "The same table as a text reading: spaces between the cells and no tab. The slots of a line "
    "are the text before its first number token, then each number token. The column of y2025 "
    "comes from the sibling row r2, and slot 2 of the row of r1 holds 1,300. So r1 goes to "
    "review, as with tabs (spec 1.0, #820).",
    STATS_TEXT,
    STATS,
    [
        stat("a1", "item", "r1", "Production, mine", expect=RNA),
        stat("a2", "y2024", "r1", "1,200", expect=RNA),
        stat("b1", "item", "r2", "Consumption, apparent"),
        stat("b2", "y2024", "r2", "900"),
        stat("b3", "y2025", "r2", "1,100"),
    ],
    records=[
        stat_line("r1", "Production, mine", "1200", None, {"y2025": (42, 47)}),
        stat_line("r2", "Consumption, apparent", "900", "1100"),
    ],
)  # fmt: skip

vector(
    "177-record-unread-header",
    "Only record r1 cites the table, so there is no sibling row. The nearest line above the row, "
    "with no blank line between, has 3 slots and a mention of an alias of each member in its "
    "own slot. The alias 2025 is in slot 2, so the column of y2025 is 2. Slot 2 of the row "
    "holds 1,300, and r1 goes to review (spec 1.0, #820).",
    STATS_TAB,
    STATS,
    [
        stat("a1", "item", "r1", "Production, mine", expect=RNA),
        stat("a2", "y2024", "r1", "1,200", expect=RNA),
    ],
    records=[stat_line("r1", "Production, mine", "1200", None, {"y2025": (38, 43)})],
)  # fmt: skip

vector(
    "178-record-unread-reference",
    "The table is in a reference. The rule reads the text of the record, so a record of a "
    "reference gets the same check. The span of the member unread is in the text of the "
    "reference (spec 1.0, #820).",
    "Annual report. Table 2 is attached.\n",
    STATS,
    [
        stat("a1", "item", "r1", "Production, mine", expect=RNA, ref="t2"),
        stat("a2", "y2024", "r1", "1,200", expect=RNA, ref="t2"),
        stat("b1", "item", "r2", "Consumption, apparent", ref="t2"),
        stat("b2", "y2024", "r2", "900", ref="t2"),
        stat("b3", "y2025", "r2", "1,100", ref="t2"),
    ],
    references=[{"id": "t2", "text": STATS_TAB}],
    records=[
        stat_line("r1", "Production, mine", "1200", None, {"y2025": (38, 43)},
                  source="reference", ref="t2"),
        stat_line("r2", "Consumption, apparent", "900", "1100", source="reference", ref="t2"),
    ],
)  # fmt: skip

vector(
    "179-record-unread-empty-cell",
    "The 2024 cell of row 2 holds only a space. Record r1 gives the item and the 2025 value and "
    "no 2024 value. The sibling row r2 gives the column 1 for y2024, and slot 1 of the row of "
    "r1 has no character that is not whitespace. So r1 gets no code and is admitted with a null "
    "y2024 (spec 1.0, #820).",
    "Item\t2024\t2025\nProduction, mine\t \t1,300\nConsumption, apparent\t900\t1,100\n",
    STATS,
    [
        stat("a1", "item", "r1", "Production, mine"),
        stat("a3", "y2025", "r1", "1,300"),
        stat("b1", "item", "r2", "Consumption, apparent"),
        stat("b2", "y2024", "r2", "900"),
        stat("b3", "y2025", "r2", "1,100"),
    ],
    records=[
        stat_line("r1", "Production, mine", None, "1300"),
        stat_line("r2", "Consumption, apparent", "900", "1100"),
    ],
)  # fmt: skip

vector(
    "180-record-unread-row-not-found",
    "Record r1 cites its item in row 2 and its 2024 value in row 3. The places of its values are "
    "on two lines, so the row is not found, and r1 gets no code for its null y2025. Record r2 "
    "has each member (spec 1.0, #820).",
    STATS_TAB,
    STATS,
    [
        stat("a1", "item", "r1", "Production, mine"),
        stat("a2", "y2024", "r1", "900"),
        stat("b1", "item", "r2", "Consumption, apparent"),
        stat("b2", "y2024", "r2", "900"),
        stat("b3", "y2025", "r2", "1,100"),
    ],
    records=[
        stat_line("r1", "Production, mine", "900", None),
        stat_line("r2", "Consumption, apparent", "900", "1100"),
    ],
)  # fmt: skip

vector(
    "181-record-unread-column-not-known",
    "The table has no header line, and only record r1 cites it. No sibling row and no header "
    "gives the column of y2025, so the column is not known. The gate does not use the order of "
    "the members in the schema, and r1 is admitted with a null y2025 (spec 1.0, #820).",
    "Production, mine\t1,200\t1,300\n",
    STATS,
    [
        stat("a1", "item", "r1", "Production, mine"),
        stat("a2", "y2024", "r1", "1,200"),
    ],
    records=[stat_line("r1", "Production, mine", "1200", None)],
)  # fmt: skip

vector(
    "182-record-unread-columns-disagree",
    "Record r3 gives the value 150 of row 4 as its 2025 value, in slot 1. For r1, the sibling "
    "rows r2 and r3 give the slots 2 and 1 for y2025. They disagree, so the column is not known. "
    "The header names the column, but the gate reads the header only when no sibling row gives "
    "a slot. For r3, the sibling row r2 gives slot 2 for y2025, and its value is in slot 1, so "
    "the check stops. Each record is admitted (spec 1.0, #820).",
    STATS_TAB + "Exports\t150\t175\n",
    STATS,
    [
        stat("a1", "item", "r1", "Production, mine"),
        stat("a2", "y2024", "r1", "1,200"),
        stat("b1", "item", "r2", "Consumption, apparent"),
        stat("b2", "y2024", "r2", "900"),
        stat("b3", "y2025", "r2", "1,100"),
        stat("c1", "item", "r3", "Exports"),
        stat("c3", "y2025", "r3", "150"),
    ],
    records=[
        stat_line("r1", "Production, mine", "1200", None),
        stat_line("r2", "Consumption, apparent", "900", "1100"),
        stat_line("r3", "Exports", None, "150"),
    ],
)  # fmt: skip

vector(
    "183-record-unread-each-member",
    "Each record gives each member, so no member is open, and the rule gives no code (spec 1.0, "
    "#820).",
    STATS_TAB,
    STATS,
    [
        stat("a1", "item", "r1", "Production, mine"),
        stat("a2", "y2024", "r1", "1,200"),
        stat("a3", "y2025", "r1", "1,300"),
        stat("b1", "item", "r2", "Consumption, apparent"),
        stat("b2", "y2024", "r2", "900"),
        stat("b3", "y2025", "r2", "1,100"),
    ],
    records=[
        stat_line("r1", "Production, mine", "1200", "1300"),
        stat_line("r2", "Consumption, apparent", "900", "1100"),
    ],
)  # fmt: skip

vector(
    "184-record-unread-shared-slot",
    "A text reading of a parts list: the code and the name share slot 0, the text before the "
    "price. Record r1 gives each member. Record r2 gives no name, and the sibling row r1 gives "
    "slot 0 as its column. Slot 0 of the row of r2 also holds the code of r2, so the gate cannot "
    "tell if the text there is a name. The name is not unread, and r2 is admitted (spec 1.0, "
    "#820).",
    "Part list\nHG Hinge  4.20\nBK Bracket  12.50\n",
    {"fields": {"parts": {"type": "record", "members": {
        "code": {"type": "string", "required": True}, "name": {"type": "string"},
        "price": {"type": "number"}}}}},
    [
        c("a1", "parts.code", "HG", None, [q("HG")], record="r1"),
        c("a2", "parts.name", "Hinge", None, [q("Hinge")], record="r1"),
        c("a3", "parts.price", "4.20", None, [q("4.20")], record="r1"),
        c("b1", "parts.code", "BK", None, [q("BK")], record="r2"),
        c("b3", "parts.price", "12.50", None, [q("12.50")], record="r2"),
    ],
    records=[
        rec("r1", field="parts", members={"code": "HG", "name": "Hinge", "price": "4.2"}),
        rec("r2", field="parts", members={"code": "BK", "name": None, "price": "12.5"}),
    ],
)  # fmt: skip

# ---------------------------------- a value with two or more places in its row (spec 1.0, #824)
JOBS_ROW = "Employment\t2,000\t1,900\t2,000\t2,000\t1,900"
JOBS_TAB = f"Name\t2021\t2022\t2023\t2024\t2025\n{JOBS_ROW}\nOutput\t50\t52\t54\t56\t58\n"
JOBS = {"fields": {"jobs": {"type": "record", "members": {
    "name": {"type": "string", "aliases": ["Name"]},
    **{f"y{y}": {"type": "number", "aliases": [str(y)]} for y in range(2021, 2026)}}}}}  # fmt: skip


def job(cid: str, member: str, record: str, value: str, quote: str | None = None, n: int = 1,
        expect: tuple[str, list[str]] = ADMIT) -> dict[str, Any]:  # fmt: skip
    """A candidate for ``jobs.<member>``, with the n-th occurrence of ``quote`` (default: the
    value) as its quote."""
    return c(cid, f"jobs.{member}", value, None, [q(quote or value, n)], expect,
             record=record)  # fmt: skip


def job_line(record: str, outcome: str = "admitted", unread: dict[str, tuple[int, int]] | None = None,
             **members: str | None) -> dict[str, Any]:  # fmt: skip
    """A record line of ``jobs``. A member that ``members`` does not give is null."""
    want: dict[str, Any] = {"members": {m: members.get(m) for m in JOBS["fields"]["jobs"]["members"]},
                            "source": "document", "ref": None, "replaced": False}  # fmt: skip
    if unread is not None:
        want["unread"] = {m: {"start": a, "end": b} for m, (a, b) in unread.items()}
    return rec(record, outcome, [MRU] if unread else [], field="jobs", **want)


vector(
    "185-record-unread-repeated-value",
    "The quote of the 2023 value of r1 is its whole row, and 2,000 is in slots 1, 3 and 4 of that "
    "row. So the value has three places. The sibling row r2 gives slot 3 as the column of y2023, "
    "so the place of the value is the 2,000 in slot 3. Record r1 gives no 2025 value, the sibling "
    "row gives slot 5 as its column, and slot 5 of the row of r1 holds 1,900. The member y2025 is "
    "unread, and r1 goes to review. Before #824 the place was the first 2,000, in slot 1, so the "
    "check stopped and r1 stayed admitted (spec 1.0, #824).",
    JOBS_TAB,
    JOBS,
    [
        job("a0", "name", "r1", "Employment", expect=RNA),
        job("a1", "y2021", "r1", "2,000", expect=RNA),
        job("a2", "y2022", "r1", "1,900", expect=RNA),
        job("a3", "y2023", "r1", "2,000", JOBS_ROW, expect=RNA),
        job("a4", "y2024", "r1", "2,000", n=3, expect=RNA),
        job("b0", "name", "r2", "Output"),
        *(job(f"b{i}", f"y{2020 + i}", "r2", v) for i, v in enumerate(["50", "52", "54", "56", "58"], 1)),
    ],
    records=[
        job_line("r1", REVIEW, {"y2025": (65, 70)}, name="Employment", y2021="2000",
                 y2022="1900", y2023="2000", y2024="2000"),
        job_line("r2", name="Output", y2021="50", y2022="52", y2023="54", y2024="56", y2025="58"),
    ],
)  # fmt: skip

vector(
    "186-record-unread-repeated-no-column",
    "The same row with no sibling row. The header names the name in slot 0 and 2025 in slot 5, "
    "and no other member. The 2023 value of r1 has three places, and the column of y2023 is not "
    "known. So the gate cannot tell which 2,000 is the value, the check stops, and r1 is "
    "admitted, although slot 5 holds 1,900 (spec 1.0, #824).",
    f"Name\t\t\t\t\t2025\n{JOBS_ROW}\n",
    JOBS,
    [
        job("a0", "name", "r1", "Employment"),
        job("a3", "y2023", "r1", "2,000", JOBS_ROW),
    ],
    records=[job_line("r1", name="Employment", y2023="2000")],
)  # fmt: skip

vector(
    "187-record-unread-repeated-text-row",
    "A text reading with spaces and no tab. The quote of the 2022 value of r1 is its whole row, "
    "and 73 is in slots 1 and 2. The sibling row r2 gives slot 2 as the column of y2022, so the "
    "place is the second 73. Record r1 gives no 2021 value, its column is slot 1, and slot 1 "
    "holds the first 73. The member y2021 is unread, and r1 goes to review (spec 1.0, #824).",
    "Item  2021  2022  2023\nShare  73  73  69\nTrade  10  12  14\n",
    {"fields": {"share": {"type": "record", "members": {
        "item": {"type": "string", "aliases": ["Item"]},
        **{f"y{y}": {"type": "number", "aliases": [str(y)]} for y in range(2021, 2024)}}}}},
    [
        c("a0", "share.item", "Share", None, [q("Share")], RNA, record="r1"),
        c("a2", "share.y2022", "73", None, [q("Share  73  73  69")], RNA, record="r1"),
        c("a3", "share.y2023", "69", None, [q("69")], RNA, record="r1"),
        c("b0", "share.item", "Trade", None, [q("Trade")], record="r2"),
        c("b1", "share.y2021", "10", None, [q("10")], record="r2"),
        c("b2", "share.y2022", "12", None, [q("12")], record="r2"),
        c("b3", "share.y2023", "14", None, [q("14")], record="r2"),
    ],
    records=[
        rec("r1", REVIEW, [MRU], field="share", unread={"y2021": {"start": 30, "end": 32}},
            members={"item": "Share", "y2021": None, "y2022": "73", "y2023": "69"},
            source="document", ref=None, replaced=False),
        rec("r2", field="share", members={"item": "Trade", "y2021": "10", "y2022": "12",
            "y2023": "14"}, source="document", ref=None, replaced=False),
    ],
)  # fmt: skip

COUNTS = {"fields": {"counts": {"type": "record", "members": {
    "name": {"type": "string", "aliases": ["Name"]},
    "a": {"type": "integer", "aliases": ["A"]},
    "b": {"type": "integer", "aliases": ["B"]}}}}}  # fmt: skip

vector(
    "188-record-unread-integer-member",
    "Member a is an integer. The quote of its value 10 in r1 is the whole row, so before #822 its "
    "place was the span of the quote, the place was not in one slot, and the check stopped. Now "
    "the place of an integer is its number token, in slot 1. The sibling row r2 gives slot 2 as "
    "the column of b, and slot 2 of the row of r1 holds 12. The member b is unread, and r1 goes "
    "to review (spec 1.0, #822).",
    "Name\tA\tB\nFirst\t10\t12\nSecond\t7\t9\n",
    COUNTS,
    [
        c("a0", "counts.name", "First", None, [q("First")], RNA, record="r1"),
        c("a1", "counts.a", "10", None, [q("First\t10\t12")], RNA, record="r1"),
        c("b0", "counts.name", "Second", None, [q("Second")], record="r2"),
        c("b1", "counts.a", "7", None, [q("7")], record="r2"),
        c("b2", "counts.b", "9", None, [q("9")], record="r2"),
    ],
    records=[
        rec("r1", REVIEW, [MRU], field="counts", unread={"b": {"start": 18, "end": 20}},
            members={"name": "First", "a": "10", "b": None}, source="document", ref=None,
            replaced=False),
        rec("r2", field="counts", members={"name": "Second", "a": "7", "b": "9"},
            source="document", ref=None, replaced=False),
    ],
)  # fmt: skip

vector(
    "189-record-unread-integer-empty-cell",
    "The same integer member, and the cell of b in the row of r1 is empty. The place of 10 is its "
    "number token in slot 1, the column of b is slot 2, and slot 2 is empty. So b is not unread, "
    "and r1 is admitted (spec 1.0, #822).",
    "Name\tA\tB\nFirst\t10\t\nSecond\t7\t9\n",
    COUNTS,
    [
        c("a0", "counts.name", "First", None, [q("First")], record="r1"),
        c("a1", "counts.a", "10", None, [q("First\t10\t")], record="r1"),
        c("b0", "counts.name", "Second", None, [q("Second")], record="r2"),
        c("b1", "counts.a", "7", None, [q("7")], record="r2"),
        c("b2", "counts.b", "9", None, [q("9")], record="r2"),
    ],
    records=[
        rec("r1", field="counts", members={"name": "First", "a": "10", "b": None},
            source="document", ref=None, replaced=False),
        rec("r2", field="counts", members={"name": "Second", "a": "7", "b": "9"},
            source="document", ref=None, replaced=False),
    ],
)  # fmt: skip


def _items_with(**member: Any) -> dict[str, Any]:
    out = items()
    out["members"] = {**out["members"], **member}
    return out


for name, why, schema, refs in [
    ("record-member-keys", "a member with keys",
     {"fields": {"items": _items_with(code={"type": "string", "required": True,
                                           "keys": ["2026"]})}}, None),
    ("record-member-multiple", "a member with multiple",
     {"fields": {"items": _items_with(description={"type": "string", "multiple": True})}}, None),
    ("record-member-template", "a member with a template",
     {"fields": {"items": _items_with(description={"type": "string",
                                                  "template": "x/y"})}}, None),
    ("record-nested", "a member that is a record",
     {"fields": {"items": _items_with(parts=items())}}, None),
    ("record-member-name", "a member name with a capital letter",
     {"fields": {"items": _items_with(Code={"type": "string"})}}, None),
    ("record-unit", "a record field with a unit",
     {"fields": {"items": {**items(), "unit": "USD"}}}, None),
    ("record-members-empty", "a record field with no members",
     {"fields": {"items": {"type": "record", "members": {}}}}, None),
    ("record-no-members", "a record field without members", {"fields": {"items": {"type": "record"}}},
     None),
    ("members-on-string", "members on a string field",
     {"fields": {"code": {"type": "string", "members": {"a": {"type": "string"}}}}}, None),
    ("record-relation", "a relation that names a member field",
     {"fields": {"items": items(), "total": {"type": "number", "unit": "USD"}},
      "relations": [{"id": "r", "total": "total", "parts": [{"field": "items.unit_price"}]}]},
     None),
    ("check-kind", "a check of a kind that is not in the list",
     {"fields": {"items": items()}, "checks": [{**ONE_CODE, "check": "sum"}]}, None),
    ("check-not-record", "a check on a field that is not a record field",
     {"fields": {"items": items(), "code": {"type": "string"}},
      "checks": [{**ONE_CODE, "field": "code"}]}, None),
    ("check-member-optional", "a check on a member that is not required",
     {"fields": {"items": items()}, "checks": [{**ONE_CODE, "member": "description"}]}, None),
    ("check-member-unknown", "a check on a member that the field does not have",
     {"fields": {"items": items()}, "checks": [{**ONE_CODE, "member": "sku"}]}, None),
    ("check-agree-no-compare", "an agree check without compare",
     {"fields": {"items": items()}, "checks": [{**ONE_CODE, "check": "agree"}]}, None),
    ("check-compare-on-unique", "a unique check with compare",
     {"fields": {"items": items()}, "checks": [{**ONE_CODE, "compare": ["unit_price"]}]}, None),
    ("check-compare-member", "an agree check that compares its own member",
     {"fields": {"items": items()}, "checks": [{**SAME_PRICE, "compare": ["code"]}]}, None),
    ("check-compare-twice", "an agree check that compares one member two times",
     {"fields": {"items": items()},
      "checks": [{**SAME_PRICE, "compare": ["unit_price", "unit_price"]}]}, None),
    ("check-id-twice", "two checks with one id",
     {"fields": {"items": items()}, "checks": [ONE_CODE, {**CORRIGENDUM, "id": "one_code"}]},
     None),
    ("check-other-key", "a check with another key",
     {"fields": {"items": items()}, "checks": [{**ONE_CODE, "scope": "all"}]}, None),
    ("checks-not-list", "checks that are not a list",
     {"fields": {"items": items()}, "checks": ONE_CODE}, None),
    ("set-zero", "a reference at set position 0",
     {"fields": {"items": items()}}, [{"id": "corr-1", "text": CORR, "set": 0}]),
    ("set-boolean", "a reference whose set is a boolean",
     {"fields": {"items": items()}}, [{"id": "corr-1", "text": CORR, "set": True}]),
    ("set-twice", "two references at one set position",
     {"fields": {"items": items()}},
     [{"id": "corr-1", "text": CORR, "set": 1}, {"id": "corr-2", "text": CORR, "set": 1}]),
]:  # fmt: skip
    INVALID.append(
        {
            "name": name,
            "description": f"The packet has {why} (SPEC §4.12, §4.13, #613).",
            "document": PRICE_DOC,
            "schema": schema,
            "policy": None,
            **({"references": refs} if refs is not None else {}),
        }
    )


# ------------------------------------------------------------- profiles (SPEC §4.10, #639)
# A profile vector has a `profile` in place of `schema`, `policy` and `packs`. The expected
# digest is written by hand: the schema and the policy after defaults, and the profile body of
# SPEC §4.10. This script only hashes them with hashlib and canonical JSON. The data is ASCII
# with integers and short decimals, so sorted json.dumps is JCS here.

PROFILES: list[dict[str, Any]] = []
PROFILE_FIELD = {"aliases": ["Fee"], "columns": None, "comparator": "eq", "keys": None,
                 "markers": None, "maximum": None, "minimum": None, "multiple": False,
                 "required": False, "type": "integer", "unit": "USD"}  # fmt: skip
PROFILE_POLICY = {"judge": None, "min_confidence": None, "min_read_confidence": 1,
                  "proposers": {}, "reanchor": True,
                  "sources": {"external": {"allow": [], "other": "review"},
                              "knowledge": "review"},
                  "unit_window": 24}  # fmt: skip
GOLD = "sha256:" + "ab" * 32


def _sha(prefix: str, obj: Any) -> str:
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256((prefix + text).encode("utf-8")).hexdigest()


def spec_digest(kind: str, obj: Any) -> str:
    """The digest of SPEC §6."""
    return _sha(f"groundgate/1.0:{kind}\0", obj)


def profile(**members: Any) -> dict[str, Any]:
    """A profile with one field ``fee`` and the members that ``members`` gives or replaces."""
    return {"groundgate_profile": 1, "id": "fees-test", "version": "1.0.0",
            "schema": {"fields": {"fee": {**USD, "aliases": ["Fee"]}}}, **members}  # fmt: skip


def profile_vector(name: str, description: str, prof: dict[str, Any], body: dict[str, Any],
                   expect: tuple[Any, ...] = ADMIT) -> None:  # fmt: skip
    """``body`` is the profile body of SPEC §4.10 after defaults, written by hand."""
    PROFILES.append({
        "name": name, "description": description, "document": "Fee\t$90\n", "profile": prof,
        "candidates": [c("p1", "fee", 90, "USD", [q("$90"), q("Fee", role="field")], expect)],
        "receipt_profile": {"id": prof["id"], "version": prof["version"],
                            "sha256": _sha("groundgate-profile/1:", body)},
    })  # fmt: skip


def profile_body(**members: Any) -> dict[str, Any]:
    schema = {"fields": {"fee": PROFILE_FIELD}, "units": {}}
    return {"groundgate_profile": 1, "id": "fees-test", "version": "1.0.0", "description": "",
            "kind": None, "routes": [], "gold_sha256": None,
            "schema_sha256": spec_digest("schema", schema),
            "policy_sha256": spec_digest("policy", PROFILE_POLICY), **members}  # fmt: skip


profile_vector(
    "profile-01-receipt",
    "The receipt names the profile by id, version and digest. The profile gives the schema and "
    "the policy, and the decision is the decision without a profile.",
    profile(),
    profile_body(),
)
MEASURED = {"field": "fee", "route": "checked", "status": "measured", "date": "2026-11-12",
            "documents": 60, "bound": "0.0605"}  # fmt: skip
profile_vector(
    "profile-02-measured-route",
    "A measured route row and the gold set digest change the profile digest, and change no "
    "decision.",
    profile(routes=[MEASURED], gold_sha256=GOLD, description="Fees."),
    profile_body(routes=[MEASURED], gold_sha256=GOLD, description="Fees."),
)
JUDGE = {"id": "j", "digest": "j-1", "clear": {"KEY_NOT_AT_VALUE": 0.9}, "doubt": {}}
profile_vector(
    "profile-03-judge-thresholds",
    "The judge thresholds are in the policy digest, so they change the profile digest. With no "
    "judgment, the decision does not change.",
    profile(policy={"judge": {"id": "j", "digest": "j-1", "clear": {"KEY_NOT_AT_VALUE": 0.9}}}),
    profile_body(policy_sha256=spec_digest("policy", {**PROFILE_POLICY, "judge": JUDGE})),
)
ROWS = [{"field": "fee", "route": "cleared", "status": "draft"},
        {"field": "fee", "route": "checked", "status": "draft"}]  # fmt: skip
profile_vector(
    "profile-04-route-order",
    "The digest reads the route rows sorted by field, then by route.",
    profile(routes=ROWS),
    profile_body(routes=[ROWS[1], ROWS[0]]),
)


def bad_profile(name: str, why: str, prof: Any, **packet: Any) -> None:
    PROFILES.append({"name": name, "description": f"A profile with {why} is invalid (SPEC "
                     "§4.10). The packet gets no receipt.", "document": "Fee\t$90\n",
                     "profile": prof, **packet, "candidates": [], "error": True})  # fmt: skip


bad_profile("profile-bad-format", "groundgate_profile 2 (P1)", profile(groundgate_profile=2))
bad_profile("profile-bad-member", "a member that the format does not list (P1)",
            profile(status="measured"))  # fmt: skip
bad_profile("profile-bad-no-schema", "no schema (P1)",
            {k: v for k, v in profile().items() if k != "schema"})  # fmt: skip
bad_profile("profile-bad-id", "an id with a capital letter (P2)", profile(id="Fees"))
bad_profile("profile-bad-version", "the version 1.0 (P2)", profile(version="1.0"))
bad_profile("profile-bad-description", "a description that is not a text (P3)",
            profile(description=["Fees"]))  # fmt: skip
bad_profile("profile-bad-schema", "a schema that breaks SPEC 2.3 (P4)",
            profile(schema={"fields": {"Fee": USD}}))  # fmt: skip
bad_profile("profile-bad-policy", "a policy that breaks SPEC 2.4 (P4)",
            profile(policy={"unit_window": -1}))  # fmt: skip
bad_profile("profile-bad-kind", "a kind pack that the schema does not name (P5)",
            profile(kind={"id": "filings-x-test", "version": "1.0.0"}))  # fmt: skip
bad_profile("profile-bad-route-field", "a route row for a field that the schema has not (P6)",
            profile(routes=[{"field": "tax", "route": "checked", "status": "draft"}]))  # fmt: skip
bad_profile("profile-bad-route-name", "a route that is not checked or cleared (P6)",
            profile(routes=[{"field": "fee", "route": "judge", "status": "draft"}]))  # fmt: skip
bad_profile("profile-bad-route-twice", "two rows for one route (P6)",
            profile(routes=[ROWS[1], ROWS[1]]))  # fmt: skip
bad_profile("profile-bad-route-status", "the status retired (P6)",
            profile(routes=[{**ROWS[1], "status": "retired"}]))  # fmt: skip
bad_profile("profile-bad-measured-bound", "a measured row with no bound (P6)",
            profile(routes=[{k: v for k, v in MEASURED.items() if k != "bound"}],
                    gold_sha256=GOLD))  # fmt: skip
bad_profile("profile-bad-bound", "a bound above 1 (P6)",
            profile(routes=[{**MEASURED, "bound": "1.5"}], gold_sha256=GOLD))  # fmt: skip
bad_profile("profile-bad-date", "the date 2026-02-30 (P6)",
            profile(routes=[{**MEASURED, "date": "2026-02-30"}], gold_sha256=GOLD))  # fmt: skip
bad_profile("profile-bad-documents", "documents 0 (P6)",
            profile(routes=[{**MEASURED, "documents": 0}], gold_sha256=GOLD))  # fmt: skip
bad_profile("profile-bad-documents-integer", "documents 2^53, above the limit of SPEC 6 (P6)",
            profile(routes=[{**MEASURED, "documents": 2**53}], gold_sha256=GOLD))  # fmt: skip
bad_profile("profile-bad-no-gold", "a measured row and no gold set digest (P7)",
            profile(routes=[MEASURED]))  # fmt: skip
bad_profile("profile-bad-gold", "a gold set digest that is not a digest (P7)",
            profile(gold_sha256="sha256:abc"))  # fmt: skip
bad_profile("profile-bad-beside-schema", "a schema beside it in the packet",
            profile(), schema={"fields": {"fee": USD}})  # fmt: skip


# ------------------------------------------------------------- source pins (SPEC §4.14, #616)
# A pin vector has a `pin` beside the schema. The expected receipt member is written by hand:
# the pin after defaults without `groundgate_pin`, and the pin digest. This script only hashes
# the pin after defaults with hashlib and canonical JSON. The data is ASCII with one integer.

PINS: list[dict[str, Any]] = []
SOURCE_A = "sha256:" + "0a" * 32
SOURCE_B = "sha256:" + "0b" * 32
STANDARD_URL = "https://example.org/standard.pdf"


def pin_vector(name: str, description: str, pin: dict[str, Any], body: dict[str, Any],
               **packet: Any) -> None:  # fmt: skip
    """``body`` is the pin after defaults, written by hand."""
    PINS.append({
        "name": name, "description": description, "document": "Fee\t$90\n",
        "schema": {"fields": {"fee": {**USD, "aliases": ["Fee"]}}}, "pin": pin, **packet,
        "candidates": [c("p1", "fee", 90, "USD", [q("$90"), q("Fee", role="field")], ADMIT)],
        "receipt_pin": {**{k: v for k, v in body.items() if k != "groundgate_pin"},
                        "sha256": _sha("groundgate-pin/1:", body)},
    })  # fmt: skip


FETCHED = {"groundgate_pin": 1, "source_sha256": SOURCE_A, "url": STANDARD_URL,
           "retrieved": "2026-11-09", "edition": "2024 revision 2", "origin": "fetched"}  # fmt: skip

pin_vector(
    "pin-01-fetched",
    "A fetched pin: the receipt holds the pin after defaults and its digest. The decision is the "
    "decision without a pin.",
    FETCHED,
    {"groundgate_pin": 1, "source_sha256": SOURCE_A, "url": STANDARD_URL,
     "retrieved": "2026-11-09", "edition": "2024 revision 2", "origin": "fetched",
     "label": None},
)  # fmt: skip
pin_vector(
    "pin-02-supplied",
    "A copy that a person supplied, with a label because it is not the official copy. It has no "
    "url and no edition.",
    {"groundgate_pin": 1, "source_sha256": SOURCE_B, "retrieved": "2026-11-10",
     "origin": "supplied", "label": "unofficial copy"},
    {"groundgate_pin": 1, "source_sha256": SOURCE_B, "url": None, "retrieved": "2026-11-10",
     "edition": None, "origin": "supplied", "label": "unofficial copy"},
)  # fmt: skip
pin_vector(
    "pin-03-changed-edition",
    "The same URL with another edition, other bytes and a later day: another pin digest than "
    "pin-01-fetched, and the same decision.",
    {**FETCHED, "source_sha256": SOURCE_B, "retrieved": "2027-01-15",
     "edition": "2026 revision 1"},
    {"groundgate_pin": 1, "source_sha256": SOURCE_B, "url": STANDARD_URL,
     "retrieved": "2027-01-15", "edition": "2026 revision 1", "origin": "fetched",
     "label": None},
)  # fmt: skip
pin_vector(
    "pin-04-document-source",
    "A packet with a document source and a pin with the same url.",
    FETCHED,
    {"groundgate_pin": 1, "source_sha256": SOURCE_A, "url": STANDARD_URL,
     "retrieved": "2026-11-09", "edition": "2024 revision 2", "origin": "fetched",
     "label": None},
    document_source=STANDARD_URL,
)  # fmt: skip


def bad_pin(name: str, why: str, pin: Any, **packet: Any) -> None:
    PINS.append({"name": name, "description": f"A pin with {why} is invalid (SPEC §4.14).",
                 "document": "Fee\t$90\n",
                 "schema": {"fields": {"fee": {**USD, "aliases": ["Fee"]}}},
                 "pin": pin, **packet, "candidates": [], "error": True})  # fmt: skip


bad_pin("pin-bad-format", "groundgate_pin 2 (S1)", {**FETCHED, "groundgate_pin": 2})
bad_pin("pin-bad-member", "a member that the format does not list (S1)",
        {**FETCHED, "official": True})  # fmt: skip
bad_pin("pin-bad-no-origin", "no origin (S1)",
        {k: v for k, v in FETCHED.items() if k != "origin"})  # fmt: skip
bad_pin("pin-bad-digest", "a source digest of the wrong form (S2)",
        {**FETCHED, "source_sha256": "sha256:0A"})  # fmt: skip
bad_pin("pin-bad-day", "a retrieval day that is not a real day (S3)",
        {**FETCHED, "retrieved": "2026-02-30"})  # fmt: skip
bad_pin("pin-bad-origin", "the origin mirrored (S4)", {**FETCHED, "origin": "mirrored"})
bad_pin("pin-bad-fetched-no-url", "the origin fetched and no url (S5)",
        {k: v for k, v in FETCHED.items() if k != "url"})  # fmt: skip
bad_pin("pin-bad-fetched-label", "the origin fetched and a label (S5)",
        {**FETCHED, "label": "unofficial copy"})  # fmt: skip
bad_pin("pin-bad-edition", "a blank edition (S5)", {**FETCHED, "edition": " "})
bad_pin("pin-bad-source", "a url that is not the document source of the packet (S6)", FETCHED,
        document_source="https://example.org/other.pdf")  # fmt: skip


# ----------------------------------------------------- places and locators (SPEC §4.15, #614)
# A places vector has a `places` list beside the schema. Each entry is written by hand as
# (word, page, x0, y0, x1, y1): `main` only converts the word to its byte offsets, as it does
# for a quote. Each expected locator is written by hand. The digest is hashlib over canonical
# JSON of integers.

PLACES: list[dict[str, Any]] = []
PLACE_DOC = "Lessor: Example\nHoldings Ltd\nFee\t$90\n"
PLACE_SCHEMA = {"fields": {"lessor": {"type": "string", "aliases": ["Lessor"]},
                           "fee": {**USD, "aliases": ["Fee"]}}}  # fmt: skip
# One page of 612 by 792 points. "Example" is at the end of line 1, and "Holdings Ltd" is on
# line 2. The fee line is line 3.
WORDS_1 = [("Lessor:", 1, 7200, 7200, 11400, 8400), ("Example", 1, 11800, 7200, 16950, 8400),
           ("Holdings", 1, 7200, 8600, 12300, 9800), ("Ltd", 1, 12700, 8600, 14525, 9800),
           ("Fee", 1, 7200, 10000, 9000, 11200), ("$90", 1, 10000, 10000, 12050, 11200)]  # fmt: skip
LESSOR = c("l1", "lessor", "Example Holdings Ltd", None,
           [q("Example\nHoldings Ltd"), q("Lessor", role="field")], ADMIT)  # fmt: skip
FEE = c("f1", "fee", 90, "USD", [q("$90"), q("Fee", role="field")], ADMIT)


def places_vector(name: str, description: str, words: list[tuple[Any, ...]],
                  candidates: list[Any], locators: list[Any], **packet: Any) -> None:  # fmt: skip
    """``locators`` is the expected locator of each candidate, in candidate order."""
    PLACES.append({"name": name, "description": description, "words": words,
                   "candidates": candidates, "locators": locators, **packet})  # fmt: skip


places_vector(
    "places-01-one-line",
    "Digital text: the value $90 is one word, and its locator is the box of that word. The "
    "value of the lessor goes over a line break: one box covers its three words on two lines.",
    WORDS_1,
    [LESSOR, FEE],
    [{"page": 1, "box": [7200, 7200, 16950, 9800]},
     {"page": 1, "box": [10000, 10000, 12050, 11200]}],
)  # fmt: skip
places_vector(
    "places-02-page-break",
    "The words Holdings and Ltd are on page 2. The locator of the lessor is the box of its "
    "words on the first page of the value: the word Example.",
    [*WORDS_1[:2], ("Holdings", 2, 7200, 7200, 12300, 8400), ("Ltd", 2, 12700, 7200, 14525, 8400),
     ("Fee", 2, 7200, 8600, 9000, 9800), ("$90", 2, 10000, 8600, 12050, 9800)],
    [LESSOR, FEE],
    [{"page": 1, "box": [11800, 7200, 16950, 8400]},
     {"page": 2, "box": [10000, 8600, 12050, 9800]}],
)  # fmt: skip
places_vector(
    "places-03-ocr-doubt",
    "OCR text: the reader gives a low confidence for $90, so the value goes to review with "
    "READ_DOUBT. The decision still has its locator, so the person sees the place on the scan.",
    WORDS_1,
    [c("f1", "fee", 90, "USD", [q("$90"), q("Fee", role="field")],
       ("needs_verification", ["READ_DOUBT"]))],
    [{"page": 1, "box": [10000, 10000, 12050, 11200]}],
    doubt=[{"start": 33, "end": 36, "confidence": 0.4}],
)  # fmt: skip
places_vector(
    "places-04-no-word",
    "The places have no word at the value $90, and the rejected candidate has no evidence "
    "span. Each locator is null, and the receipt still names the places digest.",
    WORDS_1[:5],
    [FEE, c("f2", "fee", 95, "USD", [{"text": "$95"}], ("rejected", ["QUOTE_NOT_FOUND"]))],
    [None, None],
)  # fmt: skip
places_vector(
    "places-05-empty",
    "An empty places list is valid. Each locator is null.",
    [],
    [FEE],
    [None],
)


def bad_places(name: str, why: str, places: Any) -> None:
    PLACES.append({"name": name, "description": f"Places with {why} are invalid (SPEC §4.15).",
                   "places": places, "error": True})  # fmt: skip


bad_places("places-bad-float", "a coordinate that is not an integer",
           [[0, 7, 1, 72.5, 7200, 11400, 8400]])  # fmt: skip
bad_places("places-bad-order", "an entry that starts before the end of the entry before it",
           [[8, 15, 1, 11800, 7200, 16950, 8400], [0, 7, 1, 7200, 7200, 11400, 8400]])  # fmt: skip
bad_places("places-bad-page", "the page 0", [[0, 7, 0, 7200, 7200, 11400, 8400]])
bad_places("places-bad-span", "a span that ends after the document",
           [[0, 999, 1, 7200, 7200, 11400, 8400]])  # fmt: skip
bad_places("places-bad-box", "x0 after x1", [[0, 7, 1, 11400, 7200, 7200, 8400]])
bad_places("places-bad-length", "an entry of 6 integers", [[0, 7, 1, 7200, 7200, 11400]])
bad_places("places-bad-boolean", "a boolean in place of the page",
           [[0, 7, True, 7200, 7200, 11400, 8400]])  # fmt: skip
bad_places("places-bad-list", "an object in place of the list", {"words": []})

# ------------------------------------------- completeness of a reading (SPEC §4.16, #615)
# Each expected code is written by hand from §3.1 and §4.16.
READ_DOC = "Annual fee: $90\n"
READ_SCHEMA = {"fields": {"fee": {"type": "integer", "unit": "USD", "aliases": ["Annual fee"]}}}
READ_FEE = c("r1", "fee", 90, "USD", [{"text": "$90"}, {"role": "field", "text": "Annual fee"}])
NOT_READ = ("rejected", ["SOURCE_NOT_READ"])
QUOTE_GONE = ("rejected", ["QUOTE_NOT_FOUND"])
OCR_OFF = {"status": "partial", "missing": [{"page": 2, "reason": "ocr_off"},
                                            {"page": 3, "reason": "ocr_off"}]}  # fmt: skip

vector(
    "completeness-01-complete",
    "A complete reading. The receipt keeps the completeness. A quote that does not occur keeps "
    "the code QUOTE_NOT_FOUND, because the reader read all of the source (SPEC §4.16).",
    READ_DOC,
    READ_SCHEMA,
    [READ_FEE, c("r2", "fee", 95, "USD", [{"text": "$95"}], QUOTE_GONE)],
    completeness={"status": "complete", "missing": []},
)
vector(
    "completeness-02-partial",
    "A partial reading: pages 2 and 3 are scans and OCR was off. The value on page 1 is "
    "admitted. A quote of the document that does not occur gets SOURCE_NOT_READ, because the "
    "quote can be on a page that gave no text. A quote of the reference that does not occur "
    "keeps QUOTE_NOT_FOUND: the completeness is of the document (SPEC §4.16).",
    READ_DOC,
    READ_SCHEMA,
    [
        READ_FEE,
        c("r2", "fee", 95, "USD", [{"text": "$95"}], NOT_READ),
        c(
            "r3",
            "fee",
            95,
            "USD",
            [{"source": "reference", "ref": "rates", "text": "$95"}],
            QUOTE_GONE,
        ),
    ],
    references=[{"id": "rates", "text": "Annual fee: $90\n", "source": None}],
    completeness=OCR_OFF,
)
vector(
    "completeness-03-no-text",
    "A reading with no text: the only page is a scan, and OCR found no text. The document is "
    "one line break. Each quote of the document gets SOURCE_NOT_READ (SPEC §4.16).",
    "\n",
    READ_SCHEMA,
    [c("r1", "fee", 90, "USD", [{"text": "$90"}], NOT_READ)],
    completeness={"status": "no_text", "missing": [{"page": 1, "reason": "ocr_no_text"}]},
)
vector(
    "completeness-04-no-text-file",
    "A text file with no text: the status is no_text and no page is missing. A candidate with "
    "offsets is not a quote, so it keeps its own code (SPEC §4.16).",
    "\n",
    READ_SCHEMA,
    [
        c("r1", "fee", 90, "USD", [{"text": "$90"}], NOT_READ),
        raw(
            {
                "id": "r2",
                "field": "fee",
                "value": 90,
                "unit": "USD",
                "evidence": [{"start": 0, "end": 3, "text": "$90"}],
            },
            ("rejected", ["SPAN_INVALID"]),
        ),
    ],
    completeness={"status": "no_text", "missing": []},
)
vector(
    "completeness-05-audited",
    "The reader compared the text layer of page 1 with OCR of the page. The word $95 does not "
    "agree, so its doubt span has the confidence 0 and the value goes to review. The other value "
    "is admitted. The receipt keeps the list of the pages (SPEC §4.16).",
    "Annual fee: $90\nAnnual fee: $95\n",
    {"fields": {"fee": {**READ_SCHEMA["fields"]["fee"], "multiple": True}}},
    [
        c("r1", "fee", 90, "USD", [{"start": 12, "end": 15}]),
        c("r2", "fee", 95, "USD", [{"start": 28, "end": 31}],
          ("needs_verification", ["READ_DOUBT"])),
    ],
    doubt=[{"start": 28, "end": 31, "confidence": 0}],
    completeness={"status": "complete", "missing": [], "audited": [1]},
)  # fmt: skip
vector(
    "completeness-06-audited-none",
    "The audit was on, and no page had a text layer to compare: the list is empty. Page 2 is a "
    "scan, and OCR was off. The audit changes no decision (SPEC §4.16).",
    READ_DOC,
    READ_SCHEMA,
    [READ_FEE, c("r2", "fee", 95, "USD", [{"text": "$95"}], NOT_READ)],
    completeness={"status": "partial", "missing": [{"page": 2, "reason": "ocr_off"}],
                  "audited": []},
)  # fmt: skip
for bad_name, bad_text, bad_doc, bad in (
    ("audited-null", "audited that is null", READ_DOC,
     {"status": "complete", "missing": [], "audited": None}),
    ("audited-boolean", "a boolean in place of an audited page", READ_DOC,
     {"status": "complete", "missing": [], "audited": [True]}),
    ("audited-order", "audited pages that are not in page order", READ_DOC,
     {"status": "complete", "missing": [], "audited": [2, 1]}),
    ("audited-page", "the audited page 0", READ_DOC,
     {"status": "complete", "missing": [], "audited": [0]}),
    ("audited-missing", "a page that is missing and audited", READ_DOC,
     {"status": "partial", "missing": [{"page": 2, "reason": "ocr_off"}], "audited": [1, 2]}),
    ("status", "a status that is not one of the three", READ_DOC,
     {"status": "full", "missing": []}),
    ("member", "a member that is not status, missing or audited", READ_DOC,
     {"status": "complete", "missing": [], "pages": 3}),
    ("list", "missing that is not a list", READ_DOC, {"status": "complete", "missing": None}),
    ("reason", "a reason that is not one of the three", READ_DOC,
     {"status": "partial", "missing": [{"page": 2, "reason": "skipped"}]}),
    ("page", "the page 0", READ_DOC,
     {"status": "partial", "missing": [{"page": 0, "reason": "ocr_off"}]}),
    ("boolean", "a boolean in place of the page", READ_DOC,
     {"status": "partial", "missing": [{"page": True, "reason": "ocr_off"}]}),
    ("order", "a page that is not higher than the page before it", READ_DOC,
     {"status": "partial", "missing": [{"page": 3, "reason": "ocr_off"},
                                       {"page": 3, "reason": "ocr_off"}]}),
    ("entry", "an entry with a member that is not page or reason", READ_DOC,
     {"status": "partial", "missing": [{"page": 2, "reason": "ocr_off", "text": ""}]}),
    ("complete-missing", "the status complete and a missing page", READ_DOC,
     {"status": "complete", "missing": [{"page": 2, "reason": "ocr_off"}]}),
    ("partial-none", "the status partial and no missing page", READ_DOC,
     {"status": "partial", "missing": []}),
    ("no-text-with-text", "the status no_text for a document with text", READ_DOC,
     {"status": "no_text", "missing": []}),
    ("complete-no-text", "the status complete for a document with no text", " \n",
     {"status": "complete", "missing": []}),
):  # fmt: skip
    INVALID.append(
        {
            "name": f"completeness-bad-{bad_name}",
            "description": f"A completeness with {bad_text} is invalid (SPEC §4.16).",
            "document": bad_doc,
            "schema": READ_SCHEMA,
            "policy": None,
            "completeness": bad,
        }
    )

# --------------------------------------------------- closed options (SPEC §2.3, §3, #530)
# Each expected code is written by hand from the table of §3.
PERIODS = {"type": "string", "options": ["monthly", "quarterly", "annual", "every two years"]}
NOT_AN_OPTION = ("rejected", ["OPTION_INVALID"])
vector(
    "options-01-closed",
    "A string field with options is closed. A value that is an option and is in the cited text "
    "is admitted. A value that is in the text and is not an option is OPTION_INVALID. Letter "
    "case counts, so Monthly is not the option monthly. An option that is not in the cited "
    "text is still VALUE_NOT_IN_EVIDENCE: the options add a check and remove none (#530).",
    "Billing is monthly. The plan renews every  two years.\nSupport is billed Weekly.\n",
    {"fields": {"billing": PERIODS, "renewal": PERIODS, "support": PERIODS}},
    [
        c("o1", "billing", "monthly", None, [q("Billing is monthly.")]),
        c("o2", "renewal", "every two  years", None, [q("renews every  two years")]),
        c("o3", "support", "Weekly", None, [q("billed Weekly")], NOT_AN_OPTION),
        c("o4", "support", "Monthly", None, [q("Billing is monthly.")], NOT_AN_OPTION),
        c("o5", "support", "annual", None, [q("billed Weekly")],
          ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
    ],
)  # fmt: skip
vector(
    "options-02-record-member",
    "A member of a record can have options. The row with a status that is not an option has "
    "no admitted status: the value is OPTION_INVALID, the record is RECORD_MEMBER_MISSING, and "
    "its code that passed gets RECORD_NOT_ADMITTED (#530).",
    "A-100 active\nB-200 retired\n",
    {"fields": {"parts": {"type": "record", "members": {
        "code": {"type": "string", "required": True},
        "status": {"type": "string", "required": True, "options": ["active", "withdrawn"]},
    }}}},
    [
        c("o1", "parts.code", "A-100", None, [q("A-100")], record="r1"),
        c("o2", "parts.status", "active", None, [q("active")], record="r1"),
        c("o3", "parts.code", "B-200", None, [q("B-200")], RNA, record="r2"),
        c("o4", "parts.status", "retired", None, [q("retired")], NOT_AN_OPTION, record="r2"),
    ],
    records=[
        rec("r1", field="parts", members={"code": "A-100", "status": "active"}),
        rec("r2", "rejected", ["RECORD_MEMBER_MISSING"], field="parts"),
    ],
)  # fmt: skip
for bad_name, bad_text, bad_field in (
    ("empty", "an empty list of options", {"type": "string", "options": []}),
    ("blank", "a blank option", {"type": "string", "options": ["monthly", " "]}),
    ("twice", "two options that are equal after whitespace normalisation",
     {"type": "string", "options": ["every two years", "every  two years"]}),
    ("not-string", "an option that is not a string", {"type": "string", "options": ["1", 2]}),
    ("not-list", "options that are not a list", {"type": "string", "options": "monthly"}),
    ("number", "options on a number field", {"type": "integer", "options": ["1", "2"]}),
    ("date", "options on a date field",
     {"type": "date", "formats": ["YYYY-MM-DD"], "options": ["2026-01-01"]}),
):  # fmt: skip
    INVALID.append(
        {
            "name": f"options-bad-{bad_name}",
            "description": f"A field with {bad_text} is invalid (SPEC §2.3, #530).",
            "document": BAD_DOC,
            "schema": {"fields": {"period": bad_field}},
            "policy": None,
        }
    )

# ------------------------------------------ records in the export (SPEC §5.1, #659)
# Each span is counted by hand. "Price list 2026\n" has 16 bytes, so A-100 is at 16 to 21 and
# $4.20 at 28 to 33; B-200 is at 34 to 39 and $12.50 at 48 to 54. In the corrigendum,
# "Corrigendum 1.\n" has 15 bytes, so B-200 is at 15 to 20 and $14.00 at 35 to 41.
vector(
    "export-records",
    "A fact of a member field has the record id and the replaced mark, so an app can put the "
    "member facts into rows. The corrigendum row k1 replaces the price list row p2. The "
    "replaced row keeps its facts, with replaced true (SPEC §5.1, #659).",
    "Price list 2026\nA-100 Hinge $4.20\nB-200 Bracket $12.50\n",
    {"fields": {"items": items()}, "checks": [CORRIGENDUM]},
    [
        m("e1", "code", "p1", "A-100", "A-100"),
        m("e2", "unit_price", "p1", "4.20", "$4.20"),
        m("e3", "code", "p2", "B-200", "B-200"),
        m("e4", "unit_price", "p2", "12.50", "$12.50"),
        m("e5", "code", "k1", "B-200", "B-200", ref="corr-1"),
        m("e6", "unit_price", "k1", "14.00", "$14.00", ref="corr-1"),
    ],
    references=[{"id": "corr-1", "text": "Corrigendum 1.\nB-200 Bracket: read $14.00.\n",
                 "set": 1}],
    records=[rec("k1", replaced=False), rec("p1", replaced=False), rec("p2", replaced=True)],
    checks=[("corrigendum", True, [])],
    export=[
        {"field": "items.code", "value": "A-100", "key": None, "unit": None, "record": "p1",
         "replaced": False, "source": "document", "span": {"start": 16, "end": 21}},
        {"field": "items.unit_price", "value": "4.2", "key": None, "unit": "USD", "record": "p1",
         "replaced": False, "source": "document", "span": {"start": 28, "end": 33}},
        {"field": "items.code", "value": "B-200", "key": None, "unit": None, "record": "p2",
         "replaced": True, "source": "document", "span": {"start": 34, "end": 39}},
        {"field": "items.unit_price", "value": "12.5", "key": None, "unit": "USD", "record": "p2",
         "replaced": True, "source": "document", "span": {"start": 48, "end": 54}},
        {"field": "items.code", "value": "B-200", "key": None, "unit": None, "record": "k1",
         "replaced": False, "source": "reference", "ref": "corr-1",
         "span": {"start": 15, "end": 20}},
        {"field": "items.unit_price", "value": "14", "key": None, "unit": "USD", "record": "k1",
         "replaced": False, "source": "reference", "ref": "corr-1",
         "span": {"start": 35, "end": 41}},
    ],
)  # fmt: skip

# -------------------------------------------------------------- passages (SPEC §4.17, #638)
# Each expected code is written by hand from §4.17. ``passage_sha256`` is the digest of §6 over
# the passage text that the vector states, computed here with hashlib and not by groundgate.
LEASE = (
    "4 Payment\n\n"
    "4.1 Rent\nThe rent is $900 for each month.\n\n"
    "4.2 Fees\nThe late fee is $25.\n\n"
    "4.2.1 Waiver\nThe owner can waive the fee.\n\n"
    "4.3 Deposit\nThe deposit is $500.\n\n"
    "5 Term\nThe term is 12 months.\n"
)
S41 = "4.1 Rent\nThe rent is $900 for each month."
S421 = "4.2.1 Waiver\nThe owner can waive the fee."
S42 = "4.2 Fees\nThe late fee is $25.\n\n" + S421
S43 = "4.3 Deposit\nThe deposit is $500."
S4 = "4 Payment\n\n" + S41 + "\n\n" + S42 + "\n\n" + S43
S5 = "5 Term\nThe term is 12 months."
LEASE_OUTLINE = [
    q("4 Payment", 1, NO_TEXT, level=1),
    q("4.1 Rent", 1, NO_TEXT, level=2),
    q("4.2 Fees", 1, NO_TEXT, level=2),
    q("4.2.1 Waiver", 1, NO_TEXT, level=3),
    q("4.3 Deposit", 1, NO_TEXT, level=2),
    q("5 Term", 1, NO_TEXT, level=1),
]
SECTIONS = {"fields": {"section": {"type": "passage", "multiple": True}}}
NOT_AT_HEADING = ("rejected", ["PASSAGE_NOT_AT_HEADING"])
LABEL_MISMATCH = ("rejected", ["PASSAGE_LABEL_MISMATCH"])
CUT_SHORT = ("rejected", ["PASSAGE_CUT_SHORT"])
OVERRUN = ("rejected", ["PASSAGE_OVERRUN"])


def passage(
    cid: str, label: str, span: str, expect: tuple[Any, ...] = ADMIT, text: object = NO_TEXT
) -> dict[str, Any]:
    """A passage candidate: the label, and the span of ``span`` in the document. A decision
    that is not rejected has the digest of ``span``; a rejected one has null."""
    item = c(cid, "section", label, None, [q(span, 1, text)], expect)
    kept = expect[0] != "rejected"
    item["expect"]["passage_sha256"] = spec_digest("passage", {"text": span}) if kept else None
    return item


def no_digest(item: dict[str, Any]) -> dict[str, Any]:
    """A rejected passage candidate: its decision has a null ``passage_sha256``."""
    item["expect"]["passage_sha256"] = None
    return item


vector(
    "passage-01-exact",
    "Each span is exactly one section: from its heading to the last character before the next "
    "heading of the same level or a higher level. The last section ends at the end of the "
    "document, without the line break. A value item whose text is not exactly the span text "
    "gets NON_VERBATIM_EVIDENCE (SPEC §4.17).",
    LEASE,
    SECTIONS,
    [
        passage("p1", "4.3", S43),
        passage("p2", "5", S5),
        passage("p3", "4.2.1", S421, text=S421),
        passage(
            "p4",
            "4.1",
            S41,
            ("needs_verification", ["NON_VERBATIM_EVIDENCE"]),
            text="4.1 Rent The rent is $900 for each month.",
        ),
    ],
    outline=LEASE_OUTLINE,
)
vector(
    "passage-02-subsections",
    "The section of a heading holds the headings below it. Section 4.2 holds 4.2.1, and "
    "section 4 holds 4.1 to 4.3. The label can have the mark of the end of a number, and it "
    "can be the second word of the heading (SPEC §4.17).",
    LEASE,
    SECTIONS,
    [
        passage("p1", "4.2", S42),
        passage("p2", "4", S4),
        passage("p3", "4.3.", S43),
        passage("p4", "Deposit", S43),
    ],
    outline=LEASE_OUTLINE,
)
vector(
    "passage-03-cut-short",
    "A span that ends before the end of its section is cut short: without the subsection "
    "4.2.1, with only the heading, and without the last word (SPEC §4.17).",
    LEASE,
    SECTIONS,
    [
        passage("p1", "4.2", "4.2 Fees\nThe late fee is $25.", CUT_SHORT),
        passage("p2", "4.3", "4.3 Deposit", CUT_SHORT),
        passage("p3", "5", "5 Term\nThe term is 12", CUT_SHORT),
    ],
    outline=LEASE_OUTLINE,
)
vector(
    "passage-04-overrun",
    "A span that ends after the end of its section runs into the next section. The whitespace "
    "after the last character of a section is not part of it (SPEC §4.17).",
    LEASE,
    SECTIONS,
    [
        passage("p1", "4.3", S43 + "\n\n5 Term", OVERRUN),
        passage("p2", "4.2.1", S421 + "\n\n" + S43, OVERRUN),
        passage("p3", "4.3", S43 + "\n", OVERRUN),
    ],
    outline=LEASE_OUTLINE,
)
vector(
    "passage-05-label",
    "The heading at the start of the span must have the label. 4.2 is not the label of the "
    "heading 4.2.1 Waiver, and 4.3 is not the label of 4.2 Fees. A label with a lead word "
    "that the heading does not have does not match (SPEC §4.17).",
    LEASE,
    SECTIONS,
    [
        passage("p1", "4.2", S421, LABEL_MISMATCH),
        passage("p2", "4.3", S42, LABEL_MISMATCH),
        passage("p3", "Section 4.3", S43, LABEL_MISMATCH),
        passage("p4", "4", S41, LABEL_MISMATCH),
    ],
    outline=LEASE_OUTLINE,
)
vector(
    "passage-06-not-at-heading",
    "A span that starts in the text under a heading, or one character after the start of a "
    "heading, is not at a heading. A quote with no offsets is not at a heading (SPEC §4.17).",
    LEASE,
    SECTIONS,
    [
        passage("p1", "4.3", "The deposit is $500.", NOT_AT_HEADING),
        passage("p2", "4.3", ".3 Deposit\nThe deposit is $500.", NOT_AT_HEADING),
        no_digest(c("p3", "section", "4.3", None, [{"text": S43}], NOT_AT_HEADING)),
    ],
    outline=LEASE_OUTLINE,
)
vector(
    "passage-07-no-outline",
    "A packet with no outline has no heading, so no passage is admitted. A span in a "
    "reference is not at a heading, because the outline is of the document. A candidate with "
    "only an outside item has no evidence (SPEC §4.17).",
    LEASE,
    SECTIONS,
    [
        passage("p1", "4.3", S43, NOT_AT_HEADING),
        no_digest(
            c(
                "p2",
                "section",
                "4.3",
                None,
                [q(S43, 1, NO_TEXT, source="reference", ref="lease")],
                NOT_AT_HEADING,
            )
        ),
        no_digest(
            c(
                "p3",
                "section",
                "4.3",
                None,
                [know("Section 4.3 is the deposit.")],
                ("rejected", ["NO_EVIDENCE"]),
            )
        ),
    ],
    references=[{"id": "lease", "text": LEASE, "source": None}],
)
CONTRACT = (
    "Article 1 Parties\nThe owner and the tenant.\n\n"
    "Article 2 Fees\nSection 2.1 Late fee\nThe late fee is $25.\n\n"
    "§ 3 Term\nThe term is 12 months.\n"
)
A1 = "Article 1 Parties\nThe owner and the tenant."
S21 = "Section 2.1 Late fee\nThe late fee is $25."
A2 = "Article 2 Fees\n" + S21
A3 = "§ 3 Term\nThe term is 12 months."
vector(
    "passage-08-lead-words",
    "Headings with a lead word. The label can start at the first word or at the second word "
    "of the heading: Article 2 and 2 are labels of Article 2 Fees. Fees is its third word, so "
    "it is not a label. 2 is not the label of Section 2.1 Late fee (SPEC §4.17).",
    CONTRACT,
    SECTIONS,
    [
        passage("p1", "Article 2", A2),
        passage("p2", "2.1", S21),
        passage("p3", "3", A3),
        passage("p4", "article 1", A1),
        passage("p5", "1", "Article 1 Parties", CUT_SHORT),
        passage("p6", "1", A1 + "\n\nArticle 2 Fees", OVERRUN),
        passage("p7", "2", S21, LABEL_MISMATCH),
        passage("p8", "Fees", A2, LABEL_MISMATCH),
    ],
    outline=[
        q("Article 1 Parties", 1, NO_TEXT, level=1),
        q("Article 2 Fees", 1, NO_TEXT, level=1),
        q("Section 2.1 Late fee", 1, NO_TEXT, level=2),
        q("§ 3 Term", 1, NO_TEXT, level=1),
    ],
)
# A reading that is not complete (SPEC §4.17, #672). Each expected flag is written by hand.
PASSAGE_NOT_READ = (REVIEW, ["PASSAGE_NOT_READ"])
vector(
    "passage-09-partial-reading",
    "The reading is partial, and the packet has no places. The gate cannot find the pages of a "
    "section, so each passage that passes the four checks goes to review with "
    "PASSAGE_NOT_READ. A span that is cut short is still rejected (SPEC §4.17).",
    LEASE,
    SECTIONS,
    [
        passage("p1", "4.3", S43, PASSAGE_NOT_READ),
        passage("p2", "4", S4, PASSAGE_NOT_READ),
        passage("p3", "5", "5 Term\nThe term is 12", CUT_SHORT),
    ],
    completeness=OCR_OFF,
    outline=LEASE_OUTLINE,
)
vector(
    "passage-10-partial-reading-flags",
    "PASSAGE_NOT_READ comes with the other flags of a passage, after them in the order of "
    "the table of SPEC §3.3: a text that is not exactly the span text, and a word that the "
    "reader doubts (SPEC §4.17).",
    LEASE,
    SECTIONS,
    [
        passage(
            "p1",
            "4.1",
            S41,
            (REVIEW, ["NON_VERBATIM_EVIDENCE", "PASSAGE_NOT_READ"]),
            text="4.1 Rent The rent is $900 for each month.",
        ),
        passage("p2", "4.3", S43, (REVIEW, ["READ_DOUBT", "PASSAGE_NOT_READ"])),
        passage("p3", "5", S5, PASSAGE_NOT_READ),
    ],
    doubt=[q("$500", 1, NO_TEXT, confidence=0.4)],
    completeness={"status": "partial", "missing": [{"page": 4, "reason": "ocr_no_text"}]},
    outline=LEASE_OUTLINE,
)

# Places vectors of a passage. The source has 4 pages. Pages 1 and 3 gave the text of PAGED:
# section 2 starts on page 1 and continues on page 3. Each word and each locator is written by
# hand, as above.
PAGED = (
    "1 Scope\nThis lease covers one flat.\n\n"
    "2 Rent\nThe rent is $900.\n"
    "The tenant pays on day 1.\n\n"
    "3 Term\nThe term is 12 months.\n"
)
P1 = "1 Scope\nThis lease covers one flat."
P2 = "2 Rent\nThe rent is $900.\nThe tenant pays on day 1."
P3 = "3 Term\nThe term is 12 months."
PAGED_OUTLINE = [
    q("1 Scope", 1, NO_TEXT, level=1),
    q("2 Rent", 1, NO_TEXT, level=1),
    q("3 Term", 1, NO_TEXT, level=1),
]
PAGED_WORDS = [("Scope", 1, 8000, 7200, 11000, 8400), ("flat.", 1, 19000, 8600, 21500, 9800),
               ("Rent", 1, 8000, 11000, 10600, 12200), ("$900.", 1, 15000, 12400, 18200, 13600),
               ("tenant", 3, 9500, 7200, 13000, 8400), ("Term", 3, 8000, 9800, 10900, 11000),
               ("months.", 3, 17500, 11200, 21800, 12400)]  # fmt: skip
PAGE_2_OFF = {"status": "partial", "missing": [{"page": 2, "reason": "ocr_off"}]}
PAGE_4_OFF = {"status": "partial", "missing": [{"page": 4, "reason": "ocr_off"}]}
LOC_1 = {"page": 1, "box": [8000, 7200, 21500, 9800]}
LOC_2 = {"page": 1, "box": [8000, 11000, 18200, 13600]}
LOC_3 = {"page": 3, "box": [8000, 9800, 21800, 12400]}
PAGED_PACKET = {"document": PAGED, "schema": SECTIONS, "outline": PAGED_OUTLINE}
places_vector(
    "places-06-passage-unread-inside",
    "Page 2 gave no text. Section 2 has its first word on page 1, and the first word after "
    "it is on page 3, so page 2 can be in the section: PASSAGE_NOT_READ. The locator is the "
    "box of its words on page 1 (SPEC §4.17).",
    PAGED_WORDS,
    [passage("p1", "2", P2, PASSAGE_NOT_READ)],
    [LOC_2],
    completeness=PAGE_2_OFF,
    **PAGED_PACKET,
)
places_vector(
    "places-07-passage-read-pages",
    "Page 2 gave no text. Section 1 is on page 1, and the first word after it is on page 1. "
    "Section 3 starts on page 3, after the page that was not read. Each section has only "
    "pages that were read, and each is admitted (SPEC §4.17).",
    PAGED_WORDS,
    [passage("p1", "1", P1), passage("p2", "3", P3)],
    [LOC_1, LOC_3],
    completeness=PAGE_2_OFF,
    **PAGED_PACKET,
)
places_vector(
    "places-08-passage-unread-after",
    "Page 4 gave no text. Section 3 is the last section, and no word is after it, so page 4 "
    "can be in the section: PASSAGE_NOT_READ. Sections 1 and 2 end before a word of page 1 "
    "or page 3, and they are admitted (SPEC §4.17).",
    PAGED_WORDS,
    [passage("p1", "3", P3, PASSAGE_NOT_READ), passage("p2", "1", P1), passage("p3", "2", P2)],
    [LOC_3, LOC_1, LOC_2],
    completeness=PAGE_4_OFF,
    **PAGED_PACKET,
)
places_vector(
    "places-09-passage-no-word",
    "Page 2 gave no text, and the places have no word in section 1. The gate cannot find the "
    "pages of the section: PASSAGE_NOT_READ, as for a packet with no places. With a complete "
    "reading, the next vector admits the same section (SPEC §4.17).",
    PAGED_WORDS[2:],
    [passage("p1", "1", P1, PASSAGE_NOT_READ)],
    [None],
    completeness=PAGE_2_OFF,
    **PAGED_PACKET,
)
places_vector(
    "places-10-passage-complete",
    "The reading is complete, so no passage gets PASSAGE_NOT_READ: section 2 goes over a "
    "page break and is admitted, and section 1 has no word in the places (SPEC §4.17).",
    PAGED_WORDS[2:],
    [passage("p1", "2", P2), passage("p2", "1", P1)],
    [LOC_2, None],
    completeness={"status": "complete", "missing": []},
    **PAGED_PACKET,
)
# A printed null word (SPEC §3.1, #963). The first line of DESK is the heading row of a table.
DESK = (
    "Item\tOne guest\tNone\nDesk fee\t$10\t$20\nLocker\tn/a\t$5\n\n"
    "Nonetheless, the desk is open. The guest list is none of our business.\n"
)
NULL_WORD = ("rejected", ["NULL_STRING_LITERAL"])


def heading_field(**member: Any) -> dict[str, Any]:
    return {"fields": {"heading": {"type": "string", "multiple": True, **member}}}


vector(
    "247-printed-null-word",
    "With printed_null_words, a value such as None passes when the cited text is exactly that word, "
    "also with whitespace around it. Another value of the field does not change (SPEC §3.1, #963).",
    DESK,
    heading_field(printed_null_words=True),
    [
        c("h1", "heading", "None", None, q("None")),
        c("h2", "heading", "n/a", None, q("n/a")),
        c("h3", "heading", " None ", None, q("\tNone\n", text=NO_TEXT)),
        c("h4", "heading", "One guest", None, q("One guest")),
        c("h5", "heading", "none", None, q("none", text=NO_TEXT)),
    ],
)
vector(
    "248-printed-null-word-other-text",
    "With printed_null_words, a null word is rejected when the cited text is not exactly that word: "
    "more words, another letter case, a part of a longer word, or no such word. A knowledge item and "
    "a candidate with no evidence do not hold a printed word (SPEC §3 step 3, §3.1, #963).",
    DESK,
    heading_field(printed_null_words=True),
    [
        c("h1", "heading", "None", None, q("One guest\tNone"), NULL_WORD),
        c("h2", "heading", "none", None, q("None"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("h3", "heading", "None", None, q("None", 2), NULL_WORD),
        c("h4", "heading", "None", None, q("Locker"), ("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("h5", "heading", "None", None, know("The heading is None."), NULL_WORD),
        c("h6", "heading", "None", None, None, NULL_WORD),
    ],
)
for null_name, null_text, null_member in (
    ("249-printed-null-word-absent", "Without printed_null_words", {}),
    ("250-printed-null-word-false", "With printed_null_words false", {"printed_null_words": False}),
):
    vector(
        null_name,
        f"{null_text}, step 3 rejects each null word, as in groundgate 1.4.0 (SPEC §3, #963).",
        DESK,
        heading_field(**null_member),
        [
            c("h1", "heading", "None", None, q("None"), NULL_WORD),
            c("h2", "heading", "n/a", None, q("n/a"), NULL_WORD),
            c("h3", "heading", "One guest", None, q("One guest")),
        ],
    )
for bad_name, bad_text, bad_field in (
    ("string", "is a string", {"type": "string", "printed_null_words": "true"}),
    ("number", "is a number", {"type": "string", "printed_null_words": 1}),
    ("null", "is null", {"type": "string", "printed_null_words": None}),
    ("number-field", "is true on a number field", {"type": "number", "printed_null_words": True}),
    ("date-field", "is true on a date field",
     {"type": "date", "formats": ["YYYY-MM-DD"], "printed_null_words": True}),
    ("passage-field-false", "is false on a passage field",
     {"type": "passage", "printed_null_words": False}),
):  # fmt: skip
    INVALID.append(
        {
            "name": f"field-printed-null-words-{bad_name}",
            "description": f"A field's printed_null_words {bad_text} (SPEC §2.3, #963).",
            "document": DESK,
            "schema": {"fields": {"heading": bad_field}},
            "policy": None,
        }
    )

# A struck place as a doubt span (SPEC §2.1, #962). The page prints $10 with a line through it.
STRUCK = "Item\tFee\nLost card\t$10 $12\n"
STRUCK_FEE = {"fields": {"fee": {"type": "integer", "unit": "USD", "multiple": True}}}
vector(
    "251-struck-place-doubt",
    "A reader gives a struck amount as a doubt span with the confidence 0. The struck amount goes to "
    "review, and the amount next to it is admitted (SPEC §2.1, §3.3, #962).",
    STRUCK,
    STRUCK_FEE,
    [
        c("s1", "fee", 10, "USD", q("$10"), (REVIEW, ["READ_DOUBT"])),
        c("s2", "fee", 12, "USD", q("$12")),
    ],
    doubt=[q("$10", 1, NO_TEXT, confidence=0)],
)
vector(
    "252-struck-place-not-given",
    "The packet of 251 without the doubt span. The text has no sign that the amount is struck, so the "
    "gate admits both, as in each earlier release (SPEC §2.1, #962).",
    STRUCK,
    STRUCK_FEE,
    [c("s1", "fee", 10, "USD", q("$10")), c("s2", "fee", 12, "USD", q("$12"))],
)

# The dash match of a label (SPEC §4.17, #942). Each heading of DASHED has one dash character.
D_EN = "Part N\u2013P Returns\nBring it back in 30 days."  # en dash
D_HYPHEN = "Part Q-R Prices\nA toy costs 5 coins."  # hyphen-minus
D_2010 = "Part S\u2010T Orders\nOrder on day 1."  # hyphen
D_2011 = "Part U\u2011V Parcels\nA parcel takes 3 days."  # non-breaking hyphen
D_2012 = "Part W\u2012X Hours\nThe shop opens at 9."  # figure dash
D_RANGE = "Parts 4\u20136 Repairs\nA repair takes 2 days."  # en dash of a range
D_MINUS = "Part A\u2212B Gifts\nA gift card has no end date."  # minus sign
D_EM = "Part C\u2014D Tools\nTools stay in the shop."  # em dash
D_ALONE = "Part 7 \u2013 Fees\nThe late fee is 2 coins."  # an en dash that is a word
D_BREAK = "Part J\u2013\nK Loans\nA loan ends in 14 days."  # a line break after the dash
DASHED = "\n\n".join(
    [D_EN, D_HYPHEN, D_2010, D_2011, D_2012, D_RANGE, D_MINUS, D_EM, D_ALONE, D_BREAK]
)
DASHED_OUTLINE = [
    q(heading, 1, NO_TEXT, level=1)
    for heading in (
        "Part N\u2013P Returns",
        "Part Q-R Prices",
        "Part S\u2010T Orders",
        "Part U\u2011V Parcels",
        "Part W\u2012X Hours",
        "Parts 4\u20136 Repairs",
        "Part A\u2212B Gifts",
        "Part C\u2014D Tools",
        "Part 7 \u2013 Fees",
        "Part J\u2013\nK Loans",
    )
]


def dash_sections(**member: Any) -> dict[str, Any]:
    return {"fields": {"section": {"type": "passage", "multiple": True, **member}}}


vector(
    "passage-11-label-any-dash",
    "With label_any_dash, the dashes of §4.5 match each other in a label: a hyphen-minus finds a "
    "heading with an en dash, U+2010, U+2011 or U+2012, also the en dash of a range, and an en "
    "dash finds a heading with a hyphen-minus. A dash that is a word matches too. The value keeps "
    "the dash of the candidate (SPEC §4.17, #942).",
    DASHED,
    dash_sections(label_any_dash=True),
    [
        passage("d1", "N-P", D_EN),
        passage("d2", "N\u2013P", D_EN),
        passage("d3", "Part q\u2013r", D_HYPHEN),
        passage("d4", "S-T", D_2010),
        passage("d5", "U-V", D_2011),
        passage("d6", "W-X", D_2012),
        passage("d7", "W\u2010X.", D_2012),
        passage("d8", "4-6", D_RANGE),
        passage("d9", "Part 7 - Fees", D_ALONE),
    ],
    outline=DASHED_OUTLINE,
)
vector(
    "passage-12-label-any-dash-other",
    "With label_any_dash, the minus sign and the em dash match only themselves. A dash does not "
    "match a space, no dash or a line break, and the letters must agree (SPEC §4.17, #942).",
    DASHED,
    dash_sections(label_any_dash=True),
    [
        passage("d1", "A-B", D_MINUS, LABEL_MISMATCH),
        passage("d2", "A\u2013B", D_MINUS, LABEL_MISMATCH),
        passage("d3", "A\u2212B", D_MINUS),
        passage("d4", "C-D", D_EM, LABEL_MISMATCH),
        passage("d5", "C\u2014D", D_EM),
        passage("d6", "N\u2212P", D_EN, LABEL_MISMATCH),
        passage("d7", "N P", D_EN, LABEL_MISMATCH),
        passage("d8", "NP", D_EN, LABEL_MISMATCH),
        passage("d9", "N-R", D_EN, LABEL_MISMATCH),
        passage("d10", "J-K", D_BREAK, LABEL_MISMATCH),
    ],
    outline=DASHED_OUTLINE,
)
for dash_name, dash_text, dash_member in (
    ("13-label-any-dash-absent", "Without label_any_dash", {}),
    ("14-label-any-dash-false", "With label_any_dash false", {"label_any_dash": False}),
):
    vector(
        f"passage-{dash_name}",
        f"{dash_text}, each dash in a label matches only itself, as in groundgate 1.4.0 "
        "(SPEC §4.17, #942).",
        DASHED,
        dash_sections(**dash_member),
        [
            passage("d1", "N-P", D_EN, LABEL_MISMATCH),
            passage("d2", "N\u2013P", D_EN),
            passage("d3", "Part q\u2013r", D_HYPHEN, LABEL_MISMATCH),
            passage("d4", "Q-R", D_HYPHEN),
            passage("d5", "S-T", D_2010, LABEL_MISMATCH),
            passage("d6", "U-V", D_2011, LABEL_MISMATCH),
            passage("d7", "W-X", D_2012, LABEL_MISMATCH),
            passage("d8", "4-6", D_RANGE, LABEL_MISMATCH),
            passage("d9", "Part 7 - Fees", D_ALONE, LABEL_MISMATCH),
        ],
        outline=DASHED_OUTLINE,
    )
for bad_name, bad_text, bad_field in (
    ("string", "is a string", {"type": "passage", "label_any_dash": "true"}),
    ("number", "is a number", {"type": "passage", "label_any_dash": 1}),
    ("null", "is null", {"type": "passage", "label_any_dash": None}),
    ("other-field", "is true on a field that is not a passage field",
     {"type": "string", "label_any_dash": True}),
    ("other-field-false", "is false on a field that is not a passage field",
     {"type": "integer", "label_any_dash": False}),
):  # fmt: skip
    INVALID.append(
        {
            "name": f"field-label-any-dash-{bad_name}",
            "description": f"A field's label_any_dash {bad_text} (SPEC §2.3, §4.17, #942).",
            "document": LEASE,
            "schema": {"fields": {"section": bad_field}},
            "policy": None,
        }
    )
for bad_name, bad_text, bad_field in (
    ("unit", "a unit", {"type": "passage", "unit": "USD"}),
    ("keys", "keys", {"type": "passage", "keys": ["4.2"]}),
    ("aliases", "aliases", {"type": "passage", "aliases": ["Section"]}),
    ("bound", "a bound", {"type": "passage", "minimum": "1"}),
    ("comparator", "a comparator that is not eq", {"type": "passage", "comparator": "ge"}),
    ("formats", "formats", {"type": "passage", "formats": ["YYYY-MM-DD"]}),
):
    INVALID.append(
        {
            "name": f"passage-field-{bad_name}",
            "description": f"A passage field with {bad_text} is invalid (SPEC §4.17).",
            "document": LEASE,
            "schema": {"fields": {"section": bad_field}},
            "policy": None,
        }
    )
INVALID.append(
    {
        "name": "passage-field-in-record",
        "description": "A passage field as a member of a record is invalid (SPEC §4.17).",
        "document": LEASE,
        "schema": {"fields": {"rows": {"type": "record",
                                       "members": {"section": {"type": "passage"}}}}},
        "policy": None,
    }
)  # fmt: skip
INVALID.append(
    {
        "name": "passage-field-in-relation",
        "description": "A passage field as a field of a relation is invalid (SPEC §4.17).",
        "document": LEASE,
        "schema": {"fields": {"section": {"type": "passage"}, "total": {"type": "integer"}},
                   "relations": [{"id": "sum", "total": "total",
                                  "parts": [{"field": "section"}]}]},
        "policy": None,
    }
)  # fmt: skip
for bad_name, bad_text, bad_outline in (
    ("list", "an object in place of the list", {"start": 0, "end": 9, "level": 1}),
    ("member", "an entry with no level", [{"start": 0, "end": 9}]),
    ("extra", "an entry with a member that is not start, end or level",
     [{"start": 0, "end": 9, "level": 1, "text": "4 Payment"}]),
    ("level-zero", "the level 0", [{"start": 0, "end": 9, "level": 0}]),
    ("level-seven", "the level 7", [{"start": 0, "end": 9, "level": 7}]),
    ("level-boolean", "a boolean in place of the level", [{"start": 0, "end": 9, "level": True}]),
    ("span", "a span that ends after the document", [{"start": 0, "end": 9999, "level": 1}]),
    ("empty-span", "a span with no character", [{"start": 4, "end": 4, "level": 1}]),
    ("order", "an entry that starts before the end of the entry before it",
     [{"start": 0, "end": 9, "level": 1}, {"start": 5, "end": 12, "level": 2}]),
):  # fmt: skip
    INVALID.append(
        {
            "name": f"outline-bad-{bad_name}",
            "description": f"An outline with {bad_text} is invalid (SPEC §4.17).",
            "document": LEASE,
            "schema": SECTIONS,
            "policy": None,
            "outline": bad_outline,
        }
    )

# ------------------------------------------- the reviewed facts export (SPEC §5.2, #675)
# Each vector is a packet, a review policy and the answers of the reviewers. The expected facts
# and open slots are written by hand. The keys and the digests come from the store in the test.
EXPORTS: list[dict[str, Any]] = []
REVIEW_POLICY = {"format": "review-policy@1", "audit": {"rate": "0", "seed": ""}, "agree": 1,
                 "leads": [], "rejected": False}  # fmt: skip


def answer(reviewer: str, field: str, verdict: str, **more: Any) -> dict[str, Any]:
    """An answer of ``reviewer`` to the task of the slot of ``field`` with a null key. ``choice``
    is the id of the chosen candidate, and ``candidate`` the candidate of a correction."""
    return {"reviewer": reviewer, "slot": {"field": field, "key": None}, "verdict": verdict,
            **more}  # fmt: skip


def fact(
    field: str, value: str, status: str, span: tuple[int, int], selector: tuple[Any, ...],
    answers: list[tuple[str, str]] | None = None, **citation: Any,
) -> dict[str, Any]:  # fmt: skip
    """An expected fact. ``selector`` is (start, end, exact, prefix, suffix) in code points, or
    None. ``answers`` lists (reviewer, verdict) of each answer that settles the slot."""
    start, end, exact, prefix, suffix = selector
    return {
        "field": field, "key": None, "value": value, "unit": None, "status": status,
        "answers": None if answers is None else [{"reviewer": r, "verdict": v} for r, v in answers],
        "source": citation.get("source", "document"), "ref": citation.get("ref"),
        "span": {"start": span[0], "end": span[1]},
        "selector": {"start": start, "end": end, "exact": exact, "prefix": prefix,
                     "suffix": suffix},
    }  # fmt: skip


def reviewed(
    name: str, description: str, document: str, schema: dict[str, Any], candidates: list[Any],
    answers: list[dict[str, Any]], facts: list[dict[str, Any]], open_: list[tuple[str, str, bool]],
    review_policy: dict[str, Any] | None = None, references: list[dict[str, Any]] | None = None,
    coverage: list[dict[str, str]] | None = None,
) -> None:  # fmt: skip
    """``open_`` lists (field, status, has a task) of each slot without a value, in slot order."""
    EXPORTS.append(
        {
            "name": name, "description": description, "document": document, "schema": schema,
            "candidates": candidates, "references": references, "coverage": coverage or [],
            "review_policy": review_policy or REVIEW_POLICY, "answers": answers,
            "facts": facts,
            "open": [{"field": f, "key": None, "status": st, "task": t} for f, st, t in open_],
        }
    )  # fmt: skip


INTEGERS = {"type": "integer"}
reviewed(
    "export2-invoice",
    "The example of #675. The gate admits two values, a reviewer confirms one, and one task stays "
    "open. The é takes two bytes, so each byte offset after it is one more than the code point "
    "offset.",
    "Café invoice\nItems: 2\nBoxes: 3\nEstimate: up to 4\nWeight: about 8\n",
    {"fields": {name: INTEGERS for name in ("items", "boxes", "estimate", "weight")}},
    [
        c("a", "items", 2, evidence=q("2")),
        c("b", "boxes", 3, evidence=q("3")),
        c("c", "estimate", 4, evidence=q("4"), expect=(REVIEW, ["QUALIFIED_VALUE"])),
        c("d", "weight", 8, evidence=q("8"), expect=(REVIEW, ["QUALIFIED_VALUE"])),
    ],
    answers=[answer("ana", "estimate", "confirm")],
    facts=[
        fact("boxes", "3", "admitted", (30, 31),
             (29, 30, "3", "Café invoice\nItems: 2\nBoxes: ", "\nEstimate: up to 4\nWeight: about")),
        fact("estimate", "4", "confirmed", (48, 49),
             (47, 48, "4", "ems: 2\nBoxes: 3\nEstimate: up to ", "\nWeight: about 8\n"),
             answers=[("ana", "confirm")]),
        fact("items", "2", "admitted", (21, 22),
             (20, 21, "2", "Café invoice\nItems: ", "\nBoxes: 3\nEstimate: up to 4\nWeig")),
    ],
    open_=[("weight", "open", True)],
)  # fmt: skip

reviewed(
    "export2-scripts",
    "A Japanese document and a Greek reference. Each CJK character takes three bytes and each "
    "Greek letter two, so the byte span and the code point span differ. A reviewer corrects a "
    "rejected value and says that a required field is not in the document.",
    "請求書\n品目: 2\n箱: 3\n",
    {"fields": {"items": INTEGERS, "boxes": INTEGERS, "crates": INTEGERS,
                "pallets": {"type": "integer", "required": True}}},
    [
        c("a", "items", 2, evidence=q("2")),
        c("b", "boxes", 4, evidence=q("3"), expect=("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("c", "crates", 5, evidence=q("5", ref="stock", source="reference")),
    ],
    references=[{"id": "stock", "text": "Κιβώτια: 5"}],
    coverage=[{"field": "pallets", "code": "REQUIRED_FIELD_MISSING"}],
    review_policy={**REVIEW_POLICY, "rejected": True},
    answers=[
        answer("ana", "boxes", "correct",
               candidate={"id": "ana-1", "field": "boxes", "value": 3, "proposer": "person:ana",
                          "evidence": q("3")}),
        answer("ana", "pallets", "not_in_document"),
    ],
    facts=[
        fact("boxes", "3", "corrected", (25, 26), (13, 14, "3", "請求書\n品目: 2\n箱: ", "\n"),
             answers=[("ana", "correct")]),
        fact("crates", "5", "admitted", (16, 17), (9, 10, "5", "Κιβώτια: ", ""),
             source="reference", ref="stock"),
        fact("items", "2", "admitted", (18, 19), (8, 9, "2", "請求書\n品目: ", "\n箱: 3\n")),
    ],
    open_=[("pallets", "not_in_document", True)],
)  # fmt: skip

reviewed(
    "export2-chosen-disputed",
    "Two reviewers choose the same candidate of two, so the fact lists both answers in reviewer "
    "order. On another field they choose two candidates, and with no lead the slot is disputed.",
    "Total: 10\nTotal: 12\nFee: 3\nFee: 5\n",
    {"fields": {"total": INTEGERS, "fee": INTEGERS}},
    [
        c("t1", "total", 10, evidence=q("10"), expect=(REVIEW, ["CONFLICTING_CANDIDATES"])),
        c("t2", "total", 12, evidence=q("12"), expect=(REVIEW, ["CONFLICTING_CANDIDATES"])),
        c("f1", "fee", 3, evidence=q("3"), expect=(REVIEW, ["CONFLICTING_CANDIDATES"])),
        c("f2", "fee", 5, evidence=q("5"), expect=(REVIEW, ["CONFLICTING_CANDIDATES"])),
    ],
    answers=[
        answer("bo", "total", "choose", choice="t2"),
        answer("ana", "total", "choose", choice="t2"),
        answer("ana", "fee", "choose", choice="f1"),
        answer("bo", "fee", "choose", choice="f2"),
    ],
    facts=[
        fact("total", "12", "chosen", (17, 19),
             (17, 19, "12", "Total: 10\nTotal: ", "\nFee: 3\nFee: 5\n"),
             answers=[("ana", "choose"), ("bo", "choose")]),
    ],
    open_=[("fee", "disputed", True)],
)  # fmt: skip

# ------------------------------------------------ the blind audit sample (SPEC §4.18, #643)
# Each expectation is written by hand. A script with only hashlib and json gave the hash of
# each document entry, and ``_checked_pick`` proves each written pick with those functions.
AUDITS: list[dict[str, Any]] = []
PROFILE_A = "sha256:" + "a" * 64
PROFILE_B = "sha256:" + "b" * 64
PROFILE_C = "sha256:" + "c" * 64
AUDIT_SEED = "2026-11-audit"


def doc_entry(document: str, profile: str, items: int) -> dict[str, Any]:
    return {"entry": "document", "document": document, "profile": profile, "items": items}


def rate_entry(profile: str, rate: str) -> dict[str, Any]:
    return {"entry": "rate", "profile": profile, "rate": rate}


def _line(obj: Any) -> str:
    """The canonical JSON of an entry or a label with only ASCII strings and integers."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _blind_hash(seed: str, profile: str, document: str) -> str:
    text = "groundgate-blind-audit/1:" + _line([seed, profile, document])
    return hashlib.sha256(text.encode("utf-8")).digest()[:8].hex()


def _checked_pick(seed: str, log: list[dict[str, Any]], hashes: dict[str, str],
                  picked: list[tuple[str, str, str]]) -> None:  # fmt: skip
    """Stop the build if a written hash or a written pick is not the pick of SPEC §4.18."""
    rates: dict[str, str] = {}
    counts: dict[str, int] = {}
    found = []
    for e in log:
        profile = e["profile"]
        if e["entry"] == "rate":
            rates[profile] = e["rate"]
            continue
        if hashes[e["document"]] != _blind_hash(seed, profile, e["document"]):
            raise SystemExit(f"the written hash of {e['document']} is wrong")
        rate = rates.get(profile, "0.1")
        digits = rate.partition(".")[2]
        by_rate = int(hashes[e["document"]], 16) * 10 ** len(digits) < int(digits) * 2**64
        if counts.get(profile, 0) < 30 or by_rate:
            reason = "minimum" if counts.get(profile, 0) < 30 else "rate"
            counts[profile] = counts.get(profile, 0) + e["items"]
            found.append((e["document"], rate, reason))
    if found != picked:
        raise SystemExit(f"the written pick is wrong: {found}")


def audit_pick(name: str, description: str, seed: str, log: list[dict[str, Any]],
               hashes: dict[str, str], picked: list[tuple[str, str, str]]) -> None:  # fmt: skip
    """``hashes`` gives the first 8 bytes of the hash of each document entry, in hex.
    ``picked`` lists (document, rate, reason) of each picked document, in log order."""
    _checked_pick(seed, log, hashes, picked)
    profiles = {e["document"]: e["profile"] for e in log if e["entry"] == "document"}
    AUDITS.append({
        "name": name, "kind": "pick", "description": description, "seed": seed,
        "log": [_line(e) for e in log],
        "expected": {
            "hashes": [{"document": d, "first_8_bytes": h} for d, h in hashes.items()],
            "pick": [{"document": d, "profile": profiles[d], "rate": r, "reason": why}
                     for d, r, why in picked],
        },
    })  # fmt: skip


audit_pick(
    "audit-pick-01-rates",
    "Profile a: the first four documents are picked until 30 items are picked. Then a document "
    "is picked only when its hash is below the rate: 0.1 at first, 0.02 after the first rate "
    "entry, and 0.1 again after the second. Profile b is a new version, so its first document "
    "is picked for the minimum. A rate entry before the first document of profile c sets its "
    "rate, and the minimum still picks the document.",
    AUDIT_SEED,
    [
        doc_entry("inv-0001", PROFILE_A, 12),
        doc_entry("inv-0002", PROFILE_A, 12),
        doc_entry("inv-0003", PROFILE_A, 0),
        doc_entry("inv-0004", PROFILE_A, 10),
        doc_entry("inv-0005", PROFILE_A, 5),
        doc_entry("inv-0012", PROFILE_A, 5),
        doc_entry("inv-0019", PROFILE_A, 5),
        rate_entry(PROFILE_A, "0.02"),
        doc_entry("inv-0023", PROFILE_A, 5),
        doc_entry("inv-0084", PROFILE_A, 5),
        doc_entry("inv-0006", PROFILE_B, 40),
        doc_entry("inv-0008", PROFILE_B, 3),
        doc_entry("inv-0007", PROFILE_B, 3),
        rate_entry(PROFILE_A, "0.1"),
        doc_entry("inv-0035", PROFILE_A, 5),
        doc_entry("inv-0013", PROFILE_A, 5),
        rate_entry(PROFILE_C, "0.02"),
        doc_entry("inv-0164", PROFILE_C, 1),
    ],
    {
        "inv-0001": "266c76e894eb083c",  # 0.1501 of 2^64
        "inv-0002": "35987d8172244edf",  # 0.2094
        "inv-0003": "9fdca5ddee61412e",  # 0.6245
        "inv-0004": "e31f65d5537e98d1",  # 0.8872
        "inv-0005": "fff3cc9ba04ceffa",  # 0.9998
        "inv-0012": "0a250b141a7bd71e",  # 0.0396
        "inv-0019": "17c2b5b34477612a",  # 0.0928
        "inv-0023": "0c08c4da0796730c",  # 0.0470
        "inv-0084": "02c0c17f92769d22",  # 0.0108
        "inv-0006": "418a9777f6321f4e",  # 0.2560, profile b
        "inv-0008": "156b9cf9956bd4af",  # 0.0837, profile b
        "inv-0007": "f0ae00028ffcff99",  # 0.9402, profile b
        "inv-0035": "0cd9a64ef9924add",  # 0.0502
        "inv-0013": "c92418aa0e4b4fff",  # 0.7857
        "inv-0164": "3a6b05d7f0eed94b",  # 0.2282, profile c
    },
    [
        ("inv-0001", "0.1", "minimum"),
        ("inv-0002", "0.1", "minimum"),
        ("inv-0003", "0.1", "minimum"),
        ("inv-0004", "0.1", "minimum"),
        ("inv-0012", "0.1", "rate"),
        ("inv-0019", "0.1", "rate"),
        ("inv-0084", "0.02", "rate"),
        ("inv-0006", "0.1", "minimum"),
        ("inv-0008", "0.1", "rate"),
        ("inv-0035", "0.1", "rate"),
        ("inv-0164", "0.02", "minimum"),
    ],
)
audit_pick("audit-pick-02-empty", "A log with no entry gives an empty pick.", "", [], {}, [])


def audit_bad_log(name: str, description: str, lines: list[str]) -> None:
    AUDITS.append({"name": f"audit-log-bad-{name}", "kind": "log", "description": description,
                   "log": lines, "expected": {"error": True}})  # fmt: skip


GOOD_ENTRY = _line(doc_entry("inv-0001", PROFILE_A, 4))
audit_bad_log("spaces", "A line with a space after a comma is not canonical JSON.",
              [GOOD_ENTRY.replace(",", ", ")])  # fmt: skip
audit_bad_log("member-order", "A line with its members in another order is not canonical JSON.",
              ['{"entry":"rate","rate":"0.02","profile":"' + PROFILE_A + '"}'])  # fmt: skip
audit_bad_log("array", "An entry that is not an object.", ['["document","inv-0001"]'])
audit_bad_log("kind", "An entry kind other than document and rate.",
              [_line({"entry": "label", "document": "inv-0001", "profile": PROFILE_A,
                      "items": 4})])  # fmt: skip
audit_bad_log("extra-member", "A document entry with a member that the format does not list.",
              [_line({**doc_entry("inv-0001", PROFILE_A, 4), "value": "90"})])  # fmt: skip
audit_bad_log("no-items", "A document entry with no items.",
              [_line({"entry": "document", "document": "inv-0001", "profile": PROFILE_A})])  # fmt: skip
audit_bad_log("negative-items", "A count of items below 0.",
              [_line(doc_entry("inv-0001", PROFILE_A, -1))])  # fmt: skip
audit_bad_log("boolean-items", "A count of items that is a boolean.",
              ['{"document":"inv-0001","entry":"document","items":true,"profile":"'
               + PROFILE_A + '"}'])  # fmt: skip
audit_bad_log("name", "A document name with a path.",
              [_line(doc_entry("../inv-0001", PROFILE_A, 4))])  # fmt: skip
audit_bad_log("digest", "A profile digest with capital hex digits.",
              [_line(doc_entry("inv-0001", "sha256:" + "A" * 64, 4))])  # fmt: skip
audit_bad_log("rate", "A rate other than 0.1 and 0.02.", [_line(rate_entry(PROFILE_A, "0.05"))])
audit_bad_log("rate-number", "A rate that is a number.",
              ['{"entry":"rate","profile":"' + PROFILE_A + '","rate":0.02}'])  # fmt: skip
audit_bad_log("two-entries", "Two document entries for one name, also with two profiles.",
              [GOOD_ENTRY, _line(doc_entry("inv-0001", PROFILE_B, 4))])  # fmt: skip

AUDITS.append({
    "name": "audit-tasks-01-fields",
    "kind": "tasks",
    "description": "One task for each field and each key, in code point order, and none for a "
    "member field of a record. A task gives the document and the field only. The runner adds "
    "the format member and the digest of the profile.",
    "profile": {
        "groundgate_profile": 1, "id": "invoice-test", "version": "1.0.0",
        "schema": {"fields": {
            "total": {"type": "number"},
            "rate": {"type": "number", "keys": ["standard", "express"]},
            "due": {"type": "date", "formats": ["YYYY-MM-DD"]},
            "lines": {"type": "record", "members": {"code": {"type": "string"}}},
        }},
    },
    "document": "inv-0007",
    "expected": {"tasks": [
        {"document": "inv-0007", "field": "due", "key": None},
        {"document": "inv-0007", "field": "rate", "key": "express"},
        {"document": "inv-0007", "field": "rate", "key": "standard"},
        {"document": "inv-0007", "field": "total", "key": None},
    ]},
})  # fmt: skip


def audit_label(**members: Any) -> dict[str, Any]:
    return {"groundgate_audit_label": 1, "document": "inv-0007", "profile": PROFILE_A,
            "field": "total", "key": None, "value": "90", "labeler": "ana",
            "date": "2026-11-15", **members}  # fmt: skip


def without(obj: dict[str, Any], member: str) -> dict[str, Any]:
    return {k: v for k, v in obj.items() if k != member}


for label_name, label_text, label, label_ok in (
    ("01-value", "A label with a value.", audit_label(), True),
    ("02-no-value", "Null says that the document has no value for the field.",
     audit_label(value=None), True),
    ("03-key", "A label of one key of a field with keys.",
     audit_label(field="rate", key="express", value="12.5"), True),
    ("bad-review-answer", "An answer of the review step is not an audit label.",
     {"format": "answer@1", "task": PROFILE_B, "reviewer": "ana", "verdict": "confirm",
      "decision": None, "candidate": None, "codes_kept": [], "statements": None, "nodes": None,
      "reason_seen": False, "keys": 1, "ms": 1000, "time": "2026-11-15T10:00:00Z"}, False),
    ("bad-verdict", "A label with a verdict about a proposed value has a member that the format "
     "does not list.", audit_label(verdict="confirm"), False),
    ("bad-proposed", "A label that holds the proposed value has a member that the format does "
     "not list.", audit_label(proposed="90"), False),
    ("bad-approver", "The decision of an approver is not an audit label.",
     {"document": "inv-0007", "field": "total", "decision": "approved", "approver": "bo"}, False),
    ("bad-calibration-event", "A calibration event of SPEC 4.19 is not an audit label.",
     {"groundgate_calibration_event": 1, "decision": "correct", "profile": PROFILE_A,
      "packet_sha256": "sha256:" + "f" * 64, "receipt_sha256": "sha256:" + "e" * 64,
      "fact_sha256": "sha256:" + "d" * 64, "field": "total", "key": None, "value": "90",
      "corrected": "95", "actor": "person", "origin": {"system": "approvals", "id": "d-0001"},
      "date": "2026-11-15"}, False),
    ("bad-format", "A label format other than 1.", audit_label(groundgate_audit_label=2), False),
    ("bad-no-labeler", "A label with no labeler.", without(audit_label(), "labeler"), False),
    ("bad-blank-labeler", "A labeler name with only a space.", audit_label(labeler=" "), False),
    ("bad-number", "A value that is a JSON number.", audit_label(value=90), False),
    ("bad-date", "A date that is not a real day.", audit_label(date="2026-02-30"), False),
    ("bad-digest", "A profile that is not a digest.", audit_label(profile="invoice-test"), False),
):  # fmt: skip
    AUDITS.append({"name": f"audit-label-{label_name}", "kind": "label",
                   "description": label_text, "label": label,
                   "expected": {"valid": label_ok}})  # fmt: skip


def audit_rate(name: str, description: str, routes: list[tuple[int, int, str]], covered: int,
               rate: str) -> None:  # fmt: skip
    """``routes`` lists (admitted, unscored, status) of each route of the measure: the admitted
    values with a label, the admitted values with no label, and the status. ``covered`` is the
    count of the admitted values that the audit labels cover."""
    AUDITS.append({
        "name": f"audit-rate-{name}", "kind": "rate", "description": description,
        "routes": [{"admitted": a, "unscored": u, "status": st} for a, u, st in routes],
        "covered": covered, "expected": {"rate": rate},
    })  # fmt: skip


audit_rate("01-low", "Each route with an admitted value is measured, and the audit labels cover "
           "30 admitted values.", [(40, 0, "measured"), (12, 0, "measured")], 30, "0.02")  # fmt: skip
audit_rate("02-few-items", "The audit labels cover 29 admitted values, so the rate stays 0.1.",
           [(40, 0, "measured"), (12, 0, "measured")], 29, "0.1")  # fmt: skip
audit_rate("03-bound-passed", "One route with an admitted value is a draft: its bound is not "
           "below the target.", [(40, 0, "measured"), (12, 0, "draft")], 200, "0.1")  # fmt: skip
audit_rate("04-empty-route", "A route with no admitted value is a draft and does not count.",
           [(40, 0, "measured"), (0, 0, "draft")], 35, "0.02")  # fmt: skip
audit_rate("05-no-value", "No route has an admitted value.", [(0, 0, "draft"), (0, 0, "draft")],
           0, "0.1")  # fmt: skip
audit_rate("06-no-label", "One route has 30 admitted values and no label for them. It is a "
           "draft and it counts, so the rate stays 0.1.",
           [(30, 0, "measured"), (0, 30, "draft")], 30, "0.1")  # fmt: skip
audit_rate("07-label-missing", "One route has a label for 39 of its 40 admitted values, so it "
           "is a draft.", [(39, 1, "draft"), (12, 0, "measured")], 51, "0.1")  # fmt: skip


# The answers to a label task of the blind audit, and the labels that they give (SPEC §4.18,
# #695). Each label is written by hand: the label members are typed here, not made by a call.
ANSWER_TASK = {"document": "inv-0007", "profile": PROFILE_A, "field": "total", "key": None}
DAY_1, DAY_2 = "2026-11-15T10:00:00Z", "2026-11-16T08:30:00Z"


def blind_answer(reviewer: str, verdict: str, value: str | None = None,
                 time: str = DAY_1) -> dict[str, Any]:  # fmt: skip
    return {"reviewer": reviewer, "verdict": verdict, "value": value, "time": time}


def made_label(labeler: str, value: str | None, date: str = "2026-11-15",
               **members: Any) -> dict[str, Any]:  # fmt: skip
    return {"groundgate_audit_label": 1, "document": "inv-0007", "profile": PROFILE_A,
            "field": "total", "key": None, "value": value, "labeler": labeler, "date": date,
            **members}  # fmt: skip


for answer_name, answer_text, answer_task, answers, answer_labels in (
    ("01-correct", "A correct answer gives the canonical value of the decision of its "
     "correction.", ANSWER_TASK, [blind_answer("ana", "correct", "90")],
     [made_label("ana", "90")]),
    ("02-not-in-document", "not_in_document gives null: the document has no value.",
     ANSWER_TASK, [blind_answer("ana", "not_in_document")], [made_label("ana", None)]),
    ("03-unsure", "unsure gives no label.", ANSWER_TASK, [blind_answer("ana", "unsure")], []),
    ("04-not-counted", "A correction that does not count has no value, so it gives no label.",
     ANSWER_TASK, [blind_answer("ana", "correct", None)], []),
    ("05-last-unsure", "The last answer of a reviewer counts: an unsure after a value gives no "
     "label.", ANSWER_TASK,
     [blind_answer("ana", "correct", "90"), blind_answer("ana", "unsure", None, DAY_2)], []),
    ("06-last-value", "The last answer of a reviewer counts, with its day.", ANSWER_TASK,
     [blind_answer("ana", "not_in_document"), blind_answer("ana", "correct", "95", DAY_2)],
     [made_label("ana", "95", "2026-11-16")]),
    ("07-two-agree", "Two reviewers give the same value: one label for each reviewer, in code "
     "point order of the reviewer.", ANSWER_TASK,
     [blind_answer("bo", "correct", "90"), blind_answer("ana", "correct", "90", DAY_2)],
     [made_label("ana", "90", "2026-11-16"), made_label("bo", "90")]),
    ("08-two-differ", "Two reviewers give different values: no label.", ANSWER_TASK,
     [blind_answer("ana", "correct", "90"), blind_answer("bo", "not_in_document")], []),
    ("09-unsure-and-value", "An unsure of one reviewer does not stop the value of another.",
     ANSWER_TASK, [blind_answer("ana", "unsure"), blind_answer("bo", "correct", "90")],
     [made_label("bo", "90")]),
    ("10-key", "A label task of one key gives a label of that key.",
     {**ANSWER_TASK, "field": "rate", "key": "express"},
     [blind_answer("ana", "correct", "12.5")],
     [made_label("ana", "12.5", field="rate", key="express")]),
    ("11-utc-day", "The date is the day of the UTC time, also with a fraction of a second.",
     ANSWER_TASK, [blind_answer("ana", "correct", "90", "2026-11-15T23:59:59.5Z")],
     [made_label("ana", "90")]),
    ("12-not-utc", "A time with an offset is not a UTC time, so it gives no day and no label.",
     ANSWER_TASK, [blind_answer("ana", "correct", "90", "2026-11-16T01:00:00+02:00")], []),
    ("13-option", "A correct answer to a closed set field names one option, and the label "
     "value is that option (#696).", {**ANSWER_TASK, "field": "billing"},
     [blind_answer("ana", "correct", "quarterly")],
     [made_label("ana", "quarterly", field="billing")]),
):  # fmt: skip
    AUDITS.append({"name": f"audit-answer-{answer_name}", "kind": "answer",
                   "description": answer_text, "task": answer_task, "answers": answers,
                   "expected": {"labels": answer_labels}})  # fmt: skip

# ------------------------------------------------ calibration events (SPEC §4.19, #642)
# Each expectation is written by hand. An event is a suggestion, so no vector gives a bound.
EVENTS: list[dict[str, Any]] = []
FACT_A = "sha256:" + "d" * 64
RECEIPT_A = "sha256:" + "e" * 64
PACKET_A = "sha256:" + "f" * 64


def event(**members: Any) -> dict[str, Any]:
    return {"groundgate_calibration_event": 1, "decision": "correct", "profile": PROFILE_A,
            "packet_sha256": PACKET_A, "receipt_sha256": RECEIPT_A, "fact_sha256": FACT_A,
            "field": "total", "key": None, "value": "90", "corrected": "95", "actor": "person",
            "origin": {"system": "approvals", "id": "d-0001"}, "date": "2026-11-15",
            **members}  # fmt: skip


for event_name, event_text, ev, event_ok in (
    ("01-approve", "An approval has no corrected value.",
     event(decision="approve", corrected=None), True),
    ("02-reject", "A rejection has no corrected value.",
     event(decision="reject", corrected=None), True),
    ("03-correct", "A correction gives the right value.", event(), True),
    ("04-key", "An event of one key of a field with keys.",
     event(field="rate", key="express", value="12.5", corrected="12.75"), True),
    ("05-program", "A program can be the approver.", event(actor="program"), True),
    ("06-long-id", "An origin id of 256 characters.",
     event(origin={"system": "s" * 128, "id": "i" * 256}), True),
    ("07-text-value", "A value is any string, also an empty one, as the export gives it.",
     event(value="", corrected="Net 30"), True),
    ("08-correct-to-null", "A correction can give null as the right value.",
     event(corrected=None, decision="correct"), True),
    ("09-no-date", "The approver system does not give the day of the decision.",
     event(date=None), True),
    ("10-long-correction", "A corrected value of 65536 characters of two UTF-8 bytes each: the "
     "event is more than 64 KiB, but only the correction is long.",
     event(corrected="\u00e9" * 65536), True),
    ("bad-format", "An event format other than 1.", event(groundgate_calibration_event=2), False),
    ("bad-format-boolean", "An event format that is a boolean.",
     event(groundgate_calibration_event=True), False),
    ("bad-decision", "A decision other than approve, reject and correct.",
     event(decision="approved"), False),
    ("bad-same-value", "A correction to the same value.", event(corrected="90"), False),
    ("bad-approve-value", "An approval with a corrected value.",
     event(decision="approve"), False),
    ("bad-reject-value", "A rejection with a corrected value.", event(decision="reject"), False),
    ("bad-extra-member", "A member that the format does not list.", event(reason="typo"), False),
    ("bad-no-origin", "An event with no origin.", without(event(), "origin"), False),
    ("bad-no-fact", "An event with no fact digest.", without(event(), "fact_sha256"), False),
    ("bad-origin-member", "An origin with a member that the format does not list.",
     event(origin={"system": "approvals", "id": "d-0001", "user": "bo"}), False),
    ("bad-blank-system", "A system name with only a space.",
     event(origin={"system": " ", "id": "d-0001"}), False),
    ("bad-system-nfc", "A system name that is not NFC.",
     event(origin={"system": "Cafe\u0301", "id": "d-0001"}), False),
    ("bad-long-system", "A system name of 129 characters.",
     event(origin={"system": "s" * 129, "id": "d-0001"}), False),
    ("bad-long-id", "An origin id of 257 characters.",
     event(origin={"system": "approvals", "id": "i" * 257}), False),
    ("bad-digest", "A fact digest with capital hex digits.",
     event(fact_sha256="sha256:" + "D" * 64), False),
    ("bad-profile", "A profile that is not a digest.", event(profile="invoice"), False),
    ("bad-date", "A date that is not a real day.", event(date="2026-02-30"), False),
    ("bad-actor", "An actor kind other than person and program.", event(actor="agent"), False),
    ("bad-value-number", "A value that is a JSON number.", event(value=90), False),
    ("bad-corrected-number", "A corrected value that is a JSON number.",
     event(corrected=95), False),
    ("bad-empty-field", "A field with no characters.", event(field=""), False),
    ("bad-empty-key", "A key with no characters.", event(key=""), False),
    ("bad-value-surrogate", "A value with a lone surrogate, which has no UTF-8 form.",
     event(value="9\ud800"), False),
    ("bad-field-surrogate", "A field with a lone surrogate.", event(field="total\udc00"), False),
    ("bad-size", "An event of more than 64 KiB as canonical JSON with a null correction.",
     event(value="9" * 65536), False),
    ("bad-long-correction", "A corrected value of 65537 characters.",
     event(corrected="9" * 65537), False),
    ("bad-date-number", "A date that is not a string or null.", event(date=20261115), False),
    ("bad-audit-label", "An audit label is not an event.", audit_label(), False),
    ("bad-array", "An event that is not an object.", [event()], False),
):  # fmt: skip
    EVENTS.append({"name": f"event-{event_name}", "kind": "event",
                   "description": event_text, "event": ev,
                   "expected": {"valid": event_ok}})  # fmt: skip


def events_log(name: str, description: str, profile: str, records: list[Any],
               counted: list[str] | None) -> None:  # fmt: skip
    """``records`` are the records of the events log of ``profile`` without the chain members.
    ``counted`` lists the origin id of each event that counts, in log order, or is None when
    the log is invalid."""
    EVENTS.append({
        "name": f"events-log-{name}", "kind": "log", "description": description,
        "profile": profile, "records": records,
        "expected": {"valid": counted is not None, "counted": counted or []},
    })  # fmt: skip


def origin(n: int) -> dict[str, str]:
    return {"system": "approvals", "id": f"d-{n:04d}"}


events_log("01-copy", "The second event with the origin d-0001 is a copy, also with another "
           "decision. It does not count.", PROFILE_A,
           [event(decision="approve", corrected=None), event(origin=origin(2)),
            event(decision="reject", corrected=None)],
           ["d-0001", "d-0002"])  # fmt: skip
events_log("02-empty", "A log with no record has no event.", PROFILE_A, [], [])
events_log("03-same-id-other-system", "One id in two approver systems is two origins.",
           PROFILE_A, [event(), event(origin={"system": "audit-desk", "id": "d-0001"})],
           ["d-0001", "d-0001"])  # fmt: skip
events_log("bad-other-profile", "An event of another profile digest in the log.", PROFILE_A,
           [event(), event(profile=PROFILE_B, origin=origin(2))], None)  # fmt: skip
events_log("bad-not-event", "An audit label in the log.", PROFILE_A,
           [event(), audit_label()], None)  # fmt: skip

# ------------------------------------------------------- the review API (SPEC §4.20, #649)
# Each expectation is written by hand. ``_claim`` signs a claim with only base64, hmac and json,
# so no vector comes from a run of groundgate.
# Number reports of cited answers (SPEC §4.21, #941). Each expected outcome is written by hand: the
# text of an expression, its kind and value, and the text that supports it. ``answer_vector`` only finds
# the offsets of these texts and makes the digests.
ANSWERS: list[dict[str, Any]] = []
NOT_CITED = "number_not_cited"
UNCLEAR = "number_unclear"


def _place(text: str, quote: str, nth: int = 1) -> tuple[int, int]:
    at = -1
    for _ in range(nth):
        at = text.index(quote, at + 1)
    start = len(text[:at].encode())
    return start, start + len(quote.encode())


def num(quote: str, value: str, match: tuple[Any, ...] | None = None, *, unit: str | None = None,
        comparators: tuple[str, ...] = (), other: str | None = None, kind: str = "number",
        nth: int = 1) -> dict[str, Any]:  # fmt: skip
    """An expression of the answer. ``match`` is the id of the passage, the text there and, if the
    text is there more than one time, its number. With no match, the expression has a code."""
    code = None if match else UNCLEAR if kind == "form" else NOT_CITED
    return {"quote": quote, "nth": nth, "kind": kind, "value": value, "unit": unit,
            "comparators": list(comparators), "other": other, "code": code, "match": match}  # fmt: skip


def form(quote: str, match: tuple[Any, ...] | None = None, **members: Any) -> dict[str, Any]:
    return num(quote, members.pop("value", quote), match, kind="form", **members)


def answer_vector(name: str, description: str, answer: str, passages: Any, status: str,
                  numbers: list[dict[str, Any]], *, not_checked: tuple[Any, ...] = (),
                  markers: tuple[str, ...] = ()) -> None:  # fmt: skip
    """``passages`` is one text, which gets the id P1, or a dict of texts by id."""
    texts = {"P1": passages} if isinstance(passages, str) else passages
    lines = []
    for item in numbers:
        start, end = _place(answer, item["quote"], item["nth"])
        found = item["match"]
        if found is not None:
            a, b = _place(texts[found[0]], *found[1:])
            found = {"id": found[0], "start": a, "end": b}
        lines.append({"start": start, "end": end}
                     | {k: v for k, v in item.items() if k not in ("quote", "nth", "match")}
                     | {"match": found})  # fmt: skip
    dropped = [_place(answer, *(q if isinstance(q, tuple) else (q,))) for q in not_checked]
    marks = [(i.strip(), *_place(answer, m)) for m in markers
             for i in m[1:-1].replace(";", ",").split(",")]  # fmt: skip
    report = {
        "format": "answer-numbers@1", "language": "en", "status": status,
        "answer_sha256": spec_digest("answer", {"text": answer}),
        "passages": [{"id": i, "passage_sha256": spec_digest("passage", {"text": t})}
                     for i, t in texts.items()],
        "markers": [{"id": i, "start": a, "end": b} for i, a, b in marks],
        "numbers": lines,
        "not_checked": [{"start": a, "end": b} for a, b in dropped],
    }  # fmt: skip
    ANSWERS.append({
        "name": name, "description": description,
        "input": {"answer": answer, "language": "en",
                  "passages": [{"id": i, "text": t} for i, t in texts.items()]},
        "expected": {**report, "report_sha256": spec_digest("answer-numbers", report)},
    })  # fmt: skip


LATE = "The late fee is 2 coins for each day."
answer_vector("number-supported", "The number of the answer is in the cited passage.",
              "The late fee is 2 coins a day (P1).", LATE, "supported",
              [num("2", "2", ("P1", "2"))], markers=("(P1)",))  # fmt: skip
answer_vector("number-not-cited", "The answer has another number than the cited passage.",
              "The late fee is 3 coins a day (P1).", LATE, "refused",
              [num("3", "3")], markers=("(P1)",))  # fmt: skip
answer_vector("number-in-a-passage-that-is-not-cited",
              "The list has only the cited passages. With an empty list, no number has support.",
              "You can borrow 5 books.", {}, "refused", [num("5", "5")])  # fmt: skip
answer_vector("number-first-passage-counts",
              "Two passages support the number. The match is in the first one of the list.",
              "You can borrow 5 books [desk.2] [desk.1].",
              {"desk.2": "Limit: 5 books.", "desk.1": "You can borrow 5 books."}, "supported",
              [num("5", "5", ("desk.2", "5"))], markers=("[desk.2]", "[desk.1]"))  # fmt: skip
answer_vector("number-canonical-value",
              "Grouping, a final zero and another minus sign do not change a value. The offsets are bytes.",
              "The sums are 200000, 2 and -5.",
              "Café: 2,00,000 for the year, 2.0 for the day, and \u22125 for the loss.", "supported",
              [num("200000", "200000", ("P1", "2,00,000")), num("2", "2", ("P1", "2.0"), nth=2),
               num("-5", "-5", ("P1", "\u22125"))])  # fmt: skip
answer_vector("number-grouping-with-no-value", "12,34 has no value (SPEC §4.1), so it is a form.",
              "The fee is 12,34 coins.", "The fee is 1234 coins.", "refused",
              [form("12,34")])  # fmt: skip
answer_vector("number-words", "Number words are read as their digits.",
              "Bring twenty-one books, three cards and a two-day pass.",
              "Bring 21 books and 3 cards. The pass is for 2 days.", "supported",
              [num("twenty-one", "21", ("P1", "21")), num("three", "3", ("P1", "3")),
               num("two", "2", ("P1", "2", 2), unit="days")])  # fmt: skip
answer_vector("number-one-is-not-always-a-number",
              "'one of the books' does not count, so not_checked lists it. 'one day' is 1 day.",
              "Return one of the books within one day.", "Return a book within 1 day.", "supported",
              [num("one", "1", ("P1", "1"), unit="days", nth=2)], not_checked=("one",))  # fmt: skip
answer_vector("number-scale", "A scale word and a scale suffix give the scaled value.",
              "The city paid $2 million and $250k.", "It paid $2,000,000 and then $250,000.", "supported",
              [num("2", "2000000", ("P1", "2,000,000"), unit="USD"),
               num("250", "250000", ("P1", "250,000"), unit="USD")])  # fmt: skip
answer_vector("number-unit-differs", "Another unit, or no unit, gives no support.",
              "The rate is 5, the time is 2 days and the fee is $7.",
              "The rate is 5%. The time is 2 weeks. The fee is \u20ac7.", "refused",
              [num("5", "5"), num("2", "2", unit="days"), num("7", "7", unit="USD")])  # fmt: skip
answer_vector("number-unit-case", "A unit form matches in any case.",
              "Take 5 mg, or 2ML in 3 HOURS. Pay rs. 500, us$7 or 20 usd.",
              "Take 5 MG, or 2 mL in 3 hours. Pay RS. 500, US$7 or USD 20.", "supported",
              [num("5", "5", ("P1", "5"), unit="mg"), num("2", "2", ("P1", "2"), unit="mL"),
               num("3", "3", ("P1", "3"), unit="hours"),
               num("500", "500", ("P1", "500"), unit="INR"),
               num("7", "7", ("P1", "7"), unit="USD"),
               num("20", "20", ("P1", "20"), unit="USD")])  # fmt: skip
answer_vector("number-unit-case-dropped",
              "An answer that drops a unit has no support, also if the unit is in capitals.",
              "The dose is 5. The fee is 20.", "The dose is 5 MG. The fee is usd 20.", "refused",
              [num("5", "5"), num("20", "20")])  # fmt: skip
answer_vector("form-scale-word-plural",
              "A scale word with a final s is no scale, so the number before it is not read alone.",
              "It costs 5.", "It costs 5 thousands.", "refused", [num("5", "5")])  # fmt: skip
answer_vector("form-per-unit-case", "The unit before a per-unit matches in any case.",
              "Take 5 mg.", "Take 5 MG/KG.", "refused", [num("5", "5", unit="mg")])  # fmt: skip
answer_vector("form-changed-unit",
              "A unit with one more letter or mark is no unit, and its number is not read alone.",
              "Take 5 mg. Take 5. Pay 7 USD. Pay 7. Rent 9%. Rent 9.",
              "Take 5 mg\u03b1. Pay USD\u0303 7. Rent 9 per cent\u03b1.", "refused",
              [num("5", "5", unit="mg"), num("5", "5", nth=2), num("7", "7", unit="USD"),
               num("7", "7", nth=2), num("9", "9", unit="%"), num("9", "9", nth=2)])  # fmt: skip
answer_vector("form-changed-scale",
              "A scale word or a count word with one more letter or mark is no scale.",
              "It cost 5. It had 3.", "It cost 5 million\u0332. It had 3 dozen\u03b1.", "refused",
              [num("5", "5"), num("3", "3")])  # fmt: skip
answer_vector("form-changed-inside",
              "A mark or a hidden code point in a unit or a scale word also changes it.",
              "Take 5. It cost 6. Pay 7.",
              "Take 5 m\u200bg. It cost 6 billio\u00f1. Pay U\u00adSD 7.", "refused",
              [num("5", "5"), num("6", "6"), num("7", "7")])  # fmt: skip
answer_vector("form-changed-word-same", "The same changed word is the same form.",
              "Take 5 mg\u03b1.", "Take 5 mg\u03b1.", "supported",
              [form("5 mg\u03b1", ("P1", "5 mg\u03b1"))])  # fmt: skip
answer_vector("number-unit-across-a-blank-line",
              "A unit does not cross a blank line, before the number or after it.",
              "The fees are $5, $7 and $9.", "Fees in USD\n\n5 books, 7\n\nUSD, and USD\n9 more.",
              "refused",
              [num("5", "5", unit="USD"), num("7", "7", unit="USD"),
               num("9", "9", ("P1", "9"), unit="USD")])  # fmt: skip
answer_vector("number-unit-forms", "Each form of one unit is the same unit.",
              "Pay 2\u20ac, 5 percent, USD 9 and 4 Canadian dollars.",
              "Pay \u20ac2, 5%, $9 and CAD 4.", "supported",
              [num("2", "2", ("P1", "2"), unit="EUR"), num("5", "5", ("P1", "5"), unit="%"),
               num("9", "9", ("P1", "9"), unit="USD"),
               num("4", "4", ("P1", "4"), unit="CAD")])  # fmt: skip
answer_vector("number-comparator-differs",
              "A limit does not support the bare number, and the bare number does not support a limit.",
              "The fee is $5. You can borrow up to 9 books.",
              "The fee is at least $5. You can borrow 9 books.", "refused",
              [num("5", "5", unit="USD"), num("9", "9", comparators=("le",))])  # fmt: skip
answer_vector("number-comparator-equal", "Two phrases of one comparator are equal.",
              "You need a minimum of 3 cards.", "You need 3 or more cards.", "supported",
              [num("3", "3", ("P1", "3"), comparators=("ge",))])  # fmt: skip
answer_vector("number-range", "Each end of a range has the other end, so the pair must be equal.",
              "The loan is 3 to 5 days.", "A loan can be for 3 to 5 days.", "supported",
              [num("3", "3", ("P1", "3"), comparators=("range",), other="5"),
               num("5", "5", ("P1", "5"), unit="days", comparators=("range",), other="3")])  # fmt: skip
answer_vector("number-compact-range", "A range with a dash and no space is the range of its two ends.",
              "The loan is 3 to 5 days, and the fee is $2-$4.",
              "A loan is 3\u20135 days. The fee is between $2 and $4.", "supported",
              [num("3", "3", ("P1", "3"), comparators=("range",), other="5"),
               num("5", "5", ("P1", "5"), unit="days", comparators=("range",), other="3"),
               num("2", "2", ("P1", "2"), unit="USD", comparators=("range",), other="4"),
               num("4", "4", ("P1", "4"), unit="USD", comparators=("range",),
                   other="2")])  # fmt: skip
answer_vector("number-dash-range-across-a-blank-line",
              "Two numbers with a blank line between them are no range.",
              "It takes 5-7 days.", "Desks: 5 -\n\n7 days a week.", "refused",
              [num("5", "5", comparators=("range",), other="7"),
               num("7", "7", unit="days", comparators=("range",), other="5")])  # fmt: skip
answer_vector("number-dash-range-with-units", "A unit before the dash does not stop the range.",
              "The rate is 5%, or 2 to 4 days.", "The rate is 5%-7%, or 2 days - 4 days.", "refused",
              [num("5", "5", unit="%"), num("2", "2", comparators=("range",), other="4"),
               num("4", "4", ("P1", "4"), unit="days", comparators=("range",),
                   other="2")])  # fmt: skip
answer_vector("form-codes-with-dashes", "A code with a dash is a form, and one end supports nothing.",
              "Call 555-0123 or read part 1-2-3 for 5 days.",
              "Call 555-123. Part 1-2-4 has 5-7 days.", "refused",
              [form("555-0123"), form("1-2-3"), num("5", "5", unit="days", nth=4)])  # fmt: skip
answer_vector("number-range-of-two-other-ranges",
              "The passage has 3 to 5 days and 6 to 7 days. The answer has 3 to 7 days.",
              "The loan is 3 to 7 days.", "A loan is 3 to 5 days. A long loan is 6 to 7 days.", "refused",
              [num("3", "3", comparators=("range",), other="7"),
               num("7", "7", unit="days", comparators=("range",), other="3")])  # fmt: skip
answer_vector("date-supported", "A date supports the same date in another format.",
              "The rule starts on 1 July 2025.", "In force from 2025-07-01.", "supported",
              [num("1 July 2025", "2025-07-01", ("P1", "2025-07-01"), kind="date")])  # fmt: skip
answer_vector("date-not-cited", "No part of a date is a number.",
              "The rule starts on 2025-07-02. Bring 7 cards.", "In force from 2025-07-01.", "refused",
              [num("2025-07-02", "2025-07-02", kind="date"), num("7", "7", nth=2)])  # fmt: skip
answer_vector("form-ambiguous-date",
              "03/04/2025 is two dates, so it is a form. The same form supports it.",
              "It starts on 03/04/2025.", "Start: 03/04/2025.", "supported",
              [form("03/04/2025", ("P1", "03/04/2025"))])  # fmt: skip
answer_vector("form-supported", "A form supports the same form.",
              "Use form A4 for 1/2 day, from July 2025, at 6 p.m.",
              "Form A4 is for 1/2 day. It starts in July 2025, at 6 p.m. each day.", "supported",
              [form("A4", ("P1", "A4")), form("1/2", ("P1", "1/2"), unit="days"),
               form("July 2025", ("P1", "July 2025")),
               form("6 p.m", ("P1", "6 p.m"))])  # fmt: skip
answer_vector("form-unclear", "No part of a form is a number, in the answer or in a passage.",
              "Wait 2 days, or 6 p.m., or 1/2 hour.", "Wait 2 1/2 days, or 6 a.m., or 1 or 2 hours.",
              "refused",
              [num("2", "2", unit="days"), form("6 p.m"), form("1/2", unit="hours")])  # fmt: skip
answer_vector("form-time-range", "Each end of a range of two times has the other end.",
              "The desk is open from 9 a.m. to 5 p.m. each day.", "Hours: 9 a.m. to 5 p.m. each day.",
              "supported",
              [form("9 a.m", ("P1", "9 a.m"), comparators=("range",), other="5 p.m"),
               form("5 p.m", ("P1", "5 p.m"), comparators=("range",), other="9 a.m")])  # fmt: skip
answer_vector("form-time-range-dropped",
              "One end of a range of two times does not support that time alone.",
              "The desk opens at 6 p.m. each day, and it closes at 8 p.m.", "Hours: 6 p.m. to 8 p.m.",
              "refused", [form("6 p.m"), form("8 p.m")])  # fmt: skip
answer_vector("form-time-range-other-end", "Two ranges of times with one equal end are not equal.",
              "It is open from 6 p.m. to 9 p.m.", "It is open from 6 p.m. to 8 p.m.", "refused",
              [form("6 p.m", comparators=("range",), other="9 p.m"),
               form("9 p.m", comparators=("range",), other="6 p.m")])  # fmt: skip
answer_vector("form-time-range-dash",
              "A dash between two times makes a range, with a space beside it and with none.",
              "Come at 6 p.m. or at 7 a.m. It is open for 6 days.",
              "Open 6 p.m. - 8 p.m. in May, 7 a.m.\u20139 a.m. in June, and 6 p.m.-8:30 p.m. in July.",
              "refused", [form("6 p.m"), form("7 a.m"), num("6", "6", unit="days", nth=2)])  # fmt: skip
answer_vector("form-time-range-dash-equal", "A range of two times is equal with each written connector.",
              "It is open 6 p.m.-8:30 p.m. in July.", "In July: 6 p.m. to 8:30 p.m. each day.",
              "supported",
              [form("6 p.m", ("P1", "6 p.m"), comparators=("range",), other="8:30 p.m"),
               form("8:30 p.m", ("P1", "8:30 p.m"), comparators=("range",),
                    other="6 p.m")])  # fmt: skip
answer_vector("form-time-range-no-space", "A time with no space before 'p.m.' is an end of a range too.",
              "Come at 6p.m. in June.", "Open 6p.m. to 8p.m. in June.", "refused",
              [form("6p.m")])  # fmt: skip
answer_vector("form-time-comparator", "A comparator after 'p.m.' belongs to the time before it.",
              "Come at 6 p.m. or at 9 a.m.", "Come at 6 p.m. or less, or at 9 a.m. or above.",
              "refused", [form("6 p.m"), form("9 a.m")])  # fmt: skip
answer_vector("form-time-ends-a-sentence", "The dot of 'p.m.' ends a sentence before a capital letter.",
              "It opens at 6 p.m. We close at 8 p.m.", "It opens at 6 p.m. To 8 p.m. there is tea.",
              "supported",
              [form("6 p.m", ("P1", "6 p.m")), form("8 p.m", ("P1", "8 p.m"))])  # fmt: skip
answer_vector("form-superscript", "NFKC reads 10\u00b2 as 102. The report does not.",
              "The area is 10\u00b2.", "The area is 102.", "refused", [form("10\u00b2")])  # fmt: skip
answer_vector("form-brackets-and-signs",
              "(5) can be a loss, and -$5 has its sign outside the token. So neither supports 5.",
              "The fee is $5 and the count is 5.", "The result is -$5 (5).", "refused",
              [num("5", "5", unit="USD"), num("5", "5", nth=2)])  # fmt: skip
answer_vector("form-signs-and-short-scales", "A sign or a short scale after a space makes a form.",
              "It has 5 books, 7 cards and 8 pens.", "The share is 5 / 9. It has 7 bn cards. 9 x 8 pens.",
              "refused",
              [num("5", "5"), num("7", "7"), num("8", "8", ("P1", "8"))])  # fmt: skip
answer_vector("form-digit-groups", "The last group of a number with spaces is no number.",
              "It cost 593 coins.", "It cost 6 857 593 coins.", "refused",
              [num("593", "593")])  # fmt: skip
answer_vector("form-count-words", "'two hundred' is a form, and 'half' is one too.",
              "Two hundred readers paid half.", "Of 200 readers, 2 paid half.", "refused",
              [form("Two hundred", value="2 hundred"), form("half", ("P1", "half"))])  # fmt: skip
answer_vector("form-of-number-words", "The value of a form has the digits of its number words.",
              "Two hundred readers paid 2 thousand and five coins.",
              "Each of the two hundred readers paid. The sum is two thousand and 5 coins.", "supported",
              [form("Two hundred", ("P1", "two hundred"), value="2 hundred"),
               form("2 thousand and five", ("P1", "two thousand and 5"),
                    value="2 thousand and 5")])  # fmt: skip
answer_vector("form-end-of-a-number-in-words", "The last word of a longer number is no number.",
              "It cost 5 coins.", "It cost one hundred and five coins.", "refused",
              [num("5", "5")])  # fmt: skip
answer_vector("form-month-abbreviation", "The dot of an abbreviation does not divide a date.",
              "You get 5 books.", "The rule starts on Jan. 5.", "refused", [num("5", "5")])  # fmt: skip
answer_vector("form-per-unit", "A per-unit makes a form (SPEC §4.3).",
              "Use 10 mg/kg.", "Use 10 mg for each person.", "refused",
              [form("10 mg/kg")])  # fmt: skip
answer_vector("number-heading-scale",
              "A heading scale reaches the number of the passage, so its value is not 12.",
              "The desk paid 12.", "(in thousands)\nDesk\t12\n", "refused", [num("12", "12")])  # fmt: skip
answer_vector("labels-of-a-list", "A list label is no number, in the answer or in a passage.",
              "1. Bring 2 cards.\n2) Pay 1 coin.", "1. Bring 2 cards.\n2. Pay the fee.", "refused",
              [num("2", "2", ("P1", "2")), num("1", "1", nth=2)],
              not_checked=("1.", "2)"))  # fmt: skip
answer_vector("form-two-units", "Two units at one number make a form with no unit.",
              "Pay CAD $5.", "Pay $5.", "refused", [form("CAD $5")])  # fmt: skip
answer_vector("number-unit-singular", "The singular of a currency form is the same unit.",
              "It is one dollar.", "It is $1.", "supported",
              [num("one", "1", ("P1", "1"), unit="USD")])  # fmt: skip
answer_vector("list-with-dashes", "The dash of a list is no range and no minus sign.",
              "- The loan is 14 days\n- 3 renewals", "A loan is 14 days. You get 3 renewals.",
              "supported", [num("14", "14", ("P1", "14"), unit="days"),
                            num("3", "3", ("P1", "3"))])  # fmt: skip
answer_vector("markdown-bold-and-unit", "Bold marks do not divide a number and its unit or its range.",
              "You need **at least 5** days, or **3** to **4** weeks.",
              "You need at least 5 days, or 3 to 4 weeks.", "supported",
              [num("5", "5", ("P1", "5"), unit="days", comparators=("ge",)),
               num("3", "3", ("P1", "3"), comparators=("range",), other="4"),
               num("4", "4", ("P1", "4"), unit="weeks", comparators=("range",),
                   other="3")])  # fmt: skip
answer_vector("markdown-bold", "Bold marks are not in the core of a run.",
              "The fee is **$5**.", "The fee is $5.", "supported",
              [num("5", "5", ("P1", "5"), unit="USD")])  # fmt: skip
answer_vector("no-numbers", "The answer has no number. The marker is not one.",
              "The passage gives no fee (S-4.2).", {"S-4.2": "Fee: 2 coins."}, "no_numbers", [],
              markers=("(S-4.2)",))  # fmt: skip
answer_vector("marker-with-two-ids", "A list of passage IDs is one marker for each ID.",
              "The fee is 2 coins (P1, P2) for each day [P2;P1].", {"P1": "Fee: 2 coins.", "P2": "Daily."},
              "supported", [num("2", "2", ("P1", "2"))],
              markers=("(P1, P2)", "[P2;P1]"))  # fmt: skip
answer_vector("form-per-unit-is-one-form", "The runs of a per-unit are in one form.",
              "Use 60 mg/m\u00b2 each day.", "Use 60 mg/m\u00b2 two times.", "supported",
              [form("60 mg/m\u00b2", ("P1", "60 mg/m\u00b2"))])  # fmt: skip
answer_vector("marker-with-an-unknown-id", "Only the id of a passage makes a marker.",
              "The fee is 2 coins (S-4.2).", {"P1": "Fee: 2 coins."}, "refused",
              [num("2", "2", ("P1", "2")), form("(S-4.2)")])  # fmt: skip

ANSWER_ERRORS: list[dict[str, Any]] = [
    {"name": f"invalid-{name}", "description": description, "input": given, "expected": {"error": True}}
    for name, description, given in (
        ("same-id", "Two passages have one id.",
         {"answer": "2", "language": "en",
          "passages": [{"id": "P1", "text": "2"}, {"id": "P1", "text": "3"}]}),
        ("id-is-a-number", "An id starts with a letter, so a marker never looks like a number.",
         {"answer": "The fee is (5).", "language": "en", "passages": [{"id": "5", "text": "a"}]}),
        ("not-nfc", "A text is not NFC.",
         {"answer": "2", "language": "en", "passages": [{"id": "P1", "text": "Cafe\u0301 2"}]}),
        ("blank-answer", "The answer is blank.", {"answer": " \n", "language": "en", "passages": []}),
        ("language", "The language has no word list.",
         {"answer": "2", "language": "fr", "passages": []}),
        ("unknown-member", "The input has a member that the format does not know.",
         {"answer": "2", "language": "en", "passages": [], "strict": True}),
        ("character-not-settled", "Unicode 13.0 does not settle U+1DF0B (SPEC §2.4).",
         {"answer": "2 \U0001df0b", "language": "en", "passages": []}),
    )
]  # fmt: skip

REVIEW_API: list[dict[str, Any]] = []
API_NOW = 1795089600  # 2026-11-19T12:00:00Z
SECRET_A = b"review-api-vector-secret-A-0123456789"
SECRET_B = b"review-api-vector-secret-B-9876543210"
ISSUER_A = "https://id.example.test"
ISSUER_B = "desk"
STATIC_TOKEN = "local-token-0123456789-abcdefghijklmnopqrstuvwxyz"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


API_ISSUERS = [{"issuer": ISSUER_A, "secret": _b64(SECRET_A)},
               {"issuer": ISSUER_B, "secret": _b64(SECRET_B)}]  # fmt: skip
HS256 = {"alg": "HS256", "typ": "JWT"}


def _part(obj: Any) -> str:
    return _b64(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _claim(header: Any, payload: Any, secret: bytes) -> str:
    """The claim of SPEC §4.20: the header, the payload and the HMAC-SHA-256 signature."""
    signed = f"{_part(header)}.{_part(payload)}"
    return f"{signed}.{_b64(hmac.new(secret, signed.encode('ascii'), hashlib.sha256).digest())}"


def payload(**members: Any) -> dict[str, Any]:
    return {"iss": ISSUER_A, "sub": "ana", "aud": "groundgate-review", "exp": API_NOW + 300,
            **members}  # fmt: skip


def claim_vector(name: str, description: str, authorization: str | None,
                 actor: str | None = None, error: str | None = None) -> None:  # fmt: skip
    """``authorization`` is the value of the Authorization header, or None for no header."""
    REVIEW_API.append({
        "name": f"claim-{name}", "kind": "claim", "description": description,
        "issuers": API_ISSUERS, "now": API_NOW, "authorization": authorization,
        "expected": {"actor": actor} if error is None else {"error": error},
    })  # fmt: skip


def bearer(payload_: Any, secret: bytes = SECRET_A, header: Any = None) -> str:
    return "Bearer " + _claim(HS256 if header is None else header, payload_, secret)


_GOOD = _claim(HS256, payload(), SECRET_A)
_HEAD, _BODY, _SIG = _GOOD.split(".")

claim_vector("01-valid", "A claim of the first issuer. The actor is its sub.", "Bearer " + _GOOD,
             actor="ana")  # fmt: skip
claim_vector("02-second-issuer", "A claim of the second issuer, with no typ, an nbf of now, and "
             "two members that the check ignores.",
             bearer({"iss": ISSUER_B, "sub": "ben", "aud": "groundgate-review",
                     "exp": API_NOW + 60, "nbf": API_NOW, "iat": API_NOW - 5, "jti": "c-17"},
                    SECRET_B, {"alg": "HS256"}), actor="ben")  # fmt: skip
claim_vector("03-last-second", "An exp of now + 1 is not expired.",
             bearer(payload(exp=API_NOW + 1)), actor="ana")  # fmt: skip
claim_vector("04-name-not-ascii", "A sub in NFC with a letter outside ASCII and a space.",
             bearer(payload(sub="Zoë Faber")), actor="Zoë Faber")  # fmt: skip
claim_vector("05-long-name", "A sub of 128 characters.", bearer(payload(sub="n" * 128)),
             actor="n" * 128)  # fmt: skip
claim_vector("bad-none", "A request with no Authorization header.", None, error="no_claim")
claim_vector("bad-basic", "Another scheme than Bearer.", "Basic " + _GOOD, error="bad_claim")
claim_vector("bad-scheme-case", "The scheme in small letters.", "bearer " + _GOOD,
             error="bad_claim")  # fmt: skip
claim_vector("bad-two-spaces", "Two spaces after Bearer.", "Bearer  " + _GOOD, error="bad_claim")
claim_vector("bad-no-token", "Bearer with no claim.", "Bearer ", error="bad_claim")
claim_vector("bad-two-parts", "A claim with no signature part.", f"Bearer {_HEAD}.{_BODY}",
             error="bad_claim")  # fmt: skip
claim_vector("bad-four-parts", "A claim with four parts.", f"Bearer {_GOOD}.{_SIG}",
             error="bad_claim")  # fmt: skip
claim_vector("bad-padding", "A signature part with = at its end.", f"Bearer {_GOOD}=",
             error="bad_claim")  # fmt: skip
claim_vector("bad-base64", "A payload part with + and /, which are not base64url.",
             f"Bearer {_HEAD}.ab+/.{_SIG}", error="bad_claim")  # fmt: skip
claim_vector("bad-alg-none", "The alg none and an empty signature part.",
             "Bearer " + _part({"alg": "none", "typ": "JWT"}) + "." + _BODY + ".",
             error="bad_claim")  # fmt: skip
claim_vector("bad-alg-none-signed", "The alg none with an HMAC signature.",
             bearer(payload(), header={"alg": "none", "typ": "JWT"}), error="bad_claim")  # fmt: skip
claim_vector("bad-alg-hs512", "The alg HS512.",
             bearer(payload(), header={"alg": "HS512", "typ": "JWT"}), error="bad_claim")  # fmt: skip
claim_vector("bad-header-member", "A header with a kid.",
             bearer(payload(), header={"alg": "HS256", "typ": "JWT", "kid": "1"}),
             error="bad_claim")  # fmt: skip
claim_vector("bad-typ", "A typ other than JWT.",
             bearer(payload(), header={"alg": "HS256", "typ": "at+jwt"}), error="bad_claim")  # fmt: skip
claim_vector("bad-header-array", "A header that is a JSON array.",
             bearer(payload(), header=["HS256"]), error="bad_claim")  # fmt: skip
claim_vector("bad-payload-array", "A payload that is a JSON array.",
             bearer([ISSUER_A, "ana"]), error="bad_claim")  # fmt: skip
claim_vector("bad-payload-not-json", "A payload that is not JSON.",
             "Bearer " + _HEAD + "." + _b64(b"{iss}") + "." + _SIG, error="bad_claim")  # fmt: skip
claim_vector("bad-too-long", "A claim of more than 4096 bytes with a good signature.",
             bearer(payload(note="x" * 4000)), error="bad_claim")  # fmt: skip
claim_vector("unknown-issuer", "An issuer that the service does not have, with the secret of the "
             "first issuer.", bearer(payload(iss="https://other.example.test")),
             error="unknown_issuer")  # fmt: skip
claim_vector("unknown-issuer-none", "A payload with no iss.", bearer(without(payload(), "iss")),
             error="unknown_issuer")  # fmt: skip
claim_vector("unknown-issuer-number", "An iss that is a number.", bearer(payload(iss=7)),
             error="unknown_issuer")  # fmt: skip
claim_vector("unknown-issuer-expired", "Step 3 comes before step 6: an expired claim of an "
             "issuer that the service does not have.",
             bearer(payload(iss="other", exp=API_NOW - 60)), error="unknown_issuer")  # fmt: skip
claim_vector("bad-signature-secret", "A claim of the first issuer with the secret of the second "
             "issuer.", bearer(payload(), SECRET_B), error="bad_claim")  # fmt: skip
claim_vector("bad-signature-payload", "The signature of the valid claim with a payload that "
             "names another actor.",
             "Bearer " + _HEAD + "." + _part(payload(sub="lead")) + "." + _SIG,
             error="bad_claim")  # fmt: skip
claim_vector("bad-signature-expired", "Step 4 comes before step 6: an expired claim with a wrong "
             "signature.", bearer(payload(exp=API_NOW - 60), SECRET_B), error="bad_claim")  # fmt: skip
claim_vector("bad-aud", "A claim for another service.", bearer(payload(aud="approvals")),
             error="bad_claim")  # fmt: skip
claim_vector("bad-aud-none", "A claim with no aud.", bearer(without(payload(), "aud")),
             error="bad_claim")  # fmt: skip
claim_vector("bad-aud-list", "An aud that is a list.", bearer(payload(aud=["groundgate-review"])),
             error="bad_claim")  # fmt: skip
claim_vector("expired-now", "An exp of now.", bearer(payload(exp=API_NOW)),
             error="expired_claim")  # fmt: skip
claim_vector("expired-before", "An exp of one hour before now.",
             bearer(payload(exp=API_NOW - 3600)), error="expired_claim")  # fmt: skip
claim_vector("bad-exp-none", "A claim with no exp.", bearer(without(payload(), "exp")),
             error="bad_claim")  # fmt: skip
claim_vector("bad-exp-string", "An exp that is a string.",
             bearer(payload(exp=str(API_NOW + 300))), error="bad_claim")  # fmt: skip
claim_vector("bad-exp-fraction", "An exp with a fraction.", bearer(payload(exp=API_NOW + 300.5)),
             error="bad_claim")  # fmt: skip
claim_vector("bad-exp-boolean", "An exp that is a boolean.", bearer(payload(exp=True)),
             error="bad_claim")  # fmt: skip
claim_vector("bad-nbf-later", "An nbf of now + 1.", bearer(payload(nbf=API_NOW + 1)),
             error="bad_claim")  # fmt: skip
claim_vector("bad-nbf-string", "An nbf that is a string.", bearer(payload(nbf="0")),
             error="bad_claim")  # fmt: skip
claim_vector("bad-sub-none", "A claim with no sub.", bearer(without(payload(), "sub")),
             error="bad_claim")  # fmt: skip
claim_vector("bad-sub-empty", "An empty sub.", bearer(payload(sub="")), error="bad_claim")
claim_vector("bad-sub-spaces", "A sub with spaces only.", bearer(payload(sub="  ")),
             error="bad_claim")  # fmt: skip
claim_vector("bad-sub-not-nfc", "A sub that is not in NFC: e and a combining accent.",
             bearer(payload(sub="Zoë")), error="bad_claim")  # fmt: skip
claim_vector("bad-sub-long", "A sub of 129 characters.", bearer(payload(sub="n" * 129)),
             error="bad_claim")  # fmt: skip
claim_vector("bad-sub-number", "A sub that is a number.", bearer(payload(sub=7)),
             error="bad_claim")  # fmt: skip


def token_vector(name: str, description: str, authorization: str | None,
                 actor: str | None = None, error: str | None = None) -> None:  # fmt: skip
    REVIEW_API.append({
        "name": f"token-{name}", "kind": "token", "description": description,
        "token": STATIC_TOKEN, "reviewer": "ana", "authorization": authorization,
        "expected": {"actor": actor} if error is None else {"error": error},
    })  # fmt: skip


token_vector("01-valid", "The static token. The actor is the reviewer name of the service.",
             "Bearer " + STATIC_TOKEN, actor="ana")  # fmt: skip
token_vector("bad-none", "A request with no Authorization header.", None, error="no_claim")
token_vector("bad-other", "Another token of the same length.",
             "Bearer " + STATIC_TOKEN[:-1] + "0", error="bad_claim")  # fmt: skip
token_vector("bad-longer", "The token and one more character.", "Bearer " + STATIC_TOKEN + "z",
             error="bad_claim")  # fmt: skip
token_vector("bad-shorter", "The token without its last character.",
             "Bearer " + STATIC_TOKEN[:-1], error="bad_claim")  # fmt: skip
token_vector("bad-scheme", "The token with no scheme.", STATIC_TOKEN, error="bad_claim")
token_vector("bad-claim", "A signed claim, which a service with a static token does not take.",
             "Bearer " + _GOOD, error="bad_claim")  # fmt: skip

API_PACKET_1 = "sha256:" + "1" * 64


def api_key(letter: str) -> str:
    """A key of the store: a task key, a packet key or the key of an input."""
    return "sha256:" + letter * 64


def api_task(letter: str) -> str:
    """A task ID of the API. The digits stand for an HMAC."""
    return "task:" + letter * 64


SERVICE_KEY = bytes(range(32))  # the key of a service, for the vectors only


def _task_id(key: bytes, task_key: str) -> str:
    """The task ID of SPEC §4.20: HMAC-SHA-256 over the label and the task key."""
    data = b"groundgate-review-task/1:" + task_key.encode("ascii")
    return "task:" + hmac.new(key, data, hashlib.sha256).hexdigest()


REVIEW_API.append({
    "name": "task-id-01", "kind": "task-id",
    "description": "The ID of a task: task: and the hex of HMAC-SHA-256 over the label "
    "groundgate-review-task/1: and the task key, with the key of the service. The key is "
    "the 32 bytes 00 to 1f, in hex. The ID has no part of the task key.",
    "key": SERVICE_KEY.hex(), "task": api_key("b"),
    "expected": {"id": _task_id(SERVICE_KEY, api_key("b"))},
})  # fmt: skip
if "b" * 8 in REVIEW_API[-1]["expected"]["id"] or len(REVIEW_API[-1]["expected"]["id"]) != 69:
    raise SystemExit("the written task ID is wrong")


REVIEW_TASK = {
    "format": "task@1", "packet": API_PACKET_1,
    "slot": {"field": "total_revenue", "key": "2025", "decisions": [3, 7]},
    "item": "number", "mode": "review", "template": "number@1",
    "question": "Which amount is total revenue for 2025?",
    "parts": ["amount", "scale", "sign", "unit", "field", "key"],
    "codes": ["CONFLICTING_CANDIDATES"],
    "choices": [
        {"decision": 3, "value": "4200000", "unit": "USD",
         "shown": "$4,200,000 (written 4,200, in thousands)",
         "evidence": {"start": 18120, "end": 18125}},
        {"decision": 7, "value": "4200", "unit": "USD", "shown": "$4,200",
         "evidence": {"start": 18120, "end": 18125}},
    ],
    "places": [{"start": 18120, "end": 18125, "page": 41, "box": [72.0, 310.5, 101.2, 321.0]}],
}  # fmt: skip
AUDIT_TASK = {
    "format": "task@1", "packet": API_PACKET_1,
    "slot": {"field": "net_income", "key": None, "decisions": [4]},
    "item": "number", "mode": "audit", "template": "number@1",
    "question": "Is net income $310,000 (written 310, in thousands)?",
    "parts": ["amount", "scale", "sign", "unit", "field"],
    "codes": [],
    "choices": [{"decision": 4, "value": "310000", "unit": "USD",
                 "shown": "$310,000 (written 310, in thousands)",
                 "evidence": {"start": 18240, "end": 18243}}],
    "places": [{"start": 18240, "end": 18243, "page": 41, "box": [72.0, 334.5, 90.0, 345.0]}],
}  # fmt: skip


def task_vector(name: str, description: str, task: dict[str, Any],
                expected: dict[str, Any] | None,
                sources: dict[str, Any] | None = None) -> None:  # fmt: skip
    """``expected`` holds the members of GET /v1/tasks/{task} that come from the task object, or
    None for a task that is not a task of the API. ``options`` is null when ``expected`` does
    not give it: only a closed set task has options (#696). ``sources`` gives the ``source``
    and the ``ref`` of each decision of the task in the receipt, by its index."""
    REVIEW_API.append({"name": f"task-{name}", "kind": "task", "description": description,
                       "task": task, "sources": sources or {},
                       "expected": {"served": expected is not None,
                                    **({"options": None, **expected} if expected else {})}})  # fmt: skip


IN_DOCUMENT = {"source": "document", "ref": None}
# The body of the review task, written by hand. It has no packet key. Its slot has no decisions,
# and each choice has its number in the task in place of its index in the receipt: decision 3
# is choice 1, and decision 7 is choice 2.
REVIEW_BODY = {
    "format": "task@1",
    "slot": {"field": "total_revenue", "key": "2025"},
    "item": "number", "mode": "review", "template": "number@1",
    "question": "Which amount is total revenue for 2025?",
    "parts": ["amount", "scale", "sign", "unit", "field", "key"],
    "codes": ["CONFLICTING_CANDIDATES"],
    "choices": [
        {"choice": 1, "value": "4200000", "unit": "USD",
         "shown": "$4,200,000 (written 4,200, in thousands)",
         "evidence": {"start": 18120, "end": 18125}, "source": "document", "ref": None},
        {"choice": 2, "value": "4200", "unit": "USD", "shown": "$4,200",
         "evidence": {"start": 18120, "end": 18125}, "source": "document", "ref": None},
    ],
    "places": [{"start": 18120, "end": 18125, "page": 41, "box": [72.0, 310.5, 101.2, 321.0]}],
}  # fmt: skip
NO_CHOICE_TASK = {
    **REVIEW_TASK, "slot": {"field": "auditor", "key": None, "decisions": []}, "item": "text",
    "template": "text@1", "question": "What is the auditor?", "parts": ["field"],
    "codes": ["REQUIRED_FIELD_MISSING"], "choices": [], "places": [],
}  # fmt: skip
MODEL_TEXT_TASK = {
    **REVIEW_TASK, "slot": {"field": "summary", "key": None, "decisions": []},
    "item": "model_text", "template": "model_text@1",
    "question": "Does the source support each statement of summary?", "parts": ["statement"],
    "codes": [], "choices": [],
    "places": [{"start": 18120, "end": 18160, "page": 41, "box": None}],
    "model_text": {"key": api_key("7"), "statements": 2},
}  # fmt: skip

task_vector("01-review", "A review task. The body has no packet key: that key is a hash over "
            "each candidate of the packet, and so over the proposed value of a blind task of "
            "the same packet. It has no index of the receipt: the slot has no decisions, and "
            "each choice has its number in the task. Each choice has the source of its "
            "evidence.", REVIEW_TASK,
            {"mode": "review", "field": "total_revenue", "key": "2025", "body": REVIEW_BODY},
            {"3": IN_DOCUMENT, "7": IN_DOCUMENT})  # fmt: skip
task_vector("02-blind", "An audit task is blind. The response gives the field and the key, and "
            "no body: no value, no unit, no evidence, no place, no code, no item and no "
            "question.", AUDIT_TASK,
            {"mode": "audit", "field": "net_income", "key": None, "body": None},
            {"4": IN_DOCUMENT})  # fmt: skip
task_vector("03-blind-span", "An audit task for a long span is blind too, so the response does "
            "not say that the proposed evidence is long.",
            {**AUDIT_TASK, "slot": {"field": "indication", "key": None, "decisions": [0]},
             "item": "span", "template": "span@1",
             "question": "Is the indication the text \"Treatment of ... in adults\"?",
             "parts": ["start", "end", "field"],
             "choices": [{"decision": 0, "value": "Treatment of moderate pain in adults",
                          "unit": None, "shown": "\"Treatment of ... in adults\"",
                          "evidence": {"start": 40, "end": 76}}],
             "places": [{"start": 40, "end": 76, "page": None, "box": None}]},
            {"mode": "audit", "field": "indication", "key": None, "body": None},
            {"0": IN_DOCUMENT})  # fmt: skip
task_vector("04-review-no-choice", "A review task for a required field with no value.",
            NO_CHOICE_TASK,
            {"mode": "review", "field": "auditor", "key": None,
             "body": {**REVIEW_BODY, "slot": {"field": "auditor", "key": None}, "item": "text",
                      "template": "text@1", "question": "What is the auditor?",
                      "parts": ["field"], "codes": ["REQUIRED_FIELD_MISSING"], "choices": [],
                      "places": []}})  # fmt: skip
task_vector("05-model-text", "A model text task holds the key of its model-text@1 input. The "
            "body leaves that key out, at its depth, and keeps the count of the statements.",
            MODEL_TEXT_TASK,
            {"mode": "review", "field": "summary", "key": None,
             "body": {**REVIEW_BODY, "slot": {"field": "summary", "key": None},
                      "item": "model_text", "template": "model_text@1",
                      "question": "Does the source support each statement of summary?",
                      "parts": ["statement"], "codes": [], "choices": [],
                      "places": [{"start": 18120, "end": 18160, "page": 41, "box": None}],
                      "model_text": {"statements": 2}}})  # fmt: skip
task_vector("06-key-in-list", "A list item that is a key of the store is null, so each other "
            "item keeps its index. A string that only starts as a key stays. The member "
            "sources is made up.",
            {**REVIEW_TASK, "sources": [api_key("5"), "p. 41", {"input": api_key("6"), "n": 1},
                                        "sha256:" + "5" * 63]},
            {"mode": "review", "field": "total_revenue", "key": "2025",
             "body": {**REVIEW_BODY, "sources": [None, "p. 41", {"n": 1}, "sha256:" + "5" * 63]}},
            {"3": IN_DOCUMENT, "7": IN_DOCUMENT})  # fmt: skip
task_vector("07-reference", "Decision 7 cites a reference of the packet. Its choice has the "
            "source reference and the id of the reference: its evidence span is in the text of "
            "that reference, and the same offsets of the document are other text.",
            REVIEW_TASK,
            {"mode": "review", "field": "total_revenue", "key": "2025",
             "body": {**REVIEW_BODY, "choices": [
                 REVIEW_BODY["choices"][0],
                 {**REVIEW_BODY["choices"][1], "source": "reference", "ref": "price-list"},
             ]}},
            {"3": IN_DOCUMENT, "7": {"source": "reference", "ref": "price-list"}})  # fmt: skip
task_vector("not-served-calibrate-field", "A calibrate label task is not a task of the API.",
            {**AUDIT_TASK, "template": "calibrate_field@1"}, None)  # fmt: skip
task_vector("not-served-calibrate-key", "A calibrate key task is not a task of the API.",
            {**AUDIT_TASK, "template": "calibrate_key@1", "choices": []}, None)  # fmt: skip
# A closed set field: the proposed option is annual (#696).
BILLING_OPTIONS = ["monthly", "quarterly", "annual"]
CLOSED_AUDIT_TASK = {
    **AUDIT_TASK, "slot": {"field": "billing", "key": None, "decisions": [2]},
    "item": "closed_set", "template": "closed_set@1",
    "question": "Is annual the billing, and does no other option fit?",
    "parts": ["option", "field"],
    "choices": [{"decision": 2, "value": "annual", "unit": None, "shown": "annual",
                 "evidence": {"start": 300, "end": 318}}],
    "places": [{"start": 300, "end": 318, "page": None, "box": None}],
    "options": BILLING_OPTIONS,
}  # fmt: skip
task_vector("08-blind-closed-set", "An audit task for a closed set is blind. The response gives "
            "the options of the field in schema order, from the schema, and no body: no "
            "proposed option, no evidence, no place, no item and no question.",
            CLOSED_AUDIT_TASK,
            {"mode": "audit", "field": "billing", "key": None,
             "options": ["monthly", "quarterly", "annual"], "body": None},
            {"2": IN_DOCUMENT})  # fmt: skip
task_vector("09-blind-closed-set-label", "A label task of a closed set field has no decision. "
            "It gives the same response as the audit task with a decision.",
            {**CLOSED_AUDIT_TASK, "slot": {"field": "billing", "key": None, "decisions": []},
             "question": "Which option is the billing?", "parts": ["field"], "choices": [],
             "places": []},
            {"mode": "audit", "field": "billing", "key": None,
             "options": ["monthly", "quarterly", "annual"], "body": None})  # fmt: skip
# A closed set field with one option (#769). An audit task with a decision is only for an
# admitted value, so that task and the one option together tell the value. `review tasks`
# makes no such task. The label task and the review task of the field stay.
ONE_OPTION_AUDIT_TASK = {
    **CLOSED_AUDIT_TASK, "slot": {"field": "cycle", "key": None, "decisions": [2]},
    "question": "Is annual the cycle, and does no other option fit?", "options": ["annual"],
}  # fmt: skip
ONE_OPTION_LABEL_TASK = {
    **ONE_OPTION_AUDIT_TASK, "slot": {"field": "cycle", "key": None, "decisions": []},
    "question": "Which option is the cycle?", "parts": ["field"], "choices": [], "places": [],
}  # fmt: skip
task_vector("11-blind-one-option-label", "A label task of a closed set field with one option "
            "is a task of the API. It has no decision, so it is the same for a field with an "
            "admitted value and a field with none, and its options tell nothing of a decision.",
            ONE_OPTION_LABEL_TASK,
            {"mode": "audit", "field": "cycle", "key": None, "options": ["annual"],
             "body": None})  # fmt: skip
task_vector("12-review-one-option", "A review task of a closed set field with one option is "
            "not blind, so it is a task of the API as each other review task.",
            {**ONE_OPTION_AUDIT_TASK, "mode": "review", "question": "Is annual the cycle?",
             "codes": ["LOW_CONFIDENCE"]},
            {"mode": "review", "field": "cycle", "key": None, "options": ["annual"],
             "body": {"format": "task@1", "slot": {"field": "cycle", "key": None},
                      "item": "closed_set", "mode": "review", "template": "closed_set@1",
                      "question": "Is annual the cycle?", "parts": ["option", "field"],
                      "codes": ["LOW_CONFIDENCE"],
                      "choices": [
                          {"choice": 1, "value": "annual", "unit": None, "shown": "annual",
                           "evidence": {"start": 300, "end": 318}, "source": "document",
                           "ref": None}],
                      "places": [{"start": 300, "end": 318, "page": None, "box": None}],
                      "options": ["annual"]}},
            {"2": IN_DOCUMENT})  # fmt: skip
task_vector("10-review-closed-set", "A review task for a closed set gives the options in the "
            "response and in its body. The body marks no option: its choices give the values.",
            {**CLOSED_AUDIT_TASK, "mode": "review",
             "slot": {"field": "billing", "key": None, "decisions": [1, 2]},
             "question": "Which option is the billing?", "parts": ["option", "field"],
             "codes": ["CONFLICTING_CANDIDATES"],
             "choices": [{"decision": 1, "value": "monthly", "unit": None, "shown": "monthly",
                          "evidence": {"start": 280, "end": 298}},
                         CLOSED_AUDIT_TASK["choices"][0]]},
            {"mode": "review", "field": "billing", "key": None,
             "options": ["monthly", "quarterly", "annual"],
             "body": {"format": "task@1", "slot": {"field": "billing", "key": None},
                      "item": "closed_set", "mode": "review", "template": "closed_set@1",
                      "question": "Which option is the billing?", "parts": ["option", "field"],
                      "codes": ["CONFLICTING_CANDIDATES"],
                      "choices": [
                          {"choice": 1, "value": "monthly", "unit": None, "shown": "monthly",
                           "evidence": {"start": 280, "end": 298}, "source": "document",
                           "ref": None},
                          {"choice": 2, "value": "annual", "unit": None, "shown": "annual",
                           "evidence": {"start": 300, "end": 318}, "source": "document",
                           "ref": None}],
                      "places": [{"start": 300, "end": 318, "page": None, "box": None}],
                      "options": ["monthly", "quarterly", "annual"]}},
            {"1": IN_DOCUMENT, "2": IN_DOCUMENT})  # fmt: skip

# The statements of a model text. The sign of the euro has 3 bytes, so statement 1 ends at byte
# 27 and has 25 characters.
REVIEW_API.append({
    "name": "statements-01-model-text", "kind": "statements",
    "description": "The task response of a model text task gives the text of each statement "
    "and its cited spans of the document. The spans of the statements are in UTF-8 bytes of "
    "the model text.",
    "model_text": {
        "format": "model-text@1", "packet": API_PACKET_1, "name": "summary",
        "text": "Revenue was €4.2 million. The lease ends in 2030.",
        "statements": [
            {"start": 0, "end": 27, "cites": [{"start": 18120, "end": 18160},
                                              {"start": 40, "end": 52}]},
            {"start": 28, "end": 51, "cites": []},
        ],
    },
    "expected": {"statements": [
        {"text": "Revenue was €4.2 million.",
         "cites": [{"start": 18120, "end": 18160}, {"start": 40, "end": 52}]},
        {"text": "The lease ends in 2030.", "cites": []},
    ]},
})  # fmt: skip

# The texts of the references of a task (#702). The document response gives the text of each
# reference that a choice of the body cites, so a client reads the evidence span of the choice
# against that text. Each expected list is written by hand: one entry for each id, in code point
# order of the id. The document text is "Unrelated main document.", and the reference
# "price-list" is "Limit: $7,000 or $8,000.": $7,000 is at bytes 7 to 13, and $8,000 is at bytes
# 17 to 23. The same offsets of the document give "ed mai" and "cument".
PRICE_LIST = {"id": "price-list", "text": "Limit: $7,000 or $8,000.", "sha256": api_key("8")}
RATES = {"id": "rates", "text": "Rate: 5 % (€ 12)."}
UNUSED = {"id": "unused", "text": "No choice cites this text."}


def in_ref(choice: dict[str, Any], ref: str, start: int, end: int) -> dict[str, Any]:
    return {**choice, "evidence": {"start": start, "end": end}, "source": "reference", "ref": ref}


def references_vector(name: str, description: str, body: dict[str, Any] | None,
                      references: list[dict[str, Any]],
                      expected: list[dict[str, str]]) -> None:  # fmt: skip
    REVIEW_API.append({"name": f"references-{name}", "kind": "references",
                       "description": description, "body": body, "references": references,
                       "expected": {"references": expected}})  # fmt: skip


references_vector("01-one-reference", "Two choices cite the same reference. The response gives "
                  "its text one time, and each span of a choice is in UTF-8 bytes of that text.",
                  {**REVIEW_BODY, "choices": [in_ref(REVIEW_BODY["choices"][0], "price-list", 7, 13),
                                              in_ref(REVIEW_BODY["choices"][1], "price-list", 17, 23)],
                   "places": []},
                  [PRICE_LIST, UNUSED],
                  [{"ref": "price-list", "text": "Limit: $7,000 or $8,000."}])  # fmt: skip
references_vector("02-two-references", "A choice of the document gives no text. Two choices "
                  "cite two references, and the list is in code point order of the id, not in "
                  "the order of the choices or of the packet. A reference that no choice cites "
                  "is not in the list. The response gives only the id and the text.",
                  {**REVIEW_BODY, "choices": [
                      in_ref(REVIEW_BODY["choices"][0], "rates", 6, 9),
                      REVIEW_BODY["choices"][1],
                      in_ref({**REVIEW_BODY["choices"][1], "choice": 3}, "price-list", 7, 13)]},
                  [UNUSED, RATES, PRICE_LIST],
                  [{"ref": "price-list", "text": "Limit: $7,000 or $8,000."},
                   {"ref": "rates", "text": "Rate: 5 % (€ 12)."}])  # fmt: skip
references_vector("03-document-only", "Each choice cites the document, so the list is empty.",
                  REVIEW_BODY, [PRICE_LIST], [])  # fmt: skip
references_vector("04-blind", "A blind task has no body. The list is empty, also when the "
                  "packet has references: the response tells nothing of the proposed evidence.",
                  None, [PRICE_LIST, RATES], [])  # fmt: skip
references_vector("05-model-text", "A model text task has no choice, so the list is empty.",
                  {**REVIEW_BODY, "item": "model_text", "template": "model_text@1",
                   "choices": [], "model_text": {"statements": 2}},
                  [PRICE_LIST], [])  # fmt: skip

# The group of an actor (SPEC §4.20, #703). Each blind task of a packet is a group, and the other
# tasks of the API of the packet are the review group. The letters stand for the task IDs. The
# expected group is written by hand from the three steps, in the order of ``tasks``.
GROUP_TASKS = [
    {"task": "a", "field": "total_revenue", "key": "2025", "blind": False},
    {"task": "b", "field": "part", "key": None, "blind": True},
    {"task": "c", "field": "total", "key": None, "blind": True},
    {"task": "d", "field": "summary", "key": None, "blind": False},  # a model text task
]


def group_vector(name: str, description: str, logs: dict[str, list[Any]], group: list[str],
                 tasks: list[dict[str, Any]] | None = None, agree: int = 1) -> None:  # fmt: skip
    """``logs`` gives the records of each actor, with the letter of the task and the verdict.
    ``group`` is the group of the actor ana, by the letters of its tasks."""
    REVIEW_API.append({"name": f"group-{name}", "kind": "group", "description": description,
                       "tasks": GROUP_TASKS if tasks is None else tasks, "logs": logs,
                       "actor": "ana", "agree": agree,
                       "expected": {"group": group}})  # fmt: skip


def rec(task: str, verdict: str) -> dict[str, str]:
    return {"task": task, "verdict": verdict}


group_vector(
    "01-first-blind",
    "With no record, the group is the first blind task that needs an "
    "actor. part comes before total in the code point order of the field.",
    {},
    ["b"],
)
group_vector("02-next-blind", "ben answered b, so b has agree actors. The group is c.",
             {"ben": [rec("b", "correct")]}, ["c"])  # fmt: skip
group_vector("03-review-group", "Each blind task has agree actors, so the group is the review "
             "group: the review task and the model text task.",
             {"ben": [rec("b", "correct")], "cy": [rec("c", "not_in_document")]},
             ["a", "d"])  # fmt: skip
group_vector("04-unsure", "An answer unsure counts as no answer, so b needs an actor still.",
             {"ben": [rec("b", "unsure")], "cy": [rec("c", "correct")]}, ["b"])  # fmt: skip
group_vector("05-unsure-later", "A record that is not unsure counts, also when a later unsure "
             "answer replaces it. So the count never goes down.",
             {"ben": [rec("b", "correct"), rec("b", "unsure")]}, ["c"])  # fmt: skip
group_vector("06-first-record-review", "The first record of ana is for the review task, so the "
             "group is the review group, also when b needs an actor.",
             {"ana": [rec("a", "confirm")]}, ["a", "d"])  # fmt: skip
group_vector("07-first-record-blind", "The first record of ana is for b. A later answer to b "
             "replaces it, and the group stays b.",
             {"ana": [rec("b", "unsure"), rec("b", "correct")]}, ["b"])  # fmt: skip
group_vector("08-first-record-only", "The first record fixes the group. The page can write a "
             "record for another task to the same log, and it does not change the group.",
             {"ana": [rec("c", "correct"), rec("a", "confirm")]}, ["c"])  # fmt: skip
group_vector("09-own-record-past-agree", "ana has a record for b, so the group is b, also when "
             "ben answered b first.",
             {"ben": [rec("b", "correct")], "ana": [rec("b", "correct")]}, ["b"])  # fmt: skip
group_vector("10-agree-two", "With agree 2, one other actor is not enough, so b needs ana.",
             {"ben": [rec("b", "correct")]}, ["b"], agree=2)  # fmt: skip
group_vector("11-other-task", "A record for a task that is not a task of the API, such as a "
             "calibrate label task, does not fix the group.",
             {"ana": [rec("z", "correct")]}, ["b"])  # fmt: skip
KEYED = [
    {"task": "e", "field": "rate", "key": "standard", "blind": True},
    {"task": "f", "field": "rate", "key": None, "blind": True},
    {"task": "g", "field": "rate", "key": "express", "blind": True},
]
group_vector("12-key-null-first", "The order takes the key with null first.", {}, ["f"],
             tasks=KEYED)  # fmt: skip
group_vector("13-key-order", "After null, the order is the code point order of the key.",
             {"ben": [rec("f", "correct")]}, ["g"], tasks=KEYED)  # fmt: skip
group_vector("14-task-id-order", "Two blind tasks with the same field and key come in the order "
             "of the task ID.", {}, ["h1"],
             tasks=[{"task": "h2", "field": "rate", "key": None, "blind": True},
                    {"task": "h1", "field": "rate", "key": None, "blind": True}])  # fmt: skip
group_vector("15-no-blind", "A packet with no blind task has the review group only.", {},
             ["a", "d"], tasks=[GROUP_TASKS[0], GROUP_TASKS[3]])  # fmt: skip
group_vector("16-no-review", "A packet with no review task has no review group, so an actor "
             "gets no task after the blind tasks have agree actors.",
             {"ben": [rec("b", "correct")], "cy": [rec("c", "correct")]}, [],
             tasks=[GROUP_TASKS[1], GROUP_TASKS[2]])  # fmt: skip
# A label task of the blind audit (SPEC §4.18) has "label": true. A packet can also have an
# ordinary audit task for the same field and key, and that task exists only for an admitted
# value. So the label task comes first, also when its task ID sorts after the other ID: an
# actor who got the ordinary audit task never gets the label task after it (#766).
LABELLED = [
    {"task": "i1", "field": "items", "key": None, "blind": True},
    {"task": "i2", "field": "items", "key": None, "blind": True, "label": True},
]
group_vector("17-label-first", "The label task comes before the ordinary audit task of the "
             "same field and key, also when its task ID sorts after the other ID.", {},
             ["i2"], tasks=LABELLED)  # fmt: skip
group_vector("18-label-then-audit", "ben answered the label task, so the group is the ordinary "
             "audit task. The actor got the label task first and has no record for it.",
             {"ben": [rec("i2", "not_in_document")]}, ["i1"], tasks=LABELLED)  # fmt: skip
group_vector("19-label-field-order", "The label rank comes after the field: the audit task of "
             "part comes before the label task of rate.", {}, ["j2"],
             tasks=[{"task": "j1", "field": "rate", "key": None, "blind": True, "label": True},
                    {"task": "j2", "field": "part", "key": None, "blind": True}])  # fmt: skip
group_vector("20-label-key-order", "The label rank comes after the key: the audit task with the "
             "key null comes before the label task with the key express.", {}, ["k2"],
             tasks=[{"task": "k1", "field": "rate", "key": "express", "blind": True,
                     "label": True},
                    {"task": "k2", "field": "rate", "key": None, "blind": True}])  # fmt: skip
group_vector("21-label-false", "A task with \"label\": false is an ordinary audit task, as a "
             "task with no label member.", {}, ["m1"],
             tasks=[{"task": "m1", "field": "items", "key": None, "blind": True, "label": False},
                    {"task": "m2", "field": "items", "key": None, "blind": True}])  # fmt: skip


# The check of agree at each start of the review API (SPEC §4.20, #742).
def start_vector(
    name: str,
    description: str,
    recorded_agree: int | None,
    agree: int,
    answer_log: bool,
    expected: dict[str, Any],
    *,
    first_agree: int | None = None,
) -> None:
    vector = {
        "name": f"start-{name}", "kind": "start", "description": description,
        "recorded_agree": recorded_agree, "agree": agree, "answer_log": answer_log,
        "expected": expected,
    }  # fmt: skip
    if first_agree is not None:
        vector["first_agree"] = first_agree
    REVIEW_API.append(vector)


start_vector("01-same", "The same value is permitted with an answer log.",
             2, 2, True, {"agree": 2})  # fmt: skip
start_vector("02-lower", "A lower value replaces the recorded value with an answer log.",
             2, 1, True, {"agree": 1})  # fmt: skip
start_vector("03-higher-with-log", "An answer log stops a start with a higher value.",
             1, 2, True,
             {"agree": 1, "error": "the store has an answer log. Recorded agree is 1. "
              "New agree is 2. Use a new store to increase agree."})  # fmt: skip
start_vector("04-higher-without-log", "A higher value is permitted if there is no answer log.",
             1, 2, False, {"agree": 2})  # fmt: skip
start_vector("05-no-record", "An answer log stops a first start without the option.",
             None, 2, True,
             {"agree": None, "error": "the store has answers and no recorded agree. "
              "Use --first-agree N with the previous value."})  # fmt: skip
start_vector("06-first-agree", "With an answer log, the option records the previous value.",
             None, 1, True, {"agree": 1}, first_agree=1)  # fmt: skip
start_vector("07-no-record-or-log", "With no answer log, the first start records the value.",
             None, 2, False, {"agree": 2})  # fmt: skip
start_vector("08-first-agree-mismatch", "The option must give the policy value.",
             None, 2, True,
             {"agree": None, "error": "--first-agree must equal the policy agree (2)."},
             first_agree=1)  # fmt: skip
start_vector("09-first-agree-with-record", "A recorded value stops a start with the option.",
             2, 2, True,
             {"agree": 2, "error": "--first-agree requires a store with no recorded agree."},
             first_agree=2)  # fmt: skip

# The decisions that the check of a correction leaves out, in addition to the decisions of its
# own slot (SPEC §4.20, #703). For a blind task, they are each other decision of the receipt:
# the decisions of the other blind tasks, of the review tasks, and of no task.
LEFT_OUT_TASKS = [
    {"task": "t", "mode": "audit", "item": "number", "decisions": [0]},
    {"task": "p", "mode": "audit", "item": "number", "decisions": [1]},
    {"task": "r", "mode": "review", "item": "number", "decisions": [2, 3]},
    {"task": "s", "mode": "audit", "item": "closed_set", "decisions": [4]},
]


def left_out_vector(name: str, description: str, task: str, decisions: list[int],
                    tasks: list[dict[str, Any]] | None = None) -> None:  # fmt: skip
    REVIEW_API.append({"name": f"left-out-{name}", "kind": "left-out",
                       "description": description, "count": 6,
                       "tasks": LEFT_OUT_TASKS if tasks is None else tasks, "task": task,
                       "expected": {"decisions": decisions}})  # fmt: skip


# The receipt has 6 decisions. Decision 5 is in no task: the sample did not pick it, or its
# audit task is not written yet.
left_out_vector(
    "01-blind",
    "A correction of the blind task t keeps no other candidate, also not those of r.",
    "t",
    [1, 2, 3, 4, 5],
)
left_out_vector(
    "02-blind-other", "The same holds for p: it keeps no other candidate.", "p", [0, 2, 3, 4, 5]
)
left_out_vector(
    "03-review", "A correction of a review task leaves out no other candidate.", "r", []
)
left_out_vector(
    "04-one-blind",
    "With one blind task and a review task, the check leaves out the candidates of the review "
    "task: a relation can join them to the blind field.",
    "t",
    [1, 2, 3, 4, 5],
    tasks=[LEFT_OUT_TASKS[0], LEFT_OUT_TASKS[2]],
)
left_out_vector(
    "05-no-review-task",
    "Before review tasks writes the review tasks, the check keeps no other candidate.",
    "t",
    [1, 2, 3, 4, 5],
    tasks=[LEFT_OUT_TASKS[0]],
)


# The tasks of the API in one store, in no order. ``task`` is the task ID. ``open`` is false
# for a task that the actor answered or that an answer settles.
API_IDS = {letter: api_task(letter) for letter in "abcdef9"}
API_ENTRIES = [
    {"task": API_IDS["a"], "document": "inv-0002", "field": "total", "key": None, "open": True},
    {"task": API_IDS["f"], "document": "inv-0001", "field": "total", "key": None, "open": True},
    {"task": API_IDS["e"], "document": "inv-0001", "field": "rate", "key": "standard",
     "open": True},
    {"task": API_IDS["d"], "document": "inv-0001", "field": "rate", "key": None, "open": True},
    {"task": API_IDS["c"], "document": "inv-0001", "field": "rate", "key": "express",
     "open": False},
    {"task": API_IDS["b"], "document": "inv-0001", "field": "rate", "key": "express",
     "open": True},
]  # fmt: skip


def page_vector(name: str, description: str, query: str, tasks: str | None = None,
                next_: str | None = None) -> None:  # fmt: skip
    """``query`` is the query string of GET /v1/tasks. ``tasks`` gives one letter for each task of
    the page, in order, and ``next_`` the letter of the cursor. No ``tasks`` is bad_request."""
    expected: dict[str, Any] = {"error": "bad_request"}
    if tasks is not None:
        expected = {"tasks": [API_IDS[t] for t in tasks],
                    "next": None if next_ is None else API_IDS[next_]}  # fmt: skip
    REVIEW_API.append({"name": f"page-{name}", "kind": "page", "description": description,
                       "entries": API_ENTRIES, "query": query, "expected": expected})  # fmt: skip


# The order: document inv-0001 before inv-0002; in inv-0001, rate before total; for rate, the
# null key, then express, then standard. For rate and express, the ID of task b comes before
# the ID of task c. Task c is not open.
# So the open tasks are d, b, e, f, a.
page_vector("01-all", "No query: each open task, in the order of the document, the field, the "
            "key with null first, and the task ID.", "", "dbefa")  # fmt: skip
page_vector("02-first", "A limit of 2 gives two tasks and the cursor of the second.", "limit=2",
            "db", "b")  # fmt: skip
page_vector("03-second", "The cursor of page 1 gives the next two tasks.",
            f"limit=2&cursor={API_IDS['b']}", "ef", "f")  # fmt: skip
page_vector("04-last", "The last page has no cursor.", f"cursor={API_IDS['f']}&limit=2", "a")
page_vector("05-exact", "A page that ends at the last open task has no cursor.", "limit=5",
            "dbefa")  # fmt: skip
page_vector("06-cursor-not-open", "The cursor can be a task that is not open now. The page "
            "starts after its place in the order.", f"cursor={API_IDS['c']}&limit=1", "e",
            "e")  # fmt: skip
page_vector("07-cursor-at-end", "The cursor of the last task gives an empty page.",
            f"cursor={API_IDS['a']}", "")  # fmt: skip
page_vector("08-limit-200", "The largest limit.", "limit=200", "dbefa")
page_vector("bad-limit-zero", "A limit of 0.", "limit=0")
page_vector("bad-limit-201", "A limit of 201.", "limit=201")
page_vector("bad-limit-sign", "A limit with a sign.", "limit=+2")
page_vector("bad-limit-fraction", "A limit with a fraction.", "limit=2.0")
page_vector("bad-limit-empty", "An empty limit.", "limit=")
page_vector("bad-limit-two", "Two limits.", "limit=2&limit=2")
page_vector("bad-member", "A query member that the operation does not have.", "limit=2&page=2")
page_vector("bad-cursor-unknown", "A cursor that is the ID of no task of the API.",
            f"cursor={API_IDS['9']}")  # fmt: skip
page_vector("bad-cursor-task-key", "A task key is not a task ID, so it is no cursor.",
            f"cursor={api_key('b')}")  # fmt: skip
page_vector("bad-cursor-form", "A cursor that is not an ID.", "cursor=2")
page_vector("bad-cursor-escape", "A cursor with a percent escape for its colon.",
            f"cursor=task%3A{'c' * 64}")  # fmt: skip


def answer_vector(name: str, description: str, body: Any, error: str | None = None,
                  blind: bool = False) -> None:  # fmt: skip
    """The form of the body of POST /v1/answers, and the verdicts of a blind task. The vector
    does not check the answer against a task."""
    REVIEW_API.append({"name": f"answer-{name}", "kind": "answer", "description": description,
                       "blind": blind, "body": body,
                       "expected": {"valid": True} if error is None else {"error": error}})  # fmt: skip


API_T = api_task("b")
answer_vector("01-choose", "A choice, by its number in the task.",
              {"task": API_T, "verdict": "choose", "choice": 1})  # fmt: skip
answer_vector("02-confirm", "The smallest body.", {"task": API_T, "verdict": "confirm"})
answer_vector("03-correct", "A correction with each member.",
              {"task": API_T, "verdict": "correct", "choice": None,
               "span": {"start": 18120, "end": 18125}, "value": "4200000",
               "parts": [{"role": "scale", "start": 17002, "end": 17025}],
               "codes_kept": ["SCALE_WORD"], "parts_seen": True, "statements": None,
               "reason_seen": True, "keys": 3, "ms": 8400})  # fmt: skip
answer_vector("04-wrong", "The verdict wrong.", {"task": API_T, "verdict": "wrong"})
answer_vector("05-limits", "The largest keys and ms.",
              {"task": API_T, "verdict": "unsure", "keys": 2**31 - 1, "ms": 2**31 - 1})  # fmt: skip
answer_vector("06-blind-correct", "A blind task takes a correction.",
              {"task": API_T, "verdict": "correct", "span": {"start": 18240, "end": 18243}},
              blind=True)  # fmt: skip
answer_vector("09-blind-option", "A blind task of a closed set names one option with correct: "
              "the value is the option, and the span is the text that gives it (#696).",
              {"task": API_T, "verdict": "correct", "span": {"start": 280, "end": 298},
               "value": "quarterly"}, blind=True)  # fmt: skip
answer_vector("10-failure", "A correction with its cause (#881).",
              {"task": API_T, "verdict": "correct", "span": {"start": 18120, "end": 18125},
               "failure": "character"})  # fmt: skip
answer_vector("11-failure-null", "A cause that is null is the same as no cause.",
              {"task": API_T, "verdict": "confirm", "failure": None})  # fmt: skip
answer_vector("bad-failure", "A cause that is not in the list.",
              {"task": API_T, "verdict": "not_in_document", "failure": "typo"},
              "bad_request")  # fmt: skip
answer_vector("bad-failure-list", "A cause that is a list.",
              {"task": API_T, "verdict": "not_in_document", "failure": ["character"]},
              "bad_request")  # fmt: skip
for _verdict in ("confirm", "unsure"):
    answer_vector(f"bad-{_verdict}-failure",
                  f"A cause with {_verdict}, which does not change the value.",
                  {"task": API_T, "verdict": _verdict, "failure": "extractor"},
                  "bad_answer")  # fmt: skip
answer_vector("bad-blind-failure", "A blind task takes no cause: the actor did not get a value.",
              {"task": API_T, "verdict": "not_in_document", "failure": "hidden_text"},
              "bad_answer", blind=True)  # fmt: skip
answer_vector("bad-task-key", "A task key is not a task ID.",
              {"task": api_key("b"), "verdict": "unsure"}, "bad_request")  # fmt: skip
answer_vector("bad-task-short", "A task ID with 63 hex digits.",
              {"task": "task:" + "b" * 63, "verdict": "unsure"}, "bad_request")  # fmt: skip
answer_vector("bad-blind-choice", "A blind task shows no choice, so it takes no number of one.",
              {"task": API_T, "verdict": "unsure", "choice": 1}, "bad_answer",
              blind=True)  # fmt: skip
answer_vector("07-blind-not-in-document", "A blind task takes not_in_document.",
              {"task": API_T, "verdict": "not_in_document"}, blind=True)  # fmt: skip
answer_vector("08-blind-unsure", "A blind task takes unsure.",
              {"task": API_T, "verdict": "unsure"}, blind=True)  # fmt: skip
for _verdict in ("confirm", "choose", "adjust_span", "wrong"):
    answer_vector(f"bad-blind-{_verdict.replace('_', '-')}",
                  f"A blind task does not take {_verdict}: the actor did not get a value.",
                  {"task": API_T, "verdict": _verdict}, "bad_answer", blind=True)  # fmt: skip
answer_vector("bad-correct-no-span", "A correction with no span.",
              {"task": API_T, "verdict": "correct", "value": "4200000"}, "bad_answer")  # fmt: skip
answer_vector("bad-confirm-span", "A span in an answer that is not a correction.",
              {"task": API_T, "verdict": "confirm", "span": {"start": 1, "end": 5}},
              "bad_answer")  # fmt: skip
answer_vector("bad-choose-codes", "A kept code in an answer that is not a correction.",
              {"task": API_T, "verdict": "choose", "choice": 1, "codes_kept": ["SCALE_WORD"]},
              "bad_answer")  # fmt: skip
answer_vector("bad-parts-null", "parts that is null.",
              {"task": API_T, "verdict": "correct", "span": {"start": 1, "end": 5},
               "parts": None}, "bad_request")  # fmt: skip
answer_vector("bad-array", "A body that is not an object.", [API_T, "confirm"], "bad_request")
answer_vector("bad-no-task", "A body with no task.", {"verdict": "confirm"}, "bad_request")
answer_vector("bad-task", "A task that is not a key.", {"task": "b", "verdict": "confirm"},
              "bad_request")  # fmt: skip
answer_vector("bad-no-verdict", "A body with no verdict.", {"task": API_T}, "bad_request")
answer_vector("bad-verdict", "A verdict that is not an answer verdict.",
              {"task": API_T, "verdict": "approve"}, "bad_request")  # fmt: skip
answer_vector("bad-reviewer", "A body cannot name the reviewer: the actor comes from the claim.",
              {"task": API_T, "verdict": "confirm", "reviewer": "lead"}, "bad_request")  # fmt: skip
answer_vector("bad-candidate", "A body cannot give a candidate: the service makes it from the "
              "span.", {"task": API_T, "verdict": "correct",
                        "candidate": {"field": "total", "value": "1", "proposer": "person:lead"}},
              "bad_request")  # fmt: skip
answer_vector("bad-time", "A body cannot give the time.",
              {"task": API_T, "verdict": "confirm", "time": "2026-11-19T12:00:00Z"},
              "bad_request")  # fmt: skip
answer_vector("bad-field-keys", "field_keys is for a calibrate label task, which is not a task "
              "of the API.", {"task": API_T, "verdict": "confirm", "field_keys": []},
              "bad_request")  # fmt: skip
answer_vector("bad-choice", "A choice that is a string.",
              {"task": API_T, "verdict": "choose", "choice": "1"}, "bad_request")  # fmt: skip
answer_vector("bad-choice-boolean", "A choice that is a boolean.",
              {"task": API_T, "verdict": "choose", "choice": True}, "bad_request")  # fmt: skip
answer_vector("bad-choice-zero", "A choice of 0: the numbers start at 1.",
              {"task": API_T, "verdict": "choose", "choice": 0}, "bad_request")  # fmt: skip
answer_vector("bad-decision", "An index of the receipt in place of the number of a choice: "
              "decision is not a member of an answer of the API.",
              {"task": API_T, "verdict": "choose", "decision": 3}, "bad_request")  # fmt: skip
answer_vector("bad-span-list", "A span that is a list.",
              {"task": API_T, "verdict": "correct", "span": [1, 5]}, "bad_request")  # fmt: skip
answer_vector("bad-span-member", "A span with a member other than start and end.",
              {"task": API_T, "verdict": "correct", "span": {"start": 1, "end": 5, "ref": "r"}},
              "bad_request")  # fmt: skip
answer_vector("bad-span-string", "A span with a start that is a string.",
              {"task": API_T, "verdict": "correct", "span": {"start": "1", "end": 5}},
              "bad_request")  # fmt: skip
answer_vector("bad-span-empty", "A span with no byte.",
              {"task": API_T, "verdict": "correct", "span": {"start": 5, "end": 5}},
              "bad_request")  # fmt: skip
answer_vector("bad-span-negative", "A span that starts before 0.",
              {"task": API_T, "verdict": "correct", "span": {"start": -1, "end": 5}},
              "bad_request")  # fmt: skip
answer_vector("bad-value", "A value that is a number.",
              {"task": API_T, "verdict": "correct", "span": {"start": 1, "end": 5}, "value": 42},
              "bad_request")  # fmt: skip
answer_vector("bad-value-long", "A value of 1001 characters.",
              {"task": API_T, "verdict": "correct", "span": {"start": 1, "end": 5},
               "value": "7" * 1001}, "bad_request")  # fmt: skip
answer_vector("bad-parts-nine", "Nine parts.",
              {"task": API_T, "verdict": "correct", "span": {"start": 1, "end": 5},
               "parts": [{"role": "scale", "start": 7, "end": 9}] * 9}, "bad_request")  # fmt: skip
answer_vector("bad-parts-role", "A part with the role amount.",
              {"task": API_T, "verdict": "correct", "span": {"start": 1, "end": 5},
               "parts": [{"role": "amount", "start": 7, "end": 9}]}, "bad_request")  # fmt: skip
answer_vector("bad-parts-member", "A part with no end.",
              {"task": API_T, "verdict": "correct", "span": {"start": 1, "end": 5},
               "parts": [{"role": "scale", "start": 7}]}, "bad_request")  # fmt: skip
answer_vector("bad-codes-kept", "codes_kept with a number.",
              {"task": API_T, "verdict": "correct", "span": {"start": 1, "end": 5},
               "codes_kept": [7]}, "bad_request")  # fmt: skip
answer_vector("bad-parts-seen", "parts_seen that is a string.",
              {"task": API_T, "verdict": "correct", "span": {"start": 1, "end": 5},
               "parts_seen": "yes"}, "bad_request")  # fmt: skip
answer_vector("bad-reason-seen", "reason_seen that is a number.",
              {"task": API_T, "verdict": "confirm", "reason_seen": 0}, "bad_request")  # fmt: skip
answer_vector("bad-keys", "keys of 2^31.", {"task": API_T, "verdict": "confirm", "keys": 2**31},
              "bad_request")  # fmt: skip
answer_vector("bad-ms", "ms below 0.", {"task": API_T, "verdict": "confirm", "ms": -1},
              "bad_request")  # fmt: skip
answer_vector("bad-statements", "statements that is an object.",
              {"task": API_T, "verdict": "confirm", "statements": {}}, "bad_request")  # fmt: skip


def request_vector(name: str, description: str, method: str, path: str, status: int,
                   error: str | None, *, host: str = "127.0.0.1:{port}", claim: bool = True,
                   headers: dict[str, str] | None = None, body: str | None = None,
                   response: dict[str, Any] | None = None) -> None:  # fmt: skip
    """One request to a service with the static token of the token vectors, the reviewer ana and
    an empty store. A runner puts the port of the service in place of ``{port}``. ``claim``
    false sends no Authorization header. A body goes with its Content-Length unless ``headers``
    gives one."""
    sent = {"Host": host}
    if claim:
        sent["Authorization"] = "Bearer " + STATIC_TOKEN
    sent.update(headers or {})
    expected: dict[str, Any] = {"status": status}
    if error is not None:
        expected["error"] = error
    if response is not None:
        expected["body"] = response
    REVIEW_API.append({"name": f"request-{name}", "kind": "request", "description": description,
                       "method": method, "path": path, "headers": sent, "body": body,
                       "expected": expected})  # fmt: skip


JSON_TYPE = {"Content-Type": "application/json"}
API_T0 = api_task("0")
request_vector("01-list", "The list of an empty store.", "GET", "/v1/tasks", 200, None,
               response={"api": "groundgate-review/1", "actor": "ana", "tasks": [],
                         "next": None})  # fmt: skip
request_vector("host-name", "A Host that is a name.", "GET", "/v1/tasks", 421, "wrong_host",
               host="localhost:{port}")  # fmt: skip
request_vector("host-no-port", "A Host with no port.", "GET", "/v1/tasks", 421, "wrong_host",
               host="127.0.0.1")  # fmt: skip
request_vector("host-first", "The Host check comes before the claim check.", "GET", "/v1/tasks",
               421, "wrong_host", host="evil.example.test", claim=False)  # fmt: skip
request_vector("no-claim", "A request with no claim.", "GET", "/v1/tasks", 401, "no_claim",
               claim=False)  # fmt: skip
request_vector("no-claim-path", "The claim check comes before the path check: a request with no "
               "claim gets no word on a path.", "GET", "/v2/tasks", 401, "no_claim",
               claim=False)  # fmt: skip
request_vector("no-claim-post", "A POST with no claim.", "POST", "/v1/answers", 401, "no_claim",
               claim=False, headers=JSON_TYPE, body="{}")  # fmt: skip
request_vector("bad-claim", "Another token.", "GET", "/v1/tasks", 401, "bad_claim",
               headers={"Authorization": "Bearer " + "0" * len(STATIC_TOKEN)})  # fmt: skip
request_vector("path-version", "A path of another version.", "GET", "/v2/tasks", 404,
               "not_found")  # fmt: skip
request_vector("path-root", "The root path.", "GET", "/", 404, "not_found")
request_vector("path-slash", "The list path with a slash at its end.", "GET", "/v1/tasks/", 404,
               "not_found")  # fmt: skip
request_vector("path-short-id", "A task path with a short ID.", "GET", "/v1/tasks/task:abc",
               404, "not_found")  # fmt: skip
request_vector("path-escape", "A task path with a percent escape for the colon of its ID.",
               "GET", f"/v1/tasks/task%3A{'0' * 64}", 404, "not_found")  # fmt: skip
request_vector("task-unknown", "An ID that names no task of the store.", "GET",
               f"/v1/tasks/{API_T0}", 404, "not_found")  # fmt: skip
request_vector("path-task-key", "A task path with a task key: a task key is not a task ID.",
               "GET", f"/v1/tasks/{api_key('0')}", 404, "not_found")  # fmt: skip
request_vector("document-task-key", "A document path with a task key.", "GET",
               f"/v1/tasks/{api_key('0')}/document", 404, "not_found")  # fmt: skip
request_vector("query-cursor-task-key", "A cursor that is a task key.", "GET",
               f"/v1/tasks?cursor={api_key('0')}", 400, "bad_request")  # fmt: skip
request_vector("answer-task-key", "An answer with a task key in place of a task ID.", "POST",
               "/v1/answers", 400, "bad_request", headers={"Content-Type": "application/json"},
               body=json.dumps({"task": api_key("0"), "verdict": "unsure"}))  # fmt: skip
request_vector("document-unknown", "The document of a key that names no task.", "GET",
               f"/v1/tasks/{API_T0}/document", 404, "not_found")  # fmt: skip
request_vector("method-put", "PUT on the list.", "PUT", "/v1/tasks", 405,
               "method_not_allowed", headers=JSON_TYPE, body="{}")  # fmt: skip
request_vector("method-post-list", "POST on the list.", "POST", "/v1/tasks", 405,
               "method_not_allowed", headers=JSON_TYPE, body="{}")  # fmt: skip
request_vector("method-delete-task", "DELETE on a task.", "DELETE", f"/v1/tasks/{API_T0}", 405,
               "method_not_allowed")  # fmt: skip
request_vector("method-get-answers", "GET on the answers.", "GET", "/v1/answers", 405,
               "method_not_allowed")  # fmt: skip
request_vector("method-options", "OPTIONS with no claim, as a browser sends before a request "
               "from another site.", "OPTIONS", "/v1/answers", 401, "no_claim", claim=False)  # fmt: skip
request_vector("query-limit", "A limit of 0.", "GET", "/v1/tasks?limit=0", 400, "bad_request")
request_vector("query-member", "A query member that the list does not have.", "GET",
               "/v1/tasks?page=2", 400, "bad_request")  # fmt: skip
request_vector("query-cursor", "A cursor that names no task.", "GET",
               f"/v1/tasks?cursor={API_T0}", 400, "bad_request")  # fmt: skip
request_vector("query-task", "A query on a task path.", "GET", f"/v1/tasks/{API_T0}?full=1",
               400, "bad_request")  # fmt: skip
request_vector("media-type", "A POST body that is not application/json.", "POST", "/v1/answers",
               415, "unsupported_media_type", headers={"Content-Type": "text/plain"},
               body="{}")  # fmt: skip
request_vector("media-type-none", "A POST with no Content-Type.", "POST", "/v1/answers", 415,
               "unsupported_media_type", body="{}")  # fmt: skip
request_vector("length-none", "A POST with no Content-Length.", "POST", "/v1/answers", 411,
               "length_required", headers=JSON_TYPE)  # fmt: skip
request_vector("length-sign", "A Content-Length with a sign.", "POST", "/v1/answers", 411,
               "length_required", headers={**JSON_TYPE, "Content-Length": "+2"}, body="{}")  # fmt: skip
request_vector("too-large", "A Content-Length of 65537.", "POST", "/v1/answers", 413,
               "body_too_large", headers={**JSON_TYPE, "Content-Length": "65537"})  # fmt: skip
request_vector("not-json", "A body that is not JSON.", "POST", "/v1/answers", 400, "bad_request",
               headers=JSON_TYPE, body="{")  # fmt: skip
request_vector("not-object", "A body that is a JSON array.", "POST", "/v1/answers", 400,
               "bad_request", headers=JSON_TYPE, body="[]")  # fmt: skip
request_vector("answer-member", "An answer with a member that the operation does not have.",
               "POST", "/v1/answers", 400, "bad_request", headers=JSON_TYPE,
               body=json.dumps({"task": API_T0, "verdict": "confirm", "reviewer": "lead"}))  # fmt: skip
request_vector("answer-unknown-task", "An answer to an ID that names no task.", "POST",
               "/v1/answers", 404, "not_found", headers=JSON_TYPE,
               body=json.dumps({"task": API_T0, "verdict": "confirm"}))  # fmt: skip

REVIEW_API.append({
    "name": "errors-01-status", "kind": "errors",
    "description": "The HTTP status of each error code of version 1.",
    "expected": {
        "wrong_host": 421, "no_claim": 401, "bad_claim": 401, "unknown_issuer": 401,
        "expired_claim": 401, "not_found": 404, "not_assigned": 403, "method_not_allowed": 405,
        "bad_request": 400,
        "unsupported_media_type": 415, "length_required": 411, "body_too_large": 413,
        "bad_answer": 400, "correction_rejected": 409, "codes_not_kept": 409,
        "parts_disagree": 409, "log_refused": 409, "server_error": 500,
    },
})  # fmt: skip

# ------------------------------------------------------------- receipts (SPEC §5, #717)
# A receipt vector is a packet with its full receipt. Each member of the expected receipt is
# written by hand from SPEC §5: each decision with its spans, the schema and the policy after
# defaults, and the lists in receipt order. This script only adds the digests of SPEC §6 with
# hashlib, and sorts the decisions and the judgments by `candidate_sha256`. The data is ASCII
# with integers and short decimals, so sorted json.dumps is JCS here. `main` stops on other
# data.

RECEIPTS: list[dict[str, Any]] = []
FINANCE_SHA = "sha256:822c91124cbd23f29e683873975d4f3f85f2207dbbb02ca3664f0ef74848162b"  # §4.8


def after(**members: Any) -> dict[str, Any]:
    """A field after the defaults of SPEC §2.3, with the members that ``members`` gives."""
    return {"aliases": None, "columns": None, "comparator": "eq", "keys": None, "markers": None,
            "maximum": None, "minimum": None, "multiple": False, "required": False,
            "type": "number", "unit": None, **members}  # fmt: skip


def decided(cid: Any, field: str | None, outcome: str, codes: list[str], value: str | None,
            unit: str | None, source: str | None, span: tuple[int, int] | None,
            **members: Any) -> dict[str, Any]:  # fmt: skip
    """One decision of a receipt (SPEC §5), written by hand. ``span`` is the evidence span.
    ``members`` replaces a member, or adds an optional member after `packs`. `main` adds
    `candidate_sha256`."""
    return {"candidate_id": cid, "field": field, "key": None, "proposer": None,
            "outcome": outcome, "codes": codes, "value": value, "unit": unit, "source": source,
            "ref": None, "url": None,
            "evidence": None if span is None else {"start": span[0], "end": span[1]},
            "parts": [], "missing": [], "packs": [], **members}  # fmt: skip


def part(role: str, start: int, end: int, passed: bool = True) -> dict[str, Any]:
    return {"role": role, "start": start, "end": end, "passed": passed}


def receipt_vector(name: str, description: str, packet: dict[str, Any],
                   decisions: list[dict[str, Any]], summary: tuple[int, int, int],
                   schema_after: dict[str, Any] | None = None,
                   policy_after: dict[str, Any] = PROFILE_POLICY, **members: Any) -> None:  # fmt: skip
    """``packet`` holds the inputs: `document`, `candidates` and each optional input.
    ``decisions`` is in candidate order. ``members`` gives the other receipt members that are
    not empty: `references` as (id, source) or (id, source, set), in receipt order, `packs`,
    `judgments` as (candidate id, question, answer, p), `coverage`, `profile`, `pin`,
    `completeness`, `relations`, `records` and `checks`."""
    RECEIPTS.append({"name": name, "description": description, "packet": packet,
                     "decisions": decisions, "summary": summary, "schema_after": schema_after,
                     "policy_after": policy_after, "members": members})  # fmt: skip


def receipt_of(r: dict[str, Any]) -> dict[str, Any]:
    """The vector file of one receipt vector: the packet with offsets, and the receipt."""
    packet, given = dict(r["packet"]), r["members"]
    doc = packet["document"]
    texts = {ref["id"]: ref["text"] for ref in packet.get("references", [])}
    packet["candidates"] = [
        {k: resolve(doc, val, texts) if k == "evidence" else val for k, val in cand.items()}
        if isinstance(cand, dict)
        else cand
        for cand in packet["candidates"]
    ]
    for key in ("doubt", "outline"):
        if key in packet:
            packet[key] = resolve(doc, packet[key])
    shas = [spec_digest("candidate", cand) for cand in packet["candidates"]]
    ids = [cand.get("id") if isinstance(cand, dict) else None for cand in packet["candidates"]]
    decisions = []
    for i, (d, sha) in enumerate(zip(r["decisions"], shas, strict=True)):
        first, *rest = d.items()
        decisions.append((sha, i, dict([first, ("candidate_sha256", sha), *rest])))
    judgments = []
    for cid, question, answer, p in given.get("judgments", []):
        position = ids.index(cid)
        line = {"candidate_sha256": shas[position], "question": question}
        if question == "key":
            line["answer"] = answer
        judgments.append((shas[position], position, question, {**line, "p": p}))
    doubt = packet.get("doubt")
    receipt: dict[str, Any] = {
        "groundgate": "1.0",
        "document": {"id": packet.get("document_id"),
                     "sha256": spec_digest("document", {"text": doc}),
                     "source": packet.get("document_source"),
                     "doubt_sha256": spec_digest("doubt", {"doubt": doubt}) if doubt else None},
        "references": [
            {"id": rid, "sha256": spec_digest("reference", {"text": texts[rid]}),
             "source": source, **({"set": at[0]} if at else {})}
            for rid, source, *at in given.get("references", [])
        ],
        "packs": given.get("packs", []),
    }  # fmt: skip
    for key in ("profile", "pin"):
        if key in given:
            receipt[key] = given[key]
    if "places" in packet:
        receipt["places_sha256"] = spec_digest("places", {"places": packet["places"]})
    if "completeness" in given:
        receipt["completeness"] = given["completeness"]
    if "outline" in packet:
        receipt["outline_sha256"] = spec_digest("outline", {"outline": packet["outline"]})
    receipt["schema_sha256"] = spec_digest("schema", r["schema_after"])
    receipt["policy_sha256"] = spec_digest("policy", r["policy_after"])
    receipt["decisions"] = [d for _, _, d in sorted(decisions, key=lambda x: x[:2])]
    receipt["coverage"] = given.get("coverage", [])
    receipt["judgments"] = [line for *_, line in sorted(judgments, key=lambda x: x[:3])]
    for key in ("relations", "records", "checks"):
        if key in given:
            receipt[key] = given[key]
    admitted, review, rejected = r["summary"]
    receipt["summary"] = {"admitted": admitted, "needs_verification": review,
                          "rejected": rejected}  # fmt: skip
    receipt["receipt_sha256"] = spec_digest("receipt", receipt)
    out = {"name": r["name"], "description": r["description"], **packet,
           "expected": {"receipt": receipt}}  # fmt: skip
    text = json.dumps(out, ensure_ascii=False)
    if not text.isascii() or any(isinstance(x, float) and x == int(x) for x in _numbers(out)):
        raise SystemExit(f"{r['name']}: sorted json.dumps is not JCS for this data")
    return out


def _numbers(obj: Any) -> list[Any]:
    if isinstance(obj, dict):
        return [x for v in obj.values() for x in _numbers(v)]
    if isinstance(obj, list):
        return [x for v in obj for x in _numbers(v)]
    return [obj] if isinstance(obj, (int, float)) and not isinstance(obj, bool) else []


FEE_LINE = "Fee\t$90\n"
receipt_vector(
    "receipt-01-required-members",
    "The smallest receipt: a packet with no optional input. The receipt has only the required "
    "members, and its decision has only the required members.",
    {"document": FEE_LINE, "schema": {"fields": {"fee": USD}}, "policy": None,
     "candidates": [{"id": "c1", "field": "fee", "value": 90, "unit": "USD",
                     "evidence": {"start": 4, "end": 7, "text": "$90"}}]},
    [decided("c1", "fee", "admitted", [], "90", "USD", "document", (4, 7))],
    (1, 0, 0),
    {"fields": {"fee": after(type="integer", unit="USD")}, "units": {}},
)  # fmt: skip

OUTCOMES = "Revenue was 5,200 in 2025.\nFee\t$90\n"
receipt_vector(
    "receipt-02-outcomes",
    "The three outcomes in one receipt, with a document id and a document source. The decision "
    "in review has `missing` and `evidence_units`, the admitted decision has a part and a "
    "proposer, and the rejected decision keeps its cited span. A required field with no "
    "candidate gives a coverage finding.",
    {"document": OUTCOMES, "document_id": "report-7",
     "document_source": "https://example.org/report",
     "schema": {"fields": {"revenue": {"unit": "USD", "aliases": ["Revenue"]},
                           "fee": {**USD, "aliases": ["Fee"]},
                           "tax": {**USD, "required": True}}},
     "policy": None,
     "candidates": [
         {"id": "o1", "field": "revenue", "value": "5200", "unit": "USD",
          "evidence": [{"start": 12, "end": 17, "text": "5,200"}]},
         {"id": "o2", "field": "fee", "value": 90, "unit": "USD", "proposer": "model-a",
          "evidence": [q("$90"), q("Fee", role="field")]},
         {"id": "o3", "field": "fee", "value": 95, "unit": "USD",
          "evidence": [{"start": 31, "end": 34, "text": "$90"}]}]},
    [decided("o1", "revenue", "needs_verification", ["PART_MISSING"], "5200", "USD", "document",
             (12, 17), missing=["unit"],
             evidence_units={"token": {"start": 12, "end": 17}, "next": [], "per": False,
                             "headers": [], "statements": [], "currency": []}),
     decided("o2", "fee", "admitted", [], "90", "USD", "document", (31, 34),
             proposer="model-a", parts=[part("field", 27, 30)]),
     decided("o3", "fee", "rejected", ["VALUE_NOT_IN_EVIDENCE"], "95", "USD", "document",
             (31, 34))],
    (1, 1, 1),
    {"fields": {"revenue": after(unit="USD", aliases=["Revenue"]),
                "fee": after(type="integer", unit="USD", aliases=["Fee"]),
                "tax": after(type="integer", unit="USD", required=True)}, "units": {}},
    coverage=[{"field": "tax", "code": "REQUIRED_FIELD_MISSING"}],
)  # fmt: skip

receipt_vector(
    "receipt-03-evidence-units-cut",
    "A header form that is longer than the limit is cut, and its entry in `evidence_units` has "
    "the member `cut`. The scale item is a part.",
    {"document": "\tABCDEFGHIJKLMNOPQRST$m\nRevenue\t5,200\n",
     "schema": {"fields": {"usd": {"unit": "USD", "aliases": ["Revenue"]}}}, "policy": None,
     "candidates": [{"id": "w15", "field": "usd", "value": "5200000000", "unit": "USD",
                     "evidence": [{"start": 32, "end": 37, "text": "5,200"},
                                  {"role": "scale", "text": "$m"}]}]},
    [decided("w15", "usd", "needs_verification", ["PART_MISSING", "VALUE_DERIVED"],
             "5200000000", "USD", "document", (32, 37), parts=[part("scale", 21, 23)],
             missing=["unit"],
             evidence_units={"token": {"start": 32, "end": 37}, "next": [], "per": False,
                             "headers": [{"form": "KLMNOPQRST$", "allows": [], "cut": True}],
                             "statements": [], "currency": []})],
    (0, 1, 0),
    {"fields": {"usd": after(unit="USD", aliases=["Revenue"])}, "units": {}},
)  # fmt: skip

NOTICE = "Notice: the late fee is $25.\n"
receipt_vector(
    "receipt-04-sources",
    "The four sources of a decision: the document, a reference with `ref`, an external item "
    "with `url`, and knowledge. The receipt lists the references by id and the built-in pack "
    "`finance`. Only the decision whose candidate holds a word of the pack names the pack.",
    {"document": "Annual fee: $90\n",
     "schema": {"packs": [{"id": "finance", "version": "1.0.0"}],
                "fields": {"fee": USD, "late_fee": USD, "deposit": USD, "net_income": USD}},
     "policy": {"sources": {"external": {"allow": ["https://example.org/"]}}},
     "references": [{"id": "notice", "text": NOTICE, "source": "https://example.org/notice"},
                    {"id": "annex", "text": "Annex: none.\n"}],
     "candidates": [
         {"id": "s1", "field": "fee", "value": 90, "unit": "USD",
          "evidence": [{"start": 12, "end": 15, "text": "$90"}]},
         {"id": "s2", "field": "late_fee", "value": 25, "unit": "USD",
          "evidence": [{"source": "reference", "ref": "notice", "start": 24, "end": 27,
                        "text": "$25"}]},
         {"id": "s3", "field": "deposit", "value": 500, "unit": "USD",
          "evidence": [{"source": "external", "url": "https://example.org/terms",
                        "retrieved": "2026-11-01", "text": "The deposit is $500."}]},
         {"id": "s4", "field": "net_income", "value": "-71000", "unit": "USD",
          "evidence": [{"source": "knowledge",
                        "text": "The net loss was $71,000 in 2024."}]}]},
    [decided("s1", "fee", "admitted", [], "90", "USD", "document", (12, 15)),
     decided("s2", "late_fee", "admitted", [], "25", "USD", "reference", (24, 27),
             ref="notice"),
     decided("s3", "deposit", "admitted", ["ADMITTED_BY_POLICY"], "500", "USD", "external",
             None, url="https://example.org/terms"),
     decided("s4", "net_income", "needs_verification", ["EVIDENCE_STATED"], "-71000", "USD",
             "knowledge", None, packs=["finance"])],
    (3, 1, 0),
    {"fields": {name: after(type="integer", unit="USD")
                for name in ("fee", "late_fee", "deposit", "net_income")},
     "units": {}, "packs": [{"id": "finance", "version": "1.0.0", "sha256": FINANCE_SHA}]},
    {**PROFILE_POLICY, "sources": {"external": {"allow": ["https://example.org/"],
                                                "other": "review"},
                                   "knowledge": "review"}},
    references=[("annex", None), ("notice", "https://example.org/notice")],
    packs=[{"id": "finance", "type": "vocabulary", "version": "1.0.0", "sha256": FINANCE_SHA}],
)  # fmt: skip

DOSES = (
    "2 DOSAGE AND ADMINISTRATION\nTake 20 mg tablets with water.\n\n"
    "2.1 Hypertension\nThe recommended starting dose is 10 mg once daily. "
    "The maximum dose is 40 mg daily.\n\n"
    "2.2 Heart Failure\nThe recommended starting dose is 5 mg once daily, taken with diuretics.\n\n"
    "2.3 Acute Myocardial Infarction\nGive 5 mg within 24 hours. "
    "In patients who also have heart failure, start at 2.5 mg."
)
DOSE_JUDGE = {"id": "jev", "digest": "jev-1.13.0", "clear": {"KEY_NOT_AT_VALUE": 0.9},
              "doubt": {"field_match": 0.2}}  # fmt: skip
receipt_vector(
    "receipt-05-keys-judgments-doubt",
    "Keyed fields with recorded judgments and a doubt list. Each decision has its `key`, and "
    "`key` stays in `missing` after a judgment clears the flag. The receipt lists each "
    "judgment that applied, with `answer` only for the question `key`, and the digest of the "
    "doubt list.",
    {"document": DOSES,
     "schema": {"fields": {"max_dose": KEYED_MG, "adjusted_dose": KEYED_MG}},
     "policy": {"judge": DOSE_JUDGE},
     "doubt": [q("water", 1, NO_TEXT, confidence=0.3)],
     "candidates": [
         {"id": "b1", "field": "adjusted_dose", "value": "2.5", "unit": "mg",
          "key": "acute myocardial infarction",
          "evidence": {"start": 362, "end": 368, "text": "2.5 mg"}},
         {"id": "b2", "field": "max_dose", "value": "40", "unit": "mg", "key": "heart failure",
          "evidence": {"start": 148, "end": 153, "text": "40 mg"}}],
     "judgments": [j("b1", "key", 0.99, "acute myocardial infarction"),
                   j("b1", "field_match", 0.1),
                   j("b2", "field_match", 0.5),
                   j("b2", "key", 0.99, "heart failure")]},
    [decided("b1", "adjusted_dose", "needs_verification", ["MODEL_DOUBT", "MODEL_CLEARED"],
             "2.5", "mg", "document", (362, 368), key="acute myocardial infarction",
             missing=["key"]),
     decided("b2", "max_dose", "admitted", ["MODEL_CLEARED"], "40", "mg", "document",
             (148, 153), key="heart failure", missing=["key"])],
    (1, 1, 0),
    {"fields": {"max_dose": after(unit="mg", keys=CONDITIONS),
                "adjusted_dose": after(unit="mg", keys=CONDITIONS)}, "units": {}},
    {**PROFILE_POLICY, "judge": DOSE_JUDGE},
    judgments=[("b1", "key", "acute myocardial infarction", 0.99),
               ("b1", "field_match", None, 0.1),
               ("b2", "field_match", None, 0.5),
               ("b2", "key", "heart failure", 0.99)],
)  # fmt: skip

FETCHED_BODY = {"groundgate_pin": 1, "source_sha256": SOURCE_A, "url": STANDARD_URL,
                "retrieved": "2026-11-09", "edition": "2024 revision 2", "origin": "fetched",
                "label": None}  # fmt: skip
receipt_vector(
    "receipt-06-profile-pin",
    "A packet with a profile and a source pin. The receipt has the members `profile` and "
    "`pin`, each with its digest. The profile gives the schema and the policy.",
    {"document": FEE_LINE, "profile": profile(), "pin": FETCHED,
     "candidates": [{"id": "p1", "field": "fee", "value": 90, "unit": "USD",
                     "evidence": [q("$90"), q("Fee", role="field")]}]},
    [decided("p1", "fee", "admitted", [], "90", "USD", "document", (4, 7),
             parts=[part("field", 0, 3)])],
    (1, 0, 0),
    {"fields": {"fee": PROFILE_FIELD}, "units": {}},
    profile={"id": "fees-test", "version": "1.0.0",
             "sha256": _sha("groundgate-profile/1:", profile_body())},
    pin={"source_sha256": SOURCE_A, "url": STANDARD_URL, "retrieved": "2026-11-09",
         "edition": "2024 revision 2", "origin": "fetched", "label": None,
         "sha256": _sha("groundgate-pin/1:", FETCHED_BODY)},
)  # fmt: skip

FLAT = (
    "1 Scope\nThis lease covers one flat.\n\n"
    "2 Rent\nThe rent is $900.\nThe tenant pays on day 1.\n\n"
    "3 Term\nThe term is 12 months.\n"
)
FLAT_1 = "1 Scope\nThis lease covers one flat."
FLAT_2 = "2 Rent\nThe rent is $900.\nThe tenant pays on day 1."
receipt_vector(
    "receipt-07-places-completeness-outline",
    "A packet with places, a completeness and an outline. The receipt has `places_sha256`, "
    "`completeness` and `outline_sha256`. Each decision of the passage field has "
    "`passage_sha256` and then `locator`. The locator is null for the section that has no word "
    "in the places.",
    {"document": FLAT,
     "schema": {"fields": {"section": {"type": "passage", "multiple": True}}}, "policy": None,
     "completeness": {"status": "complete", "missing": []},
     "outline": [q("1 Scope", 1, NO_TEXT, level=1), q("2 Rent", 1, NO_TEXT, level=1),
                 q("3 Term", 1, NO_TEXT, level=1)],
     "places": [[39, 43, 1, 8000, 11000, 10600, 12200], [56, 61, 1, 15000, 12400, 18200, 13600],
                [66, 72, 3, 9500, 7200, 13000, 8400], [91, 95, 3, 8000, 9800, 10900, 11000],
                [111, 118, 3, 17500, 11200, 21800, 12400]],
     "candidates": [{"id": "p1", "field": "section", "value": "2",
                     "evidence": [q(FLAT_2, 1, NO_TEXT)]},
                    {"id": "p2", "field": "section", "value": "1",
                     "evidence": [q(FLAT_1, 1, NO_TEXT)]}]},
    [decided("p1", "section", "admitted", [], "2", None, "document", (37, 87),
             passage_sha256=spec_digest("passage", {"text": FLAT_2}),
             locator={"page": 1, "box": [8000, 11000, 18200, 13600]}),
     decided("p2", "section", "admitted", [], "1", None, "document", (0, 35),
             passage_sha256=spec_digest("passage", {"text": FLAT_1}), locator=None)],
    (2, 0, 0),
    # A passage field gives only four members, and the schema with defaults holds each default
    # member (SPEC §2.3, §4.17).
    {"fields": {"section": after(type="passage", multiple=True)}, "units": {}},
    completeness={"status": "complete", "missing": []},
)  # fmt: skip

receipt_vector(
    "receipt-08-relations",
    "A schema with a relation. The receipt has the member `relations`, with the difference and "
    "the allowance as canonical decimals. The allowance is half of the place of each of the "
    "three values.",
    {"document": "Total: $100. Rent: $60. Fees: $40.\n",
     "schema": {"fields": {"total": USD, "rent": USD, "fees": USD},
                "relations": [{"id": "sum", "total": "total",
                               "parts": [{"field": "rent"}, {"field": "fees"}]}]},
     "policy": None,
     "candidates": [
         {"id": "t1", "field": "total", "value": 100, "unit": "USD", "evidence": [q("$100")]},
         {"id": "t2", "field": "rent", "value": 60, "unit": "USD", "evidence": [q("$60")]},
         {"id": "t3", "field": "fees", "value": 40, "unit": "USD", "evidence": [q("$40")]}]},
    [decided("t1", "total", "admitted", [], "100", "USD", "document", (7, 11)),
     decided("t2", "rent", "admitted", [], "60", "USD", "document", (19, 22)),
     decided("t3", "fees", "admitted", [], "40", "USD", "document", (30, 33))],
    (3, 0, 0),
    {"fields": {name: after(type="integer", unit="USD") for name in ("total", "rent", "fees")},
     "units": {},
     "relations": [{"id": "sum", "total": "total",
                    "parts": [{"field": "rent", "factor": "1"},
                              {"field": "fees", "factor": "1"}],
                    "tolerance": "0"}]},
    relations=[{"id": "sum", "key": None, "holds": True, "difference": "0",
                "allowance": "1.5"}],
)  # fmt: skip

SET_CHECKS = [{"id": "corrigendum", "check": "replace", "field": "items", "member": "code"},
              {"id": "one_code", "check": "unique", "field": "items", "member": "code"}]  # fmt: skip
receipt_vector(
    "receipt-09-records-checks",
    "A record field in a document set with two checks. The receipt has the members `records` "
    "and `checks`, the reference in the set has `set`, and each decision of a member field has "
    "`record`. The record of the corrigendum replaces the record of the price list.",
    {"document": "Price list 2026\nB-200 Bracket $12.50\n",
     "schema": {"fields": {"items": {"type": "record", "members": {
                    "code": {"type": "string", "required": True},
                    "unit_price": {"unit": "USD", "required": True}}}},
                "checks": SET_CHECKS},
     "policy": None,
     "references": [{"id": "corrigendum", "text": "Corrigendum 2026\nB-200 Bracket $14.00\n",
                     "set": 1}],
     "candidates": [
         {"id": "e1", "field": "items.code", "value": "B-200", "record": "p1",
          "evidence": [q("B-200")]},
         {"id": "e2", "field": "items.unit_price", "value": "12.50", "unit": "USD",
          "record": "p1", "evidence": [q("$12.50")]},
         {"id": "e3", "field": "items.code", "value": "B-200", "record": "s1",
          "evidence": [q("B-200", ref="corrigendum", source="reference")]},
         {"id": "e4", "field": "items.unit_price", "value": "14.00", "unit": "USD",
          "record": "s1", "evidence": [q("$14.00", ref="corrigendum", source="reference")]}]},
    [decided("e1", "items.code", "admitted", [], "B-200", None, "document", (16, 21),
             record="p1"),
     decided("e2", "items.unit_price", "admitted", [], "12.5", "USD", "document", (30, 36),
             record="p1"),
     decided("e3", "items.code", "admitted", [], "B-200", None, "reference", (17, 22),
             ref="corrigendum", record="s1"),
     decided("e4", "items.unit_price", "admitted", [], "14", "USD", "reference", (31, 37),
             ref="corrigendum", record="s1")],
    (4, 0, 0),
    {"fields": {"items": {"type": "record", "required": False, "members": {
        "code": after(type="string", required=True),
        "unit_price": after(unit="USD", required=True)}}},
     "units": {}, "checks": SET_CHECKS},
    references=[("corrigendum", None, 1)],
    records=[{"field": "items", "record": "p1", "outcome": "admitted", "codes": [],
              "source": "document", "ref": None, "replaced": True,
              "members": {"code": "B-200", "unit_price": "12.5"}},
             {"field": "items", "record": "s1", "outcome": "admitted", "codes": [],
              "source": "reference", "ref": "corrigendum", "replaced": False,
              "members": {"code": "B-200", "unit_price": "14"}}],
    checks=[{"id": "corrigendum", "holds": True, "records": []},
            {"id": "one_code", "holds": True, "records": []}],
)  # fmt: skip

receipt_vector(
    "receipt-10-rejected-early",
    "Candidates that an early step rejects. A decision reports what the candidate gives: "
    "`candidate_id` only for a string or an integer, `field` only for a string, the canonical "
    "value only when the field is in the schema and the value reads as a number, and the cited "
    "span and its source when the evidence is well-formed. A fraction on an integer field "
    "reads as a number, so its decision has the value.",
    {"document": FEE_LINE, "schema": {"fields": {"fee": USD}}, "policy": None,
     "candidates": [
         "not an object",
         {"id": ["a"], "field": "price", "value": "7", "unit": "mg"},
         {"id": 7, "field": "fee", "value": "n/a", "unit": "USD"},
         {"id": "r4", "field": "fee", "value": 90, "unit": "USD"},
         {"id": "r5", "field": "fee", "value": 90, "unit": "EUR",
          "evidence": {"start": 4, "end": 7, "text": "$90"}},
         {"id": "r6", "field": "fee", "value": "90.50", "unit": "USD"}]},
    [decided(None, None, "rejected", ["CANDIDATE_INVALID"], None, None, None, None),
     decided(None, "price", "rejected", ["FIELD_UNKNOWN"], None, "mg", None, None),
     decided(7, "fee", "rejected", ["NULL_STRING_LITERAL"], None, "USD", None, None),
     decided("r4", "fee", "rejected", ["NO_EVIDENCE"], "90", "USD", None, None),
     decided("r5", "fee", "rejected", ["UNIT_INVALID"], "90", "EUR", "document", (4, 7)),
     decided("r6", "fee", "rejected", ["TYPE_INVALID"], "90.5", "USD", None, None)],
    (0, 0, 6),
    {"fields": {"fee": after(type="integer", unit="USD")}, "units": {}},
)  # fmt: skip

receipt_vector(
    "receipt-11-evidence-units-heading",
    "A header and a currency statement that do not agree with the unit of the field. The "
    "`evidence_units` of the decision names the header form with the codes that it allows, the "
    "statement and the heading currency. The header entry has no `cut` member.",
    {"document": "The figures are presented in Australian dollars.\n\t$m\t$m\n"
                 "Revenue\t5,200\t4,900\n",
     "schema": {"fields": {"usd": {"unit": "USD", "aliases": ["Revenue"]}}}, "policy": None,
     "candidates": [{"id": "w2", "field": "usd", "value": "4900000000", "unit": "USD",
                     "evidence": [{"start": 70, "end": 75, "text": "4,900"},
                                  {"role": "scale", "text": "$m"}]}]},
    [decided("w2", "usd", "needs_verification", ["PART_MISSING", "VALUE_DERIVED"],
             "4900000000", "USD", "document", (70, 75), parts=[part("scale", 53, 55)],
             missing=["unit"],
             evidence_units={"token": {"start": 70, "end": 75}, "next": [], "per": False,
                             "headers": [{"form": "$", "allows": DOLLARS}],
                             "statements": ["AUD"], "currency": ["AUD"]})],
    (0, 1, 0),
    {"fields": {"usd": after(unit="USD", aliases=["Revenue"])}, "units": {}},
)  # fmt: skip

TOLL_SCHEMA = {
    "fields": {
        "tolls": {
            "type": "record",
            "members": {"lock": {"type": "string", "required": True}, "toll": {"unit": "USD"}},
        }
    }
}
receipt_vector(
    "receipt-12-record-rejected",
    "A corroborate proposer gives `n/a` for the toll of a record (spec 0.13, #736). The gate "
    "rejects it, so the record line has `RECORD_MEMBER_REJECTED` and the member `rejected`, and "
    "the lock of the record goes to review. The other record line has no member `rejected`.",
    {"document": "Tolls\nSnell $12.50\nEisenhower n/a\n", "schema": TOLL_SCHEMA,
     "policy": {"proposers": {"structure": "corroborate"}},
     "candidates": [
         {"id": "t1", "field": "tolls.lock", "value": "Snell", "record": "1",
          "evidence": [q("Snell")]},
         {"id": "t2", "field": "tolls.toll", "value": "12.50", "unit": "USD", "record": "1",
          "evidence": [q("$12.50")]},
         {"id": "t3", "field": "tolls.lock", "value": "Eisenhower", "record": "2",
          "evidence": [q("Eisenhower")]},
         {"id": "t4", "field": "tolls.toll", "value": "n/a", "unit": "USD", "record": "2",
          "proposer": "structure", "evidence": [q("n/a")]}]},
    [decided("t1", "tolls.lock", "admitted", [], "Snell", None, "document", (6, 11), record="1"),
     decided("t2", "tolls.toll", "admitted", [], "12.5", "USD", "document", (12, 18),
             record="1"),
     decided("t3", "tolls.lock", "needs_verification", ["RECORD_NOT_ADMITTED"], "Eisenhower",
             None, "document", (19, 29), record="2"),
     decided("t4", "tolls.toll", "rejected", ["NULL_STRING_LITERAL"], None, "USD", "document",
             (30, 33), proposer="structure", record="2")],
    (2, 1, 1),
    {"fields": {"tolls": {"type": "record", "required": False, "members": {
        "lock": after(type="string", required=True), "toll": after(unit="USD")}}},
     "units": {}},
    {**PROFILE_POLICY, "proposers": {"structure": "corroborate"}},
    records=[{"field": "tolls", "record": "1", "outcome": "admitted", "codes": [],
              "source": "document", "ref": None, "replaced": False,
              "members": {"lock": "Snell", "toll": "12.5"}},
             {"field": "tolls", "record": "2", "outcome": "needs_verification",
              "codes": ["RECORD_MEMBER_REJECTED"], "source": "document", "ref": None,
              "replaced": False, "members": {"lock": "Eisenhower", "toll": None},
              "rejected": {"toll": ["NULL_STRING_LITERAL"]}}],
)  # fmt: skip

receipt_vector(
    "receipt-13-record-unread",
    "A text reading of a table (spec 1.0, #820). The record gives the item and the 2024 value of "
    "row 2, and no 2025 value. The header line gives the column of the 2025 value, and its cell "
    "in the row holds 1,300. So the record line has `RECORD_MEMBER_UNREAD` and the member "
    "`unread` with the span of the cell, and the two values go to review.",
    {"document": STATS_TEXT, "schema": STATS,
     "candidates": [
         {"id": "u1", "field": "stats.item", "value": "Production, mine", "record": "r1",
          "evidence": [q("Production, mine")]},
         {"id": "u2", "field": "stats.y2024", "value": "1,200", "record": "r1",
          "evidence": [q("1,200")]}]},
    [decided("u1", "stats.item", "needs_verification", ["RECORD_NOT_ADMITTED"],
             "Production, mine", None, "document", (17, 33), record="r1"),
     decided("u2", "stats.y2024", "needs_verification", ["RECORD_NOT_ADMITTED"], "1200", None,
             "document", (35, 40), record="r1")],
    (0, 2, 0),
    {"fields": {"stats": {"type": "record", "required": False, "members": {
        "item": after(type="string", aliases=["Item"]), "y2024": after(aliases=["2024"]),
        "y2025": after(aliases=["2025"])}}},
     "units": {}},
    records=[{"field": "stats", "record": "r1", "outcome": "needs_verification",
              "codes": ["RECORD_MEMBER_UNREAD"], "source": "document", "ref": None,
              "replaced": False,
              "members": {"item": "Production, mine", "y2024": "1200", "y2025": None},
              "unread": {"y2025": {"start": 42, "end": 47}}}],
)  # fmt: skip


# ------------------------------------------- the extra check signed_currency (1.3.0, #912)
SIGNED = {"extra_checks": ["signed_currency"]}
MINUS_TEXT = (
    "Account summary\n"
    "Opening balance: -$95\n"
    "Fee credit: \u2212$45\n"
    "Refund: -US$30\n"
    "Bank charge: -USD 20\n"
    "Net result: -$5 million\n"
)
MINUS = {"fields": {"amount": usd("Opening balance", "Fee credit", "Refund", "Bank charge",
                                  "Net result")}}  # fmt: skip


def minus_rows(expect: tuple[Any, ...], scaled: list[str]) -> list[dict[str, Any]]:
    """The candidates of 190 and 191. ``expect`` is the decision of each positive value, and
    ``scaled`` has the codes of the number with no scale."""
    return [
        c("n1", "amount", "95", "USD", [q("$95"), row("Opening balance")], expect),
        c("n2", "amount", "45", "USD", [q("\u2212$45"), row("Fee credit")], expect),
        c("n3", "amount", "30", "USD", [q("US$30"), row("Refund")], expect),
        c("n4", "amount", "20", "USD", [q("USD 20"), row("Bank charge")], expect),
        c("n5", "amount", "5000000", "USD", [q("$5 million"), row("Net result")], expect),
        c("n6", "amount", "5", "USD", [q("$5"), row("Net result")], (REVIEW, scaled)),
        # must not change: the sign of a negative value has no item
        c("n7", "amount", "-95", "USD", [q("-$95"), row("Opening balance")],
          (REVIEW, ["PART_MISSING"], ["sign"])),
    ]  # fmt: skip


vector(
    "190-signed-currency",
    "With the extra check signed_currency, a positive value at an amount with a minus sign "
    "directly before its currency form goes to review with SIGN_DROPPED. The form can be a sign, "
    "a longer prefix or the code, and the amount can have a scale word. A negative value there "
    "keeps its decision (SPEC §3.3, #912).",
    MINUS_TEXT,
    MINUS,
    minus_rows(SIGN_DROPPED, ["SCALE_WORD", "SIGN_DROPPED"]),
    policy=SIGNED,
)

vector(
    "191-signed-currency-absent",
    "The packet of 190 without the extra check. Each positive value keeps the decision of spec "
    "1.0: the gate admits it (SPEC §2.4, §3.3, #912).",
    MINUS_TEXT,
    MINUS,
    minus_rows(ADMIT, ["SCALE_WORD"]),
)

BRACKET_TEXT = (
    "Item\tAmount\n"
    "Refunds\t($95)\n"
    "Credits\t$(45)\n"
    "Write-off\t($5 million)\n"
    "Rounding\t($20) net\n"
    "Share\t(5%)\n"
    "Exchange loss\t(30)\n"
    "\n"
    "The late fee ($25) is due in May.\n"
)
BRACKETS = {
    "fields": {
        "amount": usd("Refunds", "Credits", "Write-off", "Rounding", "late fee"),
        "rand": money("ZAR", "Exchange loss", multiple=True),
        "share": {"type": "number", "unit": "%", "aliases": ["Share"]},
    }
}


def bracket_rows(expect: tuple[Any, ...], codes: list[str]) -> list[dict[str, Any]]:
    """The candidates of 192 and 193. ``expect`` is the decision of each positive value in a
    cell with only brackets, and ``codes`` has the codes of the value with a sign item."""
    derived = ("admitted", ["VALUE_DERIVED"])
    return [
        c("b1", "amount", "95", "USD", [q("$95"), row("Refunds")], expect),
        c("b2", "amount", "45", "USD", [q("$(45)"), row("Credits")], expect),
        c("b3", "amount", "5000000", "USD", [q("$5 million"), row("Write-off")], expect),
        c("b4", "rand", "30", "ZAR", [q("30"), row("Exchange loss")], expect),
        # a sign item does not stop the check: a positive value does not agree with that sign
        c("b5", "amount", "95", "USD", [q("$95"), row("Refunds"), q("($95)", role="sign")],
          (expect[0], codes, [], [("sign", True), ("field", True)])),
        # must not change: a negative value
        c("b6", "amount", "-95", "USD", [q("$95"), row("Refunds")], derived),
        # must not change: other text in the cell, no currency unit, and a sentence
        c("b7", "amount", "20", "USD", [q("$20"), row("Rounding")]),
        c("b8", "share", "5", "%", [q("5%"), row("Share")]),
        c("b9", "amount", "25", "USD", [q("$25"), row("late fee")]),
    ]  # fmt: skip


vector(
    "192-signed-currency-cell",
    "With the extra check signed_currency, a positive value in a table cell that holds only "
    "brackets around the amount goes to review with SIGN_DROPPED. A cell with other text, a "
    "field with no currency unit and brackets in a sentence keep their decisions (SPEC §3.3, "
    "#912).",
    BRACKET_TEXT,
    BRACKETS,
    bracket_rows(SIGN_DROPPED, ["SIGN_DROPPED"]),
    policy=SIGNED,
)

vector(
    "193-signed-currency-cell-absent",
    "The packet of 192 without the extra check. Each value keeps the decision of spec 1.0 "
    "(SPEC §2.4, §3.3, #912).",
    BRACKET_TEXT,
    BRACKETS,
    bracket_rows(ADMIT, []),
)

vector(
    "194-signed-currency-other-marks",
    "With the extra check signed_currency, a dash with a space after it and a range are no sign. "
    "A minus between the currency and the number keeps the decisions of spec 1.0 (SPEC §3.3, "
    "#912).",
    "To pay:\n- $95 as a deposit\nThe price is $85-$75 for each set.\nBalance $-65 in May.\n",
    {"fields": {"amount": {"type": "integer", "unit": "USD", "multiple": True}}},
    [
        c("m1", "amount", "95", "USD", q("$95")),
        c("m2", "amount", "75", "USD", q("$75"), (REVIEW, ["QUALIFIED_VALUE"])),
        c("m3", "amount", "65", "USD", q("$-65"), SIGN_DROPPED),
        c("m4", "amount", "-65", "USD", q("$-65")),
    ],
    policy=SIGNED,
)

# the check doubt_beside_value (#911): the doubt is on a text that no item cites
BESIDE_TEXT = (
    "The grant is $5 million.\n\n"
    "The loan is $6M.\n\n"
    "The fee is 7 USD.\n\n"
    "The deposit is $8.\n\n"
    "The net result is ($9).\n\n"
    "The cap is up to $10.\n\n"
    "The floor is not less than $11.\n\n"
    "The total is now $12.\n\n"
    "The dose is 13 mg.\n\n"
    "The rate is 14%.\n\n"
    "In 2025 the balance was $15.\n\n"
    "The share is between $16 and $26.\n\n"
    "The refund is $17.\n\n"
    "Amounts in USD\n"
    "Item\tAmount\n"
    "Parts\t18\n"
    "Labor\t19\n"
)
BESIDE_USD = {"type": "number", "unit": "USD"}
BESIDE = {
    "fields": {
        **{n: BESIDE_USD for n in ("grant", "loan", "fee", "deposit", "net", "total", "refund")},
        "cap": {**BESIDE_USD, "comparator": "le"},
        "floor": {**BESIDE_USD, "comparator": "ge"},
        "share": {**BESIDE_USD, "comparator": "range"},
        "dose": {"type": "number", "unit": "mg"},
        "rate": {"type": "number", "unit": "%"},
        "balance": {**BESIDE_USD, "keys": ["2025", "2024"]},
        "parts": {**BESIDE_USD, "aliases": ["Parts"]},
    }
}
BESIDE_DOUBTS = [
    doubt("million", 0.4),
    doubt("M", 0.4),
    doubt("USD", 0.4),
    doubt("$", 0.4, 3),  # before 8
    doubt(")", 0.4),
    doubt("up", 0.4),
    doubt("not", 0.4),  # the negation of "less than"
    doubt("now", 0.4),  # a word that the gate does not read
    doubt("mg", 0.4),
    doubt("%", 0.4),
    doubt("2025", 0.4),
    doubt("between", 0.4),
    doubt("refund", 0.4),  # an uncited label that the gate does not read
    doubt("USD", 0.4, 2),  # the caption of the table
]


def beside_rows(expect: tuple[Any, ...]) -> list[dict[str, Any]]:
    """The candidates of 195 and 196. ``expect`` is the decision of each value with a doubt on
    a text that the gate reads for it."""
    return [
        c("b1", "grant", "5000000", "USD", [q("$5")], expect),
        c("b2", "loan", "6000000", "USD", [q("$6")], expect),
        c("b3", "fee", "7", "USD", [q("7")], expect),
        c("b4", "deposit", "8", "USD", [q("8")], expect),
        c("b5", "net", "-9", "USD", [q("$9")], (expect[0], [*expect[1], "VALUE_DERIVED"])),
        c("b6", "cap", "10", "USD", [q("$10")], expect),
        c("b7", "floor", "11", "USD", [q("$11")], expect),
        # must not change: the gate does not read "now", nor the label of the refund
        c("b8", "total", "12", "USD", [q("$12")]),
        c("b9", "dose", "13", "mg", [q("13")], expect),
        c("b10", "rate", "14", "%", [q("14")], expect),
        c("b11", "balance", "15", "USD", [q("$15")], expect, key="2025"),
        c("b12", "share", "16", "USD", [q("$16")], expect),
        c("b13", "refund", "17", "USD", [q("$17")]),
        c("b14", "parts", "18", "USD", [q("18"), row("Parts")], expect),
    ]


vector(
    "195-doubt-beside-value",
    "With the extra check doubt_beside_value, a doubt span also flags READ_DOUBT when it shares "
    "a byte with a text that the gate read for the value and that no item cites: the scale word "
    "or the scale suffix, the brackets of a negative value, the unit form, the qualifier of the "
    "field's comparator with its negation, the range, the key mention, and the form at a unit "
    "place. A doubt on another word flags nothing (SPEC §3.3, #911).",
    BESIDE_TEXT,
    BESIDE,
    beside_rows(READ_DOUBT),
    policy={"extra_checks": ["doubt_beside_value"]},
    doubt=BESIDE_DOUBTS,
)

vector(
    "196-doubt-beside-value-absent",
    "The packet of 195 without the extra check. A doubt span flags only the cited texts, as in "
    "spec 1.0 (SPEC §2.4, §3.3, #911).",
    BESIDE_TEXT,
    BESIDE,
    beside_rows(ADMIT),
    doubt=BESIDE_DOUBTS,
)

vector(
    "197-doubt-beside-value-limit",
    "The extra check doubt_beside_value counts the same doubt spans as READ_DOUBT: only those "
    "with a confidence below policy.min_read_confidence. Both extra checks can be set (SPEC "
    "§3.3, #911, #912).",
    "The fee is 7 USD.\n\nThe grant is $5 million.\n\nThe tax is -$3.\n",
    {"fields": {n: BESIDE_USD for n in ("fee", "grant", "tax")}},
    [
        c("l1", "fee", "7", "USD", [q("7")]),
        c("l2", "grant", "5000000", "USD", [q("$5")], READ_DOUBT),
        c("l3", "tax", "3", "USD", [q("$3")], (REVIEW, ["SIGN_DROPPED"])),
    ],
    policy={
        "extra_checks": ["signed_currency", "doubt_beside_value"],
        "min_read_confidence": 0.8,
    },
    doubt=[doubt("USD", 0.9), doubt("million", 0.7)],
)


for name, why, checks in (
    ("unknown", "holds an unknown name", ["signed_currency", "other_check"]),
    ("twice", "holds a name two times", ["signed_currency", "signed_currency"]),
    ("not-a-list", "is not a list", "signed_currency"),
    ("null", "is null", None),
):
    INVALID.append(
        {
            "name": f"policy-extra-checks-{name}",
            "description": f"policy.extra_checks {why} (SPEC §2.4, #912).",
            "document": BAD_DOC,
            "schema": {"fields": {"fee": USD}},
            "policy": {"extra_checks": checks},
        }
    )

receipt_vector(
    "receipt-14-extra-checks",
    "A policy with `extra_checks` (#912). The policy object after defaults holds the member, so "
    "`policy_sha256` covers it. The receipt has no other new member.",
    {"document": "Balance: -$95\n", "schema": {"fields": {"balance": USD}},
     "policy": {"extra_checks": ["signed_currency"]},
     "candidates": [{"id": "e1", "field": "balance", "value": 95, "unit": "USD",
                     "evidence": [{"start": 10, "end": 13, "text": "$95"}]}]},
    [decided("e1", "balance", "needs_verification", ["SIGN_DROPPED"], "95", "USD", "document",
             (10, 13))],
    (0, 1, 0),
    {"fields": {"balance": after(type="integer", unit="USD")}, "units": {}},
    policy_after={**PROFILE_POLICY, "extra_checks": ["signed_currency"]},
)  # fmt: skip


# the Unicode version (#953): only characters that Unicode 13.0 settles
UNICODE = {"unicode": "13.0"}
COUNT = {"fields": {"n": {"type": "integer"}}}
NEW_LETTER = "\U00011f02"  # KAWI SIGN REPHA, a letter of Unicode 15.0
NEW_DIGIT = "\U00010d41"  # GARAY DIGIT ONE, a digit of Unicode 16.0
CHANGED = (
    "\u10fc",
    "\uab69",
    "\u1734",
    "\U0001171e",
)  # Unicode 13.0 assigns them, and a later version changed them

vector(
    "238-unicode-settled",
    "With the policy member `unicode`, a document of settled characters is decided as without it "
    "(SPEC §2.4, #953). The document has letters and digits outside ASCII. `é7` is no number "
    "token, because a letter is before the digit.",
    "Café sites: 7\nMasse: é8\nसंख्या: २\n",
    COUNT,
    [
        c("u1", "n", 7, evidence=q("7")),
        c("u2", "n", 8, evidence=q("8"), expect=("rejected", ["VALUE_NOT_IN_EVIDENCE"])),
        c("u3", "n", "२", evidence=q("२"), expect=("rejected", ["TYPE_INVALID"])),
    ],
    policy=UNICODE,
)

vector(
    "239-unicode-candidate-not-settled",
    "With the policy member `unicode`, a candidate with a character that Unicode 13.0 does not "
    "settle is malformed (SPEC §3, step 1, #953). The character can be in each string of the "
    "candidate: the id, the value, the text of an item, an outside item, the proposer, or the "
    "name and the value of a member that no rule reads. The candidate beside them is admitted.",
    "Sites: 7\n",
    COUNT,
    [
        c("ok", "n", 7, evidence=q("7")),
        c(f"a{NEW_LETTER}", "n", 7, evidence=q("7"), expect=("rejected", ["CANDIDATE_INVALID"])),
        c("value", "n", f"7{NEW_DIGIT}", evidence=q("7"), expect=("rejected", ["CANDIDATE_INVALID"])),
        c("text", "n", 7, evidence=q("7", text=f"7{NEW_LETTER}"), expect=("rejected", ["CANDIDATE_INVALID"])),
        c("outside", "n", 7, evidence=[q("7"), {"source": "knowledge", "text": CHANGED[0]}],
          expect=("rejected", ["CANDIDATE_INVALID"])),
        c("proposer", "n", 7, evidence=q("7"), proposer=CHANGED[1], expect=("rejected", ["CANDIDATE_INVALID"])),
        c("name", "n", 7, evidence=q("7"), expect=("rejected", ["CANDIDATE_INVALID"]), **{NEW_LETTER: 1}),
        c("note", "n", 7, evidence=q("7"), expect=("rejected", ["CANDIDATE_INVALID"]), note=[NEW_LETTER]),
    ],
    policy=UNICODE,
)  # fmt: skip

UNICODE_JUDGE = {"candidate_id": "u1", "question": "field_match",
                 "judge": {"id": f"j{NEW_LETTER}", "digest": "1"}, "p": 0.9}  # fmt: skip
for name, why, packet in (
    ("document", "the document has a letter of Unicode 15.0", {"document": f"{NEW_LETTER}7"}),
    ("document-digit", "the document has a digit of Unicode 16.0", {"document": f"7 {NEW_DIGIT}"}),
    ("document-noncharacter", "the document has a noncharacter", {"document": "7 \ufdd0"}),
    ("document-10fc", "the document has U+10FC", {"document": f"7 {CHANGED[0]}"}),
    ("document-ab69", "the document has U+AB69", {"document": f"7 {CHANGED[1]}"}),
    ("document-1734", "the document has U+1734", {"document": f"7 {CHANGED[2]}"}),
    ("document-1171e", "the document has U+1171E", {"document": f"7 {CHANGED[3]}"}),
    ("document-source", "the document source has a letter of Unicode 15.0",
     {"document_source": f"https://a.example/{NEW_LETTER}"}),
    ("reference", "a reference has a letter of Unicode 15.0",
     {"references": [{"id": "r", "text": f"{NEW_LETTER}7"}]}),
    ("judgment", "a judgment has a letter of Unicode 15.0", {"judgments": [UNICODE_JUDGE]}),
    ("schema", "an alias of a field has a letter of Unicode 15.0",
     {"schema": {"fields": {"n": {"type": "integer", "aliases": [f"Sites {NEW_LETTER}"]}}}}),
    ("policy", "a proposer of the policy has a letter of Unicode 15.0",
     {"policy": {**UNICODE, "proposers": {NEW_LETTER: "admit"}}}),
):  # fmt: skip
    INVALID.append(
        {
            "name": f"unicode-{name}",
            "description": f"The policy has `unicode`, and {why} (SPEC §2.4, #953).",
            "document": "Sites: 7\n",
            "schema": COUNT,
            "policy": UNICODE,
            "candidates": [{"id": "u1", "field": "n", "value": 7, "evidence": {"text": "7"}}],
            **packet,
        }
    )

for name, why, value in (
    ("other-version", "names another version", "14.0"),
    ("number", "is a number", 13.0),
    ("null", "is null", None),
):
    INVALID.append(
        {
            "name": f"policy-unicode-{name}",
            "description": f"policy.unicode {why} (SPEC §2.4, #953).",
            "document": BAD_DOC,
            "schema": {"fields": {"fee": USD}},
            "policy": {"unicode": value},
        }
    )

receipt_vector(
    "receipt-19-unicode",
    "A policy with `unicode` (#953). The policy object after defaults holds the member, so "
    "`policy_sha256` covers it. The receipt has no other new member.",
    {"document": FEE_LINE, "schema": {"fields": {"fee": USD}}, "policy": UNICODE,
     "candidates": [{"id": "c1", "field": "fee", "value": 90, "unit": "USD",
                     "evidence": {"start": 4, "end": 7, "text": "$90"}}]},
    [decided("c1", "fee", "admitted", [], "90", "USD", "document", (4, 7))],
    (1, 0, 0),
    {"fields": {"fee": after(type="integer", unit="USD")}, "units": {}},
    policy_after={**PROFILE_POLICY, **UNICODE},
)  # fmt: skip


# the heading cell (#920): a column heading gives the unit of the cells below it
HEADING_TEXT = (
    "Product\tPercent\nWidget\t0.5\nGadget\t0.71\n\n"
    "Product\t%\nWidget\t0.5\nGadget\t0.72\n\n"
    "Product\tRate (%)\nWidget\t0.5\nGadget\t0.73\n\n"
    "Product\tRate (percent)\nWidget\t0.5\nGadget\t0.74\n\n"
    "Product\tUSD\nWidget\t5\nGadget\t7.5\n\n"
    "Product\t$\nWidget\t5\nGadget\t7.6\n\n"
    "Product\tPrice (USD)\nWidget\t5\nGadget\t7.7\n\n"
    "Product\tPrice ($)\nWidget\t5\nGadget\t7.8\n\n"
    "Product\tCount\tDose (mg)\nWidget\t3\t5\nGadget\t4\t7.9\n"
)


def unit_item(quote: str, n: int = 1) -> dict[str, Any]:
    return q(quote, n, role="unit")


def heading_fields(**member: Any) -> dict[str, Any]:
    return {
        "fields": {
            name: {
                "type": "number",
                "unit": unit,
                "aliases": ["Gadget"],
                "multiple": True,
                **member,
            }
            for name, unit in (("rate", "%"), ("price", "USD"), ("dose", "mg"))
        }
    }


def heading_rows(expect: tuple[Any, ...]) -> list[dict[str, Any]]:
    """The candidates of 198 and 199. ``expect`` is the decision of each value."""
    return [
        c("h1", "rate", "0.71", "%", [q("0.71"), row("Gadget"), unit_item("Percent")], expect),
        c("h2", "rate", "0.72", "%", [q("0.72"), row("Gadget"), unit_item("%")], expect),
        c("h3", "rate", "0.73", "%", [q("0.73"), row("Gadget"), unit_item("Rate (%)")], expect),
        # the item is a quote with no offsets
        c("h4", "rate", "0.74", "%",
          [q("0.74"), row("Gadget"), {"role": "unit", "text": "(percent)"}], expect),
        c("h5", "price", "7.5", "USD", [q("7.5"), row("Gadget"), unit_item("USD")], expect),
        c("h6", "price", "7.6", "USD", [q("7.6"), row("Gadget"), unit_item("$")], expect),
        c("h7", "price", "7.7", "USD", [q("7.7"), row("Gadget"), unit_item("(USD)")], expect),
        c("h8", "price", "7.8", "USD", [q("7.8"), row("Gadget"), unit_item("Price ($)")], expect),
        c("h9", "dose", "7.9", "mg", [q("7.9"), row("Gadget"), unit_item("Dose (mg)")], expect),
    ]  # fmt: skip


UNIT_INVALID = (REVIEW, ["UNIT_CITATION_INVALID"])

vector(
    "198-unit-heading",
    "On a field with unit_heading, a unit item also passes at the heading cell: the first line "
    "of the table, in the slot of the value, holds only a form of the unit, or ends with the form "
    "in brackets. A form of four or more letters also matches with other letter cases, so Percent "
    "is the form percent (SPEC §2.3, §4.6, #920).",
    HEADING_TEXT,
    heading_fields(unit_heading=True),
    heading_rows(ADMIT),
)

vector(
    "199-unit-heading-absent",
    "The packet of 198 without unit_heading. Each unit item fails, as in spec 1.0 (SPEC §2.3, "
    "§4.6, #920).",
    HEADING_TEXT,
    heading_fields(),
    heading_rows(UNIT_INVALID),
)

vector(
    "200-unit-heading-refused",
    "A heading cell gives no unit when its text is not clear, when it is above another column, in "
    "another table, in the first column or in a row of data, when a line between has another "
    "number of slots, a word in the column or a page break, and when the cell of the value holds "
    "other text. A cell with another unit rejects the value as before (SPEC §4.6, #920).",
    "Product\tPercent of change (points)\nGadget\t0.61\n\n"
    "Product\tPercent change ($)\nGadget\t0.62\n\n"
    "Product\tPercent\tCount\nGadget\t0.5\t0.63\n\n"
    "Product\tPercent\nWidget\t0.5\n\nGadget\t0.64\n\n"
    "Product\tRate\nUnit\tPercent\nGadget\t0.65\n\n"
    "Product\tPercent\nWidget\t0.5\t3\nGadget\t0.66\n\n"
    "Product\tPercent\nWidget\tnone\nGadget\t0.67\n\n"
    "Product\tPercent\nWidget\t0.5\n\fGadget\t0.68\n\n"
    "Product\tPercent\nGadget\t0.69 net\n\n"
    "Product\tRate (%)\nGadget\t$0.7\n\n"
    "Product\tRate %\nGadget\t0.75\n\n"
    "Product\tRate (% a year)\nGadget\t0.76\n",
    heading_fields(unit_heading=True),
    [
        c("r1", "rate", "0.61", "%", [q("0.61"), row("Gadget"), unit_item("Percent")],
          UNIT_INVALID),
        c("r2", "price", "0.62", "USD", [q("0.62"), row("Gadget"), unit_item("($)")],
          UNIT_INVALID),
        c("r3", "rate", "0.63", "%", [q("0.63"), row("Gadget"), unit_item("Percent", 3)],
          UNIT_INVALID),
        c("r4", "rate", "0.64", "%", [q("0.64"), row("Gadget"), unit_item("Percent", 4)],
          UNIT_INVALID),
        c("r5", "rate", "0.65", "%", [q("0.65"), row("Gadget"), unit_item("Percent", 5)],
          UNIT_INVALID),
        c("r6", "rate", "0.66", "%", [q("0.66"), row("Gadget"), unit_item("Percent", 6)],
          UNIT_INVALID),
        c("r7", "rate", "0.67", "%", [q("0.67"), row("Gadget"), unit_item("Percent", 7)],
          UNIT_INVALID),
        c("r8", "rate", "0.68", "%", [q("0.68"), row("Gadget"), unit_item("Percent", 8)],
          UNIT_INVALID),
        c("r9", "rate", "0.69", "%", [q("0.69"), row("Gadget"), unit_item("Percent", 9)],
          UNIT_INVALID),
        c("r10", "rate", "0.7", "%", [q("$0.7"), row("Gadget"), unit_item("(%)")],
          ("rejected", ["UNIT_NOT_IN_EVIDENCE"])),
        c("r11", "rate", "0.75", "%", [q("0.75"), row("Gadget"), unit_item("Rate %")],
          UNIT_INVALID),
        c("r12", "rate", "0.76", "%", [q("0.76"), row("Gadget"), unit_item("(% a year)")],
          UNIT_INVALID),
    ],
)  # fmt: skip

vector(
    "201-unit-heading-needs-the-row",
    "The heading cell needs a unit item and a passing field check. Without a unit item the unit "
    "is missing, and without a field item the unit item fails (SPEC §4.6, #920).",
    "Product\tPercent\nGadget\t0.7\n",
    heading_fields(unit_heading=True),
    [
        c("w1", "rate", "0.7", "%", [q("0.7"), row("Gadget"), unit_item("Percent")]),
        c("w2", "rate", "0.7", "%", [q("0.7"), row("Gadget")],
          (REVIEW, ["PART_MISSING"], ["unit"])),
        c("w3", "rate", "0.7", "%", [q("0.7"), unit_item("Percent")], UNIT_INVALID),
    ],
)  # fmt: skip

vector(
    "202-unit-heading-held-form",
    "The heading cell is the cell of the form that the unit item holds, and not of the whole item. "
    "An item that also holds the cell before it passes, and an item that holds no form of the "
    "heading cell above the value fails (SPEC §4.6, #920).",
    "Product\tRate (%)\nGadget\t0.7\n\nProduct\tRate (%)\tCount\nGadget\t3\t0.8\n",
    heading_fields(unit_heading=True),
    [
        c("k1", "rate", "0.7", "%", [q("0.7"), row("Gadget"), unit_item("Product\tRate (%)")],
          ADMIT),
        c("k2", "rate", "0.8", "%",
          [q("0.8"), row("Gadget"), unit_item("Product\tRate (%)\tCount")], UNIT_INVALID),
    ],
)  # fmt: skip

vector(
    "203-unit-heading-page-break",
    "A page break on the heading line stops the heading cell, also when the unit item holds it. "
    "An item cited by offsets alone that ends after the page break fails as the item before it "
    "does (SPEC §4.6, rule 3 of column items, #920).",
    "Product\tRate (%)\f\nGadget\t0.7\n",
    heading_fields(unit_heading=True),
    [
        c("b1", "rate", "0.7", "%", [q("0.7"), row("Gadget"), unit_item("Rate (%)")],
          UNIT_INVALID),
        c("b2", "rate", "0.7", "%",
          [q("0.7"), row("Gadget"), q("Rate (%)\f", text=NO_TEXT, role="unit")], UNIT_INVALID),
    ],
)  # fmt: skip

vector(
    "204-unit-heading-fold",
    "A form of four or more letters in a heading cell matches by the fold of each letter (SPEC "
    "§4). So µABC is the form µabc, and the Greek \u039cABC is not, because the micro sign µ and the "
    "Greek μ have other folds (SPEC §4.6, #920).",
    "Item\tµABC\nGadget\t95\n\nItem\t\u039cABC\nGadget\t96\n",
    {"fields": {"dose": {"type": "number", "unit": "uabc", "aliases": ["Gadget"],
                         "multiple": True, "unit_heading": True}},
     "units": {"uabc": {"suffix": ["µabc"]}}},
    [
        c("f1", "dose", "95", "uabc", [q("95"), row("Gadget"), unit_item("µABC")], ADMIT),
        c("f2", "dose", "96", "uabc", [q("96"), row("Gadget"), unit_item("\u039cABC")],
          UNIT_INVALID),
    ],
)  # fmt: skip

# the extra check heading_unit_between (#935): a cell of another unit between the heading and
# the value stops the heading cell
BETWEEN_POLICY = {"extra_checks": ["heading_unit_between"]}


def price_field(*labels: str, unit: str = "USD") -> dict[str, Any]:
    return {"type": "number", "unit": unit, "aliases": list(labels), "multiple": True,
            "unit_heading": True}  # fmt: skip


BETWEEN_TEXT = (
    "Item\tUSD\nNorth\t5\nOther\t%\nEast\t6\n\n"
    "Item\tUSD\nNorth\t5\nOther\t$\nWest\t6.1\n\n"
    "Item\tUSD\nNorth\t5\nOther\t€\nCentral\t6.3\n\n"
    "Item\tUSD\nNorth\t5\nOther\t5 kg\nMid\t6.4\n"
)
BETWEEN_SCHEMA = {"fields": {"price": price_field("East", "West", "Central", "Mid")}}


def between_rows(other: tuple[Any, ...]) -> list[dict[str, Any]]:
    """The candidates of 205 and 206. ``other`` is the decision of a value with a cell of another
    unit between it and the heading."""
    return [
        c("u1", "price", "6", "USD", [q("6"), row("East"), unit_item("USD", 1)], other),
        c("u2", "price", "6.1", "USD", [q("6.1"), row("West"), unit_item("USD", 2)]),
        c("u4", "price", "6.3", "USD", [q("6.3"), row("Central"), unit_item("USD", 3)], other),
        c("u5", "price", "6.4", "USD", [q("6.4"), row("Mid"), unit_item("USD", 4)], other),
    ]  # fmt: skip


vector(
    "205-unit-heading-between",
    "With the extra check heading_unit_between, a cell of another unit in the column between the "
    "heading and the value stops the heading cell: % and € between a USD heading and the value, "
    "and kg in a cell with a number. A cell of the same unit, $, does not stop it (SPEC "
    "§2.4, §4.6, #935).",
    BETWEEN_TEXT,
    BETWEEN_SCHEMA,
    between_rows(UNIT_INVALID),
    policy=BETWEEN_POLICY,
)

vector(
    "206-unit-heading-between-absent",
    "The packet of 205 without the extra check. Rule 5 of column items lets each of these cells "
    "stand between, so each unit item passes, as in groundgate 1.3.0 (SPEC §4.6, #935).",
    BETWEEN_TEXT,
    BETWEEN_SCHEMA,
    between_rows(ADMIT),
)

vector(
    "207-unit-heading-between-within",
    "With the extra check, a form of another unit that lies within a form of the field's unit "
    "does not count: the cell C$5 holds the $ of USD within the form C$ of CAD, so it does not "
    "stop a CAD heading. A $ alone is a form of USD, and it stops it (SPEC §4.6, #935).",
    "Item\tCAD\nNorth\t5\nOther\tC$5\nEast\t6\n\nItem\tCAD\nNorth\t5\nOther\t$\nWest\t7\n",
    {"fields": {"price": price_field("East", "West", unit="CAD")},
     "units": {"CAD": {"prefix": ["C$"], "suffix": ["CAD"]}}},
    [
        c("v1", "price", "6", "CAD", [q("6"), row("East"), unit_item("CAD", 1)]),
        c("v2", "price", "7", "CAD", [q("7"), row("West"), unit_item("CAD", 2)], UNIT_INVALID),
    ],
    policy=BETWEEN_POLICY,
)  # fmt: skip

# the heading cell on a new page (#934): a heading line can start with a page break
PH = "Item\tRate (%)"  # the heading line
PR = "North\t0.5"  # a data row of page 1
PS = "East\t0.6"  # a data row of page 2
PV = "South\t0.7"  # the value's line
PAGE_TEXT = f"{PH}\n{PR}\n\f{PH}\n{PV}\n"  # the table continues on page 2
INTRO_TEXT = f"Intro\n\f{PH}\n{PV}\n"  # the table starts on page 2


def page_field(**member: Any) -> dict[str, Any]:
    return {"fields": {"rate": {"type": "number", "unit": "%", "aliases": ["South"],
                                "multiple": True, "unit_heading": True, **member}}}  # fmt: skip


PAGE_START = page_field(unit_heading_page_start=True)


def page_value(cid: str, unit: Any = None, expect: tuple[Any, ...] = ADMIT,
               value: str = "0.7", label: bool = True) -> dict[str, Any]:  # fmt: skip
    """A candidate for 0.7 at South, with the unit item ``unit`` (default: the last Rate (%))."""
    evidence = [q(value)] + ([row("South")] if label else [])
    if unit is not False:
        evidence.append(unit if unit is not None else unit_item("Rate (%)", 2))
    return c(cid, "rate", value, "%", evidence, expect)


def page_vector(name: str, description: str, text: str, *cands: dict[str, Any],
                schema: dict[str, Any] = PAGE_START, **extra: Any) -> None:  # fmt: skip
    vector(name, description + " (SPEC §2.3, §4.6, #934).", text, schema, list(cands), **extra)


page_vector(
    "208-unit-heading-page-start",
    "With unit_heading_page_start, a heading line can start a page. After a line with no tab, the "
    "page break is the start of the line, so the heading gives the unit",
    INTRO_TEXT,
    page_value("p1", unit_item("Rate (%)")),
)
page_vector(
    "209-unit-heading-page-start-absent",
    "The packet of 208 without unit_heading_page_start, and with the member false. The page break "
    "stops the heading cell, as in groundgate 1.3.0",
    INTRO_TEXT,
    page_value("p1", unit_item("Rate (%)"), UNIT_INVALID),
    schema=page_field(),
)
page_vector(
    "210-unit-heading-page-start-false",
    "The member false is the member absent: the page break stops the heading cell",
    INTRO_TEXT,
    page_value("p1", unit_item("Rate (%)"), UNIT_INVALID),
    schema=page_field(unit_heading_page_start=False),
)
page_vector(
    "211-unit-heading-continued",
    "A table continues on page 2 under a repeated heading: the line before the heading is a data "
    "row of page 1, and the first line before the data rows that is not a data row is the same "
    "heading. The repeated heading gives the unit. The unit item can cite the whole heading line, "
    "and with offsets it can also cite the page break at its start. A quote with no offsets finds "
    "the repeated heading",
    PAGE_TEXT,
    page_value("p1"),
    page_value("p2", unit_item(PH, 2)),
    page_value("p3", q(f"\f{PH}", role="unit")),
    page_value("p4", {"role": "unit", "text": "Rate (%)"}),
)
page_vector(
    "212-unit-heading-continued-absent",
    "The packet of 211 without unit_heading_page_start. Each unit item fails, as in groundgate "
    "1.3.0",
    PAGE_TEXT,
    page_value("p1", None, UNIT_INVALID),
    page_value("p2", unit_item(PH, 2), UNIT_INVALID),
    page_value("p3", q(f"\f{PH}", role="unit"), UNIT_INVALID),
    page_value("p4", {"role": "unit", "text": "Rate (%)"}, UNIT_INVALID),
    schema=page_field(),
)
page_vector(
    "213-unit-heading-continued-refused",
    "The heading cell of page 1 gives no unit to a value on page 2. An item with no form of the "
    "cell above the value, an item that ends after the heading line, a missing unit item and a "
    "missing field item fail as in groundgate 1.3.0",
    PAGE_TEXT,
    page_value("r1", unit_item("Rate (%)", 1), UNIT_INVALID),
    page_value("r2", q("Item", 2, role="unit"), UNIT_INVALID),
    page_value("r3", q(f"{PH}\n", 2, NO_TEXT, role="unit"), UNIT_INVALID),
    page_value("r4", False, (REVIEW, ["PART_MISSING"], ["unit"])),
    page_value("r5", None, UNIT_INVALID, label=False),
)
for n, (why, text) in enumerate(
    (
        (
            "a page break inside the first word of the heading line",
            f"{PH}\n{PR}\nI\ftem\tRate (%)\n{PV}\n",
        ),
        ("a page break at the end of the heading line", f"{PH}\n{PR}\n\f{PH}\f\n{PV}\n"),
        ("two page breaks at the start of the heading line", f"{PH}\n{PR}\n\f\f{PH}\n{PV}\n"),
        (
            "a page break before the token on the value's line",
            f"{PH}\n{PR}\n\f{PH}\nSouth\t\f0.7\n",
        ),
        ("a blank line between the heading line and the value", f"{PH}\n{PR}\n\f{PH}\n\n{PV}\n"),
        ("another heading on page 1", f"{PH}\n{PR}\n\fGroup\tRate (%)\n{PV}\n"),
        ("a note mark on the repeated heading", f"{PH}\n{PR}\n\fItem*\tRate (%)\n{PV}\n"),
        ("another number of slots", f"{PH}\n{PR}\n\fItem\tRate (%)\tCount\nSouth\t0.7\t8\n"),
        (
            "a row that is not a data row before the heading",
            f"{PH}\n{PR}\nOther\t2024 (%)\n{PS}\n\f{PH}\n{PV}\n",
        ),
        (
            "a row that is not a data row after the heading",
            f"{PH}\n{PR}\n\f{PH}\nOther\t%\n{PS}\n{PV}\n",
        ),
        ("a row with a word after the heading", f"{PH}\n{PR}\n\f{PH}\nEast\tNominal\n{PV}\n"),
        (
            "another heading on page 2 of three pages",
            f"{PH}\n{PR}\n\fGroup\tRate (%)\n{PS}\n\f{PH}\n{PV}\n",
        ),
        ("a repeated heading after a data row with no page break", f"{PH}\n{PR}\n{PH}\n{PV}\n"),
        ("a value cell that holds a note mark", f"{PH}\n{PR}\n\f{PH}\nSouth\t0.7*\n"),
        ("no heading on page 2", f"{PH}\n{PR}\n\f{PV}\n"),
    ),
    start=214,
):
    page_vector(
        f"{n}-unit-heading-page-start-refused",
        f"The heading cell on a new page gives no unit with {why}",
        text,
        page_value("r1", {"role": "unit", "text": "Rate (%)"}, UNIT_INVALID),
    )
page_vector(
    "229-unit-heading-page-start-passes",
    "These layouts pass: a data row on page 2 between the heading and the value, two data rows on "
    "page 1, three pages that each repeat the heading, a section line or a blank line before the "
    "heading on page 2, and an earlier table of another heading in the same document",
    f"Item\tCount\nWest\t2\n\n{PH}\n{PR}\n{PS}\n\f{PH}\nEast\t0.8\nSouth\t0.71\n"
    f"\f{PH}\nEast\t0.9\n\f{PH}\nSouth\t0.72\n\n"
    f"Section B\n\f{PH}\nSouth\t0.73\n\n\f{PH}\nSouth\t0.74\n",
    *(
        page_value(f"a{i}", {"role": "unit", "text": "Rate (%)"}, value=v)
        for i, v in enumerate(("0.71", "0.72", "0.73", "0.74"), start=1)
    ),
)
page_vector(
    "230-unit-heading-page-start-symbol",
    "A cell with only a unit form is not a data row. So a $ row between the earlier heading and "
    "the repeated one stops the walk at the nearer line, and a $ row between the heading and the "
    "value stops the heading cell. With no such row, the heading on page 2 gives the unit",
    "Item\t$\nNorth\t5\nEast\t6\n\fItem\t$\nSouth\t7\n\n"
    "Item\t$\nNorth\t5\nOther\t$\nEast\t6\n\fItem\t$\nSouth\t8\n\n"
    "Item\t$\nNorth\t5\nEast\t6\n\fItem\t$\nOther\t$\nSouth\t9\n",
    c("s1", "price", "7", "USD", [q("7"), row("South"), unit_item("$", 2)]),
    c("s2", "price", "8", "USD", [q("8"), row("South"), unit_item("$", 5)], UNIT_INVALID),
    c("s3", "price", "9", "USD", [q("9"), row("South"), unit_item("$", 7)], UNIT_INVALID),
    schema={"fields": {"price": {**price_field("South"), "unit_heading_page_start": True}}},
)
page_vector(
    "231-unit-heading-page-start-doubt",
    "A doubt span that counts on the earlier heading stops the heading cell: the earlier heading "
    "proves that the table continues. A doubt span on the cited heading gives READ_DOUBT, as "
    "before",
    PAGE_TEXT,
    page_value("d1", None, UNIT_INVALID),
    doubt=[doubt("%", 0.5, 1)],
)
page_vector(
    "232-unit-heading-page-start-doubt-cited",
    "A doubt span that counts on the cited heading of page 2 gives READ_DOUBT, and the unit item "
    "passes",
    PAGE_TEXT,
    page_value("d1", None, (REVIEW, ["READ_DOUBT"])),
    doubt=[doubt("%", 0.5, 2)],
)
page_vector(
    "233-unit-heading-page-start-other-unit",
    "A form of another unit next to the token rejects the value, as before",
    PAGE_TEXT.replace(PV, "South\t$0.7"),
    c(
        "x1",
        "rate",
        "0.7",
        "%",
        [q("$0.7"), row("South"), unit_item("Rate (%)", 2)],
        ("rejected", ["UNIT_NOT_IN_EVIDENCE"]),
    ),
)

for name, why, spec in (
    (
        "page-start-without-heading",
        "is true on a field without unit_heading",
        {"type": "number", "unit": "%", "unit_heading_page_start": True},
    ),
    (
        "page-start-false-without-heading",
        "is false on a field without unit_heading",
        {"type": "number", "unit": "%", "unit_heading_page_start": False},
    ),
    (
        "page-start-heading-false",
        "is true on a field with unit_heading false",
        {"type": "number", "unit": "%", "unit_heading": False, "unit_heading_page_start": True},
    ),
    (
        "page-start-string",
        "is a string",
        {"type": "number", "unit": "%", "unit_heading": True, "unit_heading_page_start": "true"},
    ),
    (
        "page-start-number",
        "is a number",
        {"type": "number", "unit": "%", "unit_heading": True, "unit_heading_page_start": 1},
    ),
    (
        "page-start-null",
        "is null",
        {"type": "number", "unit": "%", "unit_heading": True, "unit_heading_page_start": None},
    ),
    (
        "page-start-passage",
        "is on a passage field",
        {"type": "passage", "unit_heading_page_start": False},
    ),
):
    INVALID.append(
        {
            "name": f"field-unit-heading-{name}",
            "description": f"A field's unit_heading_page_start {why} (SPEC §2.3, #934).",
            "document": BAD_DOC,
            "schema": {"fields": {"fee": spec}},
            "policy": {},
        }
    )

receipt_vector(
    "receipt-16-unit-heading-page-start",
    "A field with `unit_heading_page_start` true, and a field with it false (#934). The schema "
    "after defaults holds the member only when it is true, so `schema_sha256` covers it. The unit "
    "item of the value on page 2 passes at the repeated heading.",
    {"document": "Item\tRate (%)\nNorth\t5\n\fItem\tRate (%)\nSouth\t7\n",
     "schema": {"fields": {
         "rate": {"type": "integer", "unit": "%", "aliases": ["South"], "unit_heading": True,
                  "unit_heading_page_start": True},
         "count": {"type": "integer", "unit": "%", "unit_heading": True,
                   "unit_heading_page_start": False}}},
     "candidates": [{"id": "u1", "field": "rate", "value": 7, "unit": "%",
                     "evidence": [{"start": 43, "end": 44, "text": "7"},
                                  {"role": "field", "start": 37, "end": 42, "text": "South"},
                                  {"role": "unit", "start": 28, "end": 36, "text": "Rate (%)"}]}]},
    [decided("u1", "rate", "admitted", [], "7", "%", "document", (43, 44),
             parts=[part("unit", 28, 36), part("field", 37, 42)])],
    (1, 0, 0),
    {"fields": {"rate": {**after(type="integer", unit="%", aliases=["South"]),
                         "unit_heading": True, "unit_heading_page_start": True},
                "count": {**after(type="integer", unit="%"), "unit_heading": True}},
     "units": {}},
)  # fmt: skip

receipt_vector(
    "receipt-17-unit-heading-page-start-absent",
    "The packet of receipt-16 without `unit_heading_page_start` (#934). This is the receipt of "
    "groundgate 1.3.0: the unit item fails at the page break.",
    {"document": "Item\tRate (%)\nNorth\t5\n\fItem\tRate (%)\nSouth\t7\n",
     "schema": {"fields": {
         "rate": {"type": "integer", "unit": "%", "aliases": ["South"], "unit_heading": True}}},
     "candidates": [{"id": "u1", "field": "rate", "value": 7, "unit": "%",
                     "evidence": [{"start": 43, "end": 44, "text": "7"},
                                  {"role": "field", "start": 37, "end": 42, "text": "South"},
                                  {"role": "unit", "start": 28, "end": 36, "text": "Rate (%)"}]}]},
    [decided("u1", "rate", REVIEW, ["UNIT_CITATION_INVALID"], "7", "%", "document", (43, 44),
             parts=[part("unit", 28, 36, False), part("field", 37, 42)],
             evidence_units=units(43, 44))],
    (0, 1, 0),
    {"fields": {"rate": {**after(type="integer", unit="%", aliases=["South"]),
                         "unit_heading": True}},
     "units": {}},
)  # fmt: skip

receipt_vector(
    "receipt-18-heading-unit-between",
    "The policy names `heading_unit_between` (#935). The policy after defaults holds the name, so "
    "the policy digest covers it. No cell of another unit is between the heading and the value, "
    "so the unit item passes.",
    {"document": "Item\tUSD\nNorth\t5\nEast\t6\n",
     "schema": {"fields": {
         "price": {"type": "integer", "unit": "USD", "aliases": ["East"], "unit_heading": True}}},
     "policy": {"extra_checks": ["heading_unit_between"]},
     "candidates": [{"id": "u1", "field": "price", "value": 6, "unit": "USD",
                     "evidence": [{"start": 22, "end": 23, "text": "6"},
                                  {"role": "field", "start": 17, "end": 21, "text": "East"},
                                  {"role": "unit", "start": 5, "end": 8, "text": "USD"}]}]},
    [decided("u1", "price", "admitted", [], "6", "USD", "document", (22, 23),
             parts=[part("unit", 5, 8), part("field", 17, 21)])],
    (1, 0, 0),
    {"fields": {"price": {**after(type="integer", unit="USD", aliases=["East"]),
                          "unit_heading": True}},
     "units": {}},
    policy_after={**PROFILE_POLICY, "extra_checks": ["heading_unit_between"]},
)  # fmt: skip

for name, why, spec in (
    ("not-a-boolean", "is not a boolean", {"type": "number", "unit": "%", "unit_heading": "yes"}),
    ("without-unit", "is true on a field without a unit", {"type": "number", "unit_heading": True}),
):
    INVALID.append(
        {
            "name": f"field-unit-heading-{name}",
            "description": f"A field's unit_heading {why} (SPEC §2.3, #920).",
            "document": BAD_DOC,
            "schema": {"fields": {"fee": spec}},
            "policy": {},
        }
    )

receipt_vector(
    "receipt-15-unit-heading",
    "A field with `unit_heading` true, and a field with it false (#920). The schema after defaults "
    "holds the member only when it is true, so `schema_sha256` covers it.",
    {"document": "Product\tPercent\nGadget\t7\n",
     "schema": {"fields": {
         "rate": {"type": "integer", "unit": "%", "unit_heading": True},
         "count": {"type": "integer", "unit_heading": False}}},
     "candidates": [{"id": "u1", "field": "count", "value": 7,
                     "evidence": [{"start": 23, "end": 24, "text": "7"}]}]},
    [decided("u1", "count", "admitted", [], "7", None, "document", (23, 24))],
    (1, 0, 0),
    {"fields": {"rate": {**after(type="integer", unit="%"), "unit_heading": True},
                "count": after(type="integer")}, "units": {}},
)  # fmt: skip

receipt_vector(
    "receipt-19-label-any-dash",
    "A passage field with `label_any_dash` true, and one with it false (#942). The schema after "
    "defaults holds the member only when it is true, so `schema_sha256` covers it.",
    {"document": "Part N-P\nBring it back.\n",
     "schema": {"fields": {
         "section": {"type": "passage", "label_any_dash": True},
         "other": {"type": "passage", "label_any_dash": False}}},
     "outline": [{"start": 0, "end": 8, "level": 1}],
     "candidates": [{"id": "p1", "field": "section", "value": "N-P",
                     "evidence": [{"start": 0, "end": 23}]}]},
    [decided("p1", "section", "admitted", [], "N-P", None, "document", (0, 23),
             passage_sha256=spec_digest("passage", {"text": "Part N-P\nBring it back."}))],
    (1, 0, 0),
    {"fields": {"section": {**after(type="passage"), "label_any_dash": True},
                "other": after(type="passage")}, "units": {}},
)  # fmt: skip

receipt_vector(
    "receipt-20-printed-null-words",
    "A string field with `printed_null_words` true, and one with it false (#963). The schema after "
    "defaults holds the member only when it is true, so `schema_sha256` covers it.",
    {"document": "Item\tNone\n",
     "schema": {"fields": {
         "heading": {"type": "string", "printed_null_words": True},
         "other": {"type": "string", "printed_null_words": False}}},
     "candidates": [{"id": "h1", "field": "heading", "value": "None",
                     "evidence": [{"start": 5, "end": 9, "text": "None"}]}]},
    [decided("h1", "heading", "admitted", [], "None", None, "document", (5, 9))],
    (1, 0, 0),
    {"fields": {"heading": {**after(type="string"), "printed_null_words": True},
                "other": after(type="string")}, "units": {}},
)  # fmt: skip


def main() -> None:
    out_dir = HERE / "vectors"
    out_dir.mkdir(exist_ok=True)
    for old in out_dir.glob("*.json"):
        old.unlink()
    for v in VECTORS:
        doc = v["document"]
        refs = {r["id"]: r["text"] for r in v["references"] or []}
        cands, expected = [], []
        for item in v["candidates"]:
            cand = item["candidate"]
            if isinstance(cand, dict):
                cand = {
                    k: resolve(doc, val, refs) if k in ("evidence", "search_region") else val
                    for k, val in cand.items()
                }
            cands.append(cand)
            expected.append(item["expect"])
        body = {
            "name": v["name"],
            "description": v["description"],
            "document": doc,
            "schema": v["schema"],
            "policy": v["policy"],
            **({"document_source": v["document_source"]} if v["document_source"] else {}),
            **({"references": v["references"]} if v["references"] is not None else {}),
            **({"packs": v["packs"]} if v["packs"] is not None else {}),
            **({"doubt": resolve(doc, v["doubt"])} if v["doubt"] is not None else {}),
            **({"completeness": v["completeness"]} if v["completeness"] is not None else {}),
            **({"outline": resolve(doc, v["outline"])} if v["outline"] is not None else {}),
            "candidates": cands,
            **({"judgments": v["judgments"]} if v["judgments"] is not None else {}),
            "expected": {
                "decisions": expected,
                "coverage": v["coverage"],
                **({"relations": v["relations"]} if v["relations"] is not None else {}),
                **({"export": v["export"]} if v["export"] is not None else {}),
                **({"records": v["records"]} if v["records"] is not None else {}),
                **({"checks": v["checks"]} if v["checks"] is not None else {}),
                **({"completeness": v["completeness"]} if v["completeness"] is not None else {}),
                **(
                    {
                        "outline_sha256": spec_digest(
                            "outline", {"outline": resolve(doc, v["outline"])}
                        )
                    }
                    if v["outline"] is not None
                    else {}
                ),
            },
        }
        (out_dir / f"{v['name']}.json").write_text(
            json.dumps(body, indent=None if v["name"] in ONE_LINE else 1, ensure_ascii=False) + "\n"
        )
    inv_dir = HERE / "invalid"
    inv_dir.mkdir(exist_ok=True)
    for inv in INVALID:
        (inv_dir / f"{inv['name']}.json").write_text(
            json.dumps(
                {**inv, "candidates": inv.get("candidates", []), "expected": {"error": True}},
                indent=None if inv["name"] in ONE_LINE else 1,
                ensure_ascii=False,
            )
            + "\n"
        )
    prof_dir = HERE / "profiles"
    prof_dir.mkdir(exist_ok=True)
    for old in prof_dir.glob("*.json"):
        old.unlink()
    for p in PROFILES:
        doc = p["document"]
        if p.get("error"):
            out = {k: v for k, v in p.items() if k != "error"} | {"expected": {"error": True}}
        else:
            cands = [{k: resolve(doc, val) if k == "evidence" else val
                      for k, val in item["candidate"].items()} for item in p["candidates"]]  # fmt: skip
            out = {
                "name": p["name"], "description": p["description"], "document": doc,
                "profile": p["profile"], "candidates": cands,
                "expected": {"decisions": [item["expect"] for item in p["candidates"]],
                             "profile": p["receipt_profile"]},
            }  # fmt: skip
        (prof_dir / f"{p['name']}.json").write_text(
            json.dumps(out, indent=1, ensure_ascii=False) + "\n"
        )
    pin_dir = HERE / "pins"
    pin_dir.mkdir(exist_ok=True)
    for old in pin_dir.glob("*.json"):
        old.unlink()
    for p in PINS:
        doc = p["document"]
        given = {k: p[k] for k in ("name", "description", "document", "schema", "pin")}
        if "document_source" in p:
            given["document_source"] = p["document_source"]
        if p.get("error"):
            out = given | {"candidates": [], "expected": {"error": True}}
        else:
            cands = [{k: resolve(doc, val) if k == "evidence" else val
                      for k, val in item["candidate"].items()} for item in p["candidates"]]  # fmt: skip
            out = given | {
                "candidates": cands,
                "expected": {"decisions": [item["expect"] for item in p["candidates"]],
                             "pin": p["receipt_pin"]},
            }  # fmt: skip
        (pin_dir / f"{p['name']}.json").write_text(
            json.dumps(out, indent=1, ensure_ascii=False) + "\n"
        )
    places_dir = HERE / "places"
    places_dir.mkdir(exist_ok=True)
    for old in places_dir.glob("*.json"):
        old.unlink()
    for p in PLACES:
        doc = p.get("document", PLACE_DOC)
        given = {"name": p["name"], "description": p["description"], "document": doc,
                 "schema": p.get("schema", PLACE_SCHEMA)}  # fmt: skip
        if p.get("error"):
            out = given | {"places": p["places"], "candidates": [], "expected": {"error": True}}
        else:
            places = []
            for word, *box in p["words"]:
                at = len(doc[: doc.index(word)].encode("utf-8"))
                places.append([at, at + len(word.encode("utf-8")), *box])
            if "doubt" in p:
                given["doubt"] = resolve(doc, p["doubt"])
            if "completeness" in p:
                given["completeness"] = p["completeness"]
            if "outline" in p:
                given["outline"] = resolve(doc, p["outline"])
            cands = [{k: resolve(doc, val) if k == "evidence" else val
                      for k, val in item["candidate"].items()} for item in p["candidates"]]  # fmt: skip
            decisions = [{**item["expect"], "locator": loc}
                         for item, loc in zip(p["candidates"], p["locators"], strict=True)]  # fmt: skip
            out = given | {
                "places": places, "candidates": cands,
                "expected": {"decisions": decisions,
                             "places_sha256": spec_digest("places", {"places": places})},
            }  # fmt: skip
        (places_dir / f"{p['name']}.json").write_text(
            json.dumps(out, indent=1, ensure_ascii=False) + "\n"
        )
    exp_dir = HERE / "exports"
    exp_dir.mkdir(exist_ok=True)
    for old in exp_dir.glob("*.json"):
        old.unlink()
    for e in EXPORTS:
        doc = e["document"]
        refs = {r["id"]: r["text"] for r in e["references"] or []}
        answers = [
            {**a, "candidate": {k: resolve(doc, val, refs) if k == "evidence" else val
                                for k, val in a["candidate"].items()}}
            if "candidate" in a else a
            for a in e["answers"]
        ]  # fmt: skip
        out = {
            "name": e["name"], "description": e["description"], "document": doc,
            "schema": e["schema"], "policy": None,
            **({"references": e["references"]} if e["references"] is not None else {}),
            "candidates": [
                {k: resolve(doc, val, refs) if k == "evidence" else val
                 for k, val in item["candidate"].items()}
                for item in e["candidates"]
            ],
            "review_policy": e["review_policy"], "answers": answers,
            "expected": {"decisions": [item["expect"] for item in e["candidates"]],
                         "coverage": e["coverage"], "facts": e["facts"], "open": e["open"]},
        }  # fmt: skip
        (exp_dir / f"{e['name']}.json").write_text(
            json.dumps(out, indent=1, ensure_ascii=False) + "\n"
        )
    audit_dir = HERE / "audit"
    audit_dir.mkdir(exist_ok=True)
    for old in audit_dir.glob("*.json"):
        old.unlink()
    for a in AUDITS:
        (audit_dir / f"{a['name']}.json").write_text(
            json.dumps(a, indent=1, ensure_ascii=False) + "\n"
        )
    events_dir = HERE / "events"
    events_dir.mkdir(exist_ok=True)
    for old in events_dir.glob("*.json"):
        old.unlink()
    for e in EVENTS:
        text = json.dumps(e, indent=1, ensure_ascii=False)
        if any("\ud800" <= ch <= "\udfff" for ch in text):  # keep a lone surrogate escaped
            text = json.dumps(e, indent=1)
        (events_dir / f"{e['name']}.json").write_text(text + "\n")
    api_dir = HERE / "review-api"
    api_dir.mkdir(exist_ok=True)
    for old in api_dir.glob("*.json"):
        old.unlink()
    for r in REVIEW_API:
        (api_dir / f"{r['name']}.json").write_text(
            json.dumps(r, indent=1, ensure_ascii=False) + "\n"
        )
    answer_dir = HERE / "answers"
    answer_dir.mkdir(exist_ok=True)
    for old in answer_dir.glob("*.json"):
        old.unlink()
    for a in ANSWERS + ANSWER_ERRORS:
        (answer_dir / f"{a['name']}.json").write_text(
            json.dumps(a, indent=1, ensure_ascii=False) + "\n"
        )
    receipt_dir = HERE / "receipts"
    receipt_dir.mkdir(exist_ok=True)
    for old in receipt_dir.glob("*.json"):
        old.unlink()
    for r in RECEIPTS:
        (receipt_dir / f"{r['name']}.json").write_text(
            json.dumps(receipt_of(r), indent=1, ensure_ascii=False) + "\n"
        )
    print(
        f"wrote {len(VECTORS)} vectors, {len(INVALID)} invalid packets, "
        f"{len(PROFILES)} profile vectors, {len(PINS)} pin vectors, "
        f"{len(PLACES)} places vectors, {len(EXPORTS)} export vectors, "
        f"{len(AUDITS)} audit vectors, {len(EVENTS)} event vectors, "
        f"{len(REVIEW_API)} review API vectors, {len(RECEIPTS)} receipt vectors "
        f"and {len(ANSWERS) + len(ANSWER_ERRORS)} answer vectors"
    )


if __name__ == "__main__":
    main()
