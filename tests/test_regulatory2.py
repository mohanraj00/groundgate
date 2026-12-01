"""A second set folder of the regulatory family (#750), on synthetic data only."""

from __future__ import annotations

import hashlib
import importlib
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from bench.regulatory import passes, proposers, run, slots, sources
    from bench.regulatory.test_run import REQUESTS, SCHEMA, TEXT, TRANSPORT, XML, Client, pretty

ROOT = Path(__file__).parent.parent
HERE = ROOT / "bench" / "regulatory2"


@pytest.fixture(scope="module", autouse=True)
def _bench() -> Iterator[None]:
    """Import the bench modules for this file only. Other tests check that no ``bench``
    module is loaded, so the teardown removes them again."""
    path, loaded = list(sys.path), set(sys.modules)
    sys.path.insert(0, str(ROOT))
    names = {m: f"bench.regulatory.{m}" for m in ("passes", "proposers", "run", "slots", "sources")}
    g = globals()
    for name, module in names.items():
        g[name] = importlib.import_module(module)
    test_run = importlib.import_module("bench.regulatory.test_run")
    for name in ("REQUESTS", "SCHEMA", "TEXT", "TRANSPORT", "XML", "Client", "pretty"):
        g[name] = getattr(test_run, name)
    yield
    sys.path[:] = path
    for m in set(sys.modules) - loaded:
        if m == "bench" or m.startswith("bench."):
            del sys.modules[m]


def part_xml(part: int, word: str = "rate") -> bytes:
    return (
        f'<?xml version="1.0"?><DIV5 N="{part}" TYPE="PART" hierarchy_metadata='
        f'"{{&amp;quot;citation&amp;quot;:&amp;quot;9 CFR Part {part}&amp;quot;}}">'
        f'<HEAD>PART {part}—FEES</HEAD><DIV8 N="{part}.1" TYPE="SECTION">'
        f"<HEAD>§ {part}.1 Fees.</HEAD><P>The fee of the section and the {word} for each "
        "hour to the Agency.</P></DIV8></DIV5>"
    ).encode()


def members(approved: str | None, parts: tuple[int, ...] = (391, 392)) -> dict[str, Any]:
    return {
        "format": "regulatory-members/1",
        "point_in_time": "2026-11-24",
        "calibration_set": "bench/regulatory",
        "splits": {"heldout": len(parts)},
        "download_approved": approved,
        "notice_review": None,
        "members": [{"title": 9, "part": p, "heading_words": "FEES", "sections": 1} for p in parts],
    }


def source_set(tmp_path: Path, approved: str | None) -> tuple[Path, Path]:
    here, out = tmp_path / "set", tmp_path / "out"
    here.mkdir()
    out.mkdir()
    (here / "members.json").write_text(json.dumps(members(approved)))
    for p in (391, 392):
        (out / f"cfr-9-{p}.xml").write_bytes(part_xml(p))
    return here, out


def test_the_committed_member_list_is_new_and_has_its_source_checks() -> None:
    body = json.loads((HERE / "members.json").read_text())
    config = sources.set_config(HERE)
    assert config.from_file and config.calibration == 0
    assert config.download_approved == "2026-11-27" and config.notice_review
    assert len(config.members) == body["splits"]["heldout"] == 14
    first = {sources.member_id(t, p) for t, p, _, _ in sources.MEMBERS}
    second = {sources.member_id(t, p) for t, p, _, _ in config.members}
    spares = {sources.member_id(m["title"], m["part"]) for m in body["spares"]}
    assert not first & second and not first & spares and not second & spares
    manifest = json.loads((HERE / "manifest.json").read_text())
    docs = manifest["documents"]
    assert manifest["selection_complete"] is True
    assert [d["id"] for d in docs] == [sources.member_id(t, p) for t, p, _, _ in config.members]
    assert {(d["selection_status"], d["split"]) for d in docs} == {("frozen_member", "heldout")}
    seed = sources.split_seed([d["source_sha256"] for d in docs])
    assert manifest["split_rule"]["seed"] == seed
    checks = json.loads((HERE / "source_checks.json").read_text())["documents"]
    assert [c["id"] for c in checks] == [d["id"] for d in docs]
    assert all(not c["problems"] and c["notice"]["review"] == body["notice_review"] for c in checks)
    # the labels are sealed (#750): the manifest pins the file, with one label for each slot
    raw = (HERE / "labels.json").read_bytes()
    pin = manifest["labels"]
    assert pin["file"] == "labels.json"
    assert pin["sha256"] == "sha256:" + hashlib.sha256(raw).hexdigest()
    labels = json.loads(raw)["labels"]
    slot_ids = [s["slot"] for s in json.loads((HERE / "slots.json").read_text())["slots"]]
    assert [x["slot"] for x in labels] == slot_ids
    assert pin["agree"] + pin["owner"] == len(labels)


def test_the_committed_slots_follow_the_draw_rule_and_the_manifest_pins_them() -> None:
    raw = (HERE / "slots.json").read_bytes()
    body = json.loads(raw)
    manifest = json.loads((HERE / "manifest.json").read_text())
    assert manifest["slots"] == {
        "file": "slots.json", "count": len(body["slots"]), "calibration": 0,
        "heldout": len(body["slots"]), "sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
    }  # fmt: skip
    assert body["seed"] == manifest["split_rule"]["seed"] and body["schema"] == slots.SCHEMA
    rows = body["slots"]
    assert [s["slot"] for s in rows] == [f"r{n:03d}" for n in range(1, len(rows) + 1)]
    ids = [d["id"] for d in manifest["documents"]]
    assert [s["id"] for s in rows] == sorted((s["id"] for s in rows), key=ids.index)
    for d in ids:
        got = Counter(s["field"] for s in rows if s["id"] == d)
        assert all(got[f] <= k for f, (_, k) in slots.FIELDS.items()), d
    assert {s["split"] for s in rows} == {"heldout"}
    assert all(s["request_text"] == slots.request_text(s) for s in rows)


def test_sources_refuse_a_set_without_the_download_approval(tmp_path: Path) -> None:
    here, out = source_set(tmp_path, None)
    with pytest.raises(SystemExit):
        sources.main(["--set", str(here), "--out", str(out)])
    assert not (here / "manifest.json").exists()


def test_sources_pin_a_set_with_only_heldout_parts(tmp_path: Path) -> None:
    here, out = source_set(tmp_path, "2026-11-28")
    assert sources.main(["--set", str(here), "--out", str(out)]) == 0
    manifest = json.loads((here / "manifest.json").read_text())
    docs = manifest["documents"]
    assert [d["split"] for d in docs] == ["heldout", "heldout"]
    assert {d["point_in_time"] for d in docs} == {"2026-11-24"}
    assert {d["download_approved"] for d in docs} == {"2026-11-28"}
    assert docs[0]["source"].endswith("/full/2026-11-24/title-9.xml?part=391")
    assert manifest["selection_complete"] is True
    assert manifest["split_rule"]["rule"].startswith("all members are heldout")
    seed = sources.split_seed([d["source_sha256"] for d in docs])
    assert manifest["split_rule"]["seed"] == seed
    checks = json.loads((here / "source_checks.json").read_text())
    assert checks["date"] == "2026-11-24"
    # A member that fails its check is on hold, and the selection is not complete.
    (out / "cfr-9-392.xml").write_bytes(part_xml(393))
    assert sources.main(["--set", str(here), "--out", str(out), "--repin"]) == 0
    manifest = json.loads((here / "manifest.json").read_text())
    assert manifest["selection_complete"] is False
    assert manifest["documents"][1]["selection_status"] == "on_hold"


@pytest.mark.parametrize(
    "change",
    [{"splits": {"heldout": 3}}, {"format": "other"}, {"members": [{"title": 9}]}],
)
def test_sources_refuse_a_member_list_that_is_not_valid(tmp_path: Path, change: Any) -> None:
    here, out = source_set(tmp_path, "2026-11-28")
    (here / "members.json").write_text(json.dumps(members("2026-11-28") | change))
    with pytest.raises(SystemExit):
        sources.main(["--set", str(here), "--out", str(out)])


def test_slots_write_their_pin_and_stay_frozen_after_the_seal(tmp_path: Path) -> None:
    here, out = source_set(tmp_path, "2026-11-28")
    assert sources.main(["--set", str(here), "--out", str(out)]) == 0
    with pytest.raises(SystemExit):  # the notice review comes first
        slots.main(["--set", str(here), "--sources", str(out)])
    body = members("2026-11-28") | {"notice_review": "No notice of the publisher."}
    (here / "members.json").write_text(json.dumps(body))
    assert slots.main(["--set", str(here), "--sources", str(out)]) == 0
    raw = (here / "slots.json").read_bytes()
    pin = json.loads((here / "manifest.json").read_text())["slots"]
    assert pin["sha256"] == run.digest(raw)
    assert pin["count"] == pin["heldout"] == len(json.loads(raw)["slots"]) > 0
    assert pin["calibration"] == 0
    manifest = json.loads((here / "manifest.json").read_text())
    (here / "manifest.json").write_text(json.dumps(manifest | {"labels": {}}))
    with pytest.raises(SystemExit):
        slots.main(["--set", str(here), "--sources", str(out)])


def test_seal_writes_into_the_set_and_refuses_a_second_seal(tmp_path: Path) -> None:
    here, work = tmp_path / "set", tmp_path / "work"
    here.mkdir()
    work.mkdir()
    (here / "members.json").write_text(json.dumps(members(None)))
    slot = {"slot": "r001", "id": "cfr-9-391", "split": "heldout", "field": "section_text"}
    (here / "slots.json").write_text(json.dumps({"slots": [slot | {"kind": "passage"}]}))
    (here / "manifest.json").write_text(json.dumps({"documents": []}))
    answer = {"status": "value", "value": "The fee."}
    rows = [{"slot": "r001", "state": "agree", "a": answer}]
    (work / "compare.json").write_text(json.dumps(rows))
    args = ["seal", "--set", str(here), "--work", str(work)]
    assert passes.main(args) == 0
    labels = json.loads((here / "labels.json").read_text())["labels"]
    assert labels == [slot | {"status": "value", "value": "The fee.", "unit": None,
                              "decided_by": "agree"}]  # fmt: skip
    sealed = (here / "manifest.json").read_bytes()
    assert passes.main(args) == 1
    assert (here / "manifest.json").read_bytes() == sealed


def write_set(directory: Path, sources_dir: Path, parts: dict[str, str]) -> None:
    """A sealed synthetic set: one entry of ``parts`` for each part id and its split."""
    directory.mkdir()
    docs, slot_rows, labels = [], [], []
    for name, side in parts.items():
        docs.append({
            "id": name, "citation": "Part 1", "split": side, "selection_status": "frozen_member",
            "source_bytes": len(XML), "source_sha256": run.digest(XML),
            "text_sha256": run.digest(TEXT),
        })  # fmt: skip
        (sources_dir / f"{name}.xml").write_bytes(XML)
        (sources_dir / f"{name}.txt").write_bytes(TEXT)
        for field, section, request, gold, unit in REQUESTS:
            keys = {"slot": f"r{len(slot_rows) + 1:03}", "id": name, "field": field, "split": side}
            slot_rows.append(keys | {
                "kind": SCHEMA[field]["type"], "request": {"section": section} | request,
                "request_text": f"The {field} of {section}",
            })  # fmt: skip
            labels.append(keys | {"status": "value", "value": gold, "unit": unit})
    slot_body = pretty({"format": "regulatory-slots/1", "seed": "seed", "schema": SCHEMA,
                        "slots": slot_rows})  # fmt: skip
    (directory / "slots.json").write_bytes(slot_body)
    label_body = pretty({"format": "regulatory-labels/1", "labels": labels})
    (directory / "labels.json").write_bytes(label_body)
    ranges = []
    for row in labels:
        if row["split"] == "calibration":
            block = b"\n".join(b"  " + line for line in pretty(row).splitlines())
            start = label_body.index(block)
            ranges.append((start, start + len(block)))
    count = {s: sum(r["split"] == s for r in slot_rows) for s in ("calibration", "heldout")}
    manifest = {
        "selection_complete": True, "split_rule": {"seed": "seed"}, "documents": docs,
        "slots": {"sha256": run.digest(slot_body), "count": len(slot_rows)} | count,
        "labels": {"file": "labels.json", "sha256": run.digest(label_body),
                   "sealed": "2026-11-28", "calibration_ranges": ranges,
                   "calibration_sha256": run.digest(b",".join(label_body[a:b] for a, b in ranges))},
    }  # fmt: skip
    (directory / "manifest.json").write_bytes(pretty(manifest))


@pytest.fixture
def two_sets(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    first, second = tmp_path / "first", tmp_path / "second"
    source_dir, cache = tmp_path / "sources", tmp_path / "cache"
    source_dir.mkdir()
    write_set(first, source_dir, {
        f"cfr-1-{i}": "calibration" if i % 3 == 1 else "heldout" for i in range(1, 15)
    })  # fmt: skip
    write_set(second, source_dir, {f"cfr-2-{i}": "heldout" for i in range(1, 5)})
    (second / "members.json").write_text(json.dumps({
        "format": "regulatory-members/1", "splits": {"heldout": 4},
        "calibration_set": str(first), "report_intro": "This is the second split.",
    }))  # fmt: skip
    return first, second, source_dir, cache


def test_a_heldout_set_calibrates_on_its_calibration_set(two_sets: Any) -> None:
    first, second, source_dir, cache = two_sets
    before = {f: (first / f).read_bytes() for f in ("manifest.json", "slots.json", "labels.json")}
    calibration = Client()
    run.Benchmark(second, source_dir, cache).calibrate(TRANSPORT, calibration)
    assert len(calibration.prompts) == 5
    run.Benchmark(second, source_dir, cache).freeze("2026-11-28")
    assert {f: (first / f).read_bytes() for f in before} == before
    bench = run.Benchmark(second, source_dir, cache)
    assert bench.manifest["freeze"]["profile_sha256"] == run.profile_digest(
        bench.manifest["freeze"]["profile"]
    )
    heldout = Client()
    bench.heldout(TRANSPORT, heldout)
    assert len(heldout.prompts) == 4
    result = json.loads((second / "results.json").read_text())
    assert result["total"]["admitted_right"] == 20
    other = run.Benchmark(first, source_dir, cache)
    assert result["run"]["calibration_set"] == {
        "set_sha256": other.unfrozen,
        "slots_sha256": run.digest(other.slots_raw),
        "labels_sha256": other.manifest["labels"]["sha256"],
    }
    report = (second / "RESULTS.md").read_text()
    assert "This is the second split." in report and "#686" not in report
    assert {f: (first / f).read_bytes() for f in before} == before


def test_a_change_to_the_calibration_set_after_the_freeze_stops_the_heldout_run(
    two_sets: Any,
) -> None:
    first, second, source_dir, cache = two_sets
    run.Benchmark(second, source_dir, cache).calibrate(TRANSPORT, Client())
    run.Benchmark(second, source_dir, cache).freeze("2026-11-28")
    frozen = json.loads((second / "manifest.json").read_text())["freeze"]
    assert (
        frozen["calibration_set"] == run.Benchmark(second, source_dir, cache).calibration_identity()
    )
    manifest = json.loads((first / "manifest.json").read_text())
    (first / "manifest.json").write_bytes(pretty(manifest | {"note": "changed"}))
    heldout = Client()
    with pytest.raises(ValueError, match="calibration set differs from the freeze"):
        run.Benchmark(second, source_dir, cache).heldout(TRANSPORT, heldout)
    assert heldout.prompts == []
    assert not (second / "results.json").exists()


def test_a_change_to_the_calibration_set_stops_the_run(two_sets: Any) -> None:
    first, second, source_dir, cache = two_sets
    bench = run.Benchmark(second, source_dir, cache)
    manifest = json.loads((first / "manifest.json").read_text())
    (first / "manifest.json").write_bytes(pretty(manifest | {"note": "changed"}))
    with pytest.raises(ValueError, match="run inputs changed"):
        bench.check_inputs()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"splits": {"heldout": 4, "calibration": 1}}, "only held-out parts"),
        ({"splits": {"heldout": "4"}}, "not valid"),
        ({"calibration_set": None}, "needs calibration parts"),
        ({"calibration_set": "same"}, "only held-out parts"),
        ({"format": "other"}, "not valid"),
    ],
)
def test_the_run_refuses_a_member_list_that_is_not_valid(
    two_sets: Any, change: dict[str, Any], message: str
) -> None:
    _, second, source_dir, cache = two_sets
    body = json.loads((second / "members.json").read_text()) | change
    if body.get("calibration_set") == "same":
        body["calibration_set"] = str(second)
    (second / "members.json").write_text(json.dumps(body))
    with pytest.raises(ValueError, match=message):
        run.Benchmark(second, source_dir, cache)


def test_the_run_refuses_a_part_in_both_sets(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    write_set(first, source_dir, {f"cfr-1-{i}": "calibration" if i % 3 == 1 else "heldout"
                                  for i in range(1, 15)})  # fmt: skip
    write_set(second, source_dir, {"cfr-1-2": "heldout"})
    (second / "members.json").write_text(json.dumps({
        "format": "regulatory-members/1", "splits": {"heldout": 1},
        "calibration_set": str(first),
    }))  # fmt: skip
    with pytest.raises(ValueError, match="in its calibration set"):
        run.Benchmark(second, source_dir, tmp_path / "cache")


def test_proposers_split_each_admitted_value_by_its_proposers(
    two_sets: Any, tmp_path: Path
) -> None:
    _, second, source_dir, cache = two_sets
    run.Benchmark(second, source_dir, cache).calibrate(TRANSPORT, Client())
    out = tmp_path / "calibration"
    args = ["--set", str(second), "--sources", str(source_dir), "--cache", str(cache)]
    proposers.main([*args, "--split", "calibration", "--out", str(out)])
    body = json.loads((out / "proposers.json").read_text())
    groups = body["groups"]
    # The table cells have a model and a structure candidate, and both admit each cell.
    assert set(groups) == {"agreement", "unnamed"}
    assert groups["agreement"]["total"]["admitted_right"] == 5
    assert set(groups["agreement"]["kinds"]) == {"record"}
    assert groups["unnamed"]["total"]["admitted_right"] == 20
    assert all(g["total"]["escapes"] == 0 for g in groups.values())
    assert "| agreement | total | 5 | 0 |" in (out / "PROPOSERS.md").read_text()
    run.Benchmark(second, source_dir, cache).freeze("2026-11-28")
    run.Benchmark(second, source_dir, cache).heldout(TRANSPORT, Client())
    held = proposers.replay(second, source_dir, cache, "heldout")
    assert held["groups"]["agreement"]["total"]["admitted"] == 4
    assert held["groups"]["unnamed"]["total"]["admitted"] == 16
    results = json.loads((second / "results.json").read_text())
    assert (
        sum(g["total"]["admitted"] for g in held["groups"].values())
        == (results["total"]["admitted"])
    )
    with pytest.raises(SystemExit):
        proposers.main([*args, "--split", "heldout", "--out", str(second / "out")])
    for bad in (["--policy", "structure"], ["--policy", "a=admit", "--policy", "a=admit"]):
        with pytest.raises(SystemExit):
            proposers.main([*args, "--split", "heldout", "--out", str(out), *bad])


def test_proposers_refuse_a_record_of_another_split_or_profile(two_sets: Any) -> None:
    _, second, source_dir, cache = two_sets
    run.Benchmark(second, source_dir, cache).calibrate(TRANSPORT, Client())
    path = cache / "calibration" / "run.json"
    record = json.loads(path.read_text())
    path.write_text(json.dumps(record | {"split": "heldout"}))
    with pytest.raises(ValueError, match="not of this split"):
        proposers.replay(second, source_dir, cache, "calibration")
    path.write_text(json.dumps(record | {"profile_sha256": "0" * 64}))
    with pytest.raises(ValueError, match="profile differs"):
        proposers.replay(second, source_dir, cache, "calibration")


def decision(candidate_id: str, outcome: str = "admitted") -> Any:
    return SimpleNamespace(candidate_id=candidate_id, outcome=outcome)


def test_proposer_groups_need_an_admitted_decision_for_each_admitted_slot() -> None:
    from bench.regulatory.score import Answer

    slots_ = [{"slot": "r001"}, {"slot": "r002"}, {"slot": "r003"}]
    answers = {"r001": Answer("admitted"), "r002": Answer("admitted"), "r003": Answer()}
    candidates = [
        {"id": "r001"},
        {"id": "r002.1.1.model", "proposer": "model"},
        {"id": "r002.1.1.structure", "proposer": "structure"},
        {"id": "r003", "proposer": "structure"},
    ]
    receipt = SimpleNamespace(decisions=[
        decision("r001"), decision("r002.1.1.model"), decision("r002.1.1.structure"),
        decision("r003", "needs_verification"),
    ])  # fmt: skip
    assert proposers.slot_groups(slots_, answers, [(candidates, receipt)]) == {
        "r001": "unnamed",
        "r002": "agreement",
    }
    only = SimpleNamespace(decisions=[decision("r001"), decision("r002.1.1.structure")])
    assert proposers.slot_groups(slots_, answers, [(candidates, only)])["r002"] == (
        "proposer:structure"
    )
    missing = SimpleNamespace(decisions=[decision("r001")])
    with pytest.raises(ValueError, match="no admitted decision"):
        proposers.slot_groups(slots_, answers, [(candidates, missing)])
    stray = SimpleNamespace(decisions=[decision("r009")])
    with pytest.raises(ValueError, match="no single slot"):
        proposers.slot_groups(slots_, answers, [([{"id": "r009"}], stray)])
    with pytest.raises(ValueError, match="nonblank string"):
        proposers.proposer_of({"proposer": " "})


def test_proposer_measure_holds_each_admitted_value_once() -> None:
    from bench.regulatory.score import Answer, score

    slots_ = [{"slot": f"r00{i}", "field": "section_text", "kind": "passage"} for i in (1, 2)]
    labels = {s["slot"]: {"status": "value", "value": "x"} for s in slots_}
    answers = {"r001": Answer("admitted", "x"), "r002": Answer("admitted", "y")}
    result = proposers.measure(slots_, labels, answers, {"r001": "unnamed", "r002": "a"}, score)
    assert result["unnamed"]["total"]["escapes"] == 0
    assert result["a"]["total"]["escapes"] == 1
    with pytest.raises(ValueError, match="each admitted value once"):
        proposers.measure(slots_, labels, answers, {"r001": "unnamed"}, score)


def test_the_recorder_keeps_the_candidates_of_each_admission(monkeypatch: Any) -> None:
    import groundgate

    monkeypatch.setattr(groundgate, "admit", lambda *a, **k: "receipt")
    with proposers.recorded() as calls:
        groundgate.admit("text", None, [{"id": "a"}])
        groundgate.admit("text", None, candidates=[{"id": "b"}])
    assert calls == [([{"id": "a"}], "receipt"), ([{"id": "b"}], "receipt")]
    assert groundgate.admit("text", None, []) == "receipt"


TABLE_XML = (
    "<TABLE><THEAD><TR><TH>Code</TH><TH>Rate</TH></TR></THEAD><TBODY>"
    "<TR><TD>Alpha</TD><TD>33</TD></TR><TR><TD>Beta</TD><TD>46</TD></TR></TBODY></TABLE>"
)


def table_part(part: int, tables: int, heading: int | None = None) -> bytes:
    """A part with ``tables`` tables of 2 body rows. ``heading`` gives another part number in
    the heading, so the identity check fails."""
    raw = part_xml(part).decode().replace("</P></DIV8>", "</P>" + TABLE_XML * tables + "</DIV8>")
    if heading is not None:
        raw = raw.replace(f"PART {part}\u2014", f"PART {heading}\u2014")
    return raw.encode()


def table_set(tmp_path: Path) -> tuple[Path, Path]:
    here, out = tmp_path / "set", tmp_path / "out"
    here.mkdir()
    out.mkdir()
    parts = {391: table_part(391, 0), 392: table_part(392, 2), 393: table_part(393, 2, 1),
             394: table_part(394, 3), 395: table_part(395, 2)}  # fmt: skip
    body = members("2026-11-30", tuple(parts)) | {
        "splits": {"heldout": 2},
        "table_rule": {"min_tables": 2, "take": 2},
    }
    (here / "members.json").write_text(json.dumps(body))
    for p, raw in parts.items():
        if p != 395:  # the rule stops before the last candidate, so it needs no file
            (out / f"cfr-9-{p}.xml").write_bytes(raw)
    return here, out


def test_a_table_rule_keeps_the_first_candidates_with_tables(tmp_path: Path) -> None:
    here, out = table_set(tmp_path)
    assert sources.main(["--set", str(here), "--out", str(out)]) == 0
    manifest = json.loads((here / "manifest.json").read_text())
    assert [d["id"] for d in manifest["documents"]] == ["cfr-9-392", "cfr-9-394"]
    assert {d["selection_status"] for d in manifest["documents"]} == {"frozen_member"}
    assert manifest["selection_complete"] is True
    seed = sources.split_seed([d["source_sha256"] for d in manifest["documents"]])
    assert manifest["split_rule"]["seed"] == seed
    checks = json.loads((here / "source_checks.json").read_text())["documents"]
    assert [(c["id"], c["selection_status"], c["record_tables"]) for c in checks] == [
        ("cfr-9-391", "too_few_tables", 0),
        ("cfr-9-392", "frozen_member", 2),
        ("cfr-9-393", "on_hold", 2),
        ("cfr-9-394", "frozen_member", 3),
    ]


def test_a_set_with_no_table_rule_keeps_its_old_source_checks(tmp_path: Path) -> None:
    here, out = source_set(tmp_path, "2026-11-28")
    assert sources.main(["--set", str(here), "--out", str(out)]) == 0
    checks = json.loads((here / "source_checks.json").read_text())["documents"]
    assert all("record_tables" not in c and "selection_status" not in c for c in checks)


@pytest.mark.parametrize(
    "rule",
    [{"min_tables": 0, "take": 2}, {"min_tables": 2, "take": 6}, {"take": 2}, [2, 2]],
)
def test_sources_refuse_a_table_rule_that_is_not_valid(tmp_path: Path, rule: Any) -> None:
    here, out = table_set(tmp_path)
    body = json.loads((here / "members.json").read_text()) | {"table_rule": rule}
    (here / "members.json").write_text(json.dumps(body))
    with pytest.raises(SystemExit):
        sources.main(["--set", str(here), "--out", str(out)])


PER_PART = {"section_text": 0, "definition": 0, "table_value": 0, "table_rows": 3,
            "effective_date": 1}  # fmt: skip


def test_slots_per_part_gives_the_counts_of_the_set(tmp_path: Path) -> None:
    here, out = table_set(tmp_path)
    assert sources.main(["--set", str(here), "--out", str(out)]) == 0
    body = json.loads((here / "members.json").read_text())
    body |= {"notice_review": "No notice of the publisher.", "slots_per_part": PER_PART}
    (here / "members.json").write_text(json.dumps(body))
    assert slots.main(["--set", str(here), "--sources", str(out)]) == 0
    drawn = json.loads((here / "slots.json").read_text())
    assert drawn["slots_per_part"] == PER_PART
    by = Counter((s["id"], s["field"]) for s in drawn["slots"])
    # 392 has 2 tables, so it gets 2 of its 3 table_rows slots. 394 has 3.
    assert by == {("cfr-9-392", "table_rows"): 2, ("cfr-9-392", "effective_date"): 1,
                  ("cfr-9-394", "table_rows"): 3, ("cfr-9-394", "effective_date"): 1}  # fmt: skip
    assert len({s["request"]["name"] for s in drawn["slots"] if s["id"] == "cfr-9-394"
                and s["field"] == "table_rows"}) == 3  # fmt: skip


def test_a_table_rule_leaves_out_a_table_with_two_columns_of_one_name() -> None:
    twice = TABLE_XML.replace("<TH>Code</TH>", "<TH>Rate</TH>")
    raw = part_xml(392).decode().replace("</P></DIV8>", "</P>" + twice + TABLE_XML + "</DIV8>")
    root = ET.fromstring(raw)
    assert len(slots.tables(root)) == 2  # the published draws keep both tables
    assert [t["columns"] for t in slots.tables(root, distinct=True)] == [["Code", "Rate"]]
    assert slots.record_tables(root) == 1
    for distinct, names in ((False, 2), (True, 1)):
        drawn = slots.slots_of("cfr-9-392", raw.encode(), "seed", PER_PART, distinct)
        tables = {s["request"]["name"] for s in drawn if s["field"] == "table_rows"}
        assert len(tables) == names


@pytest.mark.parametrize(
    "counts",
    [
        PER_PART | {"table_value": 3},
        PER_PART | {"table_rows": 6},
        PER_PART | {"table_rows": -1},
        PER_PART | {"table_rows": 1.0},
        {k: v for k, v in PER_PART.items() if k != "definition"},
        dict.fromkeys(PER_PART, 0),
    ],
)
def test_slots_refuse_counts_that_are_not_valid(tmp_path: Path, counts: Any) -> None:
    here, out = table_set(tmp_path)
    assert sources.main(["--set", str(here), "--out", str(out)]) == 0
    body = json.loads((here / "members.json").read_text())
    body |= {"notice_review": "No notice.", "slots_per_part": counts}
    (here / "members.json").write_text(json.dumps(body))
    with pytest.raises(SystemExit):
        slots.main(["--set", str(here), "--sources", str(out)])


def no_tables(prompt: str) -> str:
    """The fake transport, but each table answer is absent."""
    body = json.loads(Client()(prompt))
    for answer in body["slots"]:
        if "rows" in answer:
            slot = answer["slot"]
            answer.clear()
            answer.update(slot=slot, status="absent")
    return json.dumps(body)


def test_a_policy_arm_scores_the_same_replies_with_another_role(two_sets: Any) -> None:
    _, second, source_dir, cache = two_sets
    run.Benchmark(second, source_dir, cache).calibrate(TRANSPORT, Client())
    run.Benchmark(second, source_dir, cache).freeze("2026-11-28")
    run.Benchmark(second, source_dir, cache).heldout(TRANSPORT, no_tables)
    published = json.loads((second / "results.json").read_text())["total"]
    base = proposers.replay(second, source_dir, cache, "heldout")
    arm = proposers.replay(second, source_dir, cache, "heldout", {"structure": "admit"})
    # The run profile sends a table with no model row to review; the arm admits it.
    assert base["total"]["admitted"] == published["admitted"] == 16
    assert set(base["groups"]) == {"unnamed"}
    assert arm["total"]["admitted"] == 20
    assert arm["groups"]["proposer:structure"]["total"]["admitted_right"] == 4
    assert arm["arm"] == {
        "policy": {"structure": "admit"},
        "profile_sha256": run.profile_digest(
            proposers.arm_profile(
                run.Benchmark(second, source_dir, cache).manifest["freeze"]["profile"],
                {"structure": "admit"},
            )
        ),
    }
    assert arm["arm"]["profile_sha256"] != base["arm"]["profile_sha256"]
    assert base["arm"]["policy"] == {}
    for bad in ({"structure": "review"}, {"model": "admit"}, {" ": "admit"}):
        with pytest.raises(ValueError, match="policy"):
            proposers.replay(second, source_dir, cache, "heldout", bad)


def test_publish_keeps_each_arm_in_the_results_and_the_report(
    two_sets: Any, tmp_path: Path
) -> None:
    from bench.regulatory.score import markdown

    _, second, source_dir, cache = two_sets
    run.Benchmark(second, source_dir, cache).calibrate(TRANSPORT, Client())
    run.Benchmark(second, source_dir, cache).freeze("2026-11-28")
    run.Benchmark(second, source_dir, cache).heldout(TRANSPORT, no_tables)
    args = ["--set", str(second), "--sources", str(source_dir), "--cache", str(cache)]
    args += ["--split", "heldout", "--out", str(tmp_path / "out"), "--publish"]
    proposers.main([*args, "--policy", "structure=admit"])
    proposers.main(args)
    results = json.loads((second / "results.json").read_text())
    arms = results["proposers"]["arms"]
    # The arm of the run profile comes first, and each arm keeps its own groups.
    assert [a["policy"] for a in arms] == [{}, {"structure": "admit"}]
    assert arms[0]["total"]["admitted"] == results["total"]["admitted"] == 16
    assert arms[1]["groups"]["proposer:structure"]["total"]["admitted_right"] == 4
    report = (second / "RESULTS.md").read_text()
    assert report == markdown(results, run.set_config(second).intro)
    assert "| the frozen profile | unnamed | total | 16 | 16 | 0 |" in report
    assert "| `structure` admit | proposer:structure | total | 4 | 4 | 0 |" in report
    assert "- The arms give different groups or numbers." in report
    # A second publish of the same arm replaces it and gives the same bytes.
    before = (second / "results.json").read_bytes()
    proposers.main(args)
    assert (second / "results.json").read_bytes() == before
    # The arm of the run profile must give the published total.
    results["total"]["admitted_right"] += 1
    (second / "results.json").write_text(json.dumps(results))
    with pytest.raises(SystemExit):
        proposers.main(args)
    with pytest.raises(ValueError, match="held-out"):
        proposers.publish(second, {"split": "calibration"})
