"""Read one part of one set with one slow reader, for the challengers (#888, #892).

    python bench/readers/part.py read glm-ocr forms 1/3     # each third document, from the first
    python bench/readers/part.py score glm-ocr --commit SHA --host host.json --out results.json

``read`` writes each reading to ``.cache/readings/<set>/<reader>``, and it goes past a document that
is there. ``score`` reads them all and writes a results file that ``reader_bench.py`` can compare.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
import goldset
import reader_bench as bench


def _place(name: str, reader: str, doc: str) -> Path:
    return goldset.CACHE / "readings" / name / reader / f"{doc}.json"


def read(reader: str, name: str, part: str) -> None:
    first, parts = map(int, part.split("/"))
    for doc in goldset.load(name)["documents"][first - 1 :: parts]:
        place = _place(name, reader, doc["id"])
        if place.exists():
            continue
        try:
            data = goldset.source(doc)
        except goldset.SourceError as e:
            bench._dump(place, {"not_available": str(e)})
            print(e, flush=True)
            continue
        start = time.monotonic()
        raw = bench.read(reader, doc, data)
        raw["file_sha256"] = hashlib.sha256(data).hexdigest()
        bench._dump(place, raw)
        done = raw.get("refused") or f"{time.monotonic() - start:.0f} s"
        print(f"{name}: {doc['id']}: {done}", flush=True)


def score(readers: list[str], commit: str, host: dict[str, Any]) -> dict[str, Any]:
    results: dict[str, Any] = {
        "format": bench.FORMAT, "commit": commit, "host": host, "sets": {}
    }  # fmt: skip
    for name in goldset.names():
        gold = goldset.load(name)
        docs = [d["id"] for d in gold["documents"]]
        raws = {
            r: {d: json.loads(p.read_text(encoding="utf-8")) for d in docs
                if (p := _place(name, r, d)).exists()}
            for r in readers
        }  # fmt: skip
        full = {r: found for r, found in raws.items() if len(found) == len(docs)}
        for r in readers:
            if r not in full:
                print(f"{name}: {r} has {len(raws[r])} of {len(docs)} readings, so it is left out")
        if not full:
            continue
        missing = {d: raw["not_available"] for found in full.values() for d, raw in found.items()
                   if "not_available" in raw}  # fmt: skip
        full = {r: {d: raw for d, raw in found.items() if d not in missing}
                for r, found in full.items()}  # fmt: skip
        files = {
            "".join(f"{d} {found[d]['file_sha256']}\n" for d in docs if d not in missing)
            for found in full.values()
        }
        if len(files) != 1:
            raise SystemExit(f"{name}: the readers did not read the same files")
        entry = {
            "about": gold["about"],
            "gold_sha256": goldset.digest(gold),
            "files_sha256": "sha256:" + hashlib.sha256(files.pop().encode()).hexdigest(),
            "documents": len(docs),
            "values": sum(len(d.get("values", [])) for d in gold["documents"]),
            "not_available": [missing[d] for d in docs if d in missing],
            "readers": {
                r: {"versions": bench._versions(found), **bench.score(gold, found)[0]}
                for r, found in full.items()
            },
        }
        results["sets"][name] = entry
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("read")
    p.add_argument("reader")
    p.add_argument("set", choices=goldset.names())
    p.add_argument("part", nargs="?", default="1/1")
    p = sub.add_parser("score")
    p.add_argument("readers", nargs="+")
    p.add_argument("--commit", required=True)
    p.add_argument("--host", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.command == "read":
        read(args.reader, args.set, args.part)
        return
    host = json.loads(args.host.read_text(encoding="utf-8"))
    bench._dump(args.out, score(args.readers, args.commit, host))


if __name__ == "__main__":
    main()
