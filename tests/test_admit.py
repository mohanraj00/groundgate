from __future__ import annotations

import json
import random
import re
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Any

import pytest
from timing import assert_linear

import groundgate as gg
from groundgate.cli import main
from groundgate.read import reader

DOC = "The contribution limit remains $7,000 ($8,000 for individuals age 50 or older)."
SCHEMA: dict[str, Any] = {
    "fields": {
        "limit": {"type": "integer", "unit": "USD"},
        "limit_50": {"type": "integer", "unit": "USD"},
    }
}


def ev(quote: str) -> dict[str, Any]:
    start = DOC.encode().index(quote.encode())
    return {"start": start, "end": start + len(quote.encode()), "text": quote}


CANDS = [
    {"id": "a", "field": "limit", "value": "7000", "unit": "USD", "evidence": ev("$7,000")},
    {"id": "b", "field": "limit_50", "value": "8000", "unit": "USD", "evidence": ev("$8,000")},
    {"id": "c", "field": "limit_50", "value": "80000", "unit": "USD", "evidence": ev("$8,000")},
]


def test_receipt_shape_and_summary() -> None:
    r = gg.admit(DOC, SCHEMA, CANDS, document_id="doc-1").to_dict()
    assert r["groundgate"] == "1.0"
    assert r["document"]["id"] == "doc-1"
    assert r["summary"] == {"admitted": 2, "needs_verification": 0, "rejected": 1}
    shas = [d["candidate_sha256"] for d in r["decisions"]]
    assert shas == sorted(shas)


def test_order_of_candidates_does_not_change_the_receipt() -> None:
    base = gg.admit(DOC, SCHEMA, CANDS).to_dict()
    for seed in range(5):
        shuffled = CANDS[:]
        random.Random(seed).shuffle(shuffled)
        assert gg.admit(DOC, SCHEMA, shuffled).to_dict() == base


def test_accepts_schema_and_policy_objects() -> None:
    a = gg.admit(DOC, gg.Schema.from_dict(SCHEMA), CANDS, gg.Policy(unit_window=10))
    b = gg.admit(DOC, SCHEMA, CANDS, {"unit_window": 10})
    assert a == b


def test_policy_keeps_its_positional_order() -> None:
    """A new policy member comes last, so a positional call keeps its meaning (#535)."""
    p = gg.Policy(None, 0, False)
    assert (p.unit_window, p.reanchor, p.min_read_confidence) == (0, False, 1)


def test_verify_detects_tampering() -> None:
    r = gg.admit(DOC, SCHEMA, CANDS).to_dict()
    assert gg.verify(r, DOC, SCHEMA, CANDS).ok

    edited = json.loads(json.dumps(r))
    rejected = next(d for d in edited["decisions"] if d["outcome"] == "rejected")
    rejected["outcome"], rejected["codes"] = "admitted", []
    result = gg.verify(edited, DOC, SCHEMA, CANDS)
    assert not result.ok
    assert any("receipt_sha256" in p for p in result.problems)

    other_doc = DOC.replace("$8,000", "$9,000")
    assert not gg.verify(r, other_doc, SCHEMA, CANDS).ok
    assert not gg.verify(r, DOC, SCHEMA, CANDS[:2]).ok


def test_verify_refuses_a_receipt_integer_outside_the_safe_range() -> None:
    r = gg.admit(DOC, SCHEMA, CANDS).to_dict()
    with pytest.raises(gg.PacketError, match=r"^receipt\.x: integer is outside"):
        gg.verify({**r, "x": 10**30}, DOC, SCHEMA, CANDS)
    r["document"]["id"] = -(10**30)
    with pytest.raises(gg.PacketError, match=r"^receipt\.document\.id: integer is outside"):
        gg.verify(r, DOC, SCHEMA, CANDS)


def test_verify_names_a_receipt_from_another_spec_version() -> None:
    r = gg.admit(DOC, SCHEMA, CANDS).to_dict()
    r["groundgate"] = "0.1"
    result = gg.verify(r, DOC, SCHEMA, CANDS)
    assert result.problems == (
        "receipt was decided under spec 0.1; this groundgate implements 1.0. groundgate 0.1.0 "
        "implements spec 0.1: verify the receipt with that release (SPEC 8.6)",
    )


def test_packet_errors() -> None:
    with pytest.raises(gg.PacketError):
        gg.admit("Café", SCHEMA, [])
    with pytest.raises(gg.PacketError):
        gg.admit(DOC, SCHEMA, "not a list")  # type: ignore[arg-type]
    with pytest.raises(gg.PacketError):
        gg.admit(DOC, {"fields": {}, "extra": 1}, [])
    with pytest.raises(gg.PacketError):
        gg.admit(DOC, {"fields": {}, "units": {"X": {"prefix": [""]}}}, [])
    with pytest.raises(gg.PacketError):
        gg.admit(DOC, SCHEMA, [], {"unit_window": -1})


@pytest.mark.parametrize("value", [2**53, -(2**53), 10**30, -(10**30)])
@pytest.mark.parametrize(
    ("case", "path"),
    [
        ("value", "candidates[0].value"),
        ("id", "candidates[0].id"),
        ("evidence", "candidates[0].evidence.start"),
        ("evidence_list", "candidates[0].evidence[0].end"),
        ("search_region", "candidates[0].search_region.end"),
        ("metadata", "candidates[0].metadata[0].count"),
        ("malformed", "candidates[0][0]"),
        ("document_id", "document_id"),
        ("reference", "references[0].source"),
        ("reference_nested", "references[0].extra[0].count"),
        ("judgment", "judgments[0].candidate_id"),
        ("judgment_nested", "judgments[0].judge.digest"),
        ("policy", "policy.unit_window"),
        ("policy_nested", "policy.judge.doubt.field_match"),
        ("policy_object", "policy.unit_window"),
    ],
)
def test_unsafe_integers_are_packet_errors_before_any_digest(
    case: str, path: str, value: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    cand = {**CANDS[0]}
    packets: dict[str, dict[str, Any]] = {
        "value": {"candidates": [{**cand, "value": value}]},
        "id": {"candidates": [{**cand, "id": value}]},
        "evidence": {"candidates": [{**cand, "evidence": {"start": value, "end": 1}}]},
        "evidence_list": {"candidates": [{**cand, "evidence": [{"start": 0, "end": value}]}]},
        "search_region": {"candidates": [{**cand, "search_region": {"start": 0, "end": value}}]},
        "metadata": {"candidates": [{**cand, "metadata": [{"count": value}]}]},
        "malformed": {"candidates": [[value]]},
        "document_id": {"document_id": value},
        "reference": {"references": [{"id": "r", "text": "7000", "source": value}]},
        "reference_nested": {
            "references": [{"id": "r", "text": "7000", "extra": [{"count": value}]}]
        },
        "judgment": {
            "judgments": [
                {"candidate_id": value, "question": "field_match", "judge": JUDGE, "p": 1}
            ]
        },
        "judgment_nested": {
            "judgments": [
                {
                    "candidate_id": "a",
                    "question": "field_match",
                    "judge": {"id": "jev", "digest": value},
                    "p": 1,
                }
            ]
        },
        "policy": {"policy": {"unit_window": value}},
        "policy_nested": {"policy": {"judge": {**JUDGE, "doubt": {"field_match": value}}}},
        "policy_object": {"policy": gg.Policy(unit_window=value)},
    }

    def unexpected_digest(kind: str, obj: object) -> str:
        pytest.fail(f"{kind} was hashed before integer validation")

    monkeypatch.setattr(import_module("groundgate.admit"), "digest", unexpected_digest)
    with pytest.raises(gg.PacketError) as error:
        gg.admit(DOC, SCHEMA, **{"candidates": CANDS, **packets[case]})
    assert str(error.value) == f"{path}: integer is outside [-(2^53-1), 2^53-1]"


@pytest.mark.parametrize("value", [-(2**53 - 1), 2**53 - 1])
def test_safe_integer_boundaries_produce_verifiable_receipts(value: int) -> None:
    text = str(value)
    schema = {"fields": {"n": {"type": "integer"}}}
    candidates = [
        {
            "id": value,
            "field": "n",
            "value": value,
            "evidence": {"text": text},
            "metadata": [value, True, False, 1e30],
        }
    ]
    policy = {"unit_window": 2**53 - 1, "min_confidence": 0, "reanchor": True}
    judgments = [{"candidate_id": value, "question": "field_match", "judge": JUDGE, "p": 1}]
    receipt = gg.admit(text, schema, candidates, policy, judgments=judgments)
    assert receipt.decisions[0].outcome == "admitted"
    assert receipt.decisions[0].value == text
    assert gg.verify(receipt.to_dict(), text, schema, candidates, policy, judgments).ok


def test_large_integer_strings_are_admitted() -> None:
    text = "12500000000000000"
    candidates = [{"field": "n", "value": text, "evidence": {"text": text}}]
    receipt = gg.admit(text, {"fields": {"n": {"type": "integer"}}}, candidates)
    assert receipt.decisions[0].outcome == "admitted"
    assert receipt.decisions[0].value == text


def test_integer_bound_outside_safe_range_is_invalid() -> None:
    with pytest.raises(gg.PacketError) as error:
        gg.Schema.from_dict({"fields": {"n": {"maximum": 10**30}}})
    assert str(error.value) == "field bound n.maximum: integer is outside [-(2^53-1), 2^53-1]"
    with pytest.raises(gg.PacketError, match=r"^field bound n\.minimum: integer is outside"):
        gg.Schema.from_dict({"fields": {"n": {"minimum": -(2**53)}}})
    with pytest.raises(gg.PacketError, match=r"^field bound n\.maximum: integer is outside"):
        gg.Schema.from_dict({"fields": {"n": {"maximum": 2**53}}})
    edges = {"minimum": -(2**53 - 1), "maximum": 2**53 - 1}
    assert gg.admit(DOC, {"fields": {"n": edges}}, []).schema_sha256.startswith("sha256:")


def test_rejected_decision_reports_what_is_known() -> None:
    d = next(x for x in gg.admit(DOC, SCHEMA, CANDS).decisions if x.candidate_id == "c")
    assert (d.outcome, d.codes, d.value, d.unit) == (
        "rejected",
        ("VALUE_NOT_IN_EVIDENCE",),
        "80000",
        "USD",
    )
    assert d.evidence == (ev("$8,000")["start"], ev("$8,000")["end"])


def _write(tmp: Path, name: str, obj: Any) -> str:
    path = tmp / name
    path.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
    return str(path)


def test_cli_admit_and_verify(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    doc = _write(tmp_path, "doc.txt", DOC)
    schema = _write(tmp_path, "schema.json", SCHEMA)
    cands = _write(tmp_path, "cands.json", CANDS)
    out = str(tmp_path / "receipt.json")
    assert main(["admit", doc, schema, cands, "-o", out]) == 0
    assert main(["verify", out, doc, schema, cands]) == 0
    assert "verified" in capsys.readouterr().out

    policy = _write(tmp_path, "policy.json", {"unit_window": 1})
    assert main(["verify", out, doc, schema, cands, "--policy", policy]) == 1

    unsafe = tmp_path / "unsafe.json"
    stored = json.loads(Path(out).read_text(encoding="utf-8"))
    unsafe.write_text(json.dumps({**stored, "x": 10**30}), encoding="utf-8")
    assert main(["verify", str(unsafe), doc, schema, cands]) == 2
    assert "receipt.x: integer is outside" in capsys.readouterr().err

    assert main(["admit", doc, schema, cands]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["rejected"] == 1

    bad = _write(tmp_path, "bad.txt", "Café")
    assert main(["admit", bad, schema, cands]) == 2


def test_cli_admit_and_verify_with_ocr_doubt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _write(tmp_path, "source.txt", DOC)
    doc = str(tmp_path / "doc.txt")
    schema = _write(tmp_path, "schema.json", SCHEMA)
    cands = _write(tmp_path, "cands.json", CANDS[:1])
    word = ev("$7,000")
    doubt = [{"start": word["start"], "end": word["end"], "confidence": 0.5}]
    doubt_file = _write(tmp_path, "doubt.json", doubt)
    model_file = tmp_path / "document.json"
    assert main(["read", source, "--document", str(model_file), "-o", doc]) == 0
    model = json.loads(model_file.read_bytes())
    _write(tmp_path, model_file.name, {**model, "reader": reader("5.3.0"), "doubt": doubt})

    out = tmp_path / "receipt.json"
    for path in (doubt_file, str(model_file)):
        assert main(["admit", doc, schema, cands, "--doubt", path, "-o", str(out)]) == 0
        receipt = json.loads(out.read_bytes())
        assert receipt == gg.admit(DOC, SCHEMA, CANDS[:1], doubt=doubt).to_dict()
        (decision,) = receipt["decisions"]
        assert (decision["outcome"], decision["codes"]) == ("needs_verification", ["READ_DOUBT"])
        assert main(["verify", str(out), doc, schema, cands, "--doubt", path]) == 0
        assert capsys.readouterr().out == "receipt verified\n"

    assert main(["verify", str(out), doc, schema, cands]) == 1
    assert "document differs" in capsys.readouterr().err
    other = _write(tmp_path, "other.txt", DOC.replace("$7,000", "$6,000"))
    assert main(["admit", other, schema, cands, "--doubt", str(model_file)]) == 2
    assert "--doubt: the member text is not the key of this text" in capsys.readouterr().err


@pytest.mark.parametrize(
    "schema",
    [
        [],
        {"fields": []},
        {"fields": {"f": []}},
        {"fields": {"f": {"minimum": 1.5}}},
        {"fields": {"f": {"minimum": True}}},
        {"fields": {"f": {"comparator": "near"}}},
        {"fields": {"f": {"unit": 5}}},
        {"fields": {"f": {"required": "yes"}}},
        {"fields": {}, "units": []},
        {"fields": {}, "units": {"X": []}},
        {"fields": {}, "units": {"X": {"prefix": "$"}}},
        {"fields": {"f": {"keys": "adults"}}},
        {"fields": {"f": {"keys": []}}},
        {"fields": {"f": {"keys": ["adults", 1]}}},
        {"fields": {"f": {"keys": ["adults", " "]}}},
        {"fields": {"f": {"keys": ["Heart failure", "heart\nfailure"]}}},
    ],
)
def test_invalid_schemas(schema: Any) -> None:
    with pytest.raises(gg.PacketError):
        gg.Schema.from_dict(schema)


@pytest.mark.parametrize(
    "policy",
    [
        [],
        {"min_confidence": True},
        {"min_confidence": "0.5"},
        {"unit_window": 2.5},
        {"reanchor": 1},
    ],
)
def test_invalid_policies(policy: Any) -> None:
    with pytest.raises(gg.PacketError):
        gg.Policy.from_dict(policy)


def test_schema_defaults_are_hashed() -> None:
    a = gg.admit(DOC, {"fields": {"limit": {"unit": "USD"}}}, [])
    b = gg.admit(
        DOC, {"fields": {"limit": {"unit": "USD", "type": "number", "required": False}}}, []
    )
    assert a.schema_sha256 == b.schema_sha256


@pytest.mark.parametrize("description", [None, True, 485, 4.85, [], {}])
def test_description_must_be_a_string(description: object) -> None:
    with pytest.raises(gg.PacketError, match="description must be a non-blank string"):
        gg.Schema.from_dict({"fields": {"fee": {"description": description}}})


@pytest.mark.parametrize("description", [" \nFee  in dollars.\t ", "Fee details. " * 4096])
def test_description_is_preserved(description: str) -> None:
    schema = gg.Schema.from_dict({"fields": {"fee": {"description": description}}})
    assert schema.fields["fee"].description == description
    assert schema.to_dict()["fields"]["fee"]["description"] == description
    assert gg.Schema.from_dict(schema.to_dict()) == schema
    without = gg.Schema.from_dict({"fields": {"fee": {}}})
    assert without.fields["fee"].description is None
    assert "description" not in without.to_dict()["fields"]["fee"]


def test_flag_order_and_code_descriptions_are_pinned() -> None:
    from groundgate import codes
    from groundgate.admit import FLAG_ORDER, INFO_ORDER

    assert FLAG_ORDER == (
        "NON_VERBATIM_EVIDENCE", "QUALIFIED_VALUE", "SCALE_WORD", "DATE_AMBIGUOUS",
        "PART_MISSING", "SIGN_DROPPED", "SIGN_CITATION_INVALID", "SCALE_CITATION_INVALID",
        "UNIT_CITATION_INVALID",
        "FIELD_CITATION_INVALID", "KEY_NOT_AT_VALUE", "KEY_CITATION_INVALID",
        "COLUMN_NOT_AT_VALUE", "MARKER_OTHER_FIELD", "READ_DOUBT", "PASSAGE_NOT_READ",
        "EVIDENCE_QUOTED",
        "EVIDENCE_STATED", "LOW_CONFIDENCE", "CONFLICTING_CANDIDATES", "NOT_CORROBORATED",
        "OTHER_SPAN", "RELATION_FAILED",
        "MODEL_DOUBT", "RECORD_NOT_ADMITTED",
    )  # fmt: skip
    assert tuple(codes.FLAG) == FLAG_ORDER
    assert tuple(codes.INFO) == INFO_ORDER
    assert len(codes.REJECT) == 22
    assert set(codes.COVERAGE) == {"REQUIRED_FIELD_MISSING"}


def test_verify_rejects_a_receipt_that_is_not_an_object() -> None:
    with pytest.raises(gg.PacketError):
        gg.verify([], DOC, SCHEMA, CANDS)  # type: ignore[arg-type]


def test_decisions_echo_the_key_of_a_keyed_field() -> None:
    doc = "Adults: take 10 mg. Children: take 5 mg."
    schema = {
        "fields": {
            "dose": {"unit": "mg", "keys": ["adults", "children"]},
            "strength": {"unit": "mg"},
        }
    }
    span = {"start": 13, "end": 18, "text": "10 mg"}
    cands = [
        {"id": 1, "field": "dose", "value": "10", "unit": "mg", "key": "adults", "evidence": span},
        {"id": 2, "field": "dose", "value": "10", "unit": "mg", "key": "teens", "evidence": span},
        {
            "id": 3,
            "field": "strength",
            "value": "10",
            "unit": "mg",
            "key": "adults",
            "evidence": span,
        },
        {"id": 4, "field": "nope", "value": "10", "key": "adults"},
    ]
    got = {d.candidate_id: (d.outcome, d.key) for d in gg.admit(doc, schema, cands).decisions}
    assert got == {
        1: ("admitted", "adults"),
        2: ("rejected", "teens"),
        3: ("admitted", None),
        4: ("rejected", None),
    }
    assert gg.Schema.from_dict(schema).to_dict()["fields"]["strength"]["keys"] is None


JUDGE = {"id": "jev", "digest": "jev-1.13.0"}
DOUBT = {"judge": {**JUDGE, "doubt": {"field_match": 0.2}}}


def test_a_recorded_judgment_is_in_the_receipt_and_verify_needs_it() -> None:
    js = [
        {"candidate_id": "b", "question": "field_match", "judge": JUDGE, "p": 0.1},
        {"candidate_id": "a", "question": "field_match", "judge": JUDGE, "p": 0.9},
    ]
    r = gg.admit(DOC, SCHEMA, CANDS, DOUBT, judgments=js).to_dict()
    by_id = {d["candidate_id"]: d for d in r["decisions"]}
    assert by_id["a"]["outcome"] == "admitted"
    assert (by_id["b"]["outcome"], by_id["b"]["codes"]) == ("needs_verification", ["MODEL_DOUBT"])
    sha = {d["candidate_id"]: d["candidate_sha256"] for d in r["decisions"]}
    assert r["judgments"] == sorted(
        [
            {"candidate_sha256": sha["a"], "question": "field_match", "p": 0.9},
            {"candidate_sha256": sha["b"], "question": "field_match", "p": 0.1},
        ],
        key=lambda j: j["candidate_sha256"],
    )
    assert gg.verify(r, DOC, SCHEMA, CANDS, DOUBT, js).ok
    assert not gg.verify(r, DOC, SCHEMA, CANDS, DOUBT).ok
    # with no judge in the policy, nothing applies and the receipt lists no judgment
    plain = gg.admit(DOC, SCHEMA, CANDS, judgments=js).to_dict()
    assert (
        plain["judgments"] == []
        and plain["decisions"] == gg.admit(DOC, SCHEMA, CANDS).to_dict()["decisions"]
    )


def test_cli_takes_recorded_judgments(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    doc = _write(tmp_path, "doc.txt", DOC)
    schema = _write(tmp_path, "schema.json", SCHEMA)
    cands = _write(tmp_path, "cands.json", CANDS)
    policy = _write(tmp_path, "policy.json", DOUBT)
    js = _write(
        tmp_path,
        "judgments.json",
        [{"candidate_id": "b", "question": "field_match", "judge": JUDGE, "p": 0.1}],
    )
    out = str(tmp_path / "receipt.json")
    run = [doc, schema, cands, "--policy", policy, "--judgments", js]
    assert main(["admit", *run, "-o", out]) == 0
    assert main(["verify", out, *run]) == 0
    assert main(["verify", out, doc, schema, cands, "--policy", policy]) == 1
    page = str(tmp_path / "report.html")
    assert main(["report", out, *run, "-o", page]) == 0
    assert "receipt verified" in Path(page).read_text()
    capsys.readouterr()


@pytest.mark.parametrize(
    "judgments",
    [
        "not a list",
        ["not an object"],
        [{"candidate_id": "a", "question": "field_match", "judge": JUDGE, "p": 0.1, "x": 1}],
        [{"candidate_id": "a", "question": "field_match", "judge": {"id": "jev"}, "p": 0.1}],
        [{"candidate_id": "a", "question": "field_match", "judge": JUDGE, "p": True}],
        [{"candidate_id": "a", "question": "key", "judge": JUDGE, "p": 0.1}],
        [{"candidate_id": "a", "question": "key", "judge": JUDGE, "answer": 3, "p": 0.1}],
        [{"candidate_id": "a", "question": "field_match", "judge": JUDGE, "answer": None, "p": 0}],
        [{"candidate_id": True, "question": "field_match", "judge": JUDGE, "p": 0.1}],
        [{"candidate_id": 1, "question": "field_match", "judge": JUDGE, "p": 0.1}],
    ],
)
def test_malformed_judgments_are_invalid_packets(judgments: Any) -> None:
    with pytest.raises(gg.PacketError):
        gg.admit(DOC, SCHEMA, CANDS, DOUBT, judgments=judgments)


@pytest.mark.parametrize(
    "judge",
    [
        "jev",
        {**JUDGE, "model": "x"},
        {"id": "jev"},
        {**JUDGE, "clear": []},
        {**JUDGE, "doubt": {"field_match": 1.5}},
        {**JUDGE, "doubt": {"field_match": True}},
        {**JUDGE, "doubt": {"field_match": None}},
        {**JUDGE, "clear": {"KEY_NOT_AT_VALUE": None}},
    ],
)
def test_a_malformed_policy_judge_is_invalid(judge: Any) -> None:
    with pytest.raises(gg.PacketError):
        gg.admit(DOC, SCHEMA, CANDS, {"judge": judge})


def test_a_key_judgment_without_the_key_flag_is_recorded_and_changes_nothing() -> None:
    doc = "Adults: take 10 mg. Children: take 5 mg."
    schema = {"fields": {"dose": {"type": "number", "unit": "mg", "keys": ["Adults", "Children"]}}}
    start = doc.encode().index(b"10 mg")
    cand = {"id": "a", "field": "dose", "value": "10", "unit": "mg", "key": "Adults",
            "evidence": {"start": start, "end": start + 5}}  # fmt: skip
    policy = {"judge": {**JUDGE, "clear": {"KEY_NOT_AT_VALUE": 0.9}}}
    js = [{"candidate_id": "a", "question": "key", "judge": JUDGE, "answer": None, "p": 0.99}]
    r = gg.admit(doc, schema, [cand], policy, judgments=js).to_dict()
    assert (r["decisions"][0]["outcome"], r["decisions"][0]["codes"]) == ("admitted", [])
    assert [j["question"] for j in r["judgments"]] == ["key"]


def test_applied_judgments_in_a_receipt_are_immutable() -> None:
    js = [{"candidate_id": "a", "question": "field_match", "judge": JUDGE, "p": 0.9}]
    (j,) = gg.admit(DOC, SCHEMA, CANDS, DOUBT, judgments=js).judgments
    with pytest.raises(AttributeError):
        j.p = 0.1  # type: ignore[misc]


KEYED_DOC = "Café Single\n\nNotes:\n\nThe deduction is $15,000."
KEYED_SCHEMA: dict[str, Any] = {
    "fields": {"d": {"type": "integer", "unit": "USD", "keys": ["single", "joint"]}}
}


def _keyed(*roles: Any) -> dict[str, Any]:
    start = KEYED_DOC.encode().index(b"$15,000")
    return {
        "id": "k",
        "field": "d",
        "value": "15000",
        "unit": "USD",
        "key": "single",
        "evidence": [{"start": start, "end": start + 7}, *roles],
    }


def test_parts_report_byte_spans_and_verify() -> None:
    start = KEYED_DOC.encode().index(b"Single")
    cand = _keyed({"role": "key", "text": "Single"})
    r = gg.admit(KEYED_DOC, KEYED_SCHEMA, [cand])
    d = r.to_dict()["decisions"][0]
    # the label line stops the key, and without a field item the column rule does not apply
    assert (d["outcome"], d["codes"], d["missing"]) == (
        "needs_verification",
        ["KEY_NOT_AT_VALUE"],
        [],
    )
    assert d["parts"] == [{"role": "key", "start": start, "end": start + 6, "passed": True}]
    assert (d["source"], d["ref"], d["url"]) == ("document", None, None)
    assert gg.verify(r.to_dict(), KEYED_DOC, KEYED_SCHEMA, [cand]).ok
    d0 = gg.admit(KEYED_DOC, KEYED_SCHEMA, [_keyed()]).to_dict()["decisions"][0]
    assert (d0["codes"], d0["parts"], d0["missing"]) == (["KEY_NOT_AT_VALUE"], [], ["key"])


def test_a_dropped_sign_under_a_heading_scale_misses_the_scale() -> None:
    doc = "(in thousands)\n\nCost\t-500 USD\n"
    schema = {"fields": {"cost": {"type": "number", "unit": "USD"}}}
    cand = {
        "id": "a",
        "field": "cost",
        "value": "500",
        "unit": "USD",
        "evidence": {"text": "-500 USD"},
    }
    d = gg.admit(doc, schema, [cand]).to_dict()["decisions"][0]
    assert (d["outcome"], d["codes"], d["missing"]) == (
        "needs_verification",
        ["PART_MISSING", "SIGN_DROPPED"],
        ["scale"],
    )


def test_a_dropped_sign_counts_for_the_occurrence_rule() -> None:
    doc = "-500 EUR\n-500 USD"
    schema = {"fields": {"cost": {"type": "number", "unit": "USD"}}}
    cand = {"id": "a", "field": "cost", "value": "500", "unit": "USD", "evidence": {"text": "-500"}}
    d = gg.admit(doc, schema, [cand]).to_dict()["decisions"][0]
    start = doc.encode().index(b"-500 USD")
    assert (d["outcome"], d["codes"], d["missing"]) == ("needs_verification", ["SIGN_DROPPED"], [])
    assert d["evidence"] == {"start": start, "end": start + 4}


def test_a_dropped_sign_under_a_heading_scale_does_not_pass_the_strict_check() -> None:
    doc = "(in thousands)\n\nCost\t-500 USD\n\n\n-500 USD"
    schema = {"fields": {"cost": {"type": "number", "unit": "USD"}}}
    cand = {
        "id": "a",
        "field": "cost",
        "value": "500",
        "unit": "USD",
        "evidence": {"text": "-500 USD"},
    }
    d = gg.admit(doc, schema, [cand]).to_dict()["decisions"][0]
    start = doc.encode().rindex(b"-500 USD")
    assert (d["outcome"], d["codes"], d["missing"]) == ("needs_verification", ["SIGN_DROPPED"], [])
    assert d["evidence"] == {"start": start, "end": start + 8}


def test_a_dropped_sign_compares_the_value_without_rounding() -> None:
    doc = "-1.2345678901234567890123456789 USD"
    schema = {"fields": {"cost": {"type": "number", "unit": "USD"}}}

    def codes(value: str) -> list[str]:
        cand = {
            "id": "a",
            "field": "cost",
            "value": value,
            "unit": "USD",
            "evidence": {"text": doc},
        }
        return gg.admit(doc, schema, [cand]).to_dict()["decisions"][0]["codes"]  # type: ignore[no-any-return]

    assert codes("1.2345678901234567890123456789") == ["SIGN_DROPPED"]
    assert codes("1.234567890123456789012345679") == ["VALUE_NOT_IN_EVIDENCE"]


def test_a_dropped_sign_in_brackets_compares_the_value_without_rounding() -> None:
    doc = "(-1.2345678901234567890123456789) USD"
    schema = {"fields": {"cost": {"type": "number", "unit": "USD"}}}
    cand = {"id": "a", "field": "cost", "value": "1.234567890123456789012345679", "unit": "USD",
            "evidence": {"text": doc}}  # fmt: skip
    d = gg.admit(doc, schema, [cand]).to_dict()["decisions"][0]
    assert d["codes"] == ["VALUE_NOT_IN_EVIDENCE"]


# 29 digits: one more than the default Decimal context keeps (#578)
_N29 = "1.2345678901234567890123456789"
_N29_ROUND = "1.234567890123456789012345679"
_M29 = "1234567.8901234567890123456789"  # _N29 times a million
_M29_ROUND = "1234567.890123456789012345679"


def _outcome(doc: str, value: str, evidence: Any = None) -> tuple[str, list[str], list[str]]:
    schema = {"fields": {"cost": {"type": "number", "unit": "USD"}}}
    cand = {"id": "a", "field": "cost", "value": value, "unit": "USD",
            "evidence": evidence or {"text": doc}}  # fmt: skip
    d = gg.admit(doc, schema, [cand]).to_dict()["decisions"][0]
    return d["outcome"], d["codes"], d["missing"]


@pytest.mark.parametrize(
    ("doc", "value", "missing"),
    [
        (f"{_N29} USD", "-" + _N29, ["sign"]),
        (f"{_N29} USD", _M29, ["scale"]),
        (f"({_N29}) USD", "-" + _M29, ["scale"]),
        (f"{_N29} USD", "-" + _M29, ["sign", "scale"]),
    ],
)
def test_a_missing_part_compares_the_value_without_rounding(
    doc: str, value: str, missing: list[str]
) -> None:
    assert _outcome(doc, value) == ("needs_verification", ["PART_MISSING"], missing)
    rounded = value.replace(_N29, _N29_ROUND).replace(_M29, _M29_ROUND)
    assert _outcome(doc, rounded) == ("rejected", ["VALUE_NOT_IN_EVIDENCE"], [])


def test_a_scale_word_scales_the_value_without_rounding() -> None:
    doc = f"{_N29} million USD"
    assert _outcome(doc, _M29) == ("admitted", [], [])
    assert _outcome(doc, _M29_ROUND) == ("rejected", ["VALUE_NOT_IN_EVIDENCE"], [])


def test_a_scale_item_scales_the_value_without_rounding() -> None:
    doc = f"$m\nRevenue\t{_N29}\n"
    ev = [{"text": _N29}, {"role": "scale", "text": "$m"}]
    assert "VALUE_DERIVED" in _outcome(doc, _M29, ev)[1]
    assert _outcome(doc, _M29_ROUND, ev) == ("rejected", ["VALUE_NOT_IN_EVIDENCE"], [])


def test_the_scale_word_check_compares_the_value_without_rounding() -> None:
    from decimal import Decimal

    from groundgate.admit import _unscaled
    from groundgate.text import Token

    tok = Token(0, len(_N29), Decimal(_N29))
    assert _unscaled(tok, Decimal("-" + _N29))
    assert not _unscaled(tok, Decimal(_N29_ROUND))


def test_a_missing_part_at_any_token_stops_a_dropped_sign() -> None:
    doc = "0.5 USD -500 USD"
    schema = {"fields": {"cost": {"type": "number", "unit": "USD"}}}
    cand = {"id": "a", "field": "cost", "value": "500", "unit": "USD", "evidence": {"text": doc}}
    d = gg.admit(doc, schema, [cand]).to_dict()["decisions"][0]
    assert (d["outcome"], d["codes"], d["missing"]) == (
        "needs_verification",
        ["PART_MISSING"],
        ["scale"],
    )


def test_failed_key_item_is_not_cleared_by_a_judgment() -> None:
    start = KEYED_DOC.encode().index(b"Notes")
    cand = _keyed({"role": "key", "start": start, "end": start + 5})
    judge = {"id": "j", "digest": "j-1"}
    policy = {"judge": {**judge, "clear": {"KEY_NOT_AT_VALUE": 0.5}}}
    js = [
        {
            "candidate_id": "k",
            "question": "key",
            "judge": judge,
            "answer": "single",
            "p": 0.99,
        }
    ]
    d = gg.admit(KEYED_DOC, KEYED_SCHEMA, [cand], policy, None, js).to_dict()["decisions"][0]
    assert (d["outcome"], d["codes"]) == (
        "needs_verification",
        ["KEY_CITATION_INVALID", "MODEL_CLEARED"],
    )


def test_a_role_item_that_is_not_an_object_makes_the_candidate_invalid() -> None:
    d = gg.admit(KEYED_DOC, KEYED_SCHEMA, [_keyed("Single")]).to_dict()["decisions"][0]
    assert (d["outcome"], d["codes"]) == ("rejected", ["CANDIDATE_INVALID"])


FEE_SCHEMA = {"fields": {"fee": {"type": "integer", "unit": "USD"}}}


def test_receipt_lists_references_and_the_document_source() -> None:
    refs = [
        {"id": "b", "text": "The fee is $40.", "source": "https://example.org/b"},
        {"id": "a", "text": "Fees: $40."},
    ]
    cand = {"field": "fee", "value": 40, "unit": "USD",
            "evidence": [{"source": "reference", "ref": "b", "text": "$40"}]}  # fmt: skip
    r = gg.admit(
        DOC, FEE_SCHEMA, [cand], references=refs, document_source="https://example.org/doc"
    )
    body = r.to_dict()
    assert body["document"]["source"] == "https://example.org/doc"
    assert body["references"] == [
        {"id": "a", "sha256": gg.digest("reference", {"text": "Fees: $40."}), "source": None},
        {"id": "b", "sha256": gg.digest("reference", {"text": "The fee is $40."}),
         "source": "https://example.org/b"},
    ]  # fmt: skip
    d = body["decisions"][0]
    assert (d["outcome"], d["source"], d["ref"], d["evidence"]) == (
        "admitted", "reference", "b", {"start": 11, "end": 14},
    )  # fmt: skip
    assert gg.verify(body, DOC, FEE_SCHEMA, [cand], references=refs,
                     document_source="https://example.org/doc").ok  # fmt: skip
    # another document source changes the receipt
    assert not gg.verify(body, DOC, FEE_SCHEMA, [cand], references=refs).ok


def test_read_doubt_binds_the_receipt_and_reads_only_the_document() -> None:
    """The receipt names the doubt list, and a doubt span flags only a document item (#535)."""
    doubt = [{**{k: v for k, v in ev("7,000").items() if k != "text"}, "confidence": 0.5}]
    body = gg.admit(DOC, SCHEMA, CANDS[:1], doubt=doubt).to_dict()
    assert body["document"]["doubt_sha256"] == gg.digest("doubt", {"doubt": doubt})
    assert body["decisions"][0]["codes"] == ["READ_DOUBT"]
    assert gg.verify(body, DOC, SCHEMA, CANDS[:1], doubt=doubt).ok
    assert not gg.verify(body, DOC, SCHEMA, CANDS[:1]).ok  # the receipt names its doubt list
    assert gg.admit(DOC, SCHEMA, CANDS[:1], doubt=[]).to_dict()["document"]["doubt_sha256"] is None
    # a value in a reference at the same byte offsets is not on a doubt span of the document
    refs = [{"id": "r", "text": DOC}]
    cand = {"field": "limit", "value": "7000", "unit": "USD",
            "evidence": [{"source": "reference", "ref": "r", **ev("$7,000")}]}  # fmt: skip
    r = gg.admit(DOC, SCHEMA, [cand], references=refs, doubt=doubt).to_dict()
    assert (r["decisions"][0]["outcome"], r["decisions"][0]["codes"]) == ("admitted", [])
    # a limit at or below the confidence counts no span
    r = gg.admit(DOC, SCHEMA, CANDS[:1], {"min_read_confidence": 0.5}, doubt=doubt).to_dict()
    assert r["decisions"][0]["codes"] == []


def test_read_doubt_reads_the_reanchored_span() -> None:
    """A re-anchored value counts with its new span, not with the offsets as given (#535)."""
    cand = {"field": "limit", "value": "7000", "unit": "USD",
            "evidence": {"start": 0, "end": 6, "text": "$7,000"}}  # fmt: skip
    at_quote = [{**{k: v for k, v in ev("7,000").items() if k != "text"}, "confidence": 0.5}]
    at_given = [{"start": 0, "end": 3, "confidence": 0.5}]
    d = gg.admit(DOC, SCHEMA, [cand], doubt=at_quote).to_dict()["decisions"][0]
    assert d["codes"] == ["READ_DOUBT", "EVIDENCE_REANCHORED"]
    d = gg.admit(DOC, SCHEMA, [cand], doubt=at_given).to_dict()["decisions"][0]
    assert d["codes"] == ["EVIDENCE_REANCHORED"]


def test_doubted_finds_each_overlap() -> None:
    """The search on the doubt spans gives the answer of a scan of every span (#535)."""
    from groundgate.admit import _doubted

    rng = random.Random(535)
    for _ in range(200):
        cuts = sorted(rng.sample(range(60), 2 * rng.randint(0, 8)))
        spans = list(zip(cuts[::2], cuts[1::2], strict=True))
        doubt = ([s for s, _ in spans], [e for _, e in spans])
        a = rng.randrange(60)
        b = rng.randrange(a + 1, 61)
        assert _doubted(doubt, a, b) == any(a < e and s < b for s, e in spans), (spans, a, b)


def test_doubted_stays_fast_with_many_spans() -> None:
    """One look-up per cited span, not a scan of the list (#535): four times the candidates and
    the spans take less than eight times as long."""
    from groundgate.admit import _doubted

    def prepare(n: int) -> Callable[[], object]:
        doubt = ([4 * i for i in range(n)], [4 * i + 2 for i in range(n)])
        return lambda: [_doubted(doubt, 4 * i + 2, 4 * i + 4) for i in range(n)]

    assert_linear(prepare, 2000, 8000)


def test_read_doubt_ignores_a_role_item_that_fails() -> None:
    """A role item that fails its check flags its own code, not READ_DOUBT (#535)."""
    cand = {"field": "limit", "value": "7000", "unit": "USD",
            "evidence": [ev("$7,000"), {"role": "sign", **ev("contribution")}]}  # fmt: skip
    doubt = [{**{k: v for k, v in ev("contribution").items() if k != "text"}, "confidence": 0}]
    d = gg.admit(DOC, SCHEMA, [cand], doubt=doubt).to_dict()["decisions"][0]
    assert d["codes"] == ["SIGN_CITATION_INVALID"]


@pytest.mark.parametrize(
    "doubt",
    [
        {"start": 0, "end": 3, "confidence": 0.5},
        "doubt",
        [{"start": 0, "end": 3}],
        [{"start": 0, "end": 3, "confidence": True}],
        [{"start": 0, "end": 3, "confidence": -0.1}],
        [{"start": 3, "end": 0, "confidence": 0.5}],
        [{"start": 0, "end": 2**60, "confidence": 0.5}],
    ],
)
def test_an_invalid_doubt_list_makes_the_packet_invalid(doubt: object) -> None:
    with pytest.raises(gg.PacketError):
        gg.admit(DOC, SCHEMA, CANDS, doubt=doubt)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [None, True, -0.1, "0.5"])
def test_min_read_confidence_is_a_number_in_0_1(value: object) -> None:
    with pytest.raises(gg.PacketError):
        gg.Policy.from_dict({"min_read_confidence": value})


def test_a_rejected_outside_candidate_reports_its_deciding_item() -> None:
    cand = {"field": "fee", "value": 40, "unit": "USD",
            "evidence": [{"source": "external", "url": "https://example.org/fees",
                          "retrieved": "2026-10-01", "text": "The fee is $40."}]}  # fmt: skip
    policy = {"sources": {"external": {"other": "reject"}}}
    d = gg.admit(DOC, FEE_SCHEMA, [cand], policy).to_dict()["decisions"][0]
    assert (d["codes"], d["source"], d["url"], d["evidence"]) == (
        ["SOURCE_REJECTED"], "external", "https://example.org/fees", None,
    )  # fmt: skip


def test_policy_sources_defaults() -> None:
    assert gg.Policy().to_dict()["sources"] == {
        "external": {"allow": [], "other": "review"},
        "knowledge": "review",
    }
    p = gg.Policy.from_dict({"sources": {"knowledge": "admit"}})
    assert p.to_dict()["sources"]["external"] == {"allow": [], "other": "review"}


def test_host_of_a_url() -> None:
    from groundgate.text import host

    assert host("https://user@WWW.Example.org:8080/a?b#c") == "www.example.org"
    assert host("https://example.org?x=1") == "example.org"
    assert host("mailto:someone") is None


def test_an_early_reject_of_a_reference_item_names_its_text() -> None:
    refs = [{"id": "r", "text": "The fee is $40."}]
    cand = {"field": "nope", "value": 40,
            "evidence": [{"source": "reference", "ref": "r", "start": 11, "end": 14}]}  # fmt: skip
    d = gg.admit(DOC, FEE_SCHEMA, [cand], references=refs).to_dict()["decisions"][0]
    assert (d["codes"], d["source"], d["ref"], d["evidence"]) == (
        ["FIELD_UNKNOWN"], "reference", "r", {"start": 11, "end": 14},
    )  # fmt: skip


def test_host_of_an_ipv6_url() -> None:
    from groundgate.text import host

    assert host("https://[2001:DB8::1]:443/p") == "[2001:db8::1]"
    assert host("https://[2001:db8::1]/") != host("https://[2001:db8::2]/")


def test_a_repeated_unit_prefix_is_one_empty_cell() -> None:
    from groundgate.text import cells

    text = "Costs\n\n$\n\n\n\n$\n\n5,500"
    assert cells(text, 5, text.index("5,500"), ["$", "$"]) == [7]


def test_an_early_reject_of_a_quoted_reference_item_names_its_source() -> None:
    refs = [{"id": "r", "text": "The fee is $40."}]
    cand = {
        "field": "nope",
        "value": 40,
        "evidence": [{"source": "reference", "ref": "r", "text": "$40"}],
    }
    d = gg.admit(DOC, FEE_SCHEMA, [cand], references=refs).to_dict()["decisions"][0]
    assert (d["codes"], d["source"], d["ref"], d["evidence"]) == (
        ["FIELD_UNKNOWN"],
        "reference",
        "r",
        None,
    )


def _decide(text: str, cand: dict[str, Any]) -> Callable[[], None]:
    """The run that decides one candidate on an integer field."""

    def run() -> None:
        r = gg.admit(text, {"fields": {"n": {"type": "integer"}}}, [cand])
        assert r.decisions[0].missing == ("scale",)

    return run


def test_heading_scale_reads_a_long_table_once() -> None:
    """Many copies of the value in a table under a heading scale stay linear (#206): four
    times the rows take less than eight times as long."""

    def prepare(rows: int) -> Callable[[], None]:
        text = "(in thousands)\n\n" + "Row\t0\t0\n" * rows
        span = {"source": "document", "start": 0, "end": len(text.encode())}
        return _decide(text, {"id": "c", "field": "n", "value": 0, "evidence": [span]})

    assert_linear(prepare, 2000, 8000)


def test_heading_scale_reads_a_wide_row_once() -> None:
    """Many copies of the value on one wide row under a heading scale stay linear (#206)."""

    def prepare(cells: int) -> Callable[[], None]:
        text = "(in thousands)\nRow\t" + "\t".join("0" for _ in range(cells)) + "\n"
        return _decide(text, {"id": "c", "field": "n", "value": 0, "evidence": [{"text": "0"}]})

    assert_linear(prepare, 20_000, 80_000)


def test_qualifiers_read_a_long_table_sentence_once() -> None:
    """The input of #346: a table with no sentence end, the alias on every row, and a candidate
    on every 20th row. The qualifier window reads the tokens of the one sentence once, so four
    times the rows (and the candidates) take less than eight times as long."""

    schema = {"fields": {"rev": {"type": "integer", "unit": "USD", "aliases": ["Revenue"]}}}

    def prepare(rows: int) -> Callable[[], None]:
        text = "".join(f"Revenue\t{k}\t${k * 3}m\n" for k in range(rows))
        cands = [
            {
                "id": f"c{k}",
                "field": "rev",
                "value": k * 3,
                "unit": "USD",
                "evidence": [{"text": f"${k * 3}m"}, {"role": "field", "text": "Revenue"}],
            }
            for k in range(0, rows, 20)
        ]

        def run() -> None:
            r = gg.admit(text, schema, cands)
            assert len(r.decisions) == len(cands)

        return run

    assert_linear(prepare, 500, 2000)


def test_unit_places_read_a_long_table_once() -> None:
    """A unit quote with many occurrences in a long table stays linear (#164): four times the
    rows take less than eight times as long."""

    schema = {"fields": {"total": {"type": "integer", "unit": "USD", "aliases": ["total"]}}}

    def prepare(rows: int) -> Callable[[], None]:
        text = "Row\t$\t1\t$\t2\n" * rows + "Total\t3\t7\n"
        cand = {
            "id": "c",
            "field": "total",
            "value": 7,
            "unit": "USD",
            "evidence": [
                {"text": "7"},
                {"role": "unit", "text": "$"},
                {"role": "field", "text": "Total"},
            ],
        }

        def run() -> None:
            r = gg.admit(text, schema, [cand])
            assert r.decisions[0].outcome == "admitted"

        return run

    assert_linear(prepare, 1000, 4000)


def test_label_cells_read_a_long_table_once() -> None:
    """The label cell rule (#316) reads the lines, tabs and words of a text once: four times the
    rows of a question/answer table take less than eight times as long."""

    schema = {"fields": {"ded": {"type": "integer", "unit": "USD", "aliases": ["deductible"]}}}

    def prepare(rows: int) -> Callable[[], None]:
        line = "What is the deductible?\tIn-Network: Individual $7 " + "word " * 50 + "\n"
        text = line * rows
        cand = {
            "id": "c",
            "field": "ded",
            "value": 7,
            "unit": "USD",
            "evidence": [{"text": "$7"}, {"role": "field", "text": "deductible"}],
        }

        def run() -> None:
            r = gg.admit(text, schema, [cand])
            assert r.decisions[0].outcome == "admitted"

        return run

    assert_linear(prepare, 1000, 4000)


def test_unit_places_read_a_wide_row_once() -> None:
    """A unit quote with many occurrences on one wide row stays linear (#164), also when none
    is at a unit place, so each one is checked: four times the columns take less than eight
    times as long."""

    schema = {"fields": {"amount": {"type": "integer", "unit": "USD", "aliases": ["amount"]}}}

    def prepare(cols: int) -> Callable[[], None]:
        head = "Head" + "".join(f"\t$\t{n + 1}" for n in range(cols))
        text = head + "\nAmount" + "\t7" * cols + "\t9\n"  # one column more than the head
        cand = {
            "id": "c",
            "field": "amount",
            "value": 9,
            "unit": "USD",
            "evidence": [
                {"text": "9", "start": len(text.encode()) - 2, "end": len(text.encode()) - 1},
                {"role": "unit", "text": "$"},
                {"role": "field", "text": "Amount"},
            ],
        }

        def run() -> None:
            r = gg.admit(text, schema, [cand])
            assert r.decisions[0].codes == ("UNIT_CITATION_INVALID",)

        return run

    assert_linear(prepare, 400, 1600)


def test_reanchor_needs_the_unit_next_to_the_value() -> None:
    """A unit form at a unit place makes the unit present at the cited span, not at another
    occurrence (#249): the span stays, with the unit missing."""
    text = "Other 160.\n\nRegion\t2025\nNorth\t$\nSouth\t160\n"
    schema = {"fields": {"region": {"type": "integer", "unit": "USD", "aliases": ["south"]}}}
    cand = {
        "id": "c",
        "field": "region",
        "value": 160,
        "unit": "USD",
        "evidence": [
            {"source": "document", "start": 6, "end": 9, "text": "160"},
            {"role": "field", "text": "South"},
        ],
    }
    d = gg.admit(text, schema, [cand]).decisions[0]
    assert "EVIDENCE_REANCHORED" not in d.codes
    assert d.missing == ("unit",)


@pytest.mark.parametrize(
    "layout",
    [
        "Revenue\t{}",  # the field item passes at each copy, on its row
        "Revenue was {}",  # it passes only at the first copy, in its sentence
        "Revenue\n\n{}",  # it passes at no copy
    ],
)
def test_field_occurrences_stay_linear(layout: str) -> None:
    """Many copies of a value quote with a field item stay linear (#249): the occurrences of
    the field item, the sentence ends and the next letter and number are read once, also when
    no copy has the unit. Four times the copies take less than eight times as long."""

    schema = {"fields": {"revenue": {"type": "integer", "unit": "USD", "aliases": ["revenue"]}}}
    cand = {
        "id": "c",
        "field": "revenue",
        "value": 160,
        "unit": "USD",
        "evidence": [{"text": "160"}, {"role": "field", "text": "Revenue"}],
    }

    def prepare(copies: int) -> Callable[[], None]:
        # copies split by a space on a line with a tab would make one space-grouped token
        text = layout.format(("\t" if "\t" in layout else " ").join(["160"] * copies))

        def run() -> None:
            r = gg.admit(text, schema, [cand])
            assert r.decisions[0].missing == ("unit",)

        return run

    assert_linear(prepare, 500, 2000)


def test_unit_places_find_lines_and_cells_once() -> None:
    """A wide row of empty cells above the value stays linear (#164): the line of each unit form
    and the whitespace after each empty cell are not read again for each form. Four times the
    columns take less than six times as long."""

    schema = {"fields": {"amount": {"type": "integer", "unit": "USD", "aliases": ["amount"]}}}

    def prepare(cols: int) -> Callable[[], None]:
        text = "Head\tX" + "\t$" * cols + "\nAmount\t9\n"  # no $ is in the value's column
        at = text.index("\t9") + 1
        cand = {
            "id": "c",
            "field": "amount",
            "value": 9,
            "unit": "USD",
            "evidence": [
                {"text": "9", "start": at, "end": at + 1},
                {"role": "unit", "text": "$"},
                {"role": "field", "text": "Amount"},
            ],
        }

        def run() -> None:
            r = gg.admit(text, schema, [cand])
            assert r.decisions[0].codes == ("UNIT_CITATION_INVALID",)

        return run

    assert_linear(prepare, 10000, 40000, 6)


def test_field_items_are_read_once_per_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """8 field items and many occurrences of the value: each field quote is compiled and read
    once, not once at each occurrence (#300)."""
    admit_module = import_module("groundgate.admit")

    calls = 0
    pattern = admit_module.quote_pattern

    def counted(quote: str) -> Any:
        nonlocal calls
        calls += 1
        return pattern(quote)

    monkeypatch.setattr(admit_module, "quote_pattern", counted)
    doc = " ".join(["Cash 1"] * 600)
    schema = {"fields": {"cash": {"type": "number", "aliases": ["Cash"]}}}
    ev = [{"text": "1"}, *({"role": "field", "text": f"Nope {n}"} for n in range(8))]
    r = gg.admit(doc, schema, [{"id": "c", "field": "cash", "value": "1", "evidence": ev}])
    assert r.decisions[0].outcome == "needs_verification"
    assert calls <= 20


def test_a_large_field_quote_is_read_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A field quote with very many occurrences and a second field quote do not evict each other:
    each is read once for the candidate, not once at each occurrence of the value (#300)."""
    admit_module = import_module("groundgate.admit")
    calls = 0
    pattern = admit_module.quote_pattern

    def counted(quote: str) -> Any:
        nonlocal calls
        calls += 1
        return pattern(quote)

    monkeypatch.setattr(admit_module, "quote_pattern", counted)
    doc = "x " * 300_000 + "Cash 1 " * 50
    schema = {"fields": {"cash": {"type": "number", "aliases": ["Cash"]}}}
    ev = [{"text": "1"}, {"role": "field", "text": "x"}, {"role": "field", "text": "Nope"}]
    r = gg.admit(doc, schema, [{"id": "c", "field": "cash", "value": "1", "evidence": ev}])
    assert r.decisions[0].outcome == "needs_verification"
    assert calls <= 10


def test_dense_field_quotes_stay_compact() -> None:
    """8 field quotes that occur very often keep 16 bytes for each occurrence (#300)."""
    import tracemalloc

    doc = "a" * 200_000 + " 1"
    schema = {"fields": {"n": {"type": "number"}}}

    def peak(fields: int) -> int:
        ev = [{"start": 200_001, "end": 200_002}]
        ev += [{"role": "field", "text": "a" * n} for n in range(1, fields + 1)]
        tracemalloc.start()
        try:
            r = gg.admit(doc, schema, [{"id": "c", "field": "n", "value": "1", "evidence": ev}])
            assert r.decisions[0].outcome == "admitted"
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    # about 543,000 occurrences: 9 MB as arrays, against about 100 MB as lists of tuples
    assert peak(8) - peak(0) < 30 * 2**20


def _units(doc: str, schema: dict[str, Any], cand: dict[str, Any]) -> dict[str, Any] | None:
    """The evidence_units member of the one decision, or None when it is absent (#362)."""
    r = gg.admit(doc, schema, [cand]).to_dict()
    assert gg.verify(r, doc, schema, [cand]).ok
    (d,) = r["decisions"]
    return d.get("evidence_units")  # type: ignore[no-any-return]


def test_evidence_units_on_a_quote() -> None:
    """A value item without offsets: the token of the found occurrence, and the first suffix
    after it, not a later one (SPEC §4.3, §5, #362)."""
    doc = "Give 10 mcg (maximum 500 mg) each day."
    schema = {"fields": {"dose": {"type": "number", "unit": "mg"}}}
    got = _units(doc, schema, {"id": "a", "field": "dose", "value": "10", "unit": "mg",
                               "evidence": [{"text": "10 mcg"}]})  # fmt: skip
    assert got == {"token": {"start": 5, "end": 7}, "next": ["mcg"], "per": False,
                   "headers": [], "statements": [], "currency": []}  # fmt: skip


def test_evidence_units_absent() -> None:
    """No member on an admitted value, on a string field, or on the outside path (#362)."""
    doc = "Revenue was $5,200 in 2025. The name is Acme."
    schema = {"fields": {"usd": {"type": "number", "unit": "USD"},
                         "name": {"type": "string", "unit": "USD"}}}  # fmt: skip
    assert _units(doc, schema, {"id": "a", "field": "usd", "value": "5200", "unit": "USD",
                                "evidence": [{"text": "$5,200"}]}) is None  # fmt: skip
    string = {"id": "b", "field": "name", "value": "Acme", "unit": "USD",
              "evidence": [{"text": "Acme"}, {"role": "unit", "text": "$"}]}  # fmt: skip
    r = gg.admit(doc, schema, [string]).to_dict()
    assert "UNIT_CITATION_INVALID" in r["decisions"][0]["codes"]
    assert "evidence_units" not in r["decisions"][0]
    outside = {"id": "c", "field": "usd", "value": "9", "unit": "USD",
               "evidence": [{"source": "knowledge", "text": "It is 9 euros."}]}  # fmt: skip
    assert _units(doc, schema, outside) is None


def test_evidence_units_keeps_other_bytes() -> None:
    """A receipt with no unit code is the same as before: no decision has the key (#362)."""
    r = gg.admit(DOC, SCHEMA, CANDS).to_dict()
    assert all("evidence_units" not in d for d in r["decisions"])


def test_evidence_units_cuts_a_long_form() -> None:
    """A run of 1 MB of letters before "$" gives a form of 11 code points with "cut", not 1 MB
    in the receipt (SPEC §5, #366)."""
    doc = "\t" + "A" * 2**20 + "$m\nRevenue\t5,200\n"
    schema: dict[str, Any] = {"fields": {"usd": {"type": "number", "unit": "USD"}}}
    cand = {"id": "a", "field": "usd", "value": "5200000000", "unit": "USD",
            "evidence": [{"text": "5,200"}, {"role": "scale", "text": "$m"}]}  # fmt: skip
    got = _units(doc, schema, cand)
    assert got is not None
    assert got["headers"] == [{"form": "AAAAAAAAAA$", "allows": [], "cut": True}]
    # a unit of the schema with a longer prefix makes the limit longer
    schema["units"] = {"XYZ": {"prefix": ["ABCDEFGHIJKL$"]}}
    got = _units(doc, schema, cand)
    assert got is not None
    assert got["headers"] == [{"form": "A" * 20 + "$", "allows": [], "cut": True}]


def _report_by_kind(idx: Any, pos: int, units: Any) -> Any:
    """The report as #362 made it first: from each kind of heading unit, not from the token."""
    from groundgate.text import heading_allows

    kinds = [kind for kind in idx.reach if idx.reaches(kind, pos)]
    limit = max((len(p) for pre, _ in units.values() for p in pre), default=0) + 8
    found: dict[str, Any] = {}
    for code, form in kinds:
        if code is None:
            cut = len(form) > limit
            shown = form[-limit:] if cut else form
            allows = tuple(sorted(heading_allows(None, form, units) or ()))
            found[shown] = (allows, cut or found.get(shown, ((), False))[1])
    headers = tuple((f, a, c) for f, (a, c) in sorted(found.items()))
    return headers, tuple(sorted({c for c, _ in kinds if c is not None}))


def test_evidence_units_report_reads_only_the_units_that_reach(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The report walks back from the token's line, as ``held`` does, so its cost does not grow
    with the heading units that do not reach the token. Its output is the same as from each kind
    on each digit of each vector document and of a document with many headers (#366)."""
    from groundgate.model import Schema
    from groundgate.text import HeadingIndex, HeadingUnit

    units = Schema.from_dict({"fields": {}}).units
    paths = sorted((Path(__file__).parent.parent / "conformance" / "vectors").glob("*.json"))
    docs = [json.loads(p.read_text(encoding="utf-8"))["document"] for p in paths]
    docs.append("Note $m.\nNote £m.\n\t$m\t€m\nA\t1\tUSD 2\nB\t3\t4\n\nIn euros\n\t5\n")
    for doc in docs:
        if not isinstance(doc, str):
            continue
        idx = HeadingIndex(doc)
        for pos, ch in enumerate(doc):
            if ch.isdigit():
                headers, statements, _ = idx.report(pos, units)
                assert (headers, statements) == _report_by_kind(idx, pos, units), (doc, pos)

    calls = [0]
    reaches = HeadingUnit.reaches

    def counted(self: HeadingUnit, pos: int) -> bool:
        calls[0] += 1
        return reaches(self, pos)

    monkeypatch.setattr(HeadingUnit, "reaches", counted)

    def cost(n: int) -> int:
        doc = "".join(f"Note {c}m.\n" for c in "$£€" * n) + "Other.\n\t$m\nRevenue\t5,200\n"
        idx = HeadingIndex(doc)
        calls[0] = 0
        idx.report(doc.index("5,200"), units)
        return calls[0]

    assert cost(10) == cost(10_000) == 2


@pytest.mark.parametrize("form", ["", " ", "\t\n", "\u00a0"])
def test_a_blank_unit_form_is_refused(form: str) -> None:
    """A blank prefix or suffix would match at every point, so the schema refuses it (SPEC §2.3,
    spec 0.11, #423)."""
    for forms in ({"prefix": [form]}, {"suffix": ["USD", form]}):
        schema = {"fields": {"usd": {"type": "number", "unit": "USD"}}, "units": {"USD": forms}}
        with pytest.raises(gg.PacketError, match="non-blank strings"):
            gg.admit("x", schema, [])


def test_a_marker_mention_stays_in_the_token_slot() -> None:
    """A marker word of two words can cross a tab, as "family\\tplan". That mention is not in
    the slot of the token, so the marker item fails, and the label cell keeps rule 1
    (SPEC §4.6, spec 0.12)."""
    text = "Deductible\t$400 person/$800 family\tplan\n"
    ded = {"type": "integer", "unit": "USD", "multiple": True, "aliases": ["Deductible"]}
    schema = {
        "fields": {
            "ded": {**ded, "markers": ["family plan"]},
            "ind": {**ded, "aliases": ["Individual"], "markers": ["person"]},
        }
    }
    cand = {
        "id": "c",
        "field": "ded",
        "value": 800,
        "unit": "USD",
        "evidence": [
            {"text": "$800"},
            {"role": "field", "text": "Deductible"},
            {"role": "marker", "text": "family\tplan"},
        ],
    }
    d = gg.admit(text, schema, [cand]).decisions[0]
    assert d.codes == ("FIELD_CITATION_INVALID",)
    assert [(p.role, p.passed) for p in d.parts] == [("field", False), ("marker", False)]


def test_a_column_item_reads_the_lines_between_once() -> None:
    """A column header far above the value stays linear: the lines between the header and the
    value are not copied or read again for each line (spec 0.12). Four times the rows take
    less than eight times as long."""
    schema = {"fields": {"typ": {"type": "number", "aliases": ["current"], "columns": ["Typ."]}}}
    cand = {
        "id": "c",
        "field": "typ",
        "value": 2,
        "evidence": [
            {"text": "2"},
            {"role": "field", "text": "current"},
            {"role": "column", "text": "Typ."},
        ],
    }

    def prepare(rows: int) -> Callable[[], None]:
        text = "Parameter\tTyp.\n" + "current\t1\n" * rows + "current\t2\n"

        def run() -> None:
            assert gg.admit(text, schema, [cand]).decisions[0].outcome == "admitted"

        return run

    assert_linear(prepare, 4000, 16000)


@pytest.mark.parametrize(
    "text",
    [
        "Parameter\tTyp.\n\fcurrent\t2\n",
        "Parameter\tTyp.\n\n\fcurrent\t2\n",
        "Parameter\tTyp.\n\fx\t1\ncurrent\t2\n",
        "Parameter\tTyp.\f\ncurrent\t2\n",
        "Parameter\tTyp. \f\ncurrent\t2\n",
    ],
)
def test_a_column_item_stops_at_a_page_break(text: str) -> None:
    """A page break between the header and the value stops the column item, also at the end of
    the header's line and at the start of the value's line (rule 3 of column items, SPEC §4.6,
    spec 0.12)."""
    schema = {"fields": {"x": {"type": "number", "aliases": ["current"], "columns": ["Typ."]}}}
    cand = {
        "id": "c",
        "field": "x",
        "value": 2,
        "evidence": [
            {"text": "2"},
            {"role": "field", "text": "current"},
            {"role": "column", "text": "Typ."},
        ],
    }
    d = gg.admit(text, schema, [cand]).decisions[0]
    assert "COLUMN_NOT_AT_VALUE" in d.codes
    assert ("column", False) in [(p.role, p.passed) for p in d.parts]


def test_the_boundary_rule_reads_each_marker_mention_once() -> None:
    """An answer cell with many marker mentions before the value stays linear: the boundary rule
    sweeps the mentions once (spec 0.12). Four times the mentions take less than eight times as
    long."""
    usd = {"type": "integer", "unit": "USD", "multiple": True}
    schema = {
        "fields": {
            "fam": {**usd, "aliases": ["Deductible"], "markers": ["family"]},
            "ind": {**usd, "aliases": ["Individual"], "markers": ["person"]},
        }
    }
    cand = {
        "id": "c",
        "field": "fam",
        "value": 2,
        "unit": "USD",
        "evidence": [
            {"text": "$2"},
            {"role": "field", "text": "Deductible"},
            {"role": "marker", "text": "family"},
        ],
    }

    def prepare(n: int) -> Callable[[], None]:
        text = "Deductible\t" + "$1/person/" * n + "$2 family\n"

        def run() -> None:
            assert gg.admit(text, schema, [cand]).decisions[0].outcome == "admitted"

        return run

    assert_linear(prepare, 1000, 4000)


def test_a_marker_item_reads_only_the_mentions_next_to_each_quote() -> None:
    """A quote that occurs many times in a cell with many marker mentions stays linear: each
    occurrence reads only the mentions next to it (spec 0.12). Four times the occurrences take
    less than eight times as long."""
    usd = {"type": "integer", "unit": "USD", "multiple": True}
    schema = {
        "fields": {
            "fam": {**usd, "aliases": ["Deductible"], "markers": ["family"]},
            "ind": {**usd, "aliases": ["Individual"], "markers": ["person"]},
        }
    }
    cand = {
        "id": "c",
        "field": "fam",
        "value": 1,
        "unit": "USD",
        "evidence": [
            {"text": "$1"},
            {"role": "field", "text": "Deductible"},
            {"role": "marker", "text": "family"},
        ],
    }

    def prepare(n: int) -> Callable[[], None]:
        text = "Deductible\tone two three four five " + "$1 family/person/" * n + "\n"

        def run() -> None:
            gg.admit(text, schema, [cand])

        return run

    assert_linear(prepare, 1000, 4000)


def test_the_boundary_rule_reads_an_answer_slot_once() -> None:
    """A value quote that occurs many times after many marker mentions stays linear: the boundary
    rule reads the runs of letters of the answer slot once for all occurrences (spec 0.12). Four
    times the occurrences take less than eight times as long."""
    usd = {"type": "integer", "unit": "USD", "multiple": True}
    schema = {"fields": {"f": {**usd, "aliases": ["Deductible"], "markers": ["family"]}}}
    cand = {
        "id": "c",
        "field": "f",
        "value": 1,
        "unit": "USD",
        "evidence": [
            {"text": "$1"},
            {"role": "field", "text": "Deductible"},
            {"role": "marker", "text": "family$1"},
        ],
    }

    def prepare(n: int) -> Callable[[], None]:
        text = "Deductible\t$0 bad/" + "family$1/" * n

        def run() -> None:
            assert "FIELD_CITATION_INVALID" in gg.admit(text, schema, [cand]).decisions[0].codes

        return run

    assert_linear(prepare, 1000, 4000)


_LIMIT = 1_000_000  # the most digits before the decimal point of a scaled value (#580)


@pytest.mark.parametrize(
    ("power", "doc", "unit", "scale", "under"),
    [  # under: the outcome of the scaled value just under the limit
        (12, "{} trillion USD", "USD", None, ("admitted", [], [])),
        (9, "${}bn", "USD", None, ("admitted", [], [])),
        (3, "(in thousands)\n\nCost\t{} USD\n", "USD", None,
         ("needs_verification", ["PART_MISSING"], ["scale"])),
        (6, "(in millions of Canadian dollars)\nCost\t{}\n", "CAD",
         "in millions of Canadian dollars", ("admitted", ["VALUE_DERIVED"], [])),
        (6, "$m\nRevenue\t{}\n", "USD", "$m",
         ("needs_verification", ["PART_MISSING", "VALUE_DERIVED"], ["unit"])),
    ],
)  # fmt: skip
def test_a_scale_past_the_digit_limit_gives_no_scaled_value(
    power: int, doc: str, unit: str, scale: str | None, under: tuple[str, list[str], list[str]]
) -> None:
    """A scale word, a scale suffix, a heading scale, a currency statement and a scale item."""

    def outcome(digits: int, value: str) -> tuple[str, list[str], list[str]]:
        n = "9" * digits
        ev = (
            {"text": doc.format(n)}
            if scale is None
            else [{"text": n}, {"role": "scale", "text": scale}]
        )
        schema = {"fields": {"cost": {"type": "number", "unit": unit}}}
        cand = {"id": "a", "field": "cost", "value": value.format(n), "unit": unit, "evidence": ev}
        d = gg.admit(doc.format(n), schema, [cand]).to_dict()["decisions"][0]
        return d["outcome"], d["codes"], d["missing"]

    digits = _LIMIT - power  # with the scale, exactly 1,000,000 digits
    scaled = "{}" + "0" * power
    assert outcome(digits, scaled) == under
    assert outcome(digits + 1, scaled) == ("rejected", ["VALUE_NOT_IN_EVIDENCE"], [])
    assert outcome(digits + 1, "{}") == outcome(
        digits, "{}"
    )  # the value as written does not change


def test_a_number_past_the_digit_limit_keeps_its_value_as_written() -> None:
    """#580: the limit is on a scaled value. A number of 1,000,001 digits is its own value."""
    n = "9" * 1_000_001
    assert _outcome(f"{n} USD", n) == ("admitted", [], [])
    assert _outcome(f"{n} USD", "-" + n) == ("needs_verification", ["PART_MISSING"], ["sign"])


SIGNED = {"extra_checks": ["signed_currency"]}


def _amount(
    text: str, policy: Any = None, value: str = "95", unit: str = "USD", **schema: Any
) -> gg.Receipt:
    at = len(text[: text.rindex("95")].encode())
    cand = {"id": "a", "field": "x", "value": value, "unit": unit,
            "evidence": [{"start": at, "end": at + 2}]}  # fmt: skip
    return gg.admit(
        text, {"fields": {"x": {"type": "number", "unit": unit}}, **schema}, [cand], policy
    )


@pytest.mark.parametrize(
    ("text", "negative"),
    [
        ("Due -$95", True),
        ("Due \u2212$ 95", True),
        ("Due -US$95", True),
        ("-$95", True),
        ("Due - $95", False),
        ("Due \u2013$95", False),  # an en dash is no minus (SPEC §4.1)
        ("Set A-$95", False),
        ("Due $95", False),
        ("Due\t($95)", True),
        ("($95)\tDue", True),
        ("Due\t ( $ 95 ) \t7", True),
        ("Due\t($95 million)", True),
        ("Due\t(95 USD)", True),
        ("Due\t($95) USD\r\n", True),
        ("Due ($95)", False),  # no tab on the line
        ("Due\tup ($95)", False),
        ("Due\t($95) paid", False),
        ("Due\t($95", False),
        ("Due\t(\t$95)", False),
        ("Due\t($95\tmillion)", False),  # the brackets are in two slots
        ("Due\t($95\nmillion)", False),
        ("Due\t(95 US\tdollars)", False),
        ("a\tb\n($95)\nc", False),
    ],
)
def test_signed_currency(text: str, negative: bool) -> None:
    """The extra check of SPEC §3.3 (#912), and the count of the values that it would flag."""
    value = "95000000" if "million" in text else "95"
    plain, checked = _amount(text, value=value), _amount(text, SIGNED, value)
    assert plain.decisions[0].outcome == "admitted"
    assert plain.unset_checks == ((("signed_currency", 1),) if negative else ())
    assert (checked.decisions[0].codes == ("SIGN_DROPPED",)) is negative
    assert checked.unset_checks == ()
    assert "unset_checks" not in plain.to_dict()


def test_signed_currency_reads_a_currency_name_and_the_units_of_the_schema() -> None:
    units = {"units": {"AUD": {"prefix": ["A$"], "suffix": []}}}
    assert _amount("Due -A$95", SIGNED, unit="AUD", **units).decisions[0].codes == ("SIGN_DROPPED",)
    assert _amount("Due\t(95 Swiss francs)", SIGNED, unit="CHF").decisions[0].codes == (
        "SIGN_DROPPED",
    )
    metres = {"units": {"m": {"prefix": ["m"], "suffix": []}}}
    assert _amount("Due -m 95", SIGNED, unit="m", **metres).decisions[0].outcome == "admitted"


def test_a_policy_without_extra_checks_keeps_its_digest() -> None:
    """A packet of 1.0 keeps its receipt (SPEC §2.4, §5)."""
    assert "extra_checks" not in gg.Policy().to_dict()
    receipts = [_amount("Due $95", p) for p in (None, {}, {"extra_checks": []})]
    assert len({r.receipt_sha256 for r in receipts}) == 1
    assert _amount("Due $95", SIGNED).policy_sha256 != receipts[0].policy_sha256


def test_admit_says_which_check_is_not_set(tmp_path: Path, capsys: Any) -> None:
    doc = _write(tmp_path, "doc.txt", "Due -$95")
    schema = _write(tmp_path, "s.json", {"fields": {"x": {"type": "number", "unit": "USD"}}})
    cand = {"id": "a", "field": "x", "value": 95, "unit": "USD", "evidence": {"text": "$95"}}
    cands = _write(tmp_path, "c.json", [cand])
    assert main(["admit", doc, schema, cands]) == 0
    out, err = capsys.readouterr()
    assert json.loads(out)["summary"]["admitted"] == 1
    assert err.startswith("groundgate: 1 admitted value would go to review with")
    policy = _write(tmp_path, "p.json", SIGNED)
    assert main(["admit", doc, schema, cands, "--policy", policy]) == 0
    out, err = capsys.readouterr()
    assert (json.loads(out)["summary"]["admitted"], err) == (0, "")


def _beside(text: str, doubt: str, n: int = 0, **cand: Any) -> gg.Receipt:
    """Admit the number 95 of the text with a doubt on the n-th ``doubt``, and no extra check."""
    at = [m.start() for m in re.finditer(re.escape(doubt), text)][n]
    a = len(text[:at].encode())
    spans = [{"start": a, "end": a + len(doubt.encode()), "confidence": 0.2}]
    field = {"type": "number", "unit": "USD", **cand.pop("spec", {})}
    v = len(text[: text.index("95")].encode())
    c = {"id": "a", "field": "x", "value": "95", "unit": "USD",
         "evidence": [{"start": v, "end": v + 2}], **cand}  # fmt: skip
    return gg.admit(text, {"fields": {"x": field}}, [c], None, doubt=spans)


KEYS = {"spec": {"keys": ["2025", "2024"]}, "key": "2025"}


@pytest.mark.parametrize(
    ("text", "doubt", "n", "cand", "read"),
    [
        ("Due US$95", "US", 0, {}, True),  # the longest prefix
        ("Due $95 USD", "USD", 0, {}, False),  # the sign before the number decides
        ("Due ($95)", "(", 0, {}, False),  # the brackets do not make the value 95
        ("Due ($95)", "(", 0, {"value": "-95"}, True),
        ("Due ($95)", ")", 0, {"value": "-95"}, True),
        ("from $95 to $99", "to", 0, {"spec": {"comparator": "range"}}, True),
        ("from $90 to $95", "to", 0, {"spec": {"comparator": "range"}}, True),
        ("between $90 and $95", "between", 0, {"spec": {"comparator": "range"}}, True),
        ("between about 90 and 95 USD", "between", 0, {"spec": {"comparator": "range"}}, True),
        ("$95 or more", "more", 0, {"spec": {"comparator": "ge"}}, True),
        ("$95 in 2025", "2025", 0, KEYS, True),
        ("Year 2025. Due $95", "2025", 0, KEYS, True),  # the nearest mention before it
        ("$95 in 2025, and $99 in 2024", "and", 0, KEYS, False),
    ],
)
def test_doubt_beside_value(text: str, doubt: str, n: int, cand: Any, read: bool) -> None:
    """The texts that the gate reads for a value, and no other (SPEC §3.3, #911)."""
    receipt = _beside(text, doubt, n, **cand)
    assert receipt.decisions[0].outcome == "admitted"
    assert receipt.unset_checks == ((("doubt_beside_value", 1),) if read else ())


def _headed(heading: str, unit: str = "%", cell: str = "95", **schema: Any) -> str:
    """The outcome of a value under a column heading that its unit item cites (#920)."""
    text = f"Item\t{heading}\nGadget\t{cell}\n"
    v = text.rindex("95")
    at = [len(text[:i].encode()) for i in (5, 5 + len(heading), v, v + 2)]
    items = [{"start": at[2], "end": at[3]}, {"role": "field", "text": "Gadget"},
             {"role": "unit", "start": at[0], "end": at[1]}]  # fmt: skip
    field = {"type": "number", "unit": unit, "aliases": ["Gadget"], "unit_heading": True}
    cand = {"field": "x", "value": "95", "unit": unit, "evidence": items}
    return gg.admit(text, {"fields": {"x": field}, **schema}, [cand]).decisions[0].outcome


@pytest.mark.parametrize(
    ("heading", "unit", "outcome"),
    [
        (" PERCENT ", "%", "admitted"),
        ("2025 ( % )", "%", "admitted"),
        ("Change in percent (%)", "%", "admitted"),  # the same unit two times
        ("US$", "USD", "admitted"),
        ("Dollars", "USD", "admitted"),
        ("Usd", "USD", "needs_verification"),  # a short form keeps its letter case
        ("Price per mg ($)", "USD", "needs_verification"),
        ("Dose (mg/kg)", "mg", "needs_verification"),
        ("Rate (%) (net)", "%", "needs_verification"),
        ("Rate ((%))", "%", "needs_verification"),
        ("(%) Rate", "%", "needs_verification"),
        ("Rate )%(", "%", "needs_verification"),
        ("()", "%", "needs_verification"),
    ],
)
def test_heading_cell(heading: str, unit: str, outcome: str) -> None:
    """Which headings are clear (SPEC §4.6, the heading cell, #920)."""
    assert _headed(heading, unit) == outcome


def test_heading_cell_reads_the_units_of_the_schema_and_only_a_lone_number() -> None:
    units = {"units": {"pt": {"prefix": [], "suffix": ["points"]}}}
    assert _headed("Points", "pt", **units) == "admitted"
    assert _headed("Change in points (%)", **units) == "needs_verification"
    assert _headed("Change in points (%)") == "admitted"
    assert _headed("Rate (%)", cell="(95)") == "needs_verification"
    assert _headed("Rate (%)", cell="about 95") == "needs_verification"


@pytest.mark.parametrize(
    ("cell", "own", "others", "foreign"),
    [
        ("C$5", ["$"], ["C$"], True),  # the $ of C$ covers only a part of it
        ("US$ 5", ["US$"], ["$"], False),  # the $ lies within US$
        ("5 %", ["$"], ["%"], True),
        ("5", ["$"], ["%"], False),
        ("", ["$"], ["%"], False),
    ],
)
def test_foreign_heading_form(cell: str, own: list[str], others: list[str], foreign: bool) -> None:
    """A form of another unit that lies within no form of the field's unit (#935)."""
    from groundgate.text import foreign_heading_form

    assert foreign_heading_form(cell, 0, len(cell), own, others) is foreign


def test_foreign_heading_form_keeps_no_list_of_the_overlaps() -> None:
    """A long cell of forms that overlap needs no memory for each span (#936 review)."""
    import tracemalloc

    from groundgate.text import foreign_heading_form

    cell = "US$" * 300_000
    tracemalloc.start()
    try:
        assert not foreign_heading_form(cell, 0, len(cell), ["US$"], ["$"])
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 2**20  # a list of 300,000 spans takes about 30 MB


def test_heading_unit_between_scans_each_line_once() -> None:
    """With a table that repeats on each page, the extra check reads each line of a page once:
    the scan stops at the reach of the slot, not at the end of the text (#936 review)."""
    import sys

    module = sys.modules["groundgate.admit"]
    real = module.foreign_heading_form
    calls = 0

    def counting(*args: Any) -> bool:
        nonlocal calls
        calls += 1
        return real(*args)  # type: ignore[no-any-return]

    def run(n: int) -> int:
        nonlocal calls
        calls = 0
        page = "Item\tRate (%)\nSouth\t0.7\nLongerLabel\t0.6\n"
        text = "\f".join([page] * n)
        cands = []
        for k in range(n):
            v = text.index("0.7", k * (len(page) + 1))
            h = text.index("Rate (%)", k * (len(page) + 1))
            items = [{"start": v, "end": v + 3}, {"role": "field", "text": "South"},
                     {"role": "unit", "start": h, "end": h + 8}]  # fmt: skip
            cands.append(
                {"id": f"c{k}", "field": "x", "value": "0.7", "unit": "%", "evidence": items}
            )
        field = {"type": "number", "unit": "%", "aliases": ["South"], "multiple": True,
                 "unit_heading": True, "unit_heading_page_start": True}  # fmt: skip
        policy = {"extra_checks": ["heading_unit_between"]}
        r = gg.admit(text, {"fields": {"x": field}}, cands, policy)
        assert {d.outcome for d in r.decisions} == {"admitted"}
        return calls

    module.foreign_heading_form = counting
    try:
        small, large = run(20), run(80)
    finally:
        module.foreign_heading_form = real
    assert large < 5 * small  # a scan to the end of the text takes 16 times


def test_unit_heading_false_keeps_the_digest_of_the_schema() -> None:
    """A packet of 1.0 keeps its receipt (SPEC §2.3, §5)."""
    spec = {"type": "number", "unit": "%"}
    off = gg.Schema.from_dict({"fields": {"x": {**spec, "unit_heading": False}}})
    assert off.to_dict() == gg.Schema.from_dict({"fields": {"x": spec}}).to_dict()
    for bad in (
        {"type": "passage", "unit_heading": False},
        {"type": "string", "unit_heading": True},
    ):
        with pytest.raises(gg.PacketError):
            gg.Schema.from_dict({"fields": {"x": bad}})


def test_a_whole_number_with_a_fraction_is_not_an_integer() -> None:
    """1.0 has the digest of 1, but not its decision (SPEC §2.5 and §6, #954)."""
    schema = {"fields": {"n": {"type": "integer"}}}
    given = {"id": 1.0, "field": "n", "value": 1.0, "evidence": {"text": "1"}}
    receipt = gg.admit("1", schema, [given])
    decision = receipt.decisions[0]
    assert (decision.codes, decision.candidate_id) == (("CANDIDATE_INVALID",), None)
    canonical = [json.loads(gg.canonical.jcs(given))]
    assert gg.digest("candidate", canonical[0]) == gg.digest("candidate", given)
    assert gg.verify(receipt.to_dict(), "1", schema, [given]).ok
    assert not gg.verify(receipt.to_dict(), "1", schema, canonical).ok
    assert gg.admit("1", schema, canonical).decisions[0].candidate_id == 1


@pytest.mark.parametrize(
    ("text", "quote", "outcome"),
    [
        ("Room\tNone\t5", "None", "admitted"),
        ("Room\tNone", "\tNone", "admitted"),
        ("Nonetheless open", "None", "rejected"),
        ("None2", "None", "rejected"),
        ("None of the rooms", "None of", "rejected"),
    ],
)
def test_a_printed_null_word_is_a_whole_word(text: str, quote: str, outcome: str) -> None:
    schema = {"fields": {"x": {"type": "string", "printed_null_words": True}}}
    start = text.index(quote)
    item = {"start": start, "end": start + len(quote), "text": quote}
    (d,) = gg.admit(text, schema, [{"field": "x", "value": "None", "evidence": item}]).decisions
    assert (d.outcome, d.codes) == (
        outcome,
        () if outcome == "admitted" else ("NULL_STRING_LITERAL",),
    )


def test_a_printed_null_word_in_a_reference_and_in_a_record() -> None:
    word = {"type": "string", "printed_null_words": True}
    item = {"source": "reference", "ref": "r", "text": "None"}
    cand = {"field": "x", "value": "None", "evidence": item}
    refs = [{"id": "r", "text": "Item\tNone"}]
    (d,) = gg.admit("A", {"fields": {"x": word}}, [cand], references=refs).decisions
    assert d.outcome == "admitted"
    schema = {"fields": {"rows": {"type": "record", "members": {"guest": word}}}}
    cand = {"field": "rows.guest", "record": "1", "value": "None", "evidence": {"text": "None"}}
    receipt = gg.admit("Desk\tNone", schema, [cand]).to_dict()
    assert receipt["decisions"][0]["outcome"] == "admitted"
    assert receipt["records"][0]["members"] == {"guest": "None"}
