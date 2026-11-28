"""The member list of the 1.0 release set (#748)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
SET = ROOT / "bench" / "release1"


def members() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release1_members", SET / "members.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_member_list_comes_from_metadata_only() -> None:
    body = json.loads((SET / "members.json").read_text())
    assert body["body_read"] is False
    assert body["download_approved"] == "2026-11-27"
    opinions = body["kinds"]["opinions"]["members"]
    reports = body["kinds"]["reports"]["members"]
    assert len(opinions) == len(reports) == 30
    ids = [m["package"] for m in opinions + reports]
    assert len(set(ids)) == 60
    for m in opinions:
        assert m["court_type"] == "Appellate" and m["granules"] == 1
        assert 6 <= m["pages"] <= 60 and m["date_issued"].startswith("2025")
    assert max(Counter(m["court"] for m in opinions).values()) <= 3
    assert Counter(m["doc_class"] for m in reports) == {"HRPT": 15, "SRPT": 15}
    for m in reports:
        assert m["bill"] and m["committee"] not in ("hsru00", "ssra00")
        assert 8 <= m["pages"] <= 150
    minerals = body["kinds"]["minerals"]["members"]
    assert len(minerals) == 30 and len({m["package"] for m in minerals}) == 30
    assert len({m["etag"] for m in minerals}) == 30
    for m in minerals:
        assert m["url"] == "https://pubs.usgs.gov/periodicals/mcs2026/" + m["package"]
        assert "_ver." not in m["package"] and m["package"] != "mcs2026-appendixes.pdf"
    ids += [m["package"] for m in minerals]
    rejected = [r for k in body["kinds"].values() for r in k["rejected"]]
    assert not {r["package"] for r in rejected} & set(ids)


def test_a_document_in_two_packages_is_one_member() -> None:
    twins = members().Twins()
    first = {"court": "ca2", "entry": "3646899", "title": "In Re: A", "date_issued": "2025-08-05"}
    twins.add("USCOURTS-ca2-22-02166", {**first, "pages": 51})
    other_docket = {**first, "title": "In Re: B", "pages": 50}
    assert twins.problem(other_docket) == "the same document as USCOURTS-ca2-22-02166"
    same_text = {**first, "court": "ca3", "entry": "", "title": "IN RE: A", "pages": 51}
    assert twins.problem(same_text) == "the same document as USCOURTS-ca2-22-02166"
    assert twins.problem({**first, "court": "ca3", "pages": 51, "title": "In Re: C"}) is None
    report = {"title": "A BILL", "date_issued": "2025-06-10", "pages": 12}
    twins.add("CRPT-119hrpt1", report)
    assert twins.problem({**report}) == "the same document as CRPT-119hrpt1"
    assert twins.problem({**report, "pages": 13}) is None


def test_one_bill_gives_one_member() -> None:
    twins = members().Twins()
    house = {"title": "A BILL", "date_issued": "2025-06-10", "pages": 132, "bill": "HR 3944"}
    twins.add("CRPT-119hrpt161", house)
    senate = {"title": "A BILL", "date_issued": "2025-07-17", "pages": 118, "bill": "HR 3944"}
    assert twins.problem(senate) == "the same bill as CRPT-119hrpt161"
    assert twins.problem({**senate, "bill": "HR 3945"}) is None


def test_the_members_have_no_twins_and_the_set_does_not_exclude_itself() -> None:
    body = json.loads((SET / "members.json").read_text())
    mod = members()
    twins = mod.Twins()
    for kind in ("opinions", "reports"):
        for m in body["kinds"][kind]["members"]:
            assert twins.problem(m) is None, m["package"]
            twins.add(m["package"], m)
    names = mod.named_in_bench()
    assert not names & {m["package"] for k in body["kinds"].values() for m in k["members"]}


def test_the_usgs_rule_skips_the_appendixes_old_versions_and_copies() -> None:
    mod = members()
    names = ["abrasives", "appendixes", "tin", "tin_ver.1.2", "zinc"]
    index = "".join(f'<a href="mcs2026-{n}.pdf">x</a>' for n in names)
    etags = {"mcs2026-abrasives.pdf": "a", "mcs2026-tin.pdf": "t", "mcs2026-zinc.pdf": "a"}

    class Meta:
        def get(self, url: str, name: str) -> bytes:
            return index.encode()

        def head(self, url: str, name: str) -> dict[str, object]:
            return {"bytes": 1, "etag": etags[url.rsplit("/", 1)[1]], "last_modified": ""}

    rejected: list[dict[str, str]] = []
    got = mod.minerals(Meta(), set(), rejected)
    reasons = {r["package"]: r["reason"] for r in rejected}
    assert reasons["mcs2026-appendixes.pdf"] == "not a commodity chapter"
    assert reasons["mcs2026-tin_ver.1.2.pdf"] == "an earlier version of mcs2026-tin.pdf"
    chosen = {m["package"] for m in got}
    assert "mcs2026-tin.pdf" in chosen and len(chosen) == 2
    assert {"mcs2026-abrasives.pdf", "mcs2026-zinc.pdf"} & set(reasons)


def sources() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release1_sources", SET / "sources.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_identity_check_needs_the_member_on_the_first_page() -> None:
    identity = sources().identity
    mineral = {"commodity": "iron-steel"}
    head = "IRON AND STEEL\n(Data in thousand metric tons)"
    end = head + "\nU.S. Geological Survey, Mineral Commodity Summaries,\nFebruary 2026"
    assert identity("minerals", mineral, head, end) is None
    assert identity("minerals", mineral, head, head) is not None
    assert identity("minerals", {"commodity": "tin"}, head, end) is not None
    opinion = {"case": "24-02002"}
    assert identity("opinions", opinion, "United States Court of Appeals\nNo. 24-2002") is None
    assert identity("opinions", opinion, "No. 24-20021") is not None
    report = {"package": "CRPT-119hrpt161"}
    assert identity("reports", report, "Report\n119\u2013161\nMILITARY") is None
    assert identity("reports", report, "Report 119\u20131610") is not None


def test_the_download_waits_for_the_owner(tmp_path: Path, monkeypatch) -> None:
    mod = sources()
    body = json.loads((SET / "members.json").read_text())
    body["download_approved"] = None
    here = tmp_path / "set"
    here.mkdir()
    (here / "members.json").write_text(json.dumps(body))
    monkeypatch.setattr(mod, "HERE", here)
    try:
        mod.main(["--out", str(tmp_path / "out"), "--meta", str(tmp_path / "meta")])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("the script did not refuse")
    assert not (here / "manifest.json").exists()


def test_the_manifest_pins_each_member_and_the_split_follows_the_seed() -> None:
    body = json.loads((SET / "members.json").read_text())
    manifest = json.loads((SET / "manifest.json").read_text())
    checks = json.loads((SET / "source_checks.json").read_text())["documents"]
    mod = sources()
    docs = manifest["documents"]
    want = [
        m["package"].removesuffix(".pdf") for k in mod.KINDS for m in body["kinds"][k]["members"]
    ]
    assert [d["id"] for d in docs] == want
    assert manifest["selection_complete"] is True
    assert all(d["selection_status"] == "frozen_member" for d in docs)
    assert all(not c["problems"] for c in checks)
    for c in checks:
        assert bool(c["notice"]["matches"]) == bool(c["notice"]["review"]), c["id"]
    seed = mod.split_seed([d["source_sha256"] for d in docs])
    assert manifest["split_rule"]["seed"] == seed
    for kind in mod.KINDS:
        ids = [d["id"] for d in docs if d["kind"] == kind]
        assert mod.split(ids, seed, 5) == {d["id"]: d["split"] for d in docs if d["kind"] == kind}
        assert Counter(d["split"] for d in docs if d["kind"] == kind) == {
            "calibration": 5,
            "heldout": 25,
        }


def test_a_repin_keeps_the_slots_only_for_the_same_members(tmp_path: Path, monkeypatch) -> None:
    mod = sources()
    here, out = tmp_path / "set", tmp_path / "out"
    here.mkdir()
    (here / "members.json").write_text((SET / "members.json").read_text())
    body = json.loads((SET / "members.json").read_text())
    for kind in mod.KINDS:
        for m in body["kinds"][kind]["members"]:
            path = out / kind / (m["package"].removesuffix(".pdf") + ".pdf")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"%PDF- " + m["package"].encode())

    def check(kind, member, raw, etag):
        text = raw.decode()
        return {"text": text, "pages": 1, "text_sha256": mod.sha(text.encode()), "problems": [],
                "notice": {"matches": []}}  # fmt: skip

    monkeypatch.setattr(mod, "HERE", here)
    monkeypatch.setattr(mod, "check", check)
    monkeypatch.setattr(mod, "pdf_url", lambda kind, member, meta: "https://example.invalid/")
    args = ["--out", str(out), "--meta", str(tmp_path / "meta")]
    manifest = here / "manifest.json"

    def pins(extra: dict) -> None:
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()), **extra}))

    assert mod.main(args) == 0
    pins({"slots": {"count": 1}})
    assert mod.main(args) == 0
    assert json.loads(manifest.read_text())["slots"] == {"count": 1}
    first = next((out / "minerals").glob("*.pdf"))
    first.write_bytes(b"%PDF- a new freeze")
    assert mod.main(args) == 1
    assert mod.main([*args, "--repin"]) == 0
    assert "slots" not in json.loads(manifest.read_text())
    pins({"slots": {"count": 1}, "labels": {"file": "labels.json"}})
    first.write_bytes(b"%PDF- one more freeze")
    before = manifest.read_text()
    assert mod.main([*args, "--repin"]) == 1
    assert manifest.read_text() == before


def labels() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release1_labels", SET / "labels.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_each_member_has_one_slot_for_each_field_and_the_manifest_pins_them() -> None:
    lab = labels()
    manifest = json.loads((SET / "manifest.json").read_text())
    raw = (SET / "slots.json").read_bytes()
    body = json.loads(raw)
    assert manifest["slots"]["sha256"] == lab.sha(raw)
    assert body["slots"] == lab.make_slots(manifest)
    assert (manifest["slots"]["calibration"], manifest["slots"]["heldout"]) == (60, 300)
    assert Counter(s["id"] for s in body["slots"]) == {d["id"]: 4 for d in manifest["documents"]}
    # the field rules are the rules of the README that the owner approved
    readme = (SET / "README.md").read_text()
    for field, rule in body["schema"].items():
        assert f"| `{field}` | {rule['type']} | {rule['description']} |" in readme


def test_a_pass_reads_only_the_pinned_pdf_text(tmp_path: Path) -> None:
    lab = labels()
    doc = {"id": "x", "kind": "reports", "source_sha256": lab.sha(b"pdf")}
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "x.pdf").write_bytes(b"pdf")
    (tmp_path / "reports" / "x.txt").write_bytes(b"Purpose of the bill.")
    slot = {"slot": "l001", "kind": "passage", "field": "purpose", "request_text": "purpose of x"}
    doc["text_sha256"] = lab.sha(b"another text")
    with pytest.raises(lab.passes.NotPinned, match="reader text"):
        lab.pdf_prompt(tmp_path, [slot], lab.SCHEMA, doc)
    doc["text_sha256"] = lab.sha(b"Purpose of the bill.")
    text = lab.pdf_prompt(tmp_path, [slot], lab.SCHEMA, doc)
    assert "<<<\nPurpose of the bill.\n>>>" in text and lab.SCHEMA["purpose"]["description"] in text
    (tmp_path / "reports" / "x.pdf").write_bytes(b"changed")
    with pytest.raises(lab.passes.NotPinned, match="PDF"):
        lab.pdf_prompt(tmp_path, [slot], lab.SCHEMA, doc)


def test_a_pass_writes_the_answers_of_each_slot(tmp_path: Path, monkeypatch) -> None:
    lab = labels()
    seen: list[tuple[str, str]] = []

    def fake(text: str, system: str) -> str:
        seen.append((text, system))
        answers = [{"slot": s, "status": "absent"} for s in ("l001", "l002", "l003", "l004")]
        return json.dumps({"slots": answers})

    monkeypatch.setattr(lab, "reader_text", lambda sources, doc: "the chapter text")
    monkeypatch.setattr(lab.passes, "claude", fake)
    work = tmp_path / "work"
    args = ["run", "--pass", "a", "--sources", str(tmp_path), "--work", str(work)]
    assert lab.main([*args, "--ids", "mcs2026-rubidium"]) == 0
    got = json.loads((work / "pass-a" / "mcs2026-rubidium.json").read_text())
    assert got["harness"] == "claude" and set(got["answers"]) == {"l001", "l002", "l003", "l004"}
    assert len(seen) == 1 and seen[0][1] == lab.SYSTEM and "the chapter text" in seen[0][0]


def test_the_decide_command_starts_from_its_script_folder() -> None:
    cmd = [sys.executable, str(SET / "labels.py"), "decide", "--help"]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-500:]
    assert "--sources" in proc.stdout and "--port" in proc.stdout


def test_no_bench_script_has_the_name_of_a_standard_module() -> None:
    # Python puts the folder of a script first on sys.path, so a bench/release1/select.py
    # hid the standard select module from subprocess.
    clash = [
        str(p.relative_to(ROOT))
        for p in (ROOT / "bench").rglob("*.py")
        if p.stem in sys.stdlib_module_names
    ]
    assert clash == []
