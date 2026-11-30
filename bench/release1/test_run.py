"""The release set runner with fixed replies. No test makes a model call."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE / "slots.json").read_text())["schema"]
# A test of tests/ checks that no bench module is loaded, and pytest collects this file before
# that test runs. So the bench modules load when the first test of this file runs.
parse_reply: Any = None
Answer: Any = None
extract: Any = None
run: Any = None
score: Any = None
upper95: Any = None
PROFILE: Any = None


@pytest.fixture(autouse=True, scope="module")
def _bench_modules() -> None:
    global parse_reply, Answer, extract, run, score, upper95, PROFILE
    sys.path.insert(0, str(HERE.parents[1]))
    from bench.regulatory.run import parse_reply
    from bench.regulatory.score import Answer
    from bench.release1 import extract, run, score
    from bench.requested.metrics import upper95

    PROFILE = extract.base_profile(SCHEMA)


TEXT = (
    "Salient Statistics, United States: item 2024 2025\n"
    "Pig iron production 20.6 21\n"
    "Events, Trends, and Issues: Prices rose.\n"
    "Filed October 17, 2025.\n"
    "Budget authority $8 billion.\n"
)


def slot(key: str, field: str, doc: str = "d1") -> dict:
    return {"slot": key, "id": doc, "split": "heldout", "doc_kind": "minerals", "field": field,
            "kind": SCHEMA[field]["type"], "request_text": f"The value of {field}"}  # fmt: skip


SLOTS = [
    slot("s1", "decision_date"),
    slot("s2", "events_trends"),
    slot("s3", "salient_statistics"),
    slot("s4", "cbo_total"),
    slot("s5", "us_production"),
]
REPLY = {
    "s1": {"slot": "s1", "status": "value", "value": "2025-10-17",
           "evidence": {"value": "October 17, 2025"}},
    "s2": {"slot": "s2", "status": "value", "heading": "Events, Trends, and Issues:",
           "quote": "Events, Trends, and Issues: Prices rose."},
    "s3": {"slot": "s3", "status": "value", "columns": ["item", "2025"],
           "rows": [[{"value": "Pig iron production", "quote": "Pig iron production"},
                     {"value": "21", "quote": "20.6 21"}]]},
    "s4": {"slot": "s4", "status": "absent"},
    "s5": {"slot": "s5", "status": "value", "value": "21", "unit": "million metric tons",
           "evidence": {"value": "20.6 21"}},
}  # fmt: skip


def test_the_prompt_holds_the_requests_and_the_text() -> None:
    member = {"id": "d1"}
    prompt = extract.prompt(member, SLOTS, SCHEMA, TEXT)
    assert prompt.startswith(extract.INSTRUCTIONS)
    body = json.loads(prompt[len(extract.INSTRUCTIONS) :])
    assert body["text"] == TEXT
    assert [r["slot"] for r in body["requests"]] == ["s1", "s2", "s3", "s4", "s5"]
    assert body["requests"][0]["field_rule"] == SCHEMA["decision_date"]["description"]


def test_a_fixed_reply_gives_one_answer_for_each_slot() -> None:
    reply = parse_reply("```json\n" + json.dumps({"slots": list(REPLY.values())}) + "\n```", SLOTS)
    answers = extract.admit(TEXT, "d1", SLOTS, reply, PROFILE)["answers"]
    assert answers["s1"] == Answer("admitted", "2025-10-17")
    # The PDF reader gives no outline, so the gate rejects each passage.
    assert answers["s2"] == Answer("rejected")
    assert answers["s3"] == Answer("admitted", [{"item": "Pig iron production", "2025": "21"}])
    assert answers["s4"] == Answer()
    # The gate has no unit code for metric tons.
    assert answers["s5"].outcome == "rejected"


def test_a_reply_that_breaks_the_format_is_invalid() -> None:
    reply = dict(REPLY)
    reply["s1"] = {"slot": "s1", "status": "value", "value": "2025-10-17"}
    reply["s3"] = {"slot": "s3", "status": "value", "columns": ["item"], "rows": [["x", "y"]]}
    answers = extract.admit(TEXT, "d1", SLOTS, reply, PROFILE)["answers"]
    assert answers["s1"].invalid and answers["s3"].invalid
    assert parse_reply("not json", SLOTS) == {}
    assert parse_reply(json.dumps({"slots": [{"slot": "other"}]}), SLOTS) == {}


def test_a_record_with_a_rejected_row_is_rejected() -> None:
    reply = dict(REPLY)
    reply["s3"] = {"slot": "s3", "status": "value", "columns": ["item"],
                   "rows": [[{"value": "Pig iron production", "quote": "Pig iron production"}],
                            [{"value": "Steel", "quote": "Raw steel"}]]}  # fmt: skip
    answers = extract.admit(TEXT, "d1", SLOTS, reply, PROFILE)["answers"]
    assert answers["s3"].outcome == "rejected"


def label(key: str, value: object, unit: str | None = None) -> dict:
    status = "absent" if value is None else "value"
    return {"slot": key, "status": status, "value": value, "unit": unit}


def test_the_score_gives_the_cluster_bound_the_review_share_and_the_targets() -> None:
    slots = [slot(f"a{i}", "decision_date", doc=f"d{i // 2}") for i in range(6)]
    labels = {s["slot"]: label(s["slot"], "2025-01-02") for s in slots}
    answers = {
        "a0": Answer("admitted", "2025-01-02"),
        "a1": Answer("admitted", "2025-01-03"),  # an escape in d0
        "a2": Answer("admitted", "2025-01-02"),
        "a3": Answer("needs_verification", "2025-01-02"),  # a right value in review
        "a4": Answer("needs_verification", "2025-01-09"),
        "a5": Answer(),
    }
    result = score.score(slots, labels, answers)
    total = result["total"]
    assert (total["admitted"], total["escapes"], total["reviews"], total["reviews_right"]) == (
        3, 1, 2, 1
    )  # fmt: skip
    assert total["miss_rate"] == round(4 / 6, 4)
    assert total["right_value_review_share"] == round(1 / 6, 4)
    bounds = total["bounds"]
    # d0 has 2 admitted values: the design effect is 2, so 3 values give 1 trial with 1 error.
    assert (bounds["design_effect"], bounds["effective_trials"], bounds["effective_errors"]) == (
        2, 1, 1
    )  # fmt: skip
    assert bounds["value_upper95"] == 1.0
    assert (bounds["document_trials"], bounds["document_errors"]) == (2, 1)
    assert bounds["document_upper95"] == upper95(1, 2)
    assert bounds["combined_upper95"] == 1.0
    assert result["targets"]["miss_rate"] == {"target": 0.4, "value": 0.6667, "met": False}
    assert result["targets"]["right_value_review_share"]["met"] is True
    assert set(result["fields"]) == {"decision_date"} and set(result["doc_kinds"]) == {"minerals"}


def test_a_number_needs_the_unit_of_its_label() -> None:
    slots = [slot("n1", "cbo_total"), slot("n2", "cbo_total")]
    labels = {"n1": label("n1", "8", "USD"), "n2": label("n2", "8", "USD")}
    answers = {"n1": Answer("admitted", "8.0", "USD"), "n2": Answer("admitted", "8", None)}
    total = score.score(slots, labels, answers)["total"]
    assert (total["admitted_right"], total["escapes"]) == (1, 1)


def test_the_report_check_refuses_a_report_that_differs(tmp_path: Path) -> None:
    slots = [slot("a0", "decision_date")]
    results = {
        "format": "release1-results/1",
        "run": {"documents": [{"id": "d1"}], "rc_commit": "abc", "run_commit": "def"},
    }
    results |= score.score(
        slots, {"a0": label("a0", "2025-01-02")}, {"a0": Answer("admitted", "2025-01-02")}
    )
    (tmp_path / "results.json").write_text(json.dumps(results))
    with pytest.raises(ValueError, match="missing"):
        run.render(tmp_path, check=True)
    run.render(tmp_path)
    run.render(tmp_path, check=True)
    report = (tmp_path / "RESULTS.md").read_text()
    assert "| Miss rate | 0.00% | at most 40% | yes |" in report
    (tmp_path / "RESULTS.md").write_text(report + "x")
    with pytest.raises(ValueError, match="differs"):
        run.render(tmp_path, check=True)


def test_the_set_on_main_passes_the_checks_of_the_runner(tmp_path: Path) -> None:
    bench = run.Benchmark(run.HERE, tmp_path / "sources", tmp_path / "cache")
    assert sum(len(s) for s in bench.slots.values()) == 360
    assert {d["split"] for d in bench.members.values()} == {"calibration", "heldout"}
    with pytest.raises(ValueError, match="missing"):
        bench.prepare("calibration")
