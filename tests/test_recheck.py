"""The recheck of admitted facts on a new capture (docs/design/recheck.md, #874).

I wrote the outcome of each case by hand, before the code.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

import groundgate.read
from groundgate import PacketError, __version__, verify
from groundgate.canonical import digest, jcs
from groundgate.cli import main
from groundgate.read import Extracted
from groundgate.store import FolderStore, StoreError
from groundgate.store.maintain import rebuild
from groundgate.store.packets import (
    admit_packet,
    load_packet,
    load_reading,
    put_reading,
    write_reading,
)
from groundgate.store.recheck import _other_reader, drift, recheck

from pdfgen import make_pdf

SCHEMA = {
    "fields": {
        "late_fee": {"type": "number", "unit": "USD", "aliases": ["Late fee"]},
        "lost_card": {"type": "number", "unit": "USD", "aliases": ["Lost card"]},
        "max_loans": {"type": "integer"},
        "name": {"type": "string"},
    }
}
OLD = """Rules of the caf\u00e9 library.

Late fee: $2.00 for each week.

Lost card: $5.00 for each card.

A reader can have 12 loans.
"""
Json = dict[str, Any]
COMPLETE = {"status": "complete", "missing": []}


@pytest.fixture
def store(tmp_path: Path) -> Iterator[FolderStore]:
    with FolderStore(tmp_path / "store") as found:
        yield found


def capture(store: FolderStore, tmp_path: Path, source: str | bytes, name: str) -> tuple[str, Json]:
    """The reading and the pin of a file with ``source``."""
    data = source if isinstance(source, bytes) else source.encode("utf-8")
    path = tmp_path / name
    path.write_bytes(data)
    reading, _ = put_reading(store, path, document=True)
    pin = {"groundgate_pin": 1, "source_sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
           "retrieved": "2026-12-01", "origin": "supplied"}  # fmt: skip
    return reading, pin


def item(text: str, quote: str, nth: int = 0, **more: Any) -> Json:
    """An evidence item with the offsets of match ``nth`` of ``quote``."""
    at = -1
    for _ in range(nth + 1):
        at = text.index(quote, at + 1)
    start = len(text[:at].encode("utf-8"))
    return {"start": start, "end": start + len(quote.encode("utf-8")), "text": quote, **more}


def fee(text: str, label: str = "Late fee", quote: str = "$2.00", **more: Any) -> Json:
    field = label.lower().replace(" ", "_")
    return {"id": field, "field": field, "value": quote.strip("$"), "unit": "USD",
            "evidence": [item(text, quote), item(text, label, role="field")], **more}  # fmt: skip


def loans(text: str, value: str = "12", nth: int = 0, **more: Any) -> Json:
    return {"id": "loans", "field": "max_loans", "value": value,
            "evidence": item(text, value, nth), **more}  # fmt: skip


def run(
    store: FolderStore, tmp_path: Path, old: str | bytes, new: str | bytes, candidates: Any,
    *, suffix: str = ".txt", schema: Mapping[str, Any] = SCHEMA, policy: Any = None,
    judgments: Any = (), **extra: Any,
) -> Json:  # fmt: skip
    """The report of ``candidates(old text)`` on ``new``."""
    reading, pin = capture(store, tmp_path, old, "old" + suffix)
    text = store.get("text@1", load_reading(store, reading)["text"]).decode("utf-8")
    key, receipt = admit_packet(
        store, text, schema, candidates(text), policy, reading=reading, pin=pin,
        completeness=load_reading(store, reading)["completeness"], **extra,
    )  # fmt: skip
    assert receipt.to_dict()["summary"]["admitted"], receipt.to_dict()["decisions"]
    reading, pin = capture(store, tmp_path, new, "new" + suffix)
    found = recheck(store, key, reading, pin, judgments)
    assert found == recheck(store, key, reading, pin, judgments)  # the same bytes
    assert sum(found["counts"].values()) == len(found["facts"])
    return found


def outcomes(report: Json) -> dict[str, str]:
    return {f["field"]: f["outcome"] for f in report["facts"]}


def all_three(text: str) -> list[Json]:
    return [fee(text), fee(text, "Lost card", "$5.00"), loans(text)]


def check_new_packet(store: FolderStore, report: Json) -> None:
    """Each ``same`` and ``moved`` row has an admitted decision in a receipt that verifies."""
    packet = load_packet(store, report["new"]["packet"])
    assert verify(packet.receipt, packet.text, packet.schema, packet.candidates,
                  **packet.inputs()).ok  # fmt: skip
    assert packet.receipt["receipt_sha256"] == report["new"]["receipt_sha256"]
    admitted = [d["candidate_sha256"] for d in packet.receipt["decisions"]
                if d["outcome"] == "admitted"]  # fmt: skip
    for fact in report["facts"]:
        if fact["outcome"] in ("same", "moved"):
            assert fact["new"]["candidate_sha256"] in admitted


# ------------------------------------------------------------------ the outcomes


def test_same_text_around_a_removed_paragraph(store: FolderStore, tmp_path: Path) -> None:
    new = OLD.replace("Late fee: $2.00 for each week.\n\n", "")
    report = run(store, tmp_path, OLD, new, all_three)
    assert outcomes(report) == {"late_fee": "lost", "lost_card": "same", "max_loans": "same"}
    assert report["counts"] == {"not_checked": 0, "lost": 1, "ambiguous": 0,
                                "changed_decision": 0, "moved": 0, "same": 2}  # fmt: skip
    (lost,) = (f for f in report["facts"] if f["outcome"] == "lost")
    assert lost["quote"] == "$2.00" and lost["new"]["codes"] == ["QUOTE_NOT_FOUND"]
    assert lost["new"]["span"] is None and lost["new"]["place"] is None
    assert report["covers"] == "old_facts"
    check_new_packet(store, report)


def test_a_changed_number_is_lost(store: FolderStore, tmp_path: Path) -> None:
    report = run(store, tmp_path, OLD, OLD.replace("$2.00", "$2.50"), all_three)
    assert outcomes(report) == {"late_fee": "lost", "lost_card": "same", "max_loans": "same"}


def test_a_new_line_break_is_the_same_place(store: FolderStore, tmp_path: Path) -> None:
    new = OLD.replace("A reader can have 12 loans.", "A reader\ncan have\n12 loans.")
    report = run(store, tmp_path, OLD, new, lambda t: [loans(t)])
    assert outcomes(report) == {"max_loans": "same"}


@pytest.mark.parametrize("new", ["", "A new first line.\n\n"])
def test_a_quote_that_joins_a_broken_word_is_found(
    store: FolderStore, tmp_path: Path, new: str
) -> None:
    old = "Rules.\n\nThe institu-\ntion has 12 loans.\n"
    cited = "The institu-\ntion has 12 loans."
    joined = "The institution has 12 loans."
    report = run(
        store, tmp_path, old, new + old,
        lambda t: [{**loans(t), "evidence": {**item(t, cited), "text": joined}}],
    )  # fmt: skip
    assert outcomes(report) == {"max_loans": "same"}
    check_new_packet(store, report)


def test_another_sentence_is_another_place(store: FolderStore, tmp_path: Path) -> None:
    new = OLD.replace("A reader can have 12 loans.", "Each card gives 12 loans.")
    report = run(store, tmp_path, OLD, new, lambda t: [loans(t)])
    assert outcomes(report) == {"max_loans": "moved"}
    (fact,) = report["facts"]
    assert fact["old"]["place"]["sentence"] == "A reader can have"
    assert fact["new"]["place"]["sentence"] == "Each card gives"
    check_new_packet(store, report)


def test_a_value_under_another_label_is_a_changed_decision(
    store: FolderStore, tmp_path: Path
) -> None:
    new = OLD.replace("Late fee: $2.00", "Copy fee: $2.00")
    report = run(store, tmp_path, OLD, new, lambda t: [fee(t)])
    (fact,) = report["facts"]
    assert fact["outcome"] == "changed_decision"
    assert fact["new"]["outcome"] == "needs_verification"
    assert fact["new"]["codes"] == ["FIELD_CITATION_INVALID"]


def test_two_passing_matches_with_no_window_are_ambiguous(
    store: FolderStore, tmp_path: Path
) -> None:
    new = "A child can have 12 loans.\n\nAn adult can have 12 loans.\n"
    report = run(store, tmp_path, OLD, new, lambda t: [loans(t)])
    assert outcomes(report) == {"max_loans": "ambiguous"}


def test_the_line_of_the_quote_selects_one_match(store: FolderStore, tmp_path: Path) -> None:
    new = "The desk has 12 chairs.\n\nA reader can have 12 loans.\n"
    report = run(store, tmp_path, OLD, new, lambda t: [loans(t)])
    assert outcomes(report) == {"max_loans": "same"}
    (fact,) = report["facts"]
    assert fact["new"]["span"] == {"start": 43, "end": 45}


def test_the_lines_before_select_one_of_two_equal_lines(store: FolderStore, tmp_path: Path) -> None:
    old = "Children\nLoans: 12\nAdults\nLoans: 12\n"
    new = "Rules\nChildren\nLoans: 12\nAdults\nLoans: 12\n"
    report = run(store, tmp_path, old, new, lambda t: [loans(t, nth=1)])
    (fact,) = report["facts"]
    assert fact["outcome"] == "same"
    assert fact["new"]["span"] == {"start": 39, "end": 41}


def test_the_gate_selects_the_one_match_that_passes(store: FolderStore, tmp_path: Path) -> None:
    new = "Lost card: $2.00 for each card.\n\nLate fee: $2.00 for a week.\n"
    report = run(store, tmp_path, OLD, new, lambda t: [fee(t)])
    (fact,) = report["facts"]
    assert fact["outcome"] == "same"  # the text before the value in the sentence is the same
    assert fact["new"]["span"] == {"start": 43, "end": 48}


def test_a_row_of_a_table_and_its_headings_are_the_place(
    store: FolderStore, tmp_path: Path
) -> None:
    def page(*parts: tuple[str, list[tuple[str, str]]]) -> str:
        rows = ("<h1>{}</h1><table><tr><th>Item</th><th>Count</th></tr>{}</table>".format(
            head, "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in cells)
        ) for head, cells in parts)  # fmt: skip
        return "".join(rows)

    old = page(("Loans", [("Maps", "14"), ("Books", "31")]), ("Cards", [("New", "77")]))
    new = page(("Loans", [("Films", "9"), ("Books", "31")]),
               ("Visits", [("Maps", "14")]), ("Cards", [("New", "77")]))  # fmt: skip

    def rows(text: str) -> list[Json]:
        return [{"id": v, "field": "n", "value": v, "evidence": item(text, v)}
                for v in ("14", "31", "77")]  # fmt: skip

    schema = {"fields": {"n": {"type": "integer", "multiple": True}}}
    report = run(store, tmp_path, old, new, rows, suffix=".html", schema=schema)
    found = {f["candidate_id"]: f for f in report["facts"]}
    assert {k: f["outcome"] for k, f in found.items()} == {
        "14": "moved",
        "31": "same",
        "77": "same",
    }
    assert found["14"]["old"]["place"] == {
        "page": None, "headings": ["Loans"], "row": "Maps", "column": 1, "line": "",
        "sentence": None,
    }  # fmt: skip
    assert found["14"]["new"]["place"]["headings"] == ["Visits"]


def test_a_new_first_page_moves_each_fact(store: FolderStore, tmp_path: Path) -> None:
    lines = [[(72, 720, "Late fee: $2.00 for each week")]]
    old, new = make_pdf(lines), make_pdf([[(72, 720, "A new cover")], *lines])
    report = run(store, tmp_path, old, new, lambda t: [fee(t)], suffix=".pdf")
    (fact,) = report["facts"]
    assert fact["outcome"] == "moved"
    assert fact["old"]["locator"] is None and fact["new"]["locator"]["page"] == 2
    assert (fact["old"]["place"]["page"], fact["new"]["place"]["page"]) == (1, 2)


# ------------------------------------------------------------------ offsets and regions


def test_an_old_offset_is_never_in_the_new_packet(store: FolderStore, tmp_path: Path) -> None:
    # at the old offsets, the new text has another 12
    old = "A reader can have 12 loans.\n"
    new = "A child can have: 12 books.\nA reader can have 12 loans.\n"
    report = run(store, tmp_path, old, new, lambda t: [loans(t)])
    (fact,) = report["facts"]
    assert fact["old"]["span"] == {"start": 18, "end": 20}
    assert fact["new"]["span"] == {"start": 46, "end": 48}
    packet = load_packet(store, report["new"]["packet"])
    assert packet.candidates[0]["evidence"] == {"start": 46, "end": 48, "text": "12"}


def test_a_search_region_moves_with_its_lines(store: FolderStore, tmp_path: Path) -> None:
    old = "Children\nLoans: 12\nEnd of part 1\nAdults\nLoans: 12\nEnd of part 2\n"
    new = "Rules\n" + old

    def second(text: str) -> list[Json]:
        region = {"start": text.index("Adults"), "end": len(text)}
        return [loans(text, nth=1, search_region=region)]

    report = run(store, tmp_path, old, new, second)
    (fact,) = report["facts"]
    assert fact["outcome"] == "same" and fact["new"]["span"] == {"start": 53, "end": 55}
    packet = load_packet(store, report["new"]["packet"])
    assert packet.candidates[0]["search_region"] == {"start": 39, "end": 69}


def test_a_region_whose_first_line_changed_has_no_place(store: FolderStore, tmp_path: Path) -> None:
    old = "Adults\nLoans: 12\nEnd\n\nAppendix\n"

    def part(text: str) -> list[Json]:
        return [loans(text, search_region={"start": 0, "end": text.index("End") + 3})]

    report = run(store, tmp_path, old, old.replace("Adults", "Grown people"), part)
    (fact,) = report["facts"]
    assert (fact["outcome"], fact["reason"]) == ("not_checked", "search_region")
    packet = load_packet(store, report["new"]["packet"])
    assert "search_region" not in packet.candidates[0]


def test_a_quote_outside_its_region_is_lost(store: FolderStore, tmp_path: Path) -> None:
    old = "Adults\nLoans: 12\nEnd\nChildren\nNo loans\n"
    new = "Adults\nLoans: none\nEnd\nChildren\nLoans: 12\n"

    def part(text: str) -> list[Json]:
        return [loans(text, search_region={"start": 0, "end": text.index("End") + 3})]

    assert outcomes(run(store, tmp_path, old, new, part)) == {"max_loans": "lost"}


def test_a_reference_fact_stays(store: FolderStore, tmp_path: Path) -> None:
    notes = "The notes give 12 loans."
    row = {"id": "r", "field": "max_loans", "value": "12",
           "evidence": item(notes, "12", source="reference", ref="notes")}  # fmt: skip
    report = run(store, tmp_path, OLD, "Another text.\n", lambda t: [row],
                 references=[{"id": "notes", "text": notes}])  # fmt: skip
    (fact,) = report["facts"]
    assert fact["outcome"] == "same" and fact["old"]["place"] is None and fact["quote"] is None


# ------------------------------------------------------------------ judgments


KEYED = {"fields": {"fee": {"type": "number", "unit": "USD", "keys": ["adult", "child"]}}}
JUDGE = {"id": "j", "digest": "j-1"}
POLICY = {"judge": {**JUDGE, "clear": {"KEY_NOT_AT_VALUE": 0.9}, "doubt": {}}}


def test_an_old_judgment_is_not_used_and_a_new_one_must_name_its_text(
    store: FolderStore, tmp_path: Path
) -> None:
    answer = {"candidate_id": "c", "question": "key", "judge": JUDGE, "answer": "adult", "p": 0.95}

    def row(text: str) -> list[Json]:
        return [{"id": "c", "field": "fee", "key": "adult", "value": "2.00", "unit": "USD",
                 "evidence": item(text, "$2.00")}]  # fmt: skip

    old = "The fee is $2.00 for each week.\n"
    new = "Rules.\n\n" + old
    reading, pin = capture(store, tmp_path, old, "old.txt")
    text = store.get("text@1", load_reading(store, reading)["text"]).decode("utf-8")
    key, _ = admit_packet(store, text, KEYED, row(text), POLICY, None, [answer], reading=reading)
    reading, pin = capture(store, tmp_path, new, "new.txt")

    report = recheck(store, key, reading, pin)
    (fact,) = report["facts"]
    assert (fact["outcome"], fact["reason"]) == ("not_checked", "judgment")
    assert load_packet(store, report["new"]["packet"]).judgments is None

    given = {"document_sha256": report["new"]["document_sha256"],
             "candidate_sha256": fact["new"]["candidate_sha256"], "judgment": answer}  # fmt: skip
    other = recheck(store, key, reading, pin, [{**given, "document_sha256": digest(
        "document", {"text": text})}])  # fmt: skip
    assert other["facts"][0]["reason"] == "judgment"
    assert other["judgments"] == {"used": 0, "unused": 1}

    report = recheck(store, key, reading, pin, [given])
    assert outcomes(report) == {"fee": "same"}
    assert report["judgments"] == {"used": 1, "unused": 0}
    check_new_packet(store, report)

    for wrong in ({}, {**given, "x": 1}, {**given, "judgment": []}, "j"):
        with pytest.raises(PacketError, match="judgment"):
            recheck(store, key, reading, pin, [wrong])


def test_a_judgment_with_the_digest_of_another_candidate_is_not_used(
    store: FolderStore, tmp_path: Path
) -> None:
    def rows(text: str) -> list[Json]:
        return [{"id": quote, "field": "fee", "key": key, "value": quote, "unit": "USD",
                 "evidence": item(text, "$" + quote)}
                for quote, key in (("2.00", "adult"), ("1.00", "child"))]  # fmt: skip

    def answer(cid: str, key: str) -> Json:
        return {"candidate_id": cid, "question": "key", "judge": JUDGE, "answer": key, "p": 0.95}

    old = "The fee is $2.00 for each week.\n\nThe other fee is $1.00 for each week.\n"
    reading, pin = capture(store, tmp_path, old, "old.txt")
    text = store.get("text@1", load_reading(store, reading)["text"]).decode("utf-8")
    both = [answer("2.00", "adult"), answer("1.00", "child")]
    key, _ = admit_packet(store, text, KEYED, rows(text), POLICY, None, both, reading=reading)
    reading, pin = capture(store, tmp_path, "Rules.\n\n" + old, "new.txt")
    report = recheck(store, key, reading, pin)
    child, adult = report["facts"]  # in the order of the ids
    given = {"document_sha256": report["new"]["document_sha256"],
             "candidate_sha256": adult["new"]["candidate_sha256"], "judgment": both[1]}  # fmt: skip
    crossed = recheck(store, key, reading, pin, [given])
    assert [f["reason"] for f in crossed["facts"]] == ["judgment", "judgment"]
    assert crossed["judgments"] == {"used": 0, "unused": 1}
    given["candidate_sha256"] = child["new"]["candidate_sha256"]
    right = recheck(store, key, reading, pin, [given])
    assert [f["outcome"] for f in right["facts"]] == ["same", "not_checked"]


# ------------------------------------------------------------------ the reasons of the call


def reason(store: FolderStore, packet: str, reading: str, pin: Json) -> str | None:
    report = recheck(store, packet, reading, pin)
    assert report["new"]["packet"] is None and report["new"]["receipt_sha256"] is None
    (why,) = {f["reason"] for f in report["facts"]}
    assert all(f["outcome"] == "not_checked" and f["new"] is None for f in report["facts"])
    return why


def test_the_reasons_of_the_call(store: FolderStore, tmp_path: Path) -> None:
    reading, pin = capture(store, tmp_path, OLD, "a.txt")
    packet, _ = admit_packet(store, OLD, SCHEMA, [loans(OLD)], reading=reading)
    other = {**pin, "source_sha256": "sha256:" + "0" * 64}
    assert reason(store, packet, reading, other) == "capture"

    pytest.importorskip("pdfminer")
    path = tmp_path / "two.pdf"
    path.write_bytes(make_pdf([[(72, 720, "A reader can have 12 loans.")], [(72, 720, "B")]]))
    part, _ = put_reading(store, path, [1], document=True)
    cut = {**pin, "source_sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()}
    assert reason(store, packet, part, cut) == "reading_not_complete"
    path.write_bytes(make_pdf([[(72, 720, "A 12")], []], drawings=[b"", b"10 10 50 50 re f\n"]))
    part, _ = put_reading(store, path, document=True)
    cut = {**pin, "source_sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()}
    assert reason(store, packet, part, cut) == "reading_not_complete"

    outlined, _ = admit_packet(store, OLD, SCHEMA, [loans(OLD)], outline=[])
    path = tmp_path / "plain.txt"
    path.write_text(OLD, encoding="utf-8")
    plain, _ = put_reading(store, path)
    assert reason(store, outlined, plain, pin) == "no_document_model"

    store.forget(json.loads(store.get("packet@1", packet))["schema"], "a test")
    assert reason(store, packet, reading, pin) == "old_packet"


def test_errors_of_the_call(store: FolderStore, tmp_path: Path) -> None:
    reading, pin = capture(store, tmp_path, OLD, "a.txt")
    packet, _ = admit_packet(store, OLD, SCHEMA, [loans(OLD)], reading=reading)
    with pytest.raises(PacketError):
        recheck(store, packet, reading, {**pin, "retrieved": "soon"})
    with pytest.raises((StoreError, ValueError)):
        recheck(store, packet, "sha256:" + "0" * 64, pin)
    with pytest.raises((StoreError, ValueError)):
        recheck(store, "sha256:" + "0" * 64, reading, pin)


def test_a_receipt_that_does_not_verify_gives_no_outcome(
    store: FolderStore, tmp_path: Path
) -> None:
    reading, pin = capture(store, tmp_path, OLD, "a.txt")
    packet, receipt = admit_packet(store, OLD, SCHEMA, [loans(OLD)], reading=reading)
    changed = receipt.to_dict()
    changed["decisions"][0]["value"] = "13"
    named = json.loads(store.get("packet@1", packet))
    for wrong, why in ((changed, "old_packet"), ({**changed, "groundgate": "0.9"}, "spec_version")):
        k = store.put("receipt@1", jcs(wrong).encode("utf-8"))
        other = {**named, "receipt": k, "spec": wrong["groundgate"]}
        assert reason(store, store.put("packet@1", jcs(other).encode("utf-8")), reading, pin) == why
    for empty in ({}, {"document": {"sha256": "x"}, "decisions": [{}]}):
        k = store.put("receipt@1", jcs(empty).encode("utf-8"))
        bad = store.put("packet@1", jcs({**named, "receipt": k}).encode("utf-8"))
        with pytest.raises(StoreError, match="is not a receipt"):
            recheck(store, bad, reading, pin)


def test_the_old_packet_does_not_change(store: FolderStore, tmp_path: Path) -> None:
    reading, _ = capture(store, tmp_path, OLD, "old.txt")
    packet, receipt = admit_packet(store, OLD, SCHEMA, [loans(OLD)], reading=reading)
    reading, pin = capture(store, tmp_path, "Rules.\n\n" + OLD, "new.txt")
    recheck(store, packet, reading, pin)
    assert load_packet(store, packet).receipt == receipt.to_dict()


# ------------------------------------------------------------------ the command


def test_the_command(
    store: FolderStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reading, _ = capture(store, tmp_path, OLD, "old.txt")
    text = OLD
    packet, _ = admit_packet(store, text, SCHEMA, all_three(text), reading=reading)
    same, pin = capture(store, tmp_path, "Rules.\n\n" + OLD, "same.txt")
    (tmp_path / "pin.json").write_text(json.dumps(pin), encoding="utf-8")
    command = ["recheck", "--store", str(tmp_path / "store"), "--pin", str(tmp_path / "pin.json")]
    store.close()
    assert main([*command, packet, same]) == 0
    out = capsys.readouterr()
    assert json.loads(out.out)["counts"]["same"] == 3
    assert "3 same" in out.err and "only the old facts" in out.err
    with FolderStore(tmp_path / "store") as again:
        lost, pin = capture(again, tmp_path, "Nothing.\n", "lost.txt")
    (tmp_path / "pin.json").write_text(json.dumps(pin), encoding="utf-8")
    report = tmp_path / "report.json"
    assert main([*command, packet, lost, "-o", str(report)]) == 1
    assert json.loads(report.read_text(encoding="utf-8"))["counts"]["lost"] == 3
    assert main([*command, "sha256:nothing", lost]) == 2
    assert jcs(json.loads(report.read_text(encoding="utf-8")))


# ------------------------------------------------- another reader (section 9, #882)


def old_reader(
    store: FolderStore, source: str, text: str, version: str = "1.0.0", **options: Any
) -> str:
    """A reading of ``source`` by an earlier reader, which gave ``text``."""
    return write_reading(
        store, source.encode("utf-8"), "text", {"name": "groundgate.read", "version": version},
        {"pages": None, **options}, Extracted(text, completeness=COMPLETE),
    )  # fmt: skip


def admitted(store: FolderStore, text: str, reading: str, **extra: Any) -> str:
    """The key of a packet of ``text`` with the three facts."""
    packet, receipt = admit_packet(
        store, text, SCHEMA, all_three(text), reading=reading, completeness=COMPLETE, **extra
    )
    assert receipt.to_dict()["summary"]["admitted"] == 3
    return packet


def test_a_new_capture_by_another_reader_is_not_checked(store: FolderStore, tmp_path: Path) -> None:
    packet = admitted(store, OLD, old_reader(store, OLD, OLD))
    new, pin = capture(store, tmp_path, "Rules.\n\n" + OLD, "new.txt")
    assert reason(store, packet, new, pin) == "reader"
    report = recheck(store, packet, new, pin)
    assert report["old"]["reader"] == {
        "name": "groundgate.read", "version": "1.0.0", "options": {"pages": None},
    }  # fmt: skip
    assert report["new"]["reader"]["version"] == __version__


def test_the_same_capture_by_another_reader_is_checked(store: FolderStore, tmp_path: Path) -> None:
    packet = admitted(store, OLD, old_reader(store, OLD, OLD))
    new, pin = capture(store, tmp_path, OLD, "new.txt")
    assert set(outcomes(recheck(store, packet, new, pin)).values()) == {"same"}


def test_an_identical_recapture_with_the_same_reader_loses_no_quote(
    store: FolderStore, tmp_path: Path
) -> None:
    for name, source in (
        ("lines.txt", OLD.replace("\n", "\r\n")),
        ("spaces.txt", OLD.replace("\n\n", "\n\n\n")),
    ):
        reading, _ = capture(store, tmp_path, OLD, "old.txt")
        new, pin = capture(store, tmp_path, source, name)
        report = recheck(store, admitted(store, OLD, reading), new, pin)
        assert set(outcomes(report).values()) == {"same"}


def test_a_packet_with_no_reading_has_no_reader(store: FolderStore, tmp_path: Path) -> None:
    packet, _ = admit_packet(store, OLD, SCHEMA, [loans(OLD)])
    new, pin = capture(store, tmp_path, "Rules.\n\n" + OLD, "new.txt")
    report = recheck(store, packet, new, pin)
    assert report["old"]["reader"] is None
    assert outcomes(report) == {"max_loans": "same"}
    with pytest.raises(StoreError, match="names no reading"):
        drift(store, packet)


@pytest.mark.parametrize(
    ("old", "new", "other"),
    [
        # (name mark, version, options) of each reader
        (("", "1.6.0", {}), ("", "1.6.0", {}), False),
        (("", "1.6.0", {}), ("", "1.6.1", {}), True),
        # A mark comes from the source: a page with no text layer, or a table with no end.
        (("", "1.6.0", {}), ("+tesseract", "1.6.0+tesseract.5.3.0", {}), False),
        (("+open-table", "1.6.0", {}), ("", "1.6.0", {}), False),
        (("+tesseract", "1.6.0+tesseract.5.3.0", {}),
         ("+tesseract", "1.6.0+tesseract.5.4.0", {}), True),
        (("", "1.6.0", {"pages": [1]}), ("", "1.6.0", {}), False),
        (("", "1.6.0", {}), ("", "1.6.0", {"signs": True}), True),
        (("", "1.6.0", {"docling": {"models": [{"name": "m", "sha256": "a"}]}}),
         ("", "1.6.0", {"docling": {"models": [{"name": "m", "sha256": "b"}]}}), True),
    ],
)  # fmt: skip
def test_what_makes_another_reader(old: Any, new: Any, other: bool) -> None:
    one, two = (
        {"reader": {"name": "groundgate.read" + mark, "version": version},
         "options": {"pages": None, **options}}
        for mark, version, options in (old, new)
    )  # fmt: skip
    assert _other_reader(one, two) is other
    assert _other_reader(two, one) is other


def test_drift_reports_each_quote_that_a_reader_changed(store: FolderStore, tmp_path: Path) -> None:
    # The earlier reader joined "1 2" and it dropped the space in "$ 5.00".
    source = OLD.replace("12 loans", "1 2 loans").replace("$5.00", "$ 5.00")
    packet = admitted(store, OLD, old_reader(store, source, OLD))
    report = drift(store, packet)
    assert report == drift(store, packet)
    assert outcomes(report) == {"late_fee": "same", "lost_card": "lost", "max_loans": "lost"}
    assert {f["quote"] for f in report["facts"] if f["outcome"] == "lost"} == {"$5.00", "12"}
    assert report["old"]["source_sha256"] == report["new"]["source_sha256"]
    assert (report["old"]["reader"]["version"], report["new"]["reader"]["version"]) == (
        "1.0.0", __version__,
    )  # fmt: skip
    check_new_packet(store, report)


def test_drift_gives_the_old_packet_of_the_next_recheck(store: FolderStore, tmp_path: Path) -> None:
    packet = admitted(store, OLD, old_reader(store, OLD, OLD))
    new, pin = capture(store, tmp_path, OLD.replace("$2.00", "$2.50"), "new.txt")
    assert reason(store, packet, new, pin) == "reader"
    report = drift(store, packet)
    assert set(outcomes(report).values()) == {"same"}
    assert outcomes(recheck(store, report["new"]["packet"], new, pin)) == {
        "late_fee": "lost", "lost_card": "same", "max_loans": "same",
    }  # fmt: skip


def test_drift_keeps_the_inputs_of_the_old_packet(store: FolderStore, tmp_path: Path) -> None:
    reading, pin = capture(store, tmp_path, OLD, "old.txt")
    read = load_reading(store, reading)
    for more in ({"pin": pin}, {"document_source": "https://library.example/fees"}):
        packet = admitted(store, OLD, old_reader(store, OLD, OLD), **more)
        report = drift(store, packet)
        old, new = (load_packet(store, report[side]["packet"]) for side in ("old", "new"))
        assert (new.pin, new.document_source) == (old.pin, old.document_source)
        assert report["old"]["pin_sha256"] == report["new"]["pin_sha256"]
    assert read["reader"]["version"] == __version__


def test_drift_does_not_read_from_the_cache(
    store: FolderStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A new version of a library changes the text, and the reader keeps its name and version.
    (tmp_path / "old.txt").write_text(OLD, encoding="utf-8")
    reading, _ = put_reading(store, tmp_path / "old.txt")
    packet = admitted(store, OLD, reading)
    rebuild(store)
    real = groundgate.read.read

    def changed(*args: Any, **more: Any) -> Any:
        found = real(*args, **more)
        return replace(found, text=found.text.replace("$5.00", "$ 5.00"))

    monkeypatch.setattr(groundgate.read, "read", changed)
    report = drift(store, packet)
    assert report["old"]["reader"] == report["new"]["reader"]
    assert outcomes(report) == {"late_fee": "same", "lost_card": "lost", "max_loans": "same"}


@pytest.mark.parametrize("cid", ["c1", 1])
def test_drift_keeps_the_judgments_of_the_same_text(
    store: FolderStore, tmp_path: Path, cid: object
) -> None:
    text = "Late fee: $2.00 for each week.\nThe other amount is $3.00.\n"
    value = {**fee(text, quote="$3.00"), "id": cid}
    policy = {"judge": {"id": "j", "digest": "sha256:" + "1" * 64,
                        "clear": {"KEY_NOT_AT_VALUE": 0.9}}}  # fmt: skip
    judgment = {"candidate_id": cid, "question": "key", "answer": "late_fee", "p": 0.97,
                "judge": {"id": "j", "digest": "sha256:" + "1" * 64}}  # fmt: skip
    packet, receipt = admit_packet(
        store, text, SCHEMA, [value], policy, judgments=[judgment],
        reading=old_reader(store, text, text), completeness=COMPLETE,
    )  # fmt: skip
    (decision,) = receipt.to_dict()["decisions"]
    report = drift(store, packet)
    new = load_packet(store, report["new"]["packet"])
    assert new.judgments == [judgment]
    assert report["judgments"] == {"used": 1, "unused": 0}
    assert new.receipt["decisions"] == [decision]


def test_drift_needs_the_source_and_a_reader_that_it_can_run(
    store: FolderStore, tmp_path: Path
) -> None:
    other = write_reading(
        store, OLD.encode("utf-8"), "text", {"name": "docling", "version": "2.1"},
        {"pages": None}, Extracted(OLD, completeness=COMPLETE),
    )  # fmt: skip
    with pytest.raises(StoreError, match="another reader made"):
        drift(store, admitted(store, OLD, other))
    reading = old_reader(store, OLD, OLD)
    packet = admitted(store, OLD, reading)
    store.forget(load_reading(store, reading)["source"], "a test")
    with pytest.raises(StoreError):
        drift(store, packet)
    with pytest.raises(ValueError, match="not a store key"):
        drift(store, "nothing")


@pytest.mark.parametrize(
    ("suffix", "source"),
    [
        (".html", "<p>Late fee: $2.00 for each week.</p>"),
        (".pdf", make_pdf([[(72, 720, "Late fee: $2.00 for each week.")], [(72, 720, "B")]])),
    ],
)
def test_drift_reads_each_format_with_its_options(
    store: FolderStore, tmp_path: Path, suffix: str, source: str | bytes
) -> None:
    if suffix == ".pdf":
        pytest.importorskip("pdfminer")
    path = tmp_path / ("old" + suffix)
    path.write_bytes(source if isinstance(source, bytes) else source.encode("utf-8"))
    pages = [1] if suffix == ".pdf" else None
    reading, doc = put_reading(store, path, pages, document=True)
    packet, _ = admit_packet(store, doc.text, SCHEMA, [fee(doc.text)], reading=reading)
    report = drift(store, packet)
    assert outcomes(report) == {"late_fee": "same"}
    assert report["new"]["reading"] == reading  # the same reader, so the same reading


def test_a_reading_with_no_valid_reader_is_an_error(store: FolderStore, tmp_path: Path) -> None:
    good = old_reader(store, OLD, OLD)
    packet = json.loads(store.get("packet@1", admitted(store, OLD, good)))
    new, pin = capture(store, tmp_path, OLD, "new.txt")
    for wrong in ({"reader": "x"}, {"reader": {"name": 1, "version": "1"}}, {"options": {}}):
        obj = {**load_reading(store, good), **wrong}
        bad = store.put("reading@2", jcs(obj).encode("utf-8"))
        named = store.put("packet@1", jcs({**packet, "reading": bad}).encode("utf-8"))
        with pytest.raises(StoreError, match="not valid"):
            drift(store, named)
        with pytest.raises(StoreError, match="not valid"):
            recheck(store, named, bad, pin)
        assert recheck(store, named, new, pin)["old"]["reader"] is None


def test_the_drift_command(
    store: FolderStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = admitted(store, OLD, old_reader(store, OLD, OLD))
    bad = admitted(store, OLD, old_reader(store, OLD.replace("12", "1 2"), OLD))
    new, pin = capture(store, tmp_path, "Rules.\n\n" + OLD, "new.txt")
    (tmp_path / "pin.json").write_text(json.dumps(pin), encoding="utf-8")
    store.close()
    where = ["--store", str(tmp_path / "store")]
    assert main(["drift", *where, good]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["same"] == 3
    assert main(["drift", *where, bad]) == 1
    assert json.loads(capsys.readouterr().out)["counts"]["lost"] == 1
    assert main(["drift", *where, "sha256:nothing"]) == 2
    capsys.readouterr()
    assert main(["recheck", *where, "--pin", str(tmp_path / "pin.json"), good, new]) == 1
    assert "Run groundgate drift" in capsys.readouterr().err
    (tmp_path / "pin.json").write_text("null", encoding="utf-8")
    assert main(["recheck", *where, "--pin", str(tmp_path / "pin.json"), good, new]) == 2
