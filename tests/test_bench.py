"""The benchmark's scoring rules and the labeling app's safeguards."""

from __future__ import annotations

import copy
import http.client
import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

BENCH = Path(__file__).parent.parent / "bench"
sys.path[:0] = [str(BENCH), str(BENCH / "label"), str(BENCH / "patterns")]  # not a package

import app  # noqa: E402  (bench/label/app.py)
import core_latency  # noqa: E402
import core_time  # noqa: E402
import localweb  # noqa: E402  (bench/localweb.py)
import pairs  # noqa: E402  (bench/patterns/pairs.py)
import score  # noqa: E402  (bench/score.py)
import triage  # noqa: E402  (bench/patterns/triage.py)

TEXT = "Tablets: 10 mg. The maximum dose is 40 mg once daily."


def test_core_latency_frozen_record(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    """The CI check records the full frozen sample in a fresh process with no latency assertion."""
    ci = (
        bool(os.environ.get("GITHUB_ACTIONS"))
        and sys.platform == "linux"
        and (sys.version_info[:2] == (3, 12))
    )
    out = tmp_path / "results.json"
    argv = [sys.executable, str(BENCH / "core_latency.py"), str(out)]
    if not ci:
        argv.extend(["--repeats", "1", "--other-load"])
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    finally:
        if ci:
            # The retained CI test log includes incomplete or missing records after a failure.
            with capsys.disabled():
                print(
                    "CORE_LATENCY_RESULTS "
                    + (
                        json.dumps(json.loads(out.read_text()), separators=(",", ":"))
                        if out.is_file()
                        else '{"status":"missing"}'
                    )
                )
    found = json.loads(out.read_text())
    assert done.returncode == 0, done.stderr
    assert found["status"] == "complete"
    manifest, _ = core_latency.workload()
    n = manifest["repeats"] if ci else 1
    assert len(found["calls"]) == 6 * n
    for case in manifest["cases"]:
        rows = [r for r in found["calls"] if r["text_bytes"] == case["text_bytes"]]
        assert len(rows) == 2 * n
        assert all(r["candidates"] == 2 * case["pairs"] for r in rows)
        for row in rows:
            if row["part"] == "admit":
                assert row["correct_admitted"] == case["admitted"]
                assert row["wrong_admitted"] == 0
                assert row["rejected"] == case["rejected"]


def test_core_latency_records_failed_and_missing_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failed(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("forbidden synthetic marker")

    monkeypatch.setattr(core_latency.gg, "admit", failed)
    out = tmp_path / "results.json"
    result = core_latency.run(out, repeats=1, other_load=True)
    assert result["status"] == "failed"
    assert [r["status"] for r in result["calls"]] == ["failed", "missing"] * 3
    assert all(r["target_met"] is False for r in result["summary"])
    assert "forbidden synthetic marker" not in out.read_text()
    with pytest.raises(FileExistsError):
        core_latency.run(out, repeats=1)


def test_core_latency_bands_and_nearest_rank() -> None:
    calls = [
        {"part": "admit", "text_bytes": 100000, "candidates": 50, "status": "ok", "wall_s": i / 10}
        for i in range(1, 21)
    ]
    calls.append({**calls[-1], "text_bytes": 100001, "candidates": 51})
    in_target, out_of_target = core_time.call_summary(calls)
    assert (in_target["attempts"], in_target["p50_s"], in_target["p95_s"]) == (20, 1, 1.9)
    assert in_target["target_met"] is False
    assert out_of_target["target_met"] is None


def gold() -> score.Gold:
    fields = {
        "tablet_strengths": {"type": "number", "unit": "mg", "multiple": True},
        "max_dose": {"type": "number", "unit": "mg"},
        "pediatric_min_age": {"type": "integer", "unit": "years"},
        "hepatic_dose": {"type": "number", "unit": "mg"},
    }
    return score.Gold(
        doc="d",
        kind="fda",
        text=TEXT,
        schema={"fields": fields, "units": {}},
        values={"tablet_strengths": {"10"}, "max_dose": {"40"}},
        evidence={("tablet_strengths", "10"): [(9, 14)], ("max_dose", "40"): [(36, 41)]},
        absent={"pediatric_min_age"},
        excluded=set(),
        checked=True,
    )


def cand(field: str, value: object, unit: str | None = "mg", at: str | None = None) -> dict:
    c: dict[str, Any] = {"field": field, "value": value}
    if unit:
        c["unit"] = unit
    if at:
        s = TEXT.index(at)
        c["evidence"] = {"start": s, "end": s + len(at), "text": at}
    return c


@pytest.mark.parametrize(
    ("c", "label", "cites"),
    [
        (cand("max_dose", "40", at="40 mg"), "correct", True),
        (cand("max_dose", 40, at="40 mg"), "correct", True),
        (cand("max_dose", "40.0"), "correct", False),
        (cand("tablet_strengths", "40", at="40 mg"), "wrong_value", False),
        (cand("max_dose", "40", unit="mcg"), "wrong_unit", False),
        (cand("max_dose", "null"), "unparsable", False),
        (cand("pediatric_min_age", "6", unit="years"), "absent_field", False),
        (cand("hepatic_dose", "5"), "unscored", False),
        (cand("dose", "40"), "off_schema", False),
    ],
)
def test_judge(c: dict, label: str, cites: bool) -> None:
    assert score.judge(gold(), c) == (label, cites)


def test_right_value_from_the_wrong_place_is_correct_but_not_cited() -> None:
    assert score.judge(gold(), cand("tablet_strengths", "10", at="10 mg")) == ("correct", True)
    wrong_place = cand("max_dose", "40")
    wrong_place["evidence"] = {"start": 9, "end": 14, "text": "10 mg"}
    assert score.judge(gold(), wrong_place) == ("correct", False)


def test_wilson() -> None:
    lo, hi = score.wilson(0, 10)
    assert lo == 0 and hi == pytest.approx(0.2775, abs=1e-4)
    lo, hi = score.wilson(5, 10)
    assert (lo, hi) == (pytest.approx(0.2366, abs=1e-4), pytest.approx(0.7634, abs=1e-4))
    assert score.rate(0, 0)["rate"] is None


def test_groundgate_decisions_map_to_accept_review_reject() -> None:
    g = gold()
    rows = score.rows_for(
        g,
        [
            cand("max_dose", "40", at="40 mg"),
            cand("max_dose", "400", at="40 mg"),
            cand("tablet_strengths", "10", at="10 mg"),
        ],
        "m",
        1000,
    )
    assert [score.decide("groundgate", r) for r in rows] == ["accept", "reject", "accept"]
    assert [score.decide("lx_all", r) for r in rows] == ["accept"] * 3
    assert [r.label for r in rows] == ["correct", "wrong_value", "correct"]


def test_near_miss_changes_the_second_digit() -> None:
    from decimal import Decimal

    assert score._near(Decimal(1800)) == Decimal(1000)
    assert score._near(Decimal(7)) == Decimal(8)
    assert score._near(Decimal("0.4")) == Decimal("0.6")


def test_a_keyed_fact_is_judged_on_its_key() -> None:
    g = gold()
    g.schema["fields"]["max_dose"]["keys"] = ["Hypertension", "Heart Failure"]
    g.keyed = {"max_dose": {("Heart Failure", "40")}}
    assert score.judge(g, cand("max_dose", "40", at="40 mg") | {"key": "heart  failure"}) == (
        "correct",
        True,
    )
    assert score.judge(g, cand("max_dose", "40") | {"key": "Hypertension"})[0] == "wrong_key"
    assert score.judge(g, cand("max_dose", "40"))[0] == "wrong_key"  # no key at all
    assert score.judge(g, cand("max_dose", "20") | {"key": "Hypertension"})[0] == "wrong_value"


def test_spec_01_sees_a_keyed_field_as_multiple() -> None:
    import decide  # bench/decide.py

    schema = {"fields": {"d": {"type": "number", "keys": ["A", "B"]}, "e": {"type": "number"}}}
    assert decide.as_01(schema)["fields"] == {
        "d": {"type": "number", "multiple": True},
        "e": {"type": "number"},
    }
    assert schema["fields"]["d"]["keys"] == ["A", "B"]  # the 0.2 schema is not changed


def test_a_control_judgment_is_saved_and_checked(
    served: tuple[int, dict], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    port, _ = served
    item = {"doc": "d", "field": "max_dose", "key": None, "value": "40", "unit": "mg"}
    item |= {"start": 36, "end": 41, "quote": "40 mg", "judgment": None, "note": ""}
    (tmp_path / "controls.json").write_text(json.dumps({"items": [item]}))
    monkeypatch.setattr(app, "CONTROLS", True)
    docs = call(port, "GET", "/api/docs", token=app.TOKEN)[1]
    assert docs == [app.control_summary("d", [item])] and docs[0]["open"] == 1
    bad = {"index": 0, "judgment": "maybe"}
    assert call(port, "POST", "/api/controls/d", bad, app.TOKEN)[0] == 422
    assert (
        call(port, "POST", "/api/controls/d", {"index": 3, "judgment": "wrong"}, app.TOKEN)[0]
        == 422
    )
    status, body = call(
        port, "POST", "/api/controls/d", {"index": 0, "judgment": "wrong"}, app.TOKEN
    )
    assert status == 200 and body["open"] == 0
    saved = json.loads((tmp_path / "controls.json").read_text())["items"][0]
    assert saved["judgment"] == "wrong"
    assert call(port, "POST", "/api/controls/d", {"index": 0, "judgment": "wrong"})[0] == 403


# ---------------------------------------------------------------------------- label app


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[int, dict]]:
    (tmp_path / "gold").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "d.txt").write_text(TEXT, encoding="utf-8")
    g = {
        "doc": "d",
        "kind": "fda",
        "fields": {"max_dose": {"schema": {"type": "number", "unit": "mg"}, "description": ""}},
        "units": {},
        "facts": [
            {
                "id": "f1",
                "field": "max_dose",
                "value": "40",
                "unit": "mg",
                "evidence": [{"start": 36, "end": 41}],
                "status": "draft",
            }
        ],
        "absent": {},
        "excluded": {},
        "checked": None,
    }
    (tmp_path / "gold" / "d.json").write_text(json.dumps(g))
    monkeypatch.setattr(app, "GOLD", tmp_path / "gold")
    monkeypatch.setattr(app, "DOCS", tmp_path / "docs")
    server = localweb.LocalServer(0, app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], g
    server.shutdown()
    server.server_close()


def call(port: int, method: str, path: str, body: Any = None, token: str | None = None) -> tuple:
    conn = http.client.HTTPConnection("127.0.0.1", port)
    headers = {"X-Label-Token": token} if token else {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn.request(method, path, json.dumps(body) if body is not None else None, headers)
    r = conn.getresponse()
    raw = r.read()
    if r.getheader("Content-Type", "").startswith("text/plain"):
        return r.status, raw.decode()
    return r.status, json.loads(raw or b"null")


def test_label_app_refuses_another_host(served: tuple[int, dict]) -> None:
    port, _ = served
    conn = http.client.HTTPConnection("127.0.0.1", port)
    conn.request("GET", "/api/docs", headers={"Host": "evil.test", "X-Label-Token": app.TOKEN})
    assert conn.getresponse().status == 421


def test_api_needs_the_page_token(served: tuple[int, dict]) -> None:
    port, _ = served
    assert call(port, "GET", "/api/docs")[0] == 403
    assert call(port, "GET", "/api/docs", token="guess")[0] == 403
    status, docs = call(port, "GET", "/api/docs", token=app.TOKEN)
    assert status == 200 and docs[0]["open"] == 1


def test_the_absent_pass_lists_only_documents_with_an_absence(
    served: tuple[int, dict], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    port, g = served
    monkeypatch.setattr(app, "ABSENT_PASS", "fda")
    assert call(port, "GET", "/api/docs", token=app.TOKEN)[1] == []
    g["absent"] = {"max_dose": "confirmed"}
    (tmp_path / "gold" / "d.json").write_text(json.dumps(g))
    assert [d["id"] for d in call(port, "GET", "/api/docs", token=app.TOKEN)[1]] == ["d"]
    monkeypatch.setattr(app, "ABSENT_PASS", "irs")
    assert call(port, "GET", "/api/docs", token=app.TOKEN)[1] == []


def test_save_rules(served: tuple[int, dict], tmp_path: Path) -> None:
    port, g = served
    status, body = call(port, "POST", "/api/doc/d", {"gold": g, "done": True}, app.TOKEN)
    assert status == 422 and "decide every" in body["error"]

    bad = copy.deepcopy(g)
    bad["facts"][0]["evidence"] = [{"start": 0, "end": 10_000}]
    assert call(port, "POST", "/api/doc/d", {"gold": bad}, app.TOKEN)[0] == 422

    bad = copy.deepcopy(g)
    bad["facts"][0]["value"] = "$40"
    assert call(port, "POST", "/api/doc/d", {"gold": bad}, app.TOKEN)[0] == 422

    ok = copy.deepcopy(g)
    ok["facts"][0].update(status="confirmed", unit="mcg")
    status, _ = call(
        port, "POST", "/api/doc/d", {"gold": ok, "done": True, "seconds": 90}, app.TOKEN
    )
    assert status == 200
    saved = json.loads((tmp_path / "gold" / "d.json").read_text())
    assert saved["checked"]["by"] == "person"
    assert saved["seconds_spent"] == 90
    assert saved["facts"][0]["unit"] == "mg"  # units always come from the field


def test_the_pdf_pane_maps_text_pages_to_pdf_pages(
    served: tuple[int, dict], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    port, _ = served
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "d.pdf").write_bytes(b"%PDF-1.4 test")
    sources = {"sources": [{"id": "d", "kind": "irs", "url": "u", "select": {"pages": [11, 6]}}]}
    (tmp_path / "sources.json").write_text(json.dumps(sources))
    monkeypatch.setattr(app, "CACHE", tmp_path / ".cache")
    monkeypatch.setattr(app, "SOURCES", tmp_path / "sources.json")
    status, body = call(port, "GET", "/api/doc/d", token=app.TOKEN)
    assert status == 200 and body["pdf"] == {"url": "/source/d", "pages": [6, 11]}
    # the pane adds a query so the viewer loads the page again
    conn = http.client.HTTPConnection("127.0.0.1", port)
    conn.request("GET", "/source/d?p=11")
    r = conn.getresponse()
    assert r.status == 200 and r.read() == b"%PDF-1.4 test"


def test_a_nested_section_with_the_same_code_is_read_once() -> None:
    from fetch import spl_sections

    xml = (
        b'<document xmlns="urn:hl7-org:v3"><section><code code="34068-7"/><text>Dose 5 mg.</text>'
        b'<component><section><code code="34068-7"/><text>Adults: 10 mg.</text></section>'
        b"</component></section></document>"
    )
    text = spl_sections(xml, ["34068-7"])
    assert text.count("Adults: 10 mg.") == 1 and "Dose 5 mg." in text


def test_keyed_facts_need_a_key_from_the_list(served: tuple[int, dict], tmp_path: Path) -> None:
    port, g = served
    keyed = copy.deepcopy(g)
    keyed["doc"] = "k"
    keyed["fields"]["max_dose"]["schema"]["keys"] = ["Hypertension", "Angina"]
    (tmp_path / "docs" / "k.txt").write_text(TEXT, encoding="utf-8")
    (tmp_path / "gold" / "k.json").write_text(json.dumps(keyed))

    keyed["facts"][0]["status"] = "confirmed"
    status, body = call(port, "POST", "/api/doc/k", {"gold": keyed, "done": True}, app.TOKEN)
    assert status == 422 and "pick a key" in body["error"]
    keyed["facts"][0]["key"] = "Migraine"
    assert call(port, "POST", "/api/doc/k", {"gold": keyed}, app.TOKEN)[0] == 422
    keyed["facts"][0]["key"] = "Angina"
    assert call(port, "POST", "/api/doc/k", {"gold": keyed, "done": True}, app.TOKEN)[0] == 200


def test_set2_drafts_must_write_their_value() -> None:
    sys.path.insert(0, str(BENCH / "set2" / "gold"))
    import build

    assert build.stated("141900000000000", "$141.9 trillion")
    assert build.stated("1600", "$1,600") and not build.stated("16000", "$1,600")
    text = "Limit: $7,000.\nOver 50:  $8,000."
    span, quote = build.locate(text, "Over 50: [[$8,000]]")
    assert quote == "$8,000" and span == {"start": 25, "end": 31}
    with pytest.raises(ValueError, match="2 times"):
        build.locate("$5 and $5", "[[$5]]")


def test_original_document_opens_without_the_token(
    served: tuple[int, dict], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    port, _ = served
    monkeypatch.setattr(app, "CACHE", tmp_path)
    assert call(port, "GET", "/api/doc/d", token=app.TOKEN)[1]["source"] is None
    (tmp_path / "d.pdf").write_bytes(b"%PDF-1.4")
    assert call(port, "GET", "/api/doc/d", token=app.TOKEN)[1]["source"] == "/source/d"
    conn = http.client.HTTPConnection("127.0.0.1", port)
    conn.request("GET", "/source/d")
    r = conn.getresponse()
    assert (r.status, r.getheader("Content-Type"), r.read()) == (
        200,
        "application/pdf",
        b"%PDF-1.4",
    )
    assert call(port, "GET", "/source/other")[0] == 403


# ---------------------------------------------------------------------------- planting


def test_text_plants_qualify_the_value_where_it_is_written() -> None:
    g = gold()
    text = "The fee is $1,500 per year."
    (num,) = [t for t in score.tokens(text) if t.value is not None]
    g.schema["fields"]["fee"] = {"type": "number", "unit": "USD"}
    plants = score._plant_text(g, text, "fee", num)
    assert plants["qualifier_in_text"][0] == "The fee is more than $1,500 per year."
    assert plants["scale_word_in_text"][0] == "The fee is $1,500 million per year."
    g.schema["fields"]["fee"]["comparator"] = "gt"
    assert "qualifier_in_text" not in score._plant_text(g, text, "fee", num)
    assert "scale_word_in_text" not in score._plant_text(g, TEXT, "max_dose", score.tokens(TEXT)[0])


def test_extraction_plants() -> None:
    pytest.importorskip("langextract")
    g = gold()
    text = "Flight time: 0.4 hours. Wage base: 184,500 dollars."
    g.schema["fields"]["t"] = {"type": "number", "unit": "hours"}
    g.schema["fields"]["w"] = {"type": "number", "unit": "USD"}
    (chunk,) = score._chunks(text)
    for name, value, quote in (("t", "0.4", "0.4 hours"), ("w", "184500", "184,500 dollars")):
        s = text.index(quote)
        num = score.tokens(text, s, s + len(quote))[0]
        plants = score._plant(g, text, chunk, name, value, s, s + len(quote), num)
        if name == "t":
            assert plants["decimal_dropped"][1] == "4"
            assert "comma_as_decimal" not in plants
        else:
            assert plants["comma_as_decimal"][1] == "184.5"
            assert "decimal_dropped" not in plants


# ---------------------------------------------------------------------------- codex harness


@pytest.mark.parametrize(("provider", "cli"), [("codex", "codex"), ("claude-cli", "claude")])
def test_propose_cli_flags_and_environment(
    provider: str, cli: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("langextract")
    import subprocess
    from unittest.mock import Mock

    import propose

    expected_env = {"PATH": "/test/bin", "HOME": "/test/home", "CODEX_HOME": "/test/codex"}
    for name, value in expected_env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("TEST_SECRET", "secret")

    out = '{"extractions": []}'
    if cli == "codex":
        reply = {"type": "item.completed", "item": {"type": "agent_message", "text": out}}
    else:
        reply = {"result": out, "modelUsage": {"m": {}}, "num_turns": 1}
    run = Mock(
        side_effect=[
            subprocess.CompletedProcess([], 0, "test version", ""),
            subprocess.CompletedProcess([], 0, json.dumps(reply), ""),
        ]
    )
    monkeypatch.setattr(propose.subprocess, "run", run)
    monkeypatch.setattr(propose, "SET", tmp_path)
    monkeypatch.setattr(propose, "KEY_SPAN", False)
    monkeypatch.setattr(propose, "ROLES", False)
    monkeypatch.setattr(
        sys, "argv", ["propose.py", "--provider", provider, "--model", "m", "--set", str(tmp_path)]
    )
    propose.main()
    assert propose.CLIModel(provider, "m", 1, None)._one("prompt")[0] == out

    version, extraction = run.call_args_list
    assert version.args[0] == [cli, "--version"]
    assert version.kwargs["env"] == extraction.kwargs["env"] == expected_env
    cmd = extraction.args[0]
    assert cmd[0] == cli
    if cli == "codex":
        options = list(pairwise(cmd))
        assert ("-c", 'web_search="disabled"') in options
        assert {value for flag, value in options if flag == "--disable"} == {
            "apps",
            "browser_use",
            "browser_use_external",
            "computer_use",
            "in_app_browser",
        }


def test_codex_replies_that_used_a_tool_are_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("langextract")
    import subprocess

    import propose

    events = [
        {"type": "item.completed", "item": {"type": "reasoning", "text": "..."}},
        {"type": "item.completed", "item": {"type": "command_execution", "command": "cat x"}},
        {"type": "item.completed", "item": {"type": "error", "message": "Skill descriptions..."}},
        {
            "type": "item.completed",
            "item": {"type": "agent_message", "text": '{"extractions": []}'},
        },
    ]
    done = subprocess.CompletedProcess([], 0, "\n".join(json.dumps(e) for e in events), "")
    monkeypatch.setattr(propose.subprocess, "run", lambda *a, **k: done)
    model = propose.CLIModel("codex", "m", 1, "low")
    assert model._codex("prompt") == ('{"extractions": []}', 1, ["Skill descriptions..."])
    assert 'model_reasoning_effort="low"' in model.command()
    assert model.command()[model.command().index("-s") + 1] == "read-only"

    failed = {"type": "turn.failed", "error": {"message": "model is not supported"}}
    monkeypatch.setattr(
        propose.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess([], 1, json.dumps(failed), ""),
    )
    with pytest.raises(RuntimeError, match="not supported"):
        model._codex("prompt")


def test_claude_replies_from_another_model_are_discarded(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("langextract")
    import subprocess

    import propose

    def reply(model: str, turns: int = 1) -> subprocess.CompletedProcess[str]:
        body = {"result": '{"extractions": []}', "modelUsage": {model: {}}, "num_turns": turns}
        return subprocess.CompletedProcess([], 0, json.dumps(body), "")

    replies = iter([reply("fallback"), reply("m", turns=2), reply("m")])
    monkeypatch.setattr(propose.subprocess, "run", lambda *a, **k: next(replies))
    monkeypatch.setattr(propose.time, "sleep", lambda s: None)
    model = propose.CLIModel("claude-cli", "m", 1, None)
    out, notes = model._one("prompt")
    assert out == '{"extractions": []}'
    assert notes == {"discarded_for_harness": 2}
    cmd = model.command()
    assert cmd[cmd.index("--tools") + 1] == "" and cmd[cmd.index("--setting-sources") + 1] == ""


def test_a_refused_chunk_is_recorded_and_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("langextract")
    import subprocess

    import langextract as lx
    import propose

    body = {"is_error": True, "stop_reason": "refusal", "result": "API Error: ..."}
    calls = []

    def run(*a: object, **k: object) -> subprocess.CompletedProcess[str]:
        calls.append(a)
        return subprocess.CompletedProcess([], 1, json.dumps(body), "")

    monkeypatch.setattr(propose.subprocess, "run", run)
    model = propose.CLIModel("claude-cli", "m", 1, None)
    assert model._one("prompt") == ("", {"refused": 1})
    assert len(calls) == 1  # not retried
    result = lx.extract(
        text_or_documents="Some text.",
        prompt_description="Extract amounts.",
        examples=propose.EXAMPLES["irs"],
        fence_output=False,
        use_schema_constraints=False,
        show_progress=False,
        model=model,
    )
    assert result.extractions == []
    assert model.raw[0]["harness"] == {"refused": 1}


def test_prompts_ask_for_keys_only_on_keyed_documents(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("langextract")
    import propose

    v01 = json.loads((BENCH / "gold" / "fda-lisinopril.json").read_text(encoding="utf-8"))
    assert not propose.keyed(v01)
    assert "one per key" not in propose.prompt_for(v01)
    assert propose.examples_for(v01) is propose.EXAMPLES["fda"]

    monkeypatch.setattr(propose, "SET", BENCH / "set2")
    gold = json.loads((BENCH / "set2" / "gold" / "fda-diltiazem.json").read_text(encoding="utf-8"))
    prompt = propose.prompt_for(gold)
    assert '- starting_dose [mg] (one per key; keys: "Hypertension"; "Angina"): ' in prompt
    assert prompt.endswith(propose.KEYS_NOTE)
    example = propose.examples_for(gold)[0].extractions
    assert {(x.extraction_class, (x.attributes or {}).get("key")) for x in example} >= {
        ("starting_dose", "Gout"),
        ("starting_dose", "Psoriasis"),
    }
    irs = json.loads((BENCH / "set2" / "gold" / "irs-p5.json").read_text(encoding="utf-8"))
    assert propose.prompt_for(irs).startswith("Extract the fields listed below from one page")


def test_targeted_fields_beyond_the_counted_matches_are_dropped() -> None:
    sys.path.insert(0, str(BENCH / "set2" / "gold"))
    import build

    text = " ".join(f"Item {i} cost ${i}0 million." for i in range(1, 8)) + "\nFootnote: $99."
    raw = text.encode()

    def fact(name: str, quote: str) -> dict:
        start = raw.index(quote.encode())
        return {"field": name, "evidence": [{"start": start, "end": start + len(quote)}]}

    names = [f"cost_{i}" for i in range(1, 8)]
    gold = {
        "kind": "irs",
        "groups": ["scale"],
        "fields": {n: {} for n in [*names, "footnote", "absent_one"]},
        "facts": [fact(n, f"${i}0 million") for i, n in enumerate(names, 1)]
        + [fact("footnote", "$99")],
        "absent": {"absent_one": "draft"},
        "excluded": {},
    }
    assert build.apply_cap(gold, text) == 2
    assert set(gold["fields"]) == {*names[:5], "footnote", "absent_one"}


def test_a_pattern_pair_is_from_a_number_a_connector_and_a_number() -> None:
    text = (
        "Raised from $1,200 to $950. Doses from 20 mg to 10 mg. From 2 through 5 years. Ages "
        "from 2-5. Taken from 5 tons of 7. From 10% to 5%. Moved from 4 to the 6th floor."
    )
    found = [(m.group(1), m.group(2)) for m in pairs.pairs_in(text)]
    assert found == [("1,200", "950"), ("20", "10"), ("2", "5"), ("2", "5"), ("10", "5")]


def test_the_label_context_marks_x_and_y_and_nothing_else() -> None:
    text = "The fee went\nfrom $5 to $7 in 2027."
    m = pairs.pairs_in(text)[0]
    shown = pairs.context(text, {"x": [m.start(1), m.end(1)], "y": [m.start(2), m.end(2)]})
    assert shown == "The fee went from $\033[1;7m5\033[0m to $\033[1;7m7\033[0m in 2027."


def test_a_pattern_pair_is_tallied_by_its_label_and_reading() -> None:
    pairs_read = [
        {"id": "a", "spec_0.3": "change"},
        {"id": "b", "spec_0.3": "range"},
        {"id": "c", "spec_0.3": "change"},
    ]
    labels = {"a": "change", "b": "change", "c": "range"}
    counts = pairs.tally(pairs_read, labels, "spec_0.3")
    assert counts["change read as change"] == 1
    assert counts["change read as range"] == 1
    assert counts["range read as change"] == 1
    assert sum(counts.values()) == 3


def test_a_results_snippet_is_the_sentence_with_x_and_y_in_bold() -> None:
    text = "First one. The fee rose\nfrom $5 to $7 in 2027. Next one."
    m = pairs.pairs_in(text)[0]
    p = {"x": [m.start(1), m.end(1)], "y": [m.start(2), m.end(2)]}
    assert pairs.snippet(text, p) == "The fee rose from $**5** to $**7** in 2027."


def test_a_model_sees_the_pair_in_brackets_and_one_fixed_question() -> None:
    text = "The fee went\nfrom $5 to $7 in 2027."
    m = pairs.pairs_in(text)[0]
    p = {"x": [m.start(1), m.end(1)], "y": [m.start(2), m.end(2)]}
    assert triage.state(text, p) == "The fee went from $[5] to $[7] in 2027."
    q = triage.question("5", "7")["pair"]
    assert q["type"] == "choice" and list(q["criteria"]) == ["change", "range", "neither"]


def test_a_dot_is_a_listed_abbreviation_before_whitespace() -> None:
    sys.path.insert(0, str(BENCH / "dots"))
    import dots

    text = "Up to Rs. 5 at 6 p.m. in the U.S. Mrs. Lee paid $9.50 on No.4 in Inc."
    assert [m.group() for m in dots.dots_in(text)] == ["Rs.", "p.m.", "U.S.", "Mrs."]
    head = "Next.\n12 Federal Register / Vol. 90, No. 5 / Rules\nSee No. 4 here."
    assert [m.start() for m in dots.dots_in(head)] == [head.index("No. 4")]
    split = "Federal Register\nVol. 90, No. 123 / Rules\nSee No. 4 here."
    assert [m.start() for m in dots.dots_in(split)] == [split.index("No. 4")]


def test_an_india_token_is_a_number_token_with_a_comma() -> None:
    sys.path.insert(0, str(BENCH / "india"))
    import india

    text = "Rs 2,00,000 and 1,2,3, then 5,000, x12,3, page-width,-16,842 and 7."
    assert [text[t.start : t.end] for t in india.commas_in(text)] == [
        "2,00,000",
        "1,2,3",
        "5,000",
    ]


def test_a_caps_dot_is_us_or_no_before_whitespace_and_an_uppercase_letter() -> None:
    sys.path.insert(0, str(BENCH / "caps"))
    import caps

    text = "In the U.S. Tax Court, Docket No. DEA-1086 and Nos. A-1 but no. 4 and U.S. citizens."
    assert [m.group() for m in caps.caps_in(text)] == ["U.S.", "No.", "Nos."]
    assert not caps.caps_in("Made in the U.S.A. Here.\nU.S.\n\nThe end. No.\r\n  \nThe")
    assert [m.start() for m in caps.caps_in("Sold in the U.S.\r\n The")] == [12]
    head = "Federal Register / Vol. 89, No. 5 / Rules\nSee No. Five."
    assert [m.start() for m in caps.caps_in(head)] == [head.index("No. Five")]


def test_a_caps_dot_with_the_text_of_an_earlier_dot_does_not_count_again() -> None:
    sys.path.insert(0, str(BENCH / "caps"))
    import caps

    find = caps.fresh_finder()
    page = "Rules of the U.S. Tax Court apply here."
    assert len(find(page)) == 1
    assert find("Rules of the  U.S.\nTax Court apply here.") == []
    assert len(find("Rules in the U.S. Code apply here.")) == 1
    seeded = caps.fresh_finder(caps.dot_keys(page, caps.caps_in(page)[0]))
    assert seeded(page) == []
    sign = "Captain, U.S. Coast Guard, Captain of the Port San Francisco."
    find = caps.fresh_finder()
    assert len(find("Dated: May 1. " + sign + " [FR Doc. 1]")) == 1
    assert find("Dated: June 9. " + sign + " [FR Doc. 2]") == []


def test_a_keys_dose_is_a_number_token_before_mg_or_mcg() -> None:
    sys.path.insert(0, str(BENCH / "keys"))
    import keys

    text = "Take 10 mg, then 2.5mg, 50 mcg, 1,000 mg and 20 mL; 5 mgs is not one, but 3 mg/kg is."
    found = [text[a:b] for a, b in keys.doses_in(text)]
    assert found == ["10", "2.5", "50", "1,000", "3"]
    label, read = ["Hypertension"], ["Hypertension", "Heart Failure"]
    assert keys.outcome(label, read) == "every right key and a wrong key"
    assert keys.outcome(read, label) == "a right key missing, no wrong key"
    assert keys.outcome(read, ["Heart Failure", "Angina"]) == "a right key missing and a wrong key"
    assert keys.outcome([], []) == "no key reaches it"
    assert keys.outcome(label, []) == "a right key missing, no wrong key"


def test_a_tables_dose_lies_in_a_sentence_with_line_breaks_and_two_keys() -> None:
    sys.path.insert(0, str(BENCH / "tables"))
    import tables

    conditions = ["Hypertension", "Heart Failure"]
    table = "Dosage\nHypertension\n10 mg\nHeart failure\n5 mg\n\nFor hypertension, take 20 mg."
    assert [table[a:b] for a, b in tables.table_doses_in(table, conditions)] == ["10", "5"]
    prose = "For hypertension or\nheart failure, take 20 mg.\n\nAdults\ntake\n40 mg\nwith food."
    assert tables.table_doses_in(prose, conditions) == []


def test_a_judge_clears_a_flag_only_for_a_key_spec_03_does_not_place() -> None:
    sys.path.insert(0, str(BENCH / "judges" / "keys"))
    import judge

    it = {"keys": ["A", "B"], "label": ["A"], "spec_0.3": []}
    assert judge.clear(it, {"choice": "k1", "confidence": 0.9}, 0.8) == "right"
    assert judge.clear(it, {"choice": "k2", "confidence": 0.9}, 0.8) == "escape"
    assert judge.clear(it, {"choice": "k1", "confidence": 0.7}, 0.8) is None
    assert judge.clear(it, {"choice": "none", "confidence": 0.99}, 0.8) is None
    assert judge.clear({**it, "spec_0.3": ["A"]}, {"choice": "k1", "confidence": 0.9}, 0.8) is None
    assert judge.upper_95(0, 10) == 0.2589 and judge.upper_95(1, 20) == 0.2161


def test_a_judge_report_refuses_answers_to_other_prompts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sys.path.insert(0, str(BENCH / "judges" / "keys"))
    import judge

    for name in ("split.json", "answers-jev.json"):
        (tmp_path / name).write_text((judge.HERE / name).read_text())
    monkeypatch.setattr(judge, "HERE", tmp_path)
    monkeypatch.setattr(judge, "ENGINES", {"jev": "Jev"})
    judge.report(check=False)  # the recorded digest matches the gold prompts
    monkeypatch.setattr(judge, "question", lambda keys: {"key": keys})
    with pytest.raises(SystemExit, match="other prompts"):
        judge.report(check=False)


def test_a_judge_repeat_counts_changed_choices_and_clears() -> None:
    sys.path.insert(0, str(BENCH / "judges" / "keys"))
    import judge

    items = [
        {"id": "a", "keys": ["A", "B"], "label": ["A"], "spec_0.3": [], "part": "test"},
        {"id": "b", "keys": ["A", "B"], "label": ["B"], "spec_0.3": [], "part": "calibration"},
    ]
    first = {"a": {"choice": "k1", "confidence": 0.9}, "b": {"choice": "k2", "confidence": 0.6}}
    again = {"a": {"choice": "k1", "confidence": 0.8}, "b": {"choice": "k1", "confidence": 0.4}}
    ceilings = {str(c): {"threshold": 0.5} for c in judge.CEILINGS}
    ceilings["0.05"] = {"threshold": None}
    r = judge.repeat(items, first, again, {"by_ceiling": ceilings})
    assert (r["same_choice"], r["confidence_change_max"]) == (1, 0.2)
    assert r["by_ceiling"]["0.05"] is None
    assert r["by_ceiling"]["0.1"] == {
        "threshold": 0.5,
        "test": {"clears_right": 1, "escapes": 0},
        "clears_changed": 1,
    }
    # a dose with two right keys: a switch from one to the other changes the cleared flag
    two = [{"id": "c", "keys": ["A", "B"], "label": ["A", "B"], "spec_0.3": [], "part": "test"}]
    r = judge.repeat(
        two,
        {"c": {"choice": "k1", "confidence": 0.9}},
        {"c": {"choice": "k2", "confidence": 0.9}},
        {"by_ceiling": ceilings},
    )
    assert r["by_ceiling"]["0.1"]["clears_changed"] == 1


def test_a_judge_report_refuses_a_repeat_from_another_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sys.path.insert(0, str(BENCH / "judges" / "keys"))
    import judge

    for name in ("split.json", "answers-jev.json", "answers-jev-2.json"):
        (tmp_path / name).write_text((judge.HERE / name).read_text())
    monkeypatch.setattr(judge, "HERE", tmp_path)
    monkeypatch.setattr(judge, "ENGINES", {"jev": "Jev"})
    judge.report(check=False)
    again = json.loads((tmp_path / "answers-jev-2.json").read_text())
    again["meta"]["model"] = "jev-2.0.0"
    (tmp_path / "answers-jev-2.json").write_text(json.dumps(again))
    with pytest.raises(SystemExit, match="another model"):
        judge.report(check=False)


def test_a_relations_item_is_a_value_with_a_qualifier() -> None:
    sys.path.insert(0, str(BENCH / "relations"))
    import relations

    text = "Take 20 mg daily. Do not take more than 40 mg a day. Patients 65 years or older."
    found = [text[a:b] for a, b in relations.qualified_values_in(text, [])]
    assert found == ["40", "65"]


def test_a_relation_judge_clears_a_flag_only_for_the_field_comparator() -> None:
    import importlib.util

    path = BENCH / "judges" / "relations" / "judge.py"
    spec = importlib.util.spec_from_file_location("relations_judge", path)
    assert spec and spec.loader
    relations_judge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(relations_judge)

    it = {"label": "le", "spec_0.3": ["le", "range"]}
    sure = {"choice": "le", "confidence": 0.9}
    assert relations_judge.clear(it, sure, 0.8, "le") == "right"  # "range" is the flag
    assert relations_judge.clear(it, sure, 0.95, "le") is None
    assert relations_judge.clear(it, {"choice": "eq", "confidence": 0.9}, 0.8, "eq") == "escape"
    assert relations_judge.clear({**it, "spec_0.3": ["le"]}, sure, 0.8, "le") is None  # no flag


def test_the_fields_set_uses_the_set_2_field_definitions() -> None:
    sys.path.insert(0, str(BENCH / "fields"))
    import fields

    seen: dict[str, list[dict]] = {}
    for path in sorted((BENCH / "set2" / "gold").glob("fda-*.json")):
        for name, f in json.loads(path.read_text())["fields"].items():
            seen.setdefault(name, []).append(f)
    for name, f in fields.FIELDS.items():
        assert f in seen[name], name


def test_the_fields_web_page_marks_a_dose_by_its_non_space_characters() -> None:
    import xml.etree.ElementTree as ET

    sys.path.insert(0, str(BENCH / "fields"))
    import web

    from groundgate.read.markup import xml_text

    xml = (
        '<section xmlns="urn:hl7-org:v3"><title>2 DOSAGE</title><paragraph>Take 10<sup>3</sup> '
        "or <content styleCode='bold'>25 mg</content> daily.</paragraph><table><tr><td>50 mg</td>"
        "</tr></table></section>"
    )
    text = xml_text(xml.encode())
    marks = {}
    for dose in ("25", "50"):
        a = web.non_space(text[: text.index(dose)])
        marks[a] = (a + 2, dose)
    p = web.Page(marks)
    p.walk(ET.fromstring(xml), 0)
    assert p.seen == "".join(c for c in text if not c.isspace())
    out = "".join(p.out)
    assert '<b><mark id="25">25</mark> mg</b>' in out
    assert '<td><mark id="50">50</mark> mg</td>' in out


def test_the_field_judge_doubts_a_pair_below_the_threshold() -> None:
    import importlib.util

    path = BENCH / "judges" / "fields" / "judge.py"
    spec = importlib.util.spec_from_file_location("fields_judge", path)
    assert spec and spec.loader
    fields_judge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fields_judge)

    assert fields_judge.keep({"strengths": {"type": "noul", "noul": 0.123456}}) == {
        "strengths": 0.1235
    }
    items = [
        {
            "id": "a",
            "part": "calibration",
            "label": ["starting_dose"],
            "spec_0.3": ["starting_dose", "strengths"],
        },
        {"id": "b", "part": "test", "label": [], "spec_0.3": ["strengths"]},
    ]
    answers = {"a": {"starting_dose": 0.9, "strengths": 0.04}, "b": {"strengths": 0.15}}
    s = fields_judge.score(items, answers)
    cal = s["calibration"]["by_threshold"]
    assert (cal["0.05"]["wrong_caught"], cal["0.05"]["right_doubted"]) == (1, 0)
    assert s["test"]["by_threshold"]["0.2"]["wrong_caught"] == 1
    assert s["test"]["by_threshold"]["0.1"]["wrong_caught"] == 0
    with pytest.raises(SystemExit):
        fields_judge.score(items, {**answers, "b": {"starting_dose": 0.5}})


def test_the_conflicts_set_takes_the_lower_end_of_a_range_as_a_dose() -> None:
    sys.path.insert(0, str(BENCH / "conflicts"))
    import conflicts

    text = "Give 20 to 30 mg, or a 5-mg dose, or 5, 10 or 20 mg; not 40 kg or 7 days."
    got = [text[a:b] for a, b in conflicts.doses_in(text)]
    assert got == ["20", "30", "5", "5", "10", "20"]


def test_the_conflict_judge_clears_a_conflict_with_the_chosen_value() -> None:
    import importlib.util

    path = BENCH / "judges" / "conflicts" / "judge.py"
    spec = importlib.util.spec_from_file_location("conflicts_judge", path)
    assert spec and spec.loader
    conflicts_judge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(conflicts_judge)

    assert conflicts_judge.value("Take 1,000.0 mg", [5, 12]) == "1000"
    it = {"label": "5", "spec_0.3": ["5", "10"]}
    sure = {"choice": "5 mg", "confidence": 0.96}
    assert conflicts_judge.clear(it, sure, 0.95) == "right"
    assert conflicts_judge.clear(it, sure, 0.99) is None
    assert conflicts_judge.clear(it, {"choice": "10 mg", "confidence": 1.0}, 0.5) == "escape"
    assert conflicts_judge.clear({**it, "label": None}, sure, 0.5) == "escape"
    assert conflicts_judge.clear(it, {"choice": "none", "confidence": 1.0}, 0.5) is None
    # none is right when no admitted value is the labeled one
    assert conflicts_judge.correct({**it, "label": "20"}, {"choice": "none", "confidence": 0.6})


def test_the_aviation_set_takes_numbers_in_hours_or_feet() -> None:
    sys.path.insert(0, str(BENCH / "aviation"))
    import aviation

    text = "4200 hours (Total), 1913.7 Hrs, a 3,000-ft runway, 107 ft msl, 30.02 inches Hg, 4 knots"
    got = [text[a:b] for a, b in aviation.numbers_in(text)]
    assert got == ["4200", "1913.7", "3,000", "107"]
    assert set(aviation.FIELDS) == set(aviation.NTSB_FIELDS)


def test_the_aviation_judge_admits_a_number_only_as_a_field_of_its_unit() -> None:
    import importlib.util

    path = BENCH / "judges" / "aviation" / "judge.py"
    spec = importlib.util.spec_from_file_location("aviation_judge", path)
    assert spec and spec.loader
    aviation_judge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(aviation_judge)

    text = "Flight Time: 4200 hours (Total, all aircraft). Runway: 3,000 ft."
    hours = [text.index("4200"), text.index("4200") + 4]
    feet = [text.index("3,000"), text.index("3,000") + 5]
    assert aviation_judge.admitted(text, hours) == [
        "pilot_total_hours",
        "pilot_make_model_hours",
        "pilot_last_90_days_hours",
        "airframe_total_hours",
    ]
    assert aviation_judge.admitted(text, feet) == ["airport_elevation", "runway_length"]


def test_the_quote_count_names_how_a_quote_differs_from_its_span() -> None:
    import importlib.util

    path = BENCH / "judges" / "quotes" / "count.py"
    spec = importlib.util.spec_from_file_location("quote_count", path)
    assert spec and spec.loader
    quote_count = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(quote_count)

    assert quote_count.difference("12 to 17 years", "12 to 17 Years") == "case only"
    assert quote_count.difference("12 years", "12") == "the quote adds text"
    assert quote_count.difference("12", "12 to 17") == "the quote drops text"
    assert quote_count.difference("12 years", "12 to 17 years") == "the quote changes text"
    # line-break hyphenation is joined before the classes, as in the verbatim comparison
    assert quote_count.difference("costeffective 12 years", "cost-\neffective 12") == (
        "the quote adds text"
    )


def test_key_span_prompt_differs_only_in_its_request(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("langextract")
    import propose

    gold = {
        "kind": "fda",
        "fields": {
            "starting_dose": {
                "schema": {"unit": "mg", "keys": ["Gout", "Psoriasis"]},
                "description": "the starting dose",
            }
        },
    }
    plain_prompt, plain = propose.prompt_for(gold), propose.examples_for(gold)
    monkeypatch.setattr(propose, "KEY_SPAN", True)
    assert propose.prompt_for(gold) == plain_prompt + propose.KEY_SPAN_NOTE
    spans = propose.examples_for(gold)
    for a, b in zip(plain[0].extractions, spans[0].extractions, strict=True):
        extra = dict(b.attributes or {})
        key_text = extra.pop("key_text", None)
        assert extra == (a.attributes or {})
        if key_text is not None:  # the words occur in the example before the value
            assert spans[0].text.index(key_text) < spans[0].text.index(a.extraction_text)
    assert sum("key_text" in (x.attributes or {}) for x in spans[0].extractions) == 3
    unkeyed = {"kind": "fda", "fields": {"starting_dose": {"schema": {"unit": "mg"},
                                                           "description": "d"}}}  # fmt: skip
    monkeypatch.setattr(propose, "KEY_SPAN", False)
    before = propose.prompt_for(unkeyed)
    monkeypatch.setattr(propose, "KEY_SPAN", True)
    assert propose.prompt_for(unkeyed) == before
    guide = (Path(__file__).parent.parent / "docs" / "guide.md").read_text(encoding="utf-8")
    assert "```text\n" + propose.KEY_SPAN_NOTE.lstrip("\n") + "```" in guide


def test_role_example_admits_every_value_but_the_unit_from_another_row() -> None:
    """The made-up 10-K example of --roles (#141) shows parts that the core accepts: a prompt that
    teaches parts groundgate then rejects would measure the prompt, not the rule. The recorded
    runs used this prompt, so it stays. Since spec 0.7 (#164), its two cash values cite the $ of
    another row in a table with one cell on each line, and go to review."""
    pytest.importorskip("langextract")
    import propose

    import groundgate as gg
    from groundgate.adapters.langextract import to_candidates

    ex = propose.ROLE_EXAMPLES["sec"][0]
    exts = []
    for x in ex.extractions:
        i = ex.text.index(x.extraction_text)
        end = i + len(x.extraction_text)
        exts.append(
            {
                "extraction_class": x.extraction_class,
                "extraction_text": x.extraction_text,
                "char_interval": {"start_pos": i, "end_pos": end},
                "alignment_status": "match_exact",
                "attributes": x.attributes,
            }
        )
    cands = to_candidates({"text": ex.text, "extractions": exts})
    schema = json.loads((BENCH / "sec2" / "schema.json").read_text())
    receipt = gg.admit(ex.text, schema, cands)
    flagged = {(d.field, d.key): d.codes for d in receipt.decisions if d.outcome != "admitted"}
    assert flagged == {
        ("cash_and_equivalents", "2025"): ("UNIT_CITATION_INVALID", "VALUE_DERIVED", "KEY_CITED"),
        ("cash_and_equivalents", "2024"): ("UNIT_CITATION_INVALID", "VALUE_DERIVED", "KEY_CITED"),
    }
    assert len(receipt.decisions) == len(exts)
    for name in ("sign_text", "scale_text", "unit_text", "field_text", "key_text"):
        assert f'"{name}"' in propose.ROLES_NOTE  # the names that the adapter reads


def _regulatory() -> Any:
    sys.path.insert(0, str(BENCH / "regulatory"))
    import sources as regulatory_sources

    return regulatory_sources


def test_the_regulatory_split_comes_from_the_seed_of_the_source_digests() -> None:
    sources = _regulatory()
    manifest = json.loads((BENCH / "regulatory" / "manifest.json").read_text())
    docs = manifest["documents"]
    assert [d["id"] for d in docs] == [sources.member_id(t, p) for t, p, _, _ in sources.MEMBERS]
    assert all(d["selection_status"] == "frozen_member" for d in docs)
    seed = sources.split_seed([d["source_sha256"] for d in docs])
    assert manifest["split_rule"]["seed"] == seed
    sides = sources.split([d["id"] for d in docs], seed)
    assert {d["id"]: d["split"] for d in docs} == sides
    assert list(sides.values()).count("calibration") == sources.CALIBRATION == 5


def test_the_regulatory_check_refuses_a_part_that_is_not_the_approved_one() -> None:
    sources = _regulatory()
    raw = (
        '<?xml version="1.0"?><DIV5 N="391" TYPE="PART" hierarchy_metadata='
        '"{&amp;quot;citation&amp;quot;:&amp;quot;9 CFR Part 391&amp;quot;}">'
        '<HEAD>PART 391—FEES</HEAD><DIV8 N="391.1" TYPE="SECTION"><P>The fee of the'
        " section and the rate for each hour to the Agency.</P></DIV8></DIV5>"
    ).encode()
    good = sources.check(9, 391, "FEES", 1, raw)
    assert good["problems"] == []
    assert good["identity"]["citation"] == "9 CFR Part 391"
    assert "the root is not this part" in sources.check(9, 392, "FEES", 1, raw)["problems"]
    assert "1 sections, not 2" in sources.check(9, 391, "FEES", 2, raw)["problems"]


def _label_module() -> Any:
    _regulatory()
    import passes as regulatory_passes

    return regulatory_passes


def test_two_label_answers_agree_on_the_normal_form_only() -> None:
    label = _label_module()
    a = {"status": "value", "value": "1,250.00", "unit": "$"}
    assert label.norm("number", a) == label.norm("number", {**a, "value": "1250", "unit": "USD"})
    assert label.norm("number", a) != label.norm("number", {**a, "unit": "percent"})
    assert label.norm("passage", {"value": "Fees  shall\nbe paid."}) == label.norm(
        "passage", {"value": "Fees shall be paid."}
    )
    assert label.norm("date", {"status": "absent"}) != label.norm("date", {"value": "2026-01-01"})
    assert label.norm("number", None) == ("missing",)


def test_seal_refuses_an_open_disagreement_and_then_writes_the_owner_choice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    label = _label_module()
    here = tmp_path / "set"
    here.mkdir()
    slot = {"slot": "r001", "id": "cfr-1-1", "split": "heldout", "field": "effective_date"}
    slot["kind"] = "date"
    (here / "slots.json").write_text(json.dumps({"slots": [slot]}))
    (here / "manifest.json").write_text(json.dumps({"documents": []}))
    monkeypatch.setattr(label, "HERE", here)
    work = tmp_path / "work"
    work.mkdir()
    a, b = {"status": "absent"}, {"status": "value", "value": "2026-01-01"}
    row = {"slot": "r001", "state": "disagree", "a": a, "b": b, "absence_checks": []}
    (work / "compare.json").write_text(json.dumps([row]))
    args = type("Args", (), {"work": work})
    assert label.seal(args) == 1
    assert not (here / "labels.json").exists()
    (work / "decisions.json").write_text(json.dumps({"r001": {"choice": "b"}}))
    assert label.seal(args) == 0
    sealed = json.loads((here / "labels.json").read_text())["labels"]
    assert sealed[0]["value"] == "2026-01-01" and sealed[0]["decided_by"] == "owner"
    manifest = json.loads((here / "manifest.json").read_text())
    raw = (here / "labels.json").read_bytes()
    assert manifest["labels"]["sha256"] == "sha256:" + __import__("hashlib").sha256(raw).hexdigest()


def test_seal_takes_an_owner_decision_on_a_missing_row_and_refuses_one_with_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    label = _label_module()
    here = tmp_path / "set"
    here.mkdir()
    slots = [
        {"slot": f"r00{n}", "id": "cfr-1-1", "split": "heldout", "field": "f", "kind": "date"}
        for n in (1, 2)
    ]
    (here / "slots.json").write_text(json.dumps({"slots": slots}))
    (here / "manifest.json").write_text(json.dumps({"documents": []}))
    monkeypatch.setattr(label, "HERE", here)
    work = tmp_path / "work"
    work.mkdir()
    absent = {"status": "absent"}
    rows = [  # r001: a failed absence check; r002: a failed pass b job
        {"slot": "r001", "state": "missing", "a": absent, "b": absent, "absence_checks": []},
        {"slot": "r002", "state": "missing", "a": absent, "b": None, "absence_checks": []},
    ]
    (work / "compare.json").write_text(json.dumps(rows))
    args = type("Args", (), {"work": work})
    (work / "decisions.json").write_text(json.dumps({"r001": {"choice": "a"}}))
    assert label.seal(args) == 1  # r002 has no decision
    assert not (here / "labels.json").exists()
    decided = {"r001": {"choice": "a"}, "r002": {"choice": "b"}}
    (work / "decisions.json").write_text(json.dumps(decided))
    assert label.seal(args) == 1  # pass b gave no answer for r002
    assert not (here / "labels.json").exists()
    decided["r002"] = {"choice": "other", "value": "2026-01-01", "unit": None}
    (work / "decisions.json").write_text(json.dumps(decided))
    assert label.seal(args) == 0
    sealed = {x["slot"]: x for x in json.loads((here / "labels.json").read_text())["labels"]}
    assert sealed["r001"]["status"] == "absent" and sealed["r001"]["decided_by"] == "owner"
    assert sealed["r002"]["value"] == "2026-01-01" and sealed["r002"]["decided_by"] == "owner"


def test_an_answer_with_no_value_or_no_absence_check_does_not_agree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    label = _label_module()
    assert label.problem("date", {"status": "value", "value": None})
    assert label.problem("number", {"status": "value", "value": "1625-0086"})
    assert label.problem("record", {"status": "value", "value": []})
    assert label.problem("maybe", {"status": "unsure"})
    assert label.problem("number", {"status": "value", "value": "-12.5"}) is None
    assert label.problem("date", {"status": "absent"}) is None
    here = tmp_path / "set"
    here.mkdir()
    slots = [{"slot": f"r00{n}", "kind": "date"} for n in (1, 2, 3)]
    (here / "slots.json").write_text(json.dumps({"slots": slots}))
    monkeypatch.setattr(label, "HERE", here)
    work = tmp_path / "work"

    def answers(name: str, got: dict[str, Any]) -> None:
        (work / name).mkdir(parents=True, exist_ok=True)
        (work / name / "x.json").write_text(json.dumps({"answers": got}))

    absent, null = {"status": "absent"}, {"status": "value", "value": None}
    answers("pass-a", {"r001": absent, "r002": null, "r003": absent})
    answers("pass-b", {"r001": absent, "r002": null, "r003": absent})
    answers("absence-codex", {"r001": absent, "r003": absent})
    answers("absence-claude", {"r003": absent})
    assert label.compare(type("Args", (), {"work": work})) == 0
    rows = {r["slot"]: r["state"] for r in json.loads((work / "compare.json").read_text())}
    assert rows == {"r001": "missing", "r002": "invalid", "r003": "agree"}


def test_the_decision_page_needs_the_cookie_and_a_known_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("label_decide", BENCH / "label" / "decide.py")
    assert spec and spec.loader
    decide = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(decide)

    monkeypatch.setattr(decide, "WORK", tmp_path)
    bad = {"status": "value", "value": None}
    monkeypatch.setattr(decide, "ITEMS", [{"slot": "r001", "kind": "date", "a": bad, "b": bad}])
    server = localweb.LocalServer(0, decide.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_address[1]
        assert call(port, "GET", "/api/items")[0] == 403

        def post(body: Any) -> tuple:
            conn = http.client.HTTPConnection("127.0.0.1", port)
            headers = {
                "Content-Type": "application/json",
                "Cookie": f"{server.cookie}={server.token}",
            }
            conn.request("POST", "/api/decide", json.dumps(body), headers)
            r = conn.getresponse()
            return r.status, json.loads(r.read())

        assert post({"slot": "r999", "choice": "a"})[0] == 422
        assert post({"slot": "r001", "choice": "other"})[0] == 422
        assert post({"slot": "r001", "choice": "other", "value": "2026-02-30"})[0] == 422
        assert post({"slot": "r001", "choice": "a"})[0] == 422
        assert post({"slot": "r001", "choice": "other", "value": "2026-01-01"}) == (
            200,
            {"decided": 1, "open": 0},
        )
        got = json.loads((tmp_path / "decisions.json").read_text())["r001"]
        assert got["value"] == "2026-01-01" and got["by"] == "owner"
    finally:
        server.shutdown()
        server.server_close()


def test_a_rerun_with_a_changed_source_fails_before_it_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = _regulatory()

    def xml(word: str) -> bytes:
        return (
            '<?xml version="1.0"?><DIV5 N="391" TYPE="PART" hierarchy_metadata='
            '"{&amp;quot;citation&amp;quot;:&amp;quot;9 CFR Part 391&amp;quot;}">'
            '<HEAD>PART 391—FEES</HEAD><DIV8 N="391.1" TYPE="SECTION"><P>The fee of the'
            f" section and the {word} for each hour to the Agency.</P></DIV8></DIV5>"
        ).encode()

    here, out = tmp_path / "set", tmp_path / "out"
    here.mkdir()
    out.mkdir()
    monkeypatch.setattr(sources, "HERE", here)
    monkeypatch.setattr(sources, "MEMBERS", ((9, 391, "FEES", 1),))
    monkeypatch.setattr(sources, "CALIBRATION", 1)
    (out / "cfr-9-391.xml").write_bytes(xml("rate"))
    assert sources.main(["--out", str(out)]) == 0
    pinned = (here / "manifest.json").read_text()
    assert (out / "cfr-9-391.txt").read_text().count("rate") == 1
    (out / "cfr-9-391.xml").write_bytes(xml("cost"))
    assert sources.main(["--out", str(out)]) == 1
    assert (here / "manifest.json").read_text() == pinned
    assert "rate" in (out / "cfr-9-391.txt").read_text()
    assert sources.main(["--out", str(out), "--repin"]) == 0
    assert (here / "manifest.json").read_text() != pinned


def test_the_sealed_regulatory_labels_match_the_manifest_and_the_slots() -> None:
    import hashlib

    here = BENCH / "regulatory"
    raw = (here / "labels.json").read_bytes()
    manifest = json.loads((here / "manifest.json").read_text())
    assert manifest["labels"]["sha256"] == "sha256:" + hashlib.sha256(raw).hexdigest()
    slots = json.loads((here / "slots.json").read_text())["slots"]
    labels = {x["slot"]: x for x in json.loads(raw)["labels"]}
    assert set(labels) == {s["slot"] for s in slots}
    label = _label_module()
    for s in slots:
        assert label.problem(s["kind"], labels[s["slot"]]) is None
