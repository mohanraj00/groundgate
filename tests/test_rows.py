"""A null member at a cell with text (SPEC §4.12, spec 1.0, #820)."""

from __future__ import annotations

import time
from typing import Any

import groundgate as gg
from groundgate.model import Schema
from groundgate.read.document import read_document
from groundgate.records import Value
from groundgate.records import decide as decide_records
from groundgate.rows import Page, Row, unread
from groundgate.text import key_mentions

UNREAD = "RECORD_MEMBER_UNREAD"
STATS: dict[str, Any] = {"fields": {"stats": {"type": "record", "members": {
    "item": {"type": "string", "aliases": ["Item"]},
    "y2024": {"type": "number", "aliases": ["2024"]},
    "y2025": {"type": "number", "aliases": ["2025"]}}}}}  # fmt: skip


def cand(cid: str, member: str, record: str, value: str, **extra: Any) -> dict[str, Any]:
    item = {"source": "document", "role": "value", "text": value}
    return {"id": cid, "field": f"stats.{member}", "value": value, "record": record,
            "evidence": [item], **extra}  # fmt: skip


def records(text: str, cands: list[dict[str, Any]], **kw: Any) -> dict[str, dict[str, Any]]:
    receipt = gg.admit(text, STATS, cands, **kw).to_dict()
    return {line["record"]: line for line in receipt["records"]}


def table(*rows: tuple[str, str, str]) -> list[dict[str, Any]]:
    """Candidates for each (record, member, value)."""
    return [cand(f"c{i}", m, r, v) for i, (r, m, v) in enumerate(rows)]


# ---------------------------------------------------------------- records.decide


def test_decide_adds_the_code_and_the_spans() -> None:
    schema = Schema.from_dict(STATS)
    doc = ("document", None)
    values = {("stats", "r1"): [Value("item", "Mine", doc, "document", None, False)]}
    lines, _ = decide_records(schema, [("stats", "r1")], values, {}, None,
                              {("stats", "r1"): {"y2025": (10, 15), "y2024": (4, 7)}})  # fmt: skip
    (line,) = lines
    assert line.outcome == "needs_verification"
    assert line.codes == (UNREAD,)
    assert line.unread == (("y2024", (4, 7)), ("y2025", (10, 15)))  # the order of the schema
    assert line.to_dict()["unread"] == {"y2024": {"start": 4, "end": 7},
                                        "y2025": {"start": 10, "end": 15}}  # fmt: skip


def test_decide_gives_no_code_to_a_missing_or_mixed_record() -> None:
    raw = {"fields": {"stats": {"type": "record", "members": {
        "item": {"type": "string", "required": True}, "y2024": {"type": "number"}}}}}  # fmt: skip
    schema = Schema.from_dict(raw)
    spans = {("stats", "r1"): {"item": (0, 4)}, ("stats", "r2"): {"y2024": (0, 4)}}
    values = {
        ("stats", "r1"): [Value("y2024", "1", ("document", None), "document", None, False)],
        ("stats", "r2"): [Value("item", "A", ("document", None), "document", None, False),
                          Value("item", "A", ("reference", "t"), "reference", "t", False)],
    }  # fmt: skip
    lines, _ = decide_records(schema, list(values), values, {"t": 1}, None, spans)
    got = {line.record: line for line in lines}
    assert got["r1"].codes == ("RECORD_MEMBER_MISSING",) and not got["r1"].unread
    assert got["r2"].codes == ("RECORD_SOURCE_MIXED",) and not got["r2"].unread
    assert "unread" not in got["r2"].to_dict()


def test_a_line_can_have_rejected_and_unread() -> None:
    schema = Schema.from_dict(STATS)
    values = {("stats", "r1"): [Value("item", "Mine", "d", "document", None, False)]}
    lines, _ = decide_records(schema, list(values), values, {},
                              {("stats", "r1"): {"y2024": {"TYPE_INVALID"}}},
                              {("stats", "r1"): {"y2025": (1, 2)}})  # fmt: skip
    out = lines[0].to_dict()
    assert out["codes"] == ["RECORD_MEMBER_REJECTED", UNREAD]
    assert out["rejected"] == {"y2024": ["TYPE_INVALID"]}
    assert out["unread"] == {"y2025": {"start": 1, "end": 2}}


# ---------------------------------------------------------------- a text reading

PDF_LINES = "Item  2024  2025\nProduction, mine  1,200  1,300\nConsumption, apparent  900  1,100\n"


def test_a_text_reading_with_a_number_cell_and_a_label_cell() -> None:
    got = records(PDF_LINES, table(
        ("r1", "item", "Production, mine"), ("r1", "y2024", "1,200"),
        ("r2", "y2024", "900"), ("r2", "y2025", "1,100")))  # fmt: skip
    assert got["r1"]["codes"] == [UNREAD] and got["r2"]["codes"] == [UNREAD]
    assert PDF_LINES.encode()[42:47] == b"1,300"
    assert got["r1"]["unread"] == {"y2025": {"start": 42, "end": 47}}
    label = PDF_LINES.index("Consumption")
    assert got["r2"]["unread"] == {"item": {"start": label, "end": label + 21}}


def test_text_after_the_last_cell_gives_no_slots() -> None:
    text = PDF_LINES.replace("1,300\n", "1,300 (1)\n")
    got = records(text, table(
        ("r1", "item", "Production, mine"), ("r1", "y2024", "1,200"),
        ("r2", "item", "Consumption, apparent"), ("r2", "y2024", "900"),
        ("r2", "y2025", "1,100")))  # fmt: skip
    assert got["r1"]["codes"] == [] and got["r1"]["outcome"] == "admitted"


def test_the_span_is_in_bytes() -> None:
    text = PDF_LINES.replace("Production", "Produktion ä")
    got = records(text, table(
        ("r1", "y2024", "1,200"), ("r2", "item", "Consumption, apparent"),
        ("r2", "y2024", "900"), ("r2", "y2025", "1,100")))  # fmt: skip
    start = text.encode().index(b"Produktion")
    end = text.encode().index(b"mine") + 4
    assert got["r1"]["unread"]["item"] == {"start": start, "end": end}
    assert got["r1"]["unread"]["y2025"]["start"] == text.encode().index(b"1,300")


# ---------------------------------------------------------------- a reading with table structure


def test_an_html_table_with_empty_cells() -> None:
    page = (b"<table><tr><th>Item</th><th>2024</th><th>2025</th></tr>"
            b"<tr><td>Mine</td><td></td><td>1,300</td></tr>"
            b"<tr><td>Use</td><td>900</td><td></td></tr>"
            b"<tr><td>Trade</td><td>40</td><td>45</td></tr></table>")  # fmt: skip
    text = read_document("x.html", data=page)[0].text
    assert text == "Item\t2024\t2025\nMine\t\t1,300\nUse\t900\nTrade\t40\t45"
    got = records(text, table(
        ("r1", "item", "Mine"), ("r1", "y2025", "1,300"),
        ("r2", "item", "Use"), ("r2", "y2024", "900"),
        ("r3", "item", "Trade"), ("r3", "y2024", "40"), ("r3", "y2025", "45")))  # fmt: skip
    # an empty middle cell: the slot is empty; an empty last cell: the reader removed the slot
    assert [got[r]["codes"] for r in ("r1", "r2", "r3")] == [[], [], []]
    assert got["r1"]["members"]["y2024"] is None and got["r2"]["members"]["y2025"] is None


# ---------------------------------------------------------------- open members and texts

TAB = "Item\t2024\t2025\nProduction, mine\t1,200\t1,300\nConsumption, apparent\t900\t1,100\n"
SIBLING = [("r2", "item", "Consumption, apparent"), ("r2", "y2024", "900"),
           ("r2", "y2025", "1,100")]  # fmt: skip


def test_a_rejected_candidate_of_an_admit_proposer_is_open() -> None:
    cands = table(("r1", "item", "Production, mine"), ("r1", "y2024", "1,200"), *SIBLING)
    cands.append(cand("x", "y2025", "r1", "1,3OO", proposer="model"))
    policy = {"proposers": {"structure": "corroborate", "model": "admit"}}
    got = records(TAB, cands, policy=policy)
    assert got["r1"]["codes"] == [UNREAD] and "rejected" not in got["r1"]


def test_a_rejected_candidate_of_a_corroborate_proposer_is_not_open() -> None:
    cands = table(("r1", "item", "Production, mine"), ("r1", "y2024", "1,200"), *SIBLING)
    cands.append(cand("x", "y2025", "r1", "1,3OO", proposer="structure"))
    policy = {"proposers": {"structure": "corroborate"}}
    got = records(TAB, cands, policy=policy)
    assert got["r1"]["codes"] == ["RECORD_MEMBER_REJECTED"] and "unread" not in got["r1"]


def test_a_record_of_the_outside_path_is_not_read() -> None:
    outside = {"source": "external", "text": "Production, mine", "retrieved": "2026-01-02",
               "url": "https://example.org/t"}  # fmt: skip
    cands = [{"id": "o1", "field": "stats.item", "value": "Production, mine", "record": "r1",
              "evidence": [outside]}, *table(*SIBLING)]  # fmt: skip
    got = records(TAB, cands)
    assert UNREAD not in got["r1"]["codes"] and "unread" not in got["r1"]


# ---------------------------------------------------------------- a value with two or more places

REPEAT = "Item\t2024\t2025\nMine\t1,200\t1,200\nUse\t900\t1,100\n"


def doc(text: str) -> list[dict[str, Any]]:
    return [{"source": "document", "role": "value", "text": text}]


def at(text: str, part: str, n: int = 1) -> tuple[int, int]:
    """The span of the n-th occurrence of ``part`` in ``text``."""
    i = -1
    for _ in range(n):
        i = text.index(part, i + 1)
    return i, i + len(part)


def test_a_repeated_value_takes_the_slot_of_its_column() -> None:
    cands = [cand("a", "y2025", "r1", "1,200", evidence=doc("Mine\t1,200\t1,200")),
             *table(("r2", "item", "Use"), ("r2", "y2024", "900"),
                    ("r2", "y2025", "1,100"))]  # fmt: skip
    got = records(REPEAT, cands)
    # y2025 is the second 1,200, so the item and y2024 are open and unread
    assert got["r1"]["codes"] == [UNREAD]
    (a, b), (c, d) = at(REPEAT, "Mine"), at(REPEAT, "1,200")
    assert got["r1"]["unread"] == {"item": {"start": a, "end": b}, "y2024": {"start": c, "end": d}}


def test_a_repeated_value_with_its_column_from_the_header() -> None:
    text = "Item\t2024\t2025\nMine\t1,200\t1,200\n"
    cands = [cand("a", "item", "r1", "Mine"),
             cand("b", "y2024", "r1", "1,200", evidence=doc("Mine\t1,200\t1,200"))]  # fmt: skip
    got = records(text, cands)
    a, b = at(text, "1,200", 2)
    assert got["r1"]["codes"] == [UNREAD]
    assert got["r1"]["unread"] == {"y2025": {"start": a, "end": b}}


def test_a_repeated_string_value_takes_the_slot_of_its_column() -> None:
    text = "Item\t2024\t2025\nAB\tAB\t5\nCD\tEF\t9\n"
    page = Page(text, _named(text))
    r1 = Row("stats", "r1", page, (("item", (at(text, "AB"), at(text, "AB", 2))),),
             ("y2024", "y2025"))  # fmt: skip
    r2 = Row("stats", "r2", page, (("item", (at(text, "CD"),)), ("y2024", (at(text, "EF"),)),
                                   ("y2025", (at(text, "9"),))), ())  # fmt: skip
    want = {"y2024": at(text, "AB", 2), "y2025": at(text, "\t5")}
    want["y2025"] = (want["y2025"][0] + 1, want["y2025"][1])
    assert unread([r1, r2], {}) == {("stats", "r1"): want}


def test_two_places_in_the_slot_of_the_column_stop_the_check() -> None:
    text = "Item\t2024\t2025\nMine\t5 5\t7\nUse\t8\t9\n"
    page = Page(text, _named(text))
    r2 = Row("stats", "r2", page, (("item", (at(text, "Use"),)), ("y2024", (at(text, "8"),)),
                                   ("y2025", (at(text, "9"),))), ())  # fmt: skip
    first, second = at(text, "5", 2), at(text, "5", 3)  # the first 5 is in the header
    two = Row("stats", "r1", page, (("y2024", (first, second)),), ("item", "y2025"))
    one = Row("stats", "r1", page, (("y2024", (first,)),), ("item", "y2025"))
    assert unread([two, r2], {}) == {}
    assert unread([one, r2], {}) == {("stats", "r1"): {"item": at(text, "Mine"),
                                                       "y2025": at(text, "7")}}  # fmt: skip


def test_a_sibling_value_with_two_places_gives_no_index() -> None:
    text = "Mine\t5\t5\nUse\t7\t9\n"
    page = Page(text, _named(text))
    r2 = Row("stats", "r2", page, (("item", (at(text, "Use"),)), ("y2025", (at(text, "9"),))),
             ("y2024",))  # fmt: skip
    two = Row("stats", "r1", page, (("y2024", (at(text, "5"), at(text, "5", 2))),), ())
    one = Row("stats", "r1", page, (("y2024", (at(text, "5"),)),), ())
    assert unread([two, r2], {}) == {}  # no column for y2024, and no header
    assert unread([one, r2], {}) == {("stats", "r2"): {"y2024": at(text, "7")}}


def test_places_on_two_lines_give_no_row() -> None:
    text = "Mine\t5\t6\nUse\t5\t9\n"
    page = Page(text, _named(text))
    r2 = Row("stats", "r2", page, (("item", (at(text, "Use"),)), ("y2025", (at(text, "9"),))), ())
    two = Row("stats", "r1", page, (("y2024", (at(text, "5"), at(text, "5", 2))),), ("y2025",))
    one = Row("stats", "r1", page, (("y2024", (at(text, "5"),)),), ("y2025",))
    assert unread([two, r2], {}) == {}
    assert unread([one, r2], {}) == {("stats", "r1"): {"y2025": at(text, "6")}}


def test_an_integer_member_is_read_at_its_token() -> None:
    schema = {"fields": {"counts": {"type": "record", "members": {
        "name": {"type": "string"}, "a": {"type": "integer"},
        "b": {"type": "integer"}}}}}  # fmt: skip
    text = "First\t10\t12\nSecond\t7\t9\n"
    cands = [
        {"id": "a", "field": "counts.a", "value": "10", "record": "r1",
         "evidence": doc("First\t10\t12")},
        {"id": "b", "field": "counts.a", "value": "7", "record": "r2", "evidence": doc("7")},
        {"id": "c", "field": "counts.b", "value": "9", "record": "r2", "evidence": doc("9")},
    ]  # fmt: skip
    got = {x["record"]: x for x in gg.admit(text, schema, cands).to_dict()["records"]}
    a, b = at(text, "12")
    assert got["r1"]["codes"] == [UNREAD] and got["r1"]["unread"] == {"b": {"start": a, "end": b}}


# ---------------------------------------------------------------- the time


def _named(text: str) -> Any:
    found: dict[tuple[str, ...], list[tuple[int, int]]] = {}

    def named(words: tuple[str, ...], a: int, b: int) -> bool:
        if words not in found:
            found[words] = [(x, y) for x, y, _ in key_mentions(text, words)]
        return any(a <= x and y <= b for x, y in found[words])

    return named


def _run(n: int) -> tuple[float, int]:
    """A table of ``n`` rows, each with a null 2025 value. No sibling row gives the column, so
    each row reads the header."""
    lines = ["Item\t2024\t2025", *(f"Row {i}\t{i}\t{i + 1}" for i in range(n))]
    text = "\n".join(lines)
    page = Page(text, _named(text))
    rows, pos = [], len(lines[0]) + 1
    for i, line in enumerate(lines[1:]):
        tab = pos + line.index("\t")
        places = (("item", ((pos, tab),)), ("y2024", ((tab + 1, tab + 1 + len(str(i))),)))
        rows.append(Row("stats", f"r{i}", page, places, ("y2025",)))
        pos += len(line) + 1
    aliases = {"stats": {"item": ("Item",), "y2024": ("2024",), "y2025": ("2025",)}}
    start = time.perf_counter()
    found = unread(rows, aliases)
    return time.perf_counter() - start, len(found)


def test_a_table_of_10000_rows_reads_in_linear_time() -> None:
    (small, n_small), (large, n_large) = min(_run(10_000), _run(10_000)), _run(40_000)
    assert (n_small, n_large) == (10_000, 40_000)
    assert small < 2.0  # about 0.1 s on a laptop
    assert large < 8 * small + 0.5  # linear: four times the rows, not sixteen times the time
