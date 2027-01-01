"""The reader bench (#875): the same documents, read by each reader, with the same metrics.

    uv run python bench/readers/reader_bench.py run                      # each reader on each set
    uv run python bench/readers/reader_bench.py run --sets smoke --readers pdf --out /tmp/bench
    uv run python bench/readers/reader_bench.py compare results.json /tmp/bench/results.json
    uv run python bench/readers/reader_bench.py join results.json /tmp/bench/results.json
    uv run python bench/report.py --readers bench/readers/results.json   # RESULTS.md, with --out

``run`` writes ``results.json`` in the folder of ``--out``. The default is this folder. Git does
not track ``.cache/``. It keeps the downloads, each reading, and the candidates of each extractor
with the digest of the text that they cite.

``compare`` lists each count that is not the same in two results, and it fails when there is one.
The nightly job uses it for the pinned and the newest version of an outside package.

``join`` puts the readers of the second results into the first, for the same gold and the same
files. An outside reader has its own environment, so it has its own run. The result of the reader
names the commit and the host of that run.

A document that is not available is listed under ``not_available`` and contributes no reading
or ordinary gate counts. The planted sign comparison keeps its gold facts as source-missing and
without candidates. A refusal of a reader is a result: its values count as missing.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import goldset  # noqa: E402
import reader_metrics as metrics  # noqa: E402
import signed_amounts  # noqa: E402
from reading import OWN, READERS  # noqa: E402

FORMAT = "reader-bench@1"
STAGES = "stages.json"  # the record of stage_diagnostics.py, next to results.json (#980)
PACKAGES = (
    "pdfminer.six",
    "pypdfium2",
    "docling-slim",
    "docling-parse",
    "torch",
)  # the outside packages of the readers
TIMEOUT = 1800  # seconds for all the reads of one document; a reader has its own limits


def _dump(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def read(reader: str, doc: dict[str, Any], data: bytes) -> dict[str, Any]:
    """Read one document in a new process."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"{doc['id']}.pdf"
        path.write_bytes(data)
        argv = [sys.executable, str(HERE / "reading.py"), reader, str(path)]
        if doc.get("pages"):
            argv.append(",".join(map(str, doc["pages"])))
        try:
            done = subprocess.run(argv, capture_output=True, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            return {"refused": f"more than {TIMEOUT} seconds", "limit": "time"}
    if done.returncode != 0:
        last = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:]
        return {"refused": f"the process stopped: {''.join(last)[:300]}", "limit": None}
    found: dict[str, Any] = json.loads(done.stdout)
    return found


def _pages(doc: dict[str, Any], raw: dict[str, Any]) -> int:
    return len(doc["pages"]) if doc.get("pages") else len(raw.get("spans", [])) or 1


def _failures(doc: dict[str, Any], states: dict[str, Any]) -> list[dict[str, Any]]:
    """Each value that the reading gives wrong. The counts have the missing values. The text of a
    document from a URL stays out of the file."""
    out = []
    for gold in doc.get("values", []):
        state = states[gold["id"]]
        if state["state"] != "wrong":
            continue
        row = {"doc": doc["id"], "value": gold["id"], "silent": state["silent"]}
        if "made" in doc["source"]:
            row.update(gold=gold["text"], read=state["text"])
        out.append(row)
    return out


def score(gold: dict[str, Any], raws: dict[str, dict[str, Any]]) -> tuple[Any, Any]:
    """The result of one reader on one set, and the candidates of each extractor."""
    groups: dict[str, dict[str, Any]] = {}
    failures: list[dict[str, Any]] = []
    cached: dict[str, Any] = {name: {} for name in metrics.EXTRACTORS}
    signs: dict[str, list[dict[str, dict[str, int]]]] = {}
    for doc in gold["documents"]:
        if doc["id"] not in raws:
            if doc.get("signed_amounts"):
                signed = signed_amounts.score(doc, None)
                for group in ("all", *doc.get("groups", [])):
                    signs.setdefault(group, []).append(signed)
                    groups.setdefault(group, {"reads": [], "counts": [], "gates": []})
            continue
        reading = metrics.Reading(raws[doc["id"]])
        found = metrics.reading_metrics(doc, reading)
        failures += _failures(doc, found["values"])
        gates = {}
        for name in metrics.EXTRACTORS:
            gates[name], rows = metrics.gate_metrics(doc, reading, name)
            if rows:
                key = raws[doc["id"]]["digests"][0]
                cached[name][doc["id"]] = {"text_sha256": key, "candidates": rows}
        signed = signed_amounts.score(doc, reading) if doc.get("signed_amounts") else None
        for group in ("all", *doc.get("groups", [])):
            if signed is not None:
                signs.setdefault(group, []).append(signed)
            part = groups.setdefault(group, {"reads": [], "counts": [], "gates": []})
            part["reads"].append((_pages(doc, raws[doc["id"]]), reading))
            part["counts"].append(found["counts"])
            part["gates"].append(gates)
    result = {
        group: {
            "documents": len(part["reads"]),
            "reading": metrics.tally(part["counts"]),
            "gate": {
                name: metrics.tally_gate(g[name] for g in part["gates"])
                for name in metrics.EXTRACTORS
            },
            "cost": metrics.cost_metrics(part["reads"]),
        }
        for group, part in groups.items()
    }
    for group, rows in signs.items():
        result[group]["signed_amounts"] = signed_amounts.tally(rows)
    refusals = [
        {"doc": doc, "reason": raw["refused"], "limit": raw["limit"]}
        for doc, raw in raws.items()
        if "refused" in raw
    ]
    return {"groups": result, "refusals": refusals, "wrong": failures}, cached


def _versions(raws: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """The reader that each reading names, each one time."""
    found = {json.dumps(raw["reader"], sort_keys=True) for raw in raws.values() if "reader" in raw}
    return [json.loads(v) for v in sorted(found)]


def _packages() -> dict[str, str]:
    """The version of each package that a reader uses, with the commit of a git install."""
    out = {}
    for name in PACKAGES:
        try:
            found = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue
        origin = json.loads(found.read_text("direct_url.json") or "{}")
        commit = origin.get("vcs_info", {}).get("commit_id")
        out[name] = f"{found.version} at {commit}" if commit else found.version
    return out


def compare(base: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """One line for each count of ``new`` that is not the count of ``base``, for the sets and the
    readers that both have. The cost changes with the host, so it is not compared."""
    out = []
    for name, found in new["sets"].items():
        old = base["sets"].get(name)
        if old is None:
            continue
        if old["gold_sha256"] != found["gold_sha256"]:
            out.append(f"{name}: the gold is not the same")
            continue
        # A result from before #876 has no digest of the files.
        if old.get("files_sha256", found["files_sha256"]) != found["files_sha256"]:
            out.append(f"{name}: the files are not the same")
        for reader in found["readers"].keys() & old["readers"].keys():
            before, after = (_flat(x["readers"][reader]["groups"]) for x in (old, found))
            for key in sorted(before.keys() | after.keys()):
                if before.get(key) != after.get(key):
                    out.append(f"{name}: {reader}: {key}: {before.get(key)} -> {after.get(key)}")
    return sorted(out)


def join(base: dict[str, Any], new: dict[str, Any]) -> None:
    """Put the readers of ``new`` into ``base``. Each one keeps the commit and the host of its run.
    A set that is not in ``base``, or that has another gold or other files, is an error."""
    for name, found in new["sets"].items():
        old = base["sets"].get(name)
        same = ("gold_sha256", "files_sha256", "not_available")
        if old is None or any(old[k] != found[k] for k in same):
            raise SystemExit(f"{name}: the set is not the same in the two results")
        for reader, result in found["readers"].items():
            run = result.get("run", {"commit": new["commit"], "host": new["host"]})
            old["readers"][reader] = {**result, "run": run}
        if "not_measured" in old:
            old["not_measured"] = [r for r in old["not_measured"] if r not in old["readers"]]


def _flat(groups: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for group, part in groups.items():
        out[f"{group}: documents"] = part["documents"]
        out.update({f"{group}: {k}": v for k, v in part["reading"].items()})
        for extractor, gate in part["gate"].items():
            out.update({f"{group}: {extractor}: {k}": v for k, v in gate.items()})
        for arm, counts in part.get("signed_amounts", {}).items():
            out.update({f"{group}: signed amounts: {arm}: {k}": v for k, v in counts.items()})
    return out


def origin() -> dict[str, Any]:
    """The commit and the host of a run."""
    git = ["git", "describe", "--always", "--abbrev=40", "--dirty", "--exclude=*"]
    commit = subprocess.run(git, capture_output=True, text=True, cwd=HERE)
    return {
        "commit": commit.stdout.strip() or None,
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "packages": _packages(),
        },
    }


def run(sets: list[str], readers: list[str], out: Path, other_load: bool = False) -> dict[str, Any]:
    results: dict[str, Any] = {
        "format": FORMAT,
        **origin(),
        "sets": {},
    }
    for name in sets:
        gold = goldset.load(name)
        files, missing = [], []
        raws: dict[str, dict[str, Any]] = {reader: {} for reader in readers}
        for doc in gold["documents"]:  # one file in memory at a time
            try:
                data = goldset.source(doc)
            except goldset.SourceError as e:
                missing.append(str(e))
                continue
            files.append(f"{doc['id']} {hashlib.sha256(data).hexdigest()}\n")
            for reader in readers:
                raw = raws[reader][doc["id"]] = read(reader, doc, data)
                _dump(goldset.reading_file(name, reader, doc["id"]), raw)
        entry: dict[str, Any] = {
            "about": gold["about"],
            "gold_sha256": goldset.digest(gold),
            # The images of a generated set can change with the renderer. This digest shows it.
            "files_sha256": "sha256:" + hashlib.sha256("".join(files).encode()).hexdigest(),
            "documents": len(gold["documents"]),
            "values": sum(len(d.get("values", [])) for d in gold["documents"]),
            "not_available": missing,
            "readers": {},
        }
        if name == "signed_amounts":
            entry["not_measured"] = [r for r in ("docling", "docling-ocr") if r not in readers]
        for reader in readers:
            result, cached = score(gold, raws[reader])
            if other_load:  # the report does not show the seconds of this run
                result["other_load"] = True
            entry["readers"][reader] = {"versions": _versions(raws[reader]), **result}
            _dump(goldset.CACHE / "candidates" / name / f"{reader}.json", cached)
        print(f"{name}: each reader read {len(files)} documents", file=sys.stderr)
        results["sets"][name] = entry
    _dump(out / "results.json", results)
    return results


def compare_stages(base: Path, new: Path) -> dict[str, Any]:
    """Compare the stage records next to two result files. Only the version of pdfminer.six can be
    different: the nightly run compares the pinned version with the main branch."""
    import stage_diagnostics as stages  # it imports this module

    return stages.compare(
        *(stages.load_record(p.with_name(STAGES)) for p in (base, new)), changed="pdfminer.six"
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="read each set with each reader, and write results.json")
    p.add_argument("--sets", nargs="+", default=goldset.names(), choices=goldset.names())
    p.add_argument("--readers", nargs="+", default=list(OWN), choices=list(READERS))
    p.add_argument("--out", type=Path, default=HERE)
    p.add_argument(
        "--other-load",
        action="store_true",
        help="the host does other work, so the seconds are high",
    )
    p = sub.add_parser("compare", help="list each count that is not the same in two results")
    p.add_argument("base", type=Path)
    p.add_argument("new", type=Path)
    p = sub.add_parser("join", help="put the readers of new into the results file base")
    p.add_argument("base", type=Path)
    p.add_argument("new", type=Path)
    args = ap.parse_args()
    if args.command == "join":
        base = json.loads(args.base.read_text(encoding="utf-8"))
        join(base, json.loads(args.new.read_text(encoding="utf-8")))
        _dump(args.base, base)
        return
    if args.command == "compare":
        found = compare(*(json.loads(p.read_text(encoding="utf-8")) for p in (args.base, args.new)))
        print("\n".join(found) or "No count changed.")
        passed = not found
        if args.base.resolve() != HERE / "results.json":  # the published results have no stages
            import stage_diagnostics

            stages = compare_stages(args.base, args.new)
            print("Stages: " + json.dumps(stages, indent=1))
            passed = passed and stages["status"] in stage_diagnostics.PASSING
        raise SystemExit(0 if passed else 1)
    if "pdf" in args.readers and args.out.resolve() != HERE:
        import stage_diagnostics

        # The comparison reads the status of this record, so an error here does not stop the bench.
        (args.out / STAGES).unlink(missing_ok=True)
        args.out.mkdir(parents=True, exist_ok=True)
        try:
            stage_diagnostics.run(args.out / STAGES, "pdf")
        except Exception:
            traceback.print_exc()
            (args.out / STAGES).write_text('{"status": "failed_or_incomplete"}\n', encoding="utf-8")
    run(args.sets, args.readers, args.out, args.other_load)


if __name__ == "__main__":
    main()
