"""Count the review tasks of the requested sets by the groups of the order ``conflicts`` (#915).

The script reads the saved ``runner`` arm of each requested set (``runs/runner.json``) and its
sealed labels (``labels.json``). It calls no model and reads no cache.

A task is a slot, a field and its key, of a document with one or more decisions in
``needs_verification``. The choices of the task are the values of those decisions. A task with a
clear label is a task whose label is ``present`` or ``absent``, not ``unclear``. The group is the
group of the review page: a conflict if a choice has ``CONFLICTING_CANDIDATES``, else a failed
citation if a choice has ``SCALE_CITATION_INVALID`` or ``UNIT_CITATION_INVALID``, else the rest.
A choice is wrong if its value and its unit are not one of the label values.

``results.json`` in this folder records the counts with the digest of each input file. The table
of docs/design/review.md section 8 comes from it.

    uv run python bench/review_order/score.py            # write results.json
    uv run python bench/review_order/score.py --check    # stop if results.json differs
    uv run python bench/review_order/score.py --table    # print the table from results.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
RESULTS = HERE / "results.json"
FORMAT = "review-order-results/1"
SETS = ("requested", "requested2", "requested3", "requested4")
GROUPS = (
    "Conflicting candidates",
    "No conflict, a scale or unit citation failed",
    "All other tasks",
)
CITATION_CODES = frozenset({"SCALE_CITATION_INVALID", "UNIT_CITATION_INVALID"})


def _value(value: Any, unit: Any) -> tuple[Any, Any]:
    """The value in a form that compares 194597000 and 194597000.0 as equal."""
    if isinstance(value, str):
        try:
            return str(Decimal(value).normalize()), unit
        except InvalidOperation:
            pass
    return value, unit


def count(root: Path = BENCH) -> list[tuple[str, int, int]]:
    """Each group with its tasks and its tasks with a wrong value among the choices."""
    tasks = [0, 0, 0]
    wrong = [0, 0, 0]
    for name in SETS:
        run = json.loads((root / name / "runs" / "runner.json").read_text(encoding="utf-8"))
        labels = json.loads((root / name / "labels.json").read_text(encoding="utf-8"))
        by_slot = {
            (d["id"], f["field"], f["key"]): f for d in labels["documents"] for f in d["fields"]
        }
        for doc in run["documents"]:
            slots: dict[tuple[str, Any], list[dict[str, Any]]] = defaultdict(list)
            for d in doc["decisions"]:
                if d["outcome"] == "needs_verification":
                    slots[d["field"], d.get("key")].append(d)
            for (field, key), choices in slots.items():
                label = by_slot.get((doc["id"], field, key))
                if label is None or label["status"] == "unclear":
                    continue
                codes = {c for d in choices for c in d["codes"]}
                if "CONFLICTING_CANDIDATES" in codes:
                    group = 0
                else:
                    group = 1 if codes & CITATION_CODES else 2
                right = {_value(v["value"], v.get("unit")) for v in label.get("values") or ()}
                tasks[group] += 1
                wrong[group] += any(_value(d["value"], d.get("unit")) not in right for d in choices)
    return [(g, tasks[i], wrong[i]) for i, g in enumerate(GROUPS)]


def inputs(root: Path = BENCH) -> dict[str, str]:
    """The sha256 of each input file, by its path in bench/."""
    out = {}
    for name in SETS:
        for part in ("runs/runner.json", "labels.json"):
            data = (root / name / part).read_bytes()
            out[f"{name}/{part}"] = "sha256:" + hashlib.sha256(data).hexdigest()
    return out


def results(root: Path = BENCH) -> dict[str, Any]:
    """The results object: the counts of each group and the digests of the inputs."""
    rows = [{"group": g, "tasks": n, "wrong": w} for g, n, w in count(root)]
    return {"format": FORMAT, "inputs": inputs(root), "groups": rows}


def encoded(obj: dict[str, Any]) -> str:
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


def table_of(saved: dict[str, Any]) -> str:
    """The table of the docs from a results object."""
    return table([(r["group"], r["tasks"], r["wrong"]) for r in saved["groups"]])


def table(rows: list[tuple[str, int, int]]) -> str:
    lines = [
        "| Tasks | Count | With a wrong value among the choices |",
        "|---|---:|---:|",
    ]
    lines += [f"| {g} | {n} | {w} |" for g, n, w in rows]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="stop if results.json differs")
    mode.add_argument("--table", action="store_true", help="print the table of results.json")
    args = parser.parse_args()
    if args.table:
        print(table_of(json.loads(RESULTS.read_text(encoding="utf-8"))), end="")
        return 0
    body = encoded(results())
    if args.check:
        if RESULTS.read_text(encoding="utf-8") != body:
            print("results.json differs from the inputs; run without --check", file=sys.stderr)
            return 1
        return 0
    RESULTS.write_text(body, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
