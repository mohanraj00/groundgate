"""The reader bench (#875): the frozen sets, the metrics, and the small set on each reader."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
from http.client import IncompleteRead
from pathlib import Path
from typing import Any

import pytest

from groundgate.store import key

BENCH = Path(__file__).parent.parent / "bench"
READERS = BENCH / "readers"
sys.path[:0] = [str(BENCH), str(READERS)]  # not a package

import goldset  # noqa: E402
import reader_bench as bench  # noqa: E402  (bench/readers/reader_bench.py)
import reader_metrics as metrics  # noqa: E402
import report  # noqa: E402  (bench/report.py)
import second_reader  # noqa: E402

TEXT = "Item\tLoans\nMaps\t1,180\nMusic\t(2,406)"


def raw(text: str = TEXT, **more: Any) -> dict[str, Any]:
    """A reading of one page with a table of 3 rows. The words are 40 points wide and 10 high."""
    words, nodes, at = [], [{"id": 0, "kind": "table", "parent": None}], 0
    for r, line in enumerate(text.split("\n")):
        row = len(nodes)
        nodes.append({"id": row, "kind": "row", "parent": 0})
        for c, word in enumerate(line.split("\t")):
            end = at + len(word)
            words.append([at, end, 1, c * 100, r * 20, c * 100 + 40, r * 20 + 10])
            nodes.append(
                {"id": len(nodes), "kind": "cell", "parent": row, "row": r, "column": c,
                 "columns": 1, "start": at, "end": end}
            )  # fmt: skip
            at = end + 1
    base = {
        "text": text,
        "words": words,
        "spans": [[1, 0, len(text)]],
        "doubt": [],
        "completeness": {"status": "complete", "missing": []},
        "document": {"nodes": nodes},
        "digests": ["a", "a", "a"],
        "seconds": [3.0, 1.0, 2.0],
        "peak_bytes": 5_000_000,
    }
    return {**base, **more}


def value(text: str, row: int, number: str, label: str) -> dict[str, Any]:
    box = [100, row * 20, 140, row * 20 + 10]
    return {"id": f"v{row}", "page": 1, "text": text, "number": number, "boxes": [box],
            "row": label, "column": "Loans"}  # fmt: skip


DOC = {
    "id": "d",
    "values": [value("1,180", 1, "1180", "Maps"), value("2,406", 2, "-2406", "Music")],
    "content": [1],
}


def counts(reading: dict[str, Any], doc: dict[str, Any] = DOC) -> dict[str, list[int]]:
    found: dict[str, list[int]] = metrics.reading_metrics(doc, metrics.Reading(reading))["counts"]
    return found


def test_a_generated_set_agrees_with_its_frozen_digest() -> None:
    for name in goldset.names():
        assert goldset.load(name)["documents"]  # load compares the digest
    for name in ("smoke", "reports"):
        for doc in goldset.load(name)["documents"]:
            if doc["source"]["sha256"] is not None:
                goldset.source(doc)  # source compares the hash of the file


def test_a_changed_generator_does_not_load(monkeypatch: pytest.MonkeyPatch) -> None:
    import smoke

    changed = smoke.gold()
    changed["documents"][0]["values"][0]["text"] = "24.51"
    monkeypatch.setattr(smoke, "gold", lambda: changed)
    with pytest.raises(SystemExit, match="the pin is"):
        goldset.load("smoke")


@pytest.mark.parametrize(
    ("text", "before", "want"),
    [
        ("35", "y 6 ", "35"),  # the 6 is another number
        ("40", " -", "-40"),
        ("85", "40-", "85"),  # a range
        ("85", "0 - ", "85"),
        ("1 180", "(", "-1180"),
        ("24.50 1,180", "", "24.50"),
        ("2,406.5", "$ (", "-2406.5"),
        ("none", "", None),
    ],
)
def test_the_number_of_a_text_has_the_sign_before_it(
    text: str, before: str, want: str | None
) -> None:
    assert metrics.number(text, before) == want


def test_a_right_reading_reaches_each_value_and_cell() -> None:
    found = counts(raw())
    assert found["R1_reach"] == [2, 2]
    assert found["R2_silent_error"] == [0, 2]
    assert found["R4_cell"] == [2, 2]  # "(2,406)" is the value with its sign
    assert found["R4_cell_and_keys"] == [2, 2]
    assert found["R7_stable"] == [1, 1]


def test_a_wrong_digit_is_a_silent_error_only_outside_doubt() -> None:
    wrong = TEXT.replace("1,180", "1,130")
    found = counts(raw(wrong))
    assert found["R1_reach"] == [1, 2]
    assert found["R2_silent_error"] == [1, 2]
    start = wrong.index("1,130")
    doubt = [
        {"start": start, "end": start + 5, "confidence": 0.5},
        {"start": wrong.index("("), "end": len(wrong), "confidence": 0.5},
    ]
    found = counts(raw(wrong, doubt=doubt))
    assert found["R2_silent_error"] == [0, 2]
    assert found["R3_doubt_precision"] == [1, 2]
    assert found["doubted"] == [2, 2]


@pytest.mark.parametrize("wrong", [("1,180", "1,130"), ("2,406", "2,4060")])
def test_a_doubt_span_on_two_values_is_right_if_one_of_them_is_wrong(wrong: Any) -> None:
    text = TEXT.replace(*wrong)
    whole = [{"start": 0, "end": len(text), "confidence": 0.5}]
    assert counts(raw(text, doubt=whole))["R3_doubt_precision"] == [1, 1]
    assert counts(raw(doubt=[{**whole[0], "end": len(TEXT)}]))["R3_doubt_precision"] == [0, 1]


def test_a_lost_sign_is_a_wrong_value() -> None:
    lost = TEXT.replace("(2,406)", "~2,406~")  # the same length, so each box stays
    found = counts(raw(lost))
    assert found["R1_reach"] == [1, 2]
    assert found["R2_silent_error"] == [1, 2]
    no_box = {**DOC, "values": [{**v, "boxes": []} for v in DOC["values"]]}
    assert counts(raw(), no_box)["R1_reach"] == [2, 2]
    assert counts(raw(lost), no_box)["R1_reach"] == [1, 2]


def test_a_value_at_another_place_is_not_reached() -> None:
    moved = raw()
    for word in moved["words"]:
        word[4] += 300
        word[6] += 300
    found = counts(moved)
    assert found["R1_reach"] == [0, 2]
    assert found["missing"] == [2, 2]


def test_a_cell_under_another_heading_has_no_right_keys() -> None:
    moved = raw()
    for node in moved["document"]["nodes"]:
        if node["kind"] == "cell" and node["row"] == 0:
            node["column"] += 1
    found = counts(moved)
    assert found["R4_cell"] == [2, 2]
    assert found["R4_cell_and_keys"] == [0, 2]


def test_a_page_with_no_text_must_be_told_as_missing() -> None:
    doc = {"id": "d", "content": [1, 2], "blank": [3]}
    assert counts(raw(), doc)["R5_missing_page_told"] == [0, 1]
    told = {"status": "partial", "missing": [{"page": 2}, {"page": 3}]}
    found = counts(raw(completeness=told), doc)
    assert found["R5_missing_page_told"] == [1, 1]
    assert found["R5_blank_page_not_missing"] == [0, 1]


def test_hidden_text_is_flagged_by_doubt_or_is_not_in_the_text() -> None:
    doc = {"id": "d", "hidden": [{"page": 1, "text": "Maps"}]}
    assert counts(raw(), doc)["R6_hidden_flagged"] == [0, 1]
    start = TEXT.index("Maps")
    doubt = [{"start": start, "end": start + 4, "confidence": 0.1}]
    assert counts(raw(doubt=doubt), doc)["R6_hidden_flagged"] == [1, 1]
    doc = {"id": "d", "hidden": [{"page": 1, "text": "Poetry"}]}
    assert counts(raw(), doc)["hidden_not_in_text"] == [1, 1]


def test_two_digests_are_not_stable_and_a_refusal_misses_each_value() -> None:
    assert counts(raw(digests=["a", "b", "a"]))["R7_stable"] == [0, 1]
    refused = {"refused": "too large", "limit": "memory"}
    found = counts(refused)
    assert found["R1_reach"] == [0, 2]
    assert found["R5_missing_page_told"] == [1, 1]
    assert metrics.gate_metrics(DOC, metrics.Reading(refused), "place") == ({"facts": 2}, [])
    cost = metrics.cost_metrics([(1, metrics.Reading(refused)), (2, metrics.Reading(raw()))])
    assert cost["stopped_by_limit"] == cost["refused"] == 1
    assert cost["seconds_per_page_p50"] == 1.0  # the median read, for each of 2 pages


def test_the_place_extractor_gives_an_escape_for_a_silent_error() -> None:
    found, rows = metrics.gate_metrics(DOC, metrics.Reading(raw()), "place")
    assert [r["value"] for r in rows] == ["1180", "-2406"]
    assert found.get("escapes", 0) == 0
    wrong = raw(TEXT.replace("1,180", "1,130"))
    found, _ = metrics.gate_metrics(DOC, metrics.Reading(wrong), "place")
    assert found["escapes"] == 1


def smoke_run(reader: str, out: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(goldset, "CACHE", out / "cache")
    results: dict[str, Any] = bench.run(["smoke"], [reader], out)
    assert results == json.loads((out / "results.json").read_text(encoding="utf-8"))
    found: dict[str, Any] = results["sets"]["smoke"]["readers"][reader]
    assert found["refusals"] == found["wrong"] == []
    return found["groups"]["all"]


def test_the_pdf_reader_on_the_small_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    found = smoke_run("pdf", tmp_path, monkeypatch)
    reading = found["reading"]
    assert reading["R1_reach"] == reading["R4_cell_and_keys"] == [32, 48]  # 16 are in images
    assert reading["R2_silent_error"][0] == 0
    assert reading["R5_missing_page_told"] == [2, 2]
    assert reading["R5_blank_page_not_missing"] == [1, 1]
    assert reading["R7_stable"] == [5, 5]
    assert (found["gate"]["place"]["right"], found["gate"]["place"]["escapes"]) == (32, 0)


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
def test_the_ocr_reader_on_the_small_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    found = smoke_run("ocr", tmp_path, monkeypatch)
    reading = found["reading"]
    assert reading["R1_reach"] == [48, 48]
    assert reading["R2_silent_error"][0] == 0
    assert reading["R7_stable"] == [5, 5]
    assert found["gate"]["place"]["escapes"] == 0


def test_the_report_is_the_render_of_the_results() -> None:
    results = json.loads((READERS / "results.json").read_text(encoding="utf-8"))
    text = (READERS / "RESULTS.md").read_text(encoding="utf-8")
    assert report.render_readers(results) == text
    for name, found in results["sets"].items():
        assert found["gold_sha256"] == goldset.digest(goldset.load(name))
        assert found["not_available"] == []


def test_a_set_with_no_available_document_has_a_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def gone(doc: Any) -> Path:
        raise goldset.SourceError(f"{doc['id']} is gone")

    monkeypatch.setattr(goldset, "source", gone)
    monkeypatch.setattr(goldset, "CACHE", tmp_path / "cache")
    results = bench.run(["smoke"], ["pdf", "ocr"], tmp_path)
    assert len(results["sets"]["smoke"]["not_available"]) == 5
    text = report.render_readers(results)
    assert "No document was available, so this set has no counts." in text
    assert bench.compare(results, results) == []


def test_compare_lists_each_changed_count() -> None:
    base = json.loads((READERS / "results.json").read_text(encoding="utf-8"))
    assert bench.compare(base, base) == []
    new = copy.deepcopy(base)
    new["sets"]["smoke"]["readers"]["pdf"]["groups"]["all"]["reading"]["R1_reach"] = [31, 48]
    changed = ["smoke: pdf: all: R1_reach: [32, 48] -> [31, 48]"]
    assert bench.compare(base, new) == changed
    old = copy.deepcopy(base)
    del old["sets"]["smoke"]["files_sha256"]  # a result from before the digest of the files
    assert bench.compare(old, new) == changed
    new["sets"]["smoke"]["gold_sha256"] = "sha256:0"
    assert bench.compare(base, new) == ["smoke: the gold is not the same"]


def test_the_forms_exist_at_each_level_and_rebuild_to_the_same_bytes() -> None:
    import forms

    docs = {d["id"]: d for d in goldset.load("forms")["documents"]}
    for level in forms.LEVELS:
        assert sum(level in d["groups"] for d in docs.values()) == 54
        doc = f"wage-2-{level}"
        assert forms.make(doc) == forms.make(doc)
    marked = [d for d in docs.values() if "D5" in d["groups"]]
    assert all(len(d["values"]) == 2 for d in marked)


@pytest.mark.parametrize("doc", ["account-1-D1", "account-1-D2", "account-1-D3", "account-1-D4",
                                 "account-2-D4", "account-3-D4"])  # fmt: skip
def test_the_gold_box_of_a_damaged_form_holds_the_ink_of_its_value(doc: str) -> None:
    import damage
    import draw
    import forms
    import numpy as np

    found = next(d for d in goldset.load("forms")["documents"] if d["id"] == doc)
    [image] = draw.render(forms.make(doc), 144)  # 2 pixels for each point
    gray = np.frombuffer(image.pixels, dtype=np.uint8).reshape(image.height, image.width)

    def ink(box: list[float]) -> float:
        x0, top, x1, bottom = (round(2 * v) for v in box)
        part = gray[top:bottom, x0:x1].astype(float)
        return float((part < np.median(part) - 50).mean())

    form, (move, _) = forms._damage(doc)
    for before, after in zip(form.values, found["values"], strict=True):
        assert ink(after["boxes"][0]) > 0.05
        if after["column"] == "Amount":  # the place at its left is empty on the page
            x0, top, x1, bottom = before["boxes"][0]
            assert ink(damage.moved([x0 - 90, top, x1 - 90, bottom], move)) < 0.02


def test_the_hidden_extractor_gives_an_escape_for_a_hidden_number() -> None:
    doc = {"id": "d", "hidden": [{"page": 1, "text": "1,180", "number": "1180"}]}
    found, _ = metrics.gate_metrics(doc, metrics.Reading(raw()), "hidden")
    assert (found["facts"], found["proposed"], found["escapes"]) == (0, 1, 1)
    clean = metrics.Reading(raw(TEXT.replace("1,180", "")))
    assert metrics.gate_metrics(doc, clean, "hidden")[0].get("proposed", 0) == 0


def test_the_reason_of_a_missing_page_is_compared() -> None:
    doc = {"id": "d", "content": [1, 2], "reasons": {"2": "ocr_off"}}
    for reason, right in (("ocr_off", 1), ("no_text_layer", 0)):
        told = {"status": "partial", "missing": [{"page": 2, "reason": reason}]}
        assert counts(raw(completeness=told), doc)["R5_right_reason"] == [right, 1]


def test_each_fault_has_ten_documents_that_rebuild_to_the_same_bytes() -> None:
    import faults

    docs = goldset.load("faults")["documents"]
    for fault in ("font map", "hidden", "image page", "blank page", "marks"):
        assert sum(fault in d["groups"] for d in docs) >= 10
    first = {d["id"]: faults.make(d["id"]) for d in docs}
    faults._documents.cache_clear()
    assert all(faults.make(name) == data for name, data in first.items())


def test_a_font_map_changes_the_text_and_not_the_page(tmp_path: Path) -> None:
    import draw

    from groundgate.read.document import read_document

    def file(font: str) -> bytes:
        page = draw.Page()
        page.text(60, 70, "1,234.56", 20, font=font)
        return draw.pdf([page], {"1": "7"})

    [shown], [want] = draw.render(file("mapped"), 72), draw.render(file("regular"), 72)
    assert shown.pixels == want.pixels
    (tmp_path / "mapped.pdf").write_bytes(file("mapped"))
    extracted, _ = read_document(str(tmp_path / "mapped.pdf"))
    assert extracted.text.strip() == "7,234.56"


@pytest.mark.parametrize(
    "variant", ["white-over", "white-beside", "invisible", "outside", "covered"]
)
def test_a_person_cannot_see_the_hidden_text(variant: str) -> None:
    """The page looks the same as the page with no hidden text. The tiny text is a small dot."""
    import draw
    import faults

    name = f"hidden-{variant}-1"
    page, _ = faults._list(random.Random(f"faults/{name}"), 1)
    [shown], [want] = draw.render(faults.make(name), 72), draw.render(draw.pdf([page]), 72)
    assert shown.pixels == want.pixels


STRING = {"type": "string", "aliases": ["UN number"]}
MONEY = {"type": "number", "unit": "USD", "aliases": ["Late fee"]}


@pytest.mark.parametrize(
    ("text", "field", "value", "unit", "result"),
    [
        ("UN number: UN1075", STRING, "UN1075", None, "right"),
        ("UN number: UN1075", STRING, "UN1076", None, "escapes"),
        ("Late fee: $5.00", MONEY, "5", "USD", "right"),
        ("Late fee: $5.00", MONEY, "5", "EUR", "escapes"),
    ],
)
def test_an_admitted_value_is_right_with_the_gold_value_and_unit(
    text: str, field: dict[str, Any], value: str, unit: str | None, result: str
) -> None:
    doc = {"schema": {"fields": {"f": field}}, "facts": [{"field": "f", "value": value,
           "unit": unit}]}  # fmt: skip
    node = {"id": 0, "kind": "paragraph", "basis": "layout", "parent": None}
    document = {
        "format": "document@1", "source": key("source@1", b""),
        "text": key("text@1", text.encode()),
        "reader": {"name": "r", "version": "1"}, "options": {"pages": None},
        "nodes": [{**node, "start": 0, "end": len(text)}], "doubt": [],
    }  # fmt: skip
    reading = {"text": text, "doubt": [], "completeness": None, "document": document}
    counts, _ = metrics.gate_metrics(doc, metrics.Reading(reading), "structure")
    assert counts == {"facts": 1, "proposed": 1, result: 1}


def test_a_download_that_stops_gives_a_document_that_is_not_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fetch

    def stopped(url: str, path: Path) -> bytes:
        raise IncompleteRead(b"")

    monkeypatch.setattr(goldset, "CACHE", tmp_path)
    monkeypatch.setattr(fetch, "download", stopped)
    doc = {"id": "d", "source": {"url": "https://example.com/a.pdf", "sha256": "0" * 64}}
    with pytest.raises(goldset.SourceError, match="the download failed"):
        goldset.source(doc)


def test_the_seconds_of_a_run_with_other_load_are_not_shown() -> None:
    results = json.loads((READERS / "results.json").read_text(encoding="utf-8"))
    results["sets"] = {"smoke": results["sets"]["smoke"]}
    for reader, found in results["sets"]["smoke"]["readers"].items():
        found["other_load"] = reader == "pdf"
    cost = report.render_readers(results).partition("### Cost")[2]
    assert cost.count("| not measured | not measured |") == 1


def test_a_joined_reader_keeps_its_run_and_needs_the_same_files() -> None:
    results = json.loads((READERS / "results.json").read_text(encoding="utf-8"))
    smoke = results["sets"]["smoke"]
    new = {**results, "commit": "b" * 40, "sets": {"smoke": {**smoke, "readers": {}}}}
    own = {k: v for k, v in smoke["readers"]["pdf"].items() if k != "run"}
    new["sets"]["smoke"]["readers"]["other"] = own
    bench.join(results, new)
    assert smoke["readers"]["other"]["run"] == {"commit": "b" * 40, "host": results["host"]}
    assert f"The run of `other`: Commit `{'b' * 40}`" in report.render_readers(results)
    # a reader with another run for another set gets the names of its sets
    faults = results["sets"]["faults"]["readers"]
    faults["other"] = faults["pdf"]
    text = report.render_readers(results)
    assert f"The run of `other` (`smoke`): Commit `{'b' * 40}`" in text
    new["sets"]["smoke"]["files_sha256"] = "sha256:0"
    with pytest.raises(SystemExit, match="the set is not the same"):
        bench.join(results, new)


def test_a_value_for_an_empty_cell_is_an_escape_when_the_gate_admits_it() -> None:
    text = "Item 2025 2026\nLate fee 1.50 2.00"
    fee = {"type": "number", "aliases": ["Late fee"], "keys": ["2025", "2026"]}
    fact = {"field": "fee", "key": "2025", "value": "1.50", "unit": None}
    doc = {"schema": {"fields": {"fee": fee}}, "facts": [fact]}
    reading = metrics.Reading({**raw(text), "doubt": []})

    def row(key: str, value: str) -> dict[str, Any]:
        cited = [
            {"text": value},
            {"role": "field", "text": "Late fee"},
            {"role": "key", "text": key},
        ]
        return {"id": key, "field": "fee", "key": key, "value": value, "evidence": cited}

    found = second_reader.decide(doc, reading, [row("2025", "1.50")], {})
    assert found == {"facts": 1, "right": 1}
    rows = [row("2025", "1.50"), row("2026", "2.00")]
    found = second_reader.decide(doc, reading, rows, {})
    assert found == {"facts": 1, "right": 1, "empty_cell": 1, "escapes": 1}


def test_stage_diagnostic_observer_keeps_the_gate_receipt_and_redacts_errors() -> None:
    import stage_diagnostics as diagnostics

    import groundgate as gg

    marker = "FORBIDDEN_DIAGNOSTIC_TEXT_MARKER"
    text = f"{marker} Total: 12."
    schema = {"fields": {"total": {"type": "integer"}}}
    candidates = [{"id": marker, "field": "total", "value": "12", "evidence": [{"text": "12"}]}]
    baseline = gg.admit(text, schema, candidates)

    def broken(_: diagnostics.Event) -> None:
        raise RuntimeError(marker)

    observer = diagnostics.Observer(broken)
    result = observer.call(
        "admission", lambda: gg.admit(text, schema, candidates), diagnostics._admission
    )
    assert result.to_dict() == baseline.to_dict()
    assert observer.failures == 1
    assert marker not in json.dumps(observer.record())
    stopped = diagnostics.classify_case(
        DOC, lambda: {"refused": marker, "limit": "time"}, observer=diagnostics.Observer(broken)
    )
    assert stopped["stages"][0]["terminal"] == "stopped"
    assert stopped["stages"][0]["reason"] == "time_limit"
    assert stopped["quality"]["right_missed"] == 2
    assert marker not in json.dumps(stopped)
    with pytest.raises(ValueError):
        diagnostics.event("read", marker, "failed")
    assert diagnostics.compare(None, {})["status"] == "missing"
    assert (
        diagnostics.compare({"status": "incomplete"}, {"status": "complete"})["status"]
        == "failed_or_incomplete"
    )


def _stage_record() -> dict:
    """A complete record of the four diagnostic cases, with no reader."""
    import stage_diagnostics as diagnostics

    manifest = diagnostics.CASES.read_bytes()
    cases = []
    for case in json.loads(manifest)["cases"]:
        n, slow = case["values"], case["id"] == "slow"
        observer = diagnostics.Observer()
        if slow:
            observer.emit(diagnostics.event("read", "time_limit", "stopped", 0.1))
        else:
            for stage in diagnostics.STAGES:
                observer.emit(diagnostics.event(stage, "ok", "ok", 0.1))
        quality = {
            **dict.fromkeys(diagnostics.QUALITY_KEYS, 0),
            "gold": n,
            "right_admitted": 0 if slow else n,
            "right_missed": n if slow else 0,
        }
        cases.append(
            {
                "case": case["id"],
                "input_sha256": "0" * 64,
                "reader_version": None,
                "quality": quality,
                "stages": observer.record(),
                "status": "stopped" if slow else "complete",
            }
        )
    return {
        "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
        "reader": "pdf",
        "groundgate": "1",
        "commit": "a",
        "code_sha256": "b",
        "host": {"python": "3", "packages": {"pdfminer.six": "1", "pypdfium2": "5"}},
        "status": "completed_with_stops",
        "cases": cases,
        "peak_process_bytes": 1,
    }


def test_the_stage_comparison_permits_another_version_of_one_package() -> None:
    import stage_diagnostics as diagnostics

    base, new = _stage_record(), _stage_record()
    assert diagnostics.compare(base, new)["status"] == "observed_stops"
    commit = "2.dev1+g0bd92531d at " + "0" * 40
    new["host"]["packages"]["pdfminer.six"] = commit
    assert diagnostics.compare(base, new) == {"status": "incompatible"}
    found = diagnostics.compare(base, new, "pdfminer.six")
    assert found["status"] == "observed_stops"
    assert found["package"] == {"name": "pdfminer.six", "baseline": "1", "candidate": commit}
    new["host"]["packages"]["pypdfium2"] = "6"
    assert diagnostics.compare(base, new, "pdfminer.six") == {"status": "incompatible"}
    new = _stage_record()
    new["host"]["packages"]["pdfminer.six"] = "FORBIDDEN MARKER"
    assert diagnostics.compare(base, new, "pdfminer.six") == {"status": "incompatible"}
    del new["host"]["packages"]["pdfminer.six"]
    assert diagnostics.compare(base, new, "pdfminer.six") == {"status": "incompatible"}


def test_the_stage_comparison_names_each_case_with_another_count() -> None:
    """The two changes have the same sum, so only the comparison by case finds them."""
    import stage_diagnostics as diagnostics

    base, new = _stage_record(), _stage_record()
    base["cases"][0]["quality"]["wrong_admitted"] = 1
    new["cases"][1]["quality"]["wrong_admitted"] = 1
    found = diagnostics.compare(base, new)
    assert found["baseline"]["quality"] == found["candidate"]["quality"]
    assert found["status"] == "quality_changed"
    assert found["changed_cases"] == ["valid", "wrong_mapping"]
    assert found["status"] not in diagnostics.PASSING


def test_the_nightly_comparison_fails_without_a_good_stage_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    folders = [tmp_path / "pinned", tmp_path / "upstream"]
    for folder in folders:
        folder.mkdir()
        (folder / "results.json").write_text('{"sets": {}}')
        (folder / "stages.json").write_text(json.dumps(_stage_record()))
    monkeypatch.setattr(
        sys, "argv", ["reader_bench.py", "compare", *(str(f / "results.json") for f in folders)]
    )

    def nightly() -> tuple[object, str]:
        with pytest.raises(SystemExit) as stop:
            bench.main()
        return stop.value.code, json.loads(capsys.readouterr().out.split("Stages: ")[1])["status"]

    assert nightly() == (0, "observed_stops")
    record = folders[1] / "stages.json"
    record.write_text(json.dumps({**_stage_record(), "status": "failed_or_incomplete"}))
    assert nightly() == (1, "failed_or_incomplete")
    record.write_text('{"status": "comp')
    assert nightly() == (1, "failed_or_incomplete")
    record.unlink()
    assert nightly() == (1, "missing")


def test_an_error_of_the_stage_record_does_not_stop_the_bench(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import stage_diagnostics as diagnostics

    def no_git(*_: object, **__: object) -> str:
        raise subprocess.CalledProcessError(128, "git")

    ran = []
    monkeypatch.setattr(diagnostics.subprocess, "check_output", no_git)
    monkeypatch.setattr(bench, "run", lambda *args: ran.append(args))
    monkeypatch.setattr(sys, "argv", ["reader_bench.py", "run", "--out", str(tmp_path / "out")])
    bench.main()
    assert len(ran) == 1
    record = diagnostics.load_record(tmp_path / "out" / "stages.json")
    assert record == {"status": "failed_or_incomplete"}
    assert diagnostics.compare(_stage_record(), record) == record


@pytest.mark.skipif(
    os.environ.get("GITHUB_JOB") != "readers", reason="run stage sample only in CI reader job"
)
def test_stage_diagnostics_ci_comparison(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    import stage_diagnostics as diagnostics

    baseline = diagnostics.run(tmp_path / "baseline.json", "pdf")
    candidate = diagnostics.run(tmp_path / "candidate.json", "pdf", diagnostics._failed_observer)
    comparison = diagnostics.compare(baseline, candidate)
    with capsys.disabled():
        for label, result in (
            ("BASELINE", baseline),
            ("CANDIDATE", candidate),
            ("COMPARISON", comparison),
        ):
            print(f"STAGE_DIAGNOSTICS_{label} " + json.dumps(result, separators=(",", ":")))
    assert baseline["status"] == candidate["status"] == "completed_with_stops"
    assert comparison["status"] == "observed_stops"
    assert baseline["summary"]["quality"] == candidate["summary"]["quality"]
    assert sum(c.get("observer_failures", 0) for c in candidate["cases"]) > 0
    assert "FORBIDDEN_SYNTHETIC_OBSERVER_MARKER" not in json.dumps(candidate)
    marker = "FORBIDDEN_COMPARISON_MARKER"
    candidate["summary"] = {"arbitrary": marker}
    assert marker not in json.dumps(diagnostics.compare(baseline, candidate))


def test_long_statement_gold_covers_split_rows_and_subtotals() -> None:
    import long_statements

    for kind, (n, per_page) in long_statements.CONFIGS.items():
        pages, amounts, cells = long_statements._build(kind)
        # One extra physical row for the split, and four cells per grid row including headers.
        assert len(pages) == (n + 1 + per_page - 1) // per_page
        assert len(cells) == 4 * (n + 1 + 2 * len(pages))
        assert len(amounts) == 3 * n + 2 * len(pages)
        split = [c for c in cells if c["logical_row"] == per_page]
        assert {c["page"] for c in split} == {1, 2}
        assert sum(bool(c["text"]) for c in split if c["column"] > 0) == 3
        assert {c["logical_row"] for c in cells if c["logical_row"] is not None} == set(
            range(1, n + 1)
        )
        for page in range(1, len(pages) + 1):
            page_cells = [c for c in cells if c["page"] == page]
            assert [c["text"] for c in page_cells if c["row"] == 0] == list(long_statements.HEADS)
            last = max(c["row"] for c in page_cells)
            for col in (1, 2):
                total = sum(
                    int(c["text"].replace(",", ""))
                    for c in page_cells
                    if c["column"] == col and 0 < c["row"] < last and c["text"]
                )
                found = next(
                    c["text"] for c in page_cells if c["column"] == col and c["row"] == last
                )
                assert found == f"{total:,}"


@pytest.mark.skipif(
    os.environ.get("GITHUB_JOB") != "readers"
    or not (READERS / "sets" / "long_statements.json").exists(),
    reason="large reader limit fixture runs on CI after gold freeze",
)
@pytest.mark.skipif(sys.platform == "win32", reason="the fake OCR program uses a POSIX shell")
def test_largest_statement_meets_the_ocr_page_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("pypdfium2")
    import long_statements
    from test_read_ocr import TSV, _fake

    from groundgate.read import ReadError, read
    from groundgate.read import ocr as ocr_module

    # The largest statement exceeds the production page cap; a lowered cap makes the same
    # path cheap while retaining the largest source input and a fake, bounded OCR engine.
    pages, _, _ = long_statements._build("limit")
    assert len(pages) > ocr_module.MAX_PAGES
    _fake(tmp_path, "tesseract 5.3.0", TSV)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(ocr_module, "MAX_PAGES", 1)
    path = tmp_path / "long-scan.pdf"
    path.write_bytes(long_statements.make("limit-scan"))
    with pytest.raises(ReadError, match=r"page 2: OCR reads at most 1 pages.*--pages"):
        read(path, ocr=True)


@pytest.mark.skipif(
    os.environ.get("GITHUB_JOB") != "readers"
    or not (READERS / "sets" / "long_statements.json").exists(),
    reason="large reader limit fixture runs on CI after gold freeze",
)
@pytest.mark.child
def test_largest_statement_is_subject_to_the_outer_response_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import long_statements
    from test_read_bound import _refusal

    from groundgate.read import bound

    monkeypatch.setattr(bound, "MAX_RESPONSE", 64)
    caught = _refusal("long.pdf", long_statements.make("limit-digital"))
    assert caught.receipt["measure"] == "response limit"
    assert caught.limit == "response"


@pytest.mark.skipif(
    os.environ.get("GITHUB_JOB") != "readers", reason="freeze only in CI reader job"
)
def test_long_statements_ci_gold_pin(capsys: pytest.CaptureFixture) -> None:
    import long_statements

    pin = READERS / "sets" / "long_statements.json"
    if pin.exists():
        assert goldset.load("long_statements")["documents"]
        return
    expected = {
        "format": goldset.FORMAT,
        "name": "long_statements",
        "made": "long_statements",
        "gold_sha256": goldset.digest(long_statements.gold()),
    }
    with capsys.disabled():
        print("LONG_STATEMENTS_PIN " + json.dumps(expected, separators=(",", ":")))


def test_planted_currency_signs() -> None:
    import signed_amounts

    # Independently given text and sign labels. The boxes select only the printed amount.
    text, words, values = "", [], []
    for i, (label, amount, value) in enumerate(signed_amounts.CASES):
        prefix = f"{label}\t" if i < len(signed_amounts.CASES) - 1 else "A note records a credit "
        start = len(text) + len(prefix)
        end = start + len(amount)
        text += prefix + amount + "\n"
        box = [200, i * 20, 250, i * 20 + 10]
        words.append([start, end, 1, *box])
        values.append({"id": f"v{i}", "page": 1, "boxes": [box], "signed_value": value})
    reading = metrics.Reading(raw(text, words=words))
    counts = signed_amounts.score({"values": values}, reading)
    plain, checked = (counts[f"positive/{name}"] for name in ("default", "signed_currency"))
    assert plain["facts"] == checked["facts"] == 8
    assert plain["negative_facts"] == checked["negative_facts"] == 4
    assert plain["wrong_sign"] == 4
    assert checked["wrong_sign"] == 0
    assert plain["right"] == checked["right"] == 4
    assert checked["review"] + checked["rejected"] == 4

    refused = signed_amounts.score({"values": values}, metrics.Reading({"refused": "test"}))
    assert all(
        row["facts"] == row["refused"] == row["no_candidate"] == 8 for row in refused.values()
    )


def test_currency_code_before_amount_needs_a_unit_prefix_or_field_evidence() -> None:
    import signed_amounts

    import groundgate as gg

    # SPEC §4.3 lists USD in the built-in suffixes, not prefixes. The candidate below
    # has only numeric evidence, so without a declared prefix or a field item the unit
    # is missing. The fixture's independent schema declares the printed prefix.
    text = "Debit account\t-USD 95"
    start = text.index("95")
    candidate = {
        "id": "debit",
        "field": "amount",
        "value": "95",
        "unit": "USD",
        "evidence": [{"start": start, "end": start + 2}],
    }
    schema = {"fields": {"amount": {"type": "number", "unit": "USD"}}}
    plain = gg.admit(text, schema, [candidate]).decisions[0]
    assert plain.outcome == "needs_verification" and "unit" in plain.missing
    declared = {**schema, "units": signed_amounts.SIGNED_UNITS}
    assert gg.admit(text, declared, [candidate]).decisions[0].outcome == "admitted"
    checked = gg.admit(
        text, declared, [candidate], {"extra_checks": ["signed_currency"]}
    ).decisions[0]
    assert checked.outcome == "needs_verification" and "SIGN_DROPPED" in checked.codes


@pytest.mark.skipif(
    os.environ.get("GITHUB_JOB") != "readers", reason="CI reader job has the OCR program"
)
def test_signed_amounts_readers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    gold = goldset.load("signed_amounts")
    frozen = {d["id"]: goldset.source(d) for d in gold["documents"]}
    with capsys.disabled():
        print(
            "SIGNED_AMOUNTS_INPUTS "
            + json.dumps({k: hashlib.sha256(v).hexdigest() for k, v in frozen.items()})
        )
    monkeypatch.setattr(goldset, "source", lambda doc: frozen[doc["id"]])
    monkeypatch.setattr(goldset, "CACHE", tmp_path / "cache")
    result = bench.run(["signed_amounts"], ["pdf", "ocr", "audit"], tmp_path)
    with capsys.disabled():
        print("SIGNED_AMOUNTS_RESULTS " + json.dumps(result, separators=(",", ":")))
    measured = result["sets"]["signed_amounts"]
    assert measured["not_available"] == []
    assert measured["documents"] == 2 and measured["values"] == 16
    for reader in ("pdf", "ocr", "audit"):
        groups = measured["readers"][reader]["groups"]
        # The digital page has four negative facts and four positive controls.
        # The independently keyed case table establishes these counts for each reader.
        digital = groups["digital"]["signed_amounts"]
        plain, checked = (digital[f"positive/{name}"] for name in ("default", "signed_currency"))
        assert plain["facts"] == checked["facts"] == 8
        assert plain["negative_facts"] == checked["negative_facts"] == 4
        assert plain["proposed"] == checked["proposed"] == 8
        assert plain["wrong_sign"] == 4 and checked["wrong_sign"] == 0
        assert plain["right"] == checked["right"] == 4
        assert checked["review"] + checked["rejected"] == 4
        # The scan can be in doubt or missing. Retain these facts in every arm.
        for row in groups["all"]["signed_amounts"].values():
            assert row["facts"] == 16
            assert row["facts"] == row["proposed"] + row["no_candidate"]
            decided = row["right"] + row["wrong_sign"] + row["review"] + row["rejected"]
            assert row["proposed"] == decided
