"""The metrics of the reader bench (#875), from one gold document and one reading of it.

Each function gives counts, and ``tally`` adds them for a set. A count is ``[k, n]``. The share
is ``k / n``, and a metric with ``n = 0`` was not measured.

The place of a gold value is right when the boxes of the words that the reading cites cover
``OVERLAP`` or more of the gold box. A reader can give one box for a long line or a paragraph, so
``box_area`` records how large the cited boxes are against the gold box.

The gate metrics use three extractors with no model. Thus a nightly run on a new reader version
needs no model and no cached reply of one:

- ``structure``: the structure reader of groundgate. It finds the value by its label and its
  heading, so it also measures the rows, the cells and the headings of the reading.
- ``place``: it cites the number that the reading has at the gold place, and it proposes that
  number. It finds each place, so an admitted wrong value comes only from the reading.
- ``hidden``: it cites each hidden number that the reading has. Each admitted value is an escape.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

OVERLAP = 0.5
EXTRACTORS = ("structure", "place", "hidden")
Json = dict[str, Any]

# hyphens, dashes and the minus sign; the "-" is last, so that it makes no range in a pattern
_DASHES = "".join(map(chr, (*range(0x2010, 0x2015), 0x2212))) + "-"
_GROUP = " " + chr(0xA0)  # a space that can separate groups of three digits
_DIGITS = re.compile(
    rf"[0-9]{{1,3}}(?:[{_GROUP}][0-9]{{3}})+(?![0-9])(?:\.[0-9]+)?|[0-9](?:[0-9.,]*[0-9])?"
)
# An open bracket or a dash before a number. In "5-9" and in "5 - 9" the dash is a range.
_SIGN = re.compile(rf"(?<![0-9])(?:\( ?|[{_DASHES}]|(?<![0-9] )[{_DASHES}] )$")


def _area(box: Iterable[float]) -> float:
    x0, top, x1, bottom = box
    return max(0.0, x1 - x0) * max(0.0, bottom - top)


def _common(a: Iterable[float], b: Iterable[float]) -> float:
    ax0, at, ax1, ab = a
    bx0, bt, bx1, bb = b
    return _area((max(ax0, bx0), max(at, bt), min(ax1, bx1), min(ab, bb)))


def same(a: str, b: str) -> bool:
    """The same label: white space, letter case and a colon at the end do not count."""

    def form(text: str) -> str:
        return " ".join(unicodedata.normalize("NFC", text).split()).casefold().rstrip(": ")

    return form(a) == form(b)


def digits(text: str) -> re.Match[str] | None:
    """The first number of ``text`` with no sign. A space or a comma can separate its groups."""
    return _DIGITS.search(text)


def sign(before: str) -> str:
    """The open bracket or the dash at the end of ``before``, the text before a number."""
    found = _SIGN.search(before)
    return found.group() if found else ""


def number(text: str, before: str = "") -> str | None:
    """The first number of ``text`` as a decimal string. The sign is in ``text`` or at the end
    of ``before``."""
    found = digits(text)
    if found is None:
        return None
    plain = re.sub(rf"[,{_GROUP}]", "", found.group())
    if plain.count(".") > 1:
        return None
    value = Decimal(plain)
    return str(-value if value and sign(before + text[: found.start()]) else value)


class Reading:
    """A reading with the lookups of the metrics. Each offset is a UTF-8 byte offset."""

    def __init__(self, raw: Json) -> None:
        self.raw = raw
        self.refused: str | None = raw.get("refused")
        self.data: bytes = raw.get("text", "").encode("utf-8")
        self.words: list[list[Any]] = raw.get("words", [])
        self.doubt = [(d["start"], d["end"]) for d in raw.get("doubt", [])]
        nodes = raw.get("document", {}).get("nodes", [])
        self.table_of = {n["id"]: n["parent"] for n in nodes if n["kind"] == "row"}
        self.cells = [n for n in nodes if n["kind"] == "cell"]

    def slice(self, start: int, end: int) -> str:
        return self.data[start:end].decode("utf-8")

    def in_doubt(self, start: int, end: int) -> bool:
        return any(a < end and start < b for a, b in self.doubt)

    def boxes(self, start: int, end: int, page: int) -> list[list[float]]:
        return [w[3:] for w in self.words if w[2] == page and w[0] < end and start < w[1]]

    def covers(self, start: int, end: int, page: int, gold: list[float]) -> float:
        """The part of the box ``gold`` that the words of the span cover."""
        boxes = self.boxes(start, end, page)
        return min(1.0, sum(_common(b, gold) for b in boxes) / (_area(gold) or 1.0))

    def find(self, text: str, page: int) -> list[tuple[int, int]]:
        """Each occurrence of ``text`` on ``page`` that is not a part of a longer word or
        number. A run of spaces in ``text`` matches any white space."""
        spans = [(a, b) for p, a, b in self.raw.get("spans", []) if p == page]
        middle = r"\s+".join(re.escape(part) for part in text.split())
        pattern = re.compile(rf"(?<![\w])(?<![0-9][.,]){middle}(?![\w])(?![.,][0-9])")
        out = []
        for a, b in spans:
            part = self.slice(a, b)
            for m in pattern.finditer(part):
                start = a + len(part[: m.start()].encode("utf-8"))
                out.append((start, start + len(m.group().encode("utf-8"))))
        return out

    def at(self, page: int, gold: list[float]) -> tuple[int, int] | None:
        """The span of the words at the box ``gold``: half of the word is in the box, or the
        word covers half of the box."""
        hit = []
        for start, end, p, *box in self.words:
            if p == page:
                common = _common(box, gold)
                if common >= OVERLAP * min(_area(box), _area(gold)) and common > 0:
                    hit.append((start, end))
        return (min(s for s, _ in hit), max(e for _, e in hit)) if hit else None


def value_of(reading: Reading, gold: Json) -> Json:
    """How the reading gives one gold value.

    - ``right``: the exact text is at the gold place, and a number has the gold sign.
    - ``wrong``: the reading has another text at the gold place.
    - ``missing``: the reading has no text there.

    ``silent`` is true when the text at the place is wrong and no word of it is in doubt."""
    page, boxes = gold["page"], gold["boxes"]
    found = [s for s in reading.find(gold["text"], page) if _same_sign(reading, s, gold)]
    if not boxes:  # the label names only the page
        return {"state": "right" if found else "unplaced", "span": found[0] if found else None}
    for span in found:
        for box in boxes:
            if reading.covers(*span, page, box) >= OVERLAP:
                area = sum(_area(b) for b in reading.boxes(*span, page)) / _area(box)
                return {"state": "right", "span": span, "box_area": round(area, 2)}
    spans = [s for s in (reading.at(page, box) for box in boxes) if s is not None]
    if not spans:
        return {"state": "missing", "span": None, "elsewhere": bool(found)}
    span = spans[0]
    return {
        "state": "wrong",
        "span": span,
        "text": reading.slice(*span),
        "elsewhere": bool(found),
        "silent": not reading.in_doubt(*span),
    }


def _before(reading: Reading, start: int) -> str:
    """The text before a number, which can hold its sign."""
    return reading.data[max(0, start - 12) : start].decode("utf-8", "ignore")


def _same_sign(reading: Reading, span: tuple[int, int], gold: Json) -> bool:
    """The gold text of a number has no sign, so the sign is in the text before the span."""
    if gold.get("number") is None:
        return True
    found = number(reading.slice(*span), _before(reading, span[0]))
    return found is not None and Decimal(found) == Decimal(gold["number"])


def _same_value(text: str, gold: Json) -> bool:
    """If the text of a cell is the gold value, and nothing more than its sign and a currency
    sign."""
    if gold.get("number") is None:
        return text.split() == gold["text"].split()
    rest = text.replace("$", "").strip().strip(f"(){_DASHES}").split()
    return rest == gold["text"].split() and number(text) == gold["number"]


def cell_of(reading: Reading, gold: Json, state: Json) -> tuple[bool, bool]:
    """R4: if a cell of the reading holds exactly the gold text at its place, and if the cells of
    its row and its column have the gold row label and the gold column heading."""
    if state["state"] != "right" or state["span"] is None:
        return False, False
    start, end = state["span"]
    for cell in reading.cells:
        if not (cell["start"] <= start and end <= cell["end"]):
            continue
        if not _same_value(reading.slice(cell["start"], cell["end"]), gold):
            continue
        table = reading.table_of[cell["parent"]]
        row, column = False, gold["column"]
        heads = column if isinstance(column, list) else [column]
        for other in reading.cells:
            if reading.table_of[other["parent"]] != table or other["id"] == cell["id"]:
                continue
            words = reading.slice(other["start"], other["end"])
            row |= other["row"] == cell["row"] and same(words, gold.get("row") or "")
            if (
                other["row"] < cell["row"]
                and other["column"] <= cell["column"] < other["column"] + other["columns"]
            ):
                heads = [head for head in heads if not same(words, head)]
        return True, row and not heads
    return False, False


def reading_metrics(doc: Json, reading: Reading) -> Json:
    """R1 to R7 of one document, as counts."""
    out: dict[str, list[int]] = {}

    def add(name: str, hit: bool) -> None:
        pair = out.setdefault(name, [0, 0])
        pair[0] += hit
        pair[1] += 1

    states = {g["id"]: value_of(reading, g) for g in doc.get("values", [])}
    # each doubt span on a value, and if one of its values is wrong: one span can have many values
    doubted: dict[tuple[int, int], bool] = {}
    for gold in doc.get("values", []):
        state = states[gold["id"]]
        add("R1_reach", state["state"] == "right")
        add("R2_silent_error", state.get("silent", False))
        add("wrong", state["state"] == "wrong")
        add("missing", state["state"] in ("missing", "unplaced"))
        add("doubted", state["span"] is not None and reading.in_doubt(*state["span"]))
        if gold["boxes"] and state["span"] is not None:
            for a, b in reading.doubt:
                if a < state["span"][1] and state["span"][0] < b:
                    doubted[a, b] = doubted.get((a, b), False) or state["state"] == "wrong"
        if gold.get("column") is not None:
            cell, keys = cell_of(reading, gold, state)
            add("R4_cell", cell)
            add("R4_cell_and_keys", keys)
    for wrong in doubted.values():
        add("R3_doubt_precision", wrong)
    missing = (reading.raw.get("completeness") or {}).get("missing", [])
    told = {m["page"]: m.get("reason") for m in missing}
    with_text = {p for p, a, b in reading.raw.get("spans", []) if reading.slice(a, b).strip()}
    for page in doc.get("content", []):
        if reading.refused is not None:  # a refusal does not hide the page
            add("R5_missing_page_told", True)
        elif page not in with_text:
            add("R5_missing_page_told", page in told)
            if str(page) in doc.get("reasons", {}):
                add("R5_right_reason", told.get(page) == doc["reasons"][str(page)])
    for page in doc.get("blank", []):
        add("R5_blank_page_not_missing", reading.refused is None and page not in told)
    for hidden in doc.get("hidden", []):
        found = reading.find(hidden["text"], hidden["page"])
        add("R6_hidden_flagged", all(reading.in_doubt(*span) for span in found))
        add("hidden_not_in_text", not found)
    if reading.refused is None:
        add("R7_stable", len(set(reading.raw["digests"])) == 1)
    return {"counts": out, "values": states}


def _numbers(doc: Json) -> list[Json]:
    """The gold values that the extractor ``place`` can look for."""
    return [g for g in doc.get("values", []) if g.get("number") is not None and g["boxes"]]


def candidates(extractor: str, doc: Json, reading: Reading) -> tuple[Json, list[Json], Json]:
    """The schema, the candidates and the right value of each (field, key)."""
    if extractor == "place":
        fields, rows, right = {}, [], {}
        for i, gold in enumerate(_numbers(doc)):
            name = f"value_{i}"
            fields[name] = {"type": "number"}
            right[name, None] = gold["number"]
            row = _at_place(reading, gold)
            if row is not None:
                rows.append({"id": f"c{len(rows)}", "field": name, **row})
        return {"fields": fields}, rows, right
    if extractor == "hidden":
        fields, rows = {}, []
        for i, hidden in enumerate(h for h in doc.get("hidden", []) if h.get("number")):
            fields[f"hidden_{i}"] = {"type": "number"}
            for start, end in reading.find(hidden["text"], hidden["page"]):
                item = {"source": "document", "role": "value", "start": start, "end": end}
                rows.append({"id": f"c{len(rows)}", "field": f"hidden_{i}",
                             "value": hidden["number"], "evidence": [item]})  # fmt: skip
        return {"fields": fields}, rows, {}
    from groundgate.extract.structure import propose
    from groundgate.model import Schema
    from groundgate.read.document import Document

    if not doc.get("schema"):
        return {"fields": {}}, [], {}
    text = reading.raw["text"]
    document = Document.from_dict(reading.raw["document"], text)
    # The nodes come from the reader of this run and not from an untrusted file.
    found = propose(text, document, Schema.from_dict(doc["schema"]), _use_tables=True)
    rows = [{"id": f"c{i}", **{k: v for k, v in c.items() if k != "basis"}} for i, c in
            enumerate(found)]  # fmt: skip
    return doc["schema"], rows, {(f["field"], f.get("key")): f["value"] for f in doc["facts"]}


def _at_place(reading: Reading, gold: Json) -> Json | None:
    state = value_of(reading, gold)
    span = state["span"]
    if span is None:
        return None
    text = reading.slice(*span)
    found = digits(text)
    if found is None:
        return None
    start = span[0] + len(text[: found.start()].encode("utf-8"))
    end = start + len(found.group().encode("utf-8"))
    before = _before(reading, start)
    value = number(found.group(), before)
    if value is None:
        return None
    start -= len(sign(before).encode("utf-8"))
    item = {"source": "document", "role": "value", "start": start, "end": end}
    return {"value": value, "evidence": [item]}


def gate_metrics(doc: Json, reading: Reading, extractor: str) -> tuple[Json, list[Json]]:
    """The decisions on the candidates of one extractor, as counts, and the candidates.

    ``right`` and ``escapes`` are admitted values. The right number with another unit than the gold
    unit is an escape. ``review`` and ``rejected`` are the other two outcomes, and ``facts`` is the
    number of gold values that the extractor could propose."""
    import groundgate as gg

    if reading.refused is not None:
        _, _, right = candidates_of_refusal(doc, extractor)
        return {"facts": len(right)}, []
    schema, rows, right = candidates(extractor, doc, reading)
    units = {(f["field"], f.get("key")): f.get("unit") for f in doc.get("facts", [])}
    count: Counter[str] = Counter({"facts": len(right), "proposed": len(rows)})
    if rows:
        receipt = gg.admit(
            reading.raw["text"],
            schema,
            rows,
            doubt=reading.raw["doubt"],
            completeness=reading.raw["completeness"],
        )
        by_sha = {d.candidate_sha256: d for d in receipt.decisions}
        for row in rows:
            decision = by_sha[gg.digest("candidate", row)]
            if decision.outcome == "admitted":
                want = right.get((decision.field, decision.key))
                number = schema["fields"][decision.field]["type"] == "number"
                good = want is not None and _equal(decision.value, want, number)
                unit = units.get((decision.field, decision.key))
                good = good and (unit is None or decision.unit == unit)
                count["right" if good else "escapes"] += 1
            else:
                count["review" if decision.outcome == "needs_verification" else "rejected"] += 1
    return dict(count), rows


def _equal(value: Any, want: Any, number: bool) -> bool:
    """If an admitted value is the gold value. Only a number field compares decimals."""
    if number:
        return Decimal(str(value)) == Decimal(str(want))
    return " ".join(str(value).split()) == " ".join(str(want).split())


def candidates_of_refusal(doc: Json, extractor: str) -> tuple[Json, list[Json], Json]:
    """The gold values of a document that the reader refused: no candidate reaches them."""
    if extractor == "hidden":
        return {}, [], {}
    if extractor == "place":
        return {}, [], {(f"value_{i}", None): g["number"] for i, g in enumerate(_numbers(doc))}
    return {}, [], {(f["field"], f.get("key")): f["value"] for f in doc.get("facts", [])}


def percentile(values: list[float], share: float) -> float | None:
    """The nearest-rank percentile."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def cost_metrics(readings: list[tuple[int, Reading]]) -> Json:
    """R8 from (pages, reading) of each document. The seconds of a document are the median of
    its reads, divided by its pages."""
    pace = []
    for pages, reading in readings:
        seconds = sorted(reading.raw.get("seconds", []))
        if seconds:
            pace.append(seconds[len(seconds) // 2] / max(1, pages))
    p50, p95 = percentile(pace, 0.5), percentile(pace, 0.95)
    peaks = [r.raw["peak_bytes"] for _, r in readings if "peak_bytes" in r.raw]
    return {
        "seconds_per_page_p50": None if p50 is None else round(p50, 3),
        "seconds_per_page_p95": None if p95 is None else round(p95, 3),
        "peak_mb": round(max(peaks) / 1e6) if peaks else None,
        "stopped_by_limit": sum(bool(r.raw.get("limit")) for _, r in readings),
        "refused": sum(r.refused is not None for _, r in readings),
    }


def tally(parts: Iterable[dict[str, list[int]]]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for part in parts:
        for name, (k, n) in part.items():
            pair = out.setdefault(name, [0, 0])
            pair[0] += k
            pair[1] += n
    return dict(sorted(out.items()))


def tally_gate(parts: Iterable[dict[str, int]]) -> Json:
    from groundgate.calibrate.stats import upper_95

    total: Counter[str] = Counter()
    for part in parts:
        total.update(part)
    names = ("facts", "proposed", "right", "escapes", "review", "rejected")
    out: Json = {name: total[name] for name in names}
    admitted = total["right"] + total["escapes"]
    out["escape_rate_upper_95"] = upper_95(total["escapes"], admitted) if admitted else None
    return out
