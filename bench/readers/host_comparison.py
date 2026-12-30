"""Retain an observation of Docling on another host from existing reader-bench records (#932)."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

Json = dict[str, Any]
READER = "docling-ocr"
METRICS = ("R1_reach", "R2_silent_error", "R4_cell", "R4_cell_and_keys")


def _run(record: Json, entry: Json, group: str) -> Json:
    reader = entry["readers"][READER]
    run = reader.get("run", record)
    part = reader["groups"][group]
    limits = Counter(
        r.get("limit") if r.get("limit") in ("time", "memory") else "other"
        for r in reader["refusals"]
    )
    return {
        "commit": run["commit"],
        "host": run["host"],
        "versions": reader["versions"],
        "set_documents": entry["documents"],
        "set_values": entry["values"],
        "documents": part["documents"],
        "gold_sha256": entry["gold_sha256"],
        "files_sha256": entry.get("files_sha256"),
        "unavailable_documents": len(entry["not_available"]),
        "set_refusal_limits": dict(limits),
        "status": "incomplete" if entry["not_available"] or part["cost"]["refused"] else "complete",
        "reading": {k: part["reading"][k] for k in METRICS if k in part["reading"]},
        "cost": part["cost"],
        "other_load": reader.get("other_load", False),
    }


def build(published: Json, observed: Json, run_id: int, artifact_id: int, sha256: str) -> Json:
    """Keep both denominators and both pins, without treating unlike hosts as a regression pair."""
    rows = []
    for name, second in observed["sets"].items():
        if name not in published["sets"] or READER not in second["readers"]:
            continue
        first = published["sets"][name]
        if READER not in first["readers"]:
            continue
        groups = ("all", "digital", "scan") if name == "reports" else ("all",)
        for group in groups:
            a, b = (
                _run(record, entry, group)
                for record, entry in ((published, first), (observed, second))
            )
            gold_matches = a["gold_sha256"] == b["gold_sha256"]
            files_a, files_b = a["files_sha256"], b["files_sha256"]
            inputs = (
                "unknown"
                if None in (files_a, files_b)
                else ("same set bytes" if files_a == files_b else "different set bytes")
            )
            if group == "digital":
                # Each digital source of reports has a SHA-256 in the gold. Both runs checked
                # each source. A matching gold pin and no unavailable source pins those bytes,
                # even if the aggregate set hash differs after generating its scanned pages.
                if gold_matches and not (a["unavailable_documents"] or b["unavailable_documents"]):
                    inputs = "same pinned digital bytes"
                else:
                    inputs = "unknown"
            rows.append(
                {
                    "set": name,
                    "group": group,
                    "gold_matches": gold_matches,
                    "inputs": inputs,
                    "published": a,
                    "observed": b,
                }
            )
    return {
        "format": "reader-host-observation@1",
        "reader": READER,
        "run_id": run_id,
        "artifact_id": artifact_id,
        "artifact_results_sha256": sha256,
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("published", type=Path)
    parser.add_argument("observed", type=Path)
    parser.add_argument("--run", type=int, required=True)
    parser.add_argument("--artifact", type=int, required=True)
    args = parser.parse_args()
    first = json.loads(args.published.read_text(encoding="utf-8"))
    raw = args.observed.read_bytes()
    entry = build(first, json.loads(raw), args.run, args.artifact, hashlib.sha256(raw).hexdigest())
    observations = first.setdefault("host_observations", [])
    if any(r["run_id"] == args.run for r in observations):
        raise SystemExit("this run is already in the record")
    observations.append(entry)
    args.published.write_text(
        json.dumps(first, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
