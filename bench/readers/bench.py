"""The reader bench (#875): the same documents, read by each reader, with the same metrics.

    uv run python bench/readers/bench.py run                      # each reader on each set
    uv run python bench/readers/bench.py run --sets smoke --readers pdf --out /tmp/bench
    uv run python bench/report.py --readers bench/readers/results.json   # RESULTS.md

``run`` writes ``results.json``, and ``candidates.json`` with the candidates of each extractor
for each reading. ``--out`` gives the folder, and the default is this folder. ``.cache/`` keeps
the downloads and the readings, and git does not track it.

A document that is not available is listed under ``not_available`` and is in no count. A refusal
of a reader is a result: its values count as missing.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import goldset  # noqa: E402
import metrics  # noqa: E402
from reading import READERS  # noqa: E402

FORMAT = "reader-bench@1"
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
    """Each value that is not right. The text of a document from a URL stays out of the file."""
    out = []
    for gold in doc.get("values", []):
        state = states[gold["id"]]
        if state["state"] == "right":
            continue
        row = {"doc": doc["id"], "value": gold["id"], "state": state["state"]}
        if "silent" in state:
            row["silent"] = state["silent"]
        if "made" in doc["source"] and "text" in state:
            row.update(gold=gold["text"], read=state["text"])
        out.append(row)
    return out


def score(gold: dict[str, Any], raws: dict[str, dict[str, Any]]) -> tuple[Any, Any]:
    """The result of one reader on one set, and the candidates of each extractor."""
    groups: dict[str, dict[str, Any]] = {}
    failures: list[dict[str, Any]] = []
    cached: dict[str, Any] = {name: {} for name in metrics.EXTRACTORS}
    for doc in gold["documents"]:
        if doc["id"] not in raws:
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
        for group in ("all", *doc.get("groups", [])):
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
    refusals = [
        {"doc": doc, "reason": raw["refused"], "limit": raw["limit"]}
        for doc, raw in raws.items()
        if "refused" in raw
    ]
    return {"groups": result, "refusals": refusals, "failures": failures}, cached


def _versions(raws: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """The reader that each reading names, each one time."""
    found = {json.dumps(raw["reader"], sort_keys=True) for raw in raws.values() if "reader" in raw}
    return [json.loads(v) for v in sorted(found)]


def run(sets: list[str], readers: list[str], out: Path) -> dict[str, Any]:
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=HERE)
    results: dict[str, Any] = {
        "format": FORMAT,
        "commit": commit.stdout.strip() or None,
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "sets": {},
    }
    candidates: dict[str, Any] = {}
    for name in sets:
        gold = goldset.load(name)
        sources, missing = {}, []
        for doc in gold["documents"]:
            try:
                sources[doc["id"]] = goldset.source(doc)
            except goldset.SourceError as e:
                missing.append(str(e))
        entry: dict[str, Any] = {
            "gold_sha256": goldset.digest(gold),
            "documents": len(gold["documents"]),
            "values": sum(len(d.get("values", [])) for d in gold["documents"]),
            "not_available": missing,
            "readers": {},
        }
        for reader in readers:
            raws = {}
            for doc in gold["documents"]:
                if doc["id"] in sources:
                    raw = read(reader, doc, sources[doc["id"]])
                    raws[doc["id"]] = raw
                    _dump(goldset.CACHE / "readings" / name / reader / f"{doc['id']}.json", raw)
            result, cached = score(gold, raws)
            entry["readers"][reader] = {"versions": _versions(raws), **result}
            candidates.setdefault(name, {})[reader] = cached
            print(f"{name}: {reader} read {len(raws)} documents", file=sys.stderr)
        results["sets"][name] = entry
    _dump(out / "results.json", results)
    _dump(out / "candidates.json", candidates)
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="read each set with each reader, and write results.json")
    p.add_argument("--sets", nargs="+", default=goldset.names(), choices=goldset.names())
    p.add_argument("--readers", nargs="+", default=list(READERS), choices=list(READERS))
    p.add_argument("--out", type=Path, default=HERE)
    args = ap.parse_args()
    run(args.sets, args.readers, args.out)


if __name__ == "__main__":
    main()
