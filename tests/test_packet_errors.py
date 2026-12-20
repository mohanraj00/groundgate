"""A packet gets a receipt or a PacketError, not another error (#955)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import groundgate as gg
from groundgate.canonical import jcs
from groundgate.cli import main

SCHEMA = {"fields": {"n": {"type": "integer"}}}
CAND = {"id": "a", "field": "n", "value": 7, "evidence": {"text": "7"}}


def nested(depth: int, obj: bool = False) -> Any:
    out: Any = 0
    for _ in range(depth):
        out = {"a": out} if obj else [out]
    return out


@pytest.mark.parametrize("obj", [False, True])
@pytest.mark.parametrize("policy", [None, {"unicode": "13.0"}])
def test_depth_limit_of_a_candidate(obj: bool, policy: Any) -> None:
    receipt = gg.admit("7", SCHEMA, [{**CAND, "x": nested(498, obj)}], policy)
    assert receipt.decisions[0].outcome == "admitted"
    with pytest.raises(gg.PacketError, match=r"^candidates: nested deeper than 500"):
        gg.admit("7", SCHEMA, [{**CAND, "x": nested(499, obj)}], policy)


@pytest.mark.parametrize(
    "member",
    ["references", "judgments", "doubt", "pin", "completeness", "outline", "places",
     "document_id", "policy", "packs", "profile"],
)  # fmt: skip
def test_each_input_that_is_too_deep_is_a_packet_error(member: str) -> None:
    deep = nested(100_000)
    schema = None if member == "profile" else SCHEMA
    with pytest.raises(gg.PacketError):
        gg.admit("7", schema, [CAND], **{member: {"schema": deep} if schema is None else deep})


def test_a_schema_that_is_too_deep_is_a_packet_error() -> None:
    with pytest.raises(gg.PacketError, match=r"^schema: nested deeper"):
        gg.admit("7", {"fields": {"n": {"type": "integer", "aliases": nested(100_000)}}}, [CAND])


def test_a_list_that_holds_itself_is_a_packet_error() -> None:
    loop: list[Any] = []
    loop.append(loop)
    with pytest.raises(gg.PacketError, match="nested deeper"):
        gg.admit("7", SCHEMA, [{**CAND, "x": loop}])


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (float("nan"), r"candidates\[0\]\.x\[1\]: NaN and infinities are not permitted"),
        (float("-inf"), r"candidates\[0\]\.x\[1\]: NaN and infinities are not permitted"),
        (2**53, r"candidates\[0\]\.x\[1\]: integer is outside"),
        ({1: 2}, r"candidates\[0\]\.x\[1\]: the name of a member must be a string"),
        (b"7", r"candidates\[0\]\.x\[1\]: a value of type bytes is not JSON data"),
    ],
)
def test_a_value_with_no_canonical_form_is_named(value: Any, message: str) -> None:
    with pytest.raises(gg.PacketError, match=f"^{message}"):
        gg.admit("7", SCHEMA, [{**CAND, "x": [0, value]}])


def test_a_lone_surrogate_in_the_document_does_not_stop_a_passage_field() -> None:
    cand = {"id": "a", "field": "p", "value": "x", "evidence": {"text": "x"}}
    receipt = gg.admit("a\udfffb x", {"fields": {"p": {"type": "passage"}}}, [cand])
    assert receipt.decisions[0].codes == ("PASSAGE_NOT_AT_HEADING",)


def test_canonical_json_does_not_use_the_stack() -> None:
    assert jcs(nested(512)) == "[" * 512 + "0" + "]" * 512
    for depth in (513, 100_000):
        with pytest.raises(ValueError, match="nested deeper than 512"):
            jcs(nested(depth))
    value = {"b": [1, {"é": None}, []], "a": {}, "c": (True, "x", 1.5)}
    assert jcs(value) == '{"a":{},"b":[1,{"é":null},[]],"c":[true,"x",1.5]}'


def test_the_cli_reports_json_that_is_too_deep(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = [tmp_path / name for name in ("d.txt", "s.json", "c.json")]
    for path, text in zip(
        paths, ("7", json.dumps(SCHEMA), "[" * 200_000 + "]" * 200_000), strict=True
    ):
        path.write_text(text, encoding="utf-8")
    assert main(["admit", *map(str, paths)]) == 2
    assert "c.json: the JSON is nested too deep" in capsys.readouterr().err
