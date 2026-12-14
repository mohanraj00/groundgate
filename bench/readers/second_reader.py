"""The gate with and without a second reader (#880), on the sets that have tables with headings.

    uv run python bench/readers/second_reader.py --first ocr --second docling-ocr

It uses the readings that ``reader_bench.py run`` keeps in ``.cache/``, and it puts the counts into
``results.json`` under ``second_reader``. ``bench/report.py --readers`` writes the table.

Two extractors with no model give one candidate for each fact of the gold:

- ``right cell`` cites the number at the gold place, the row label and the column heading;
- ``next column`` cites the number of the next column of the same row, and gives it the key of the
  fact. This is the fault of an extractor that takes the wrong column. Each value that goes in and
  is not the value of the fact is an escape.

Each one runs alone, and then with the candidates of the second reader. Then both proposers are
``corroborate`` in the policy.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import goldset  # noqa: E402
import reader_metrics as metrics  # noqa: E402

Json = dict[str, Any]
SETS = ("smoke", "reports")
EXTRACTORS = ("right cell", "next column")
BOTH = {"proposers": {"extractor": "corroborate", "second-reader": "corroborate"}}


def _near(reading: metrics.Reading, text: str, gold: Json, row: bool) -> Json | None:
    """The citation of a row label or a column heading: the nearest one that is level with the
    value, or above it."""
    x0, top, x1, bottom = gold["boxes"][0]
    best = None
    for start, end in reading.find(text, gold["page"]):
        boxes = reading.boxes(start, end, gold["page"])
        if not boxes:
            continue
        a, b = min(w[0] for w in boxes), max(w[2] for w in boxes)
        high, low = min(w[1] for w in boxes), max(w[3] for w in boxes)
        far = (abs((high + low) - (top + bottom)) if row
               else abs((a + b) - (x0 + x1)) + (0 if high < top else 1e6))  # fmt: skip
        if best is None or far < best[0]:
            best = (far, start, end)
    if best is None:
        return None
    return {"source": "document", "role": "field" if row else "key", "start": best[1],
            "end": best[2]}  # fmt: skip


def extract(doc: Json, reading: metrics.Reading, extractor: str) -> list[Json]:
    """One candidate for each fact that the extractor can cite."""
    fields = doc["schema"]["fields"]
    place = {(v["row"], v["column"]): v for v in doc["values"]}
    out = []
    for fact in doc["facts"]:
        label, key = fields[fact["field"]]["aliases"][0], fact["key"]
        gold = place[label, key]
        if extractor == "next column":
            keys = [k for k in fields[fact["field"]]["keys"] if (label, k) in place]
            gold = place[label, keys[(keys.index(key) + 1) % len(keys)]]
        found = metrics._at_place(reading, gold)
        cited = [_near(reading, label, gold, True), _near(reading, key, gold, False)]
        if found is None or None in cited:
            continue
        out.append({"id": f"e{len(out)}", "proposer": "extractor", "field": fact["field"],
                    "key": key, "value": found["value"],
                    "evidence": [*found["evidence"], *cited]})  # fmt: skip
    return out


def propose(doc: Json, first: metrics.Reading, second: metrics.Reading) -> list[Json]:
    """The candidates of the second reader, with citations into the first text."""
    from groundgate.extract.second import propose_second
    from groundgate.model import Schema
    from groundgate.read.document import Document

    read = Document.from_dict(second.raw["document"], second.raw["text"])
    # The nodes come from the reader of this run and not from an untrusted file.
    read._verified_reading = read._reading_identity()
    rows = propose_second(_layout(first), read, _layout(second), Schema.from_dict(doc["schema"]))
    return [{"id": f"s{i}", **{k: v for k, v in c.items() if k != "basis"}} for i, c in
            enumerate(rows)]  # fmt: skip


def _layout(reading: metrics.Reading) -> Any:
    from groundgate.read.layout import Box, Layout, Word

    words = tuple(Word(start, end, Box(*at)) for start, end, *at in reading.words)
    return Layout("", (), words)


def decide(doc: Json, reading: metrics.Reading, rows: list[Json], policy: Json) -> Json:
    """The result of each fact. A fact with two candidates counts one time. ``empty_cell`` counts
    the keys with a candidate where the page has no value. An admitted one is an escape too."""
    import groundgate as gg

    raw = reading.raw
    receipt = gg.admit(raw["text"], doc["schema"], rows, policy, doubt=raw["doubt"],
                       completeness=raw["completeness"])  # fmt: skip
    want = {(f["field"], f["key"]): f["value"] for f in doc["facts"]}
    found: dict[Any, set[str]] = {k: set() for k in want}
    for d in receipt.decisions:
        what = d.outcome
        if what == "admitted":
            fact = want.get((d.field, d.key))
            good = fact is not None and metrics._equal(d.value, fact, True)
            what = "right" if good else "escapes"
        found.setdefault((d.field, d.key), set()).add(what)
    count: Counter[str] = Counter(facts=len(want))
    for fact, results in found.items():
        if fact not in want:
            count["empty_cell"] += 1
            if "escapes" not in results:
                continue
        order = ("escapes", "right", "needs_verification", "rejected")
        count[next((r for r in order if r in results), "none")] += 1
    return dict(count)


def score(name: str, first: str, second: str) -> Json:
    """The counts of each group of one set, for each extractor, alone and with the second reader."""
    out: dict[str, dict[str, Counter[str]]] = {}
    for doc in goldset.load(name)["documents"]:
        if not doc.get("schema"):
            continue
        a, b = (metrics.Reading(json.loads(goldset.reading_file(name, r, doc["id"]).read_text(
            encoding="utf-8"))) for r in (first, second))  # fmt: skip
        if a.refused or b.refused:
            raise SystemExit(f"{name}: {doc['id']}: a reader refused the document")
        more = propose(doc, a, b)
        runs = {"second reader alone": decide(doc, a, more, {})}
        for extractor in EXTRACTORS:
            rows = extract(doc, a, extractor)
            runs[f"{extractor}, alone"] = decide(doc, a, rows, {})
            runs[f"{extractor}, with the second reader"] = decide(doc, a, rows + more, BOTH)
        for group in ("all", *doc.get("groups", [])):
            for run, counts in runs.items():
                out.setdefault(group, {}).setdefault(run, Counter()).update(counts)
    return {g: {r: dict(sorted(c.items())) for r, c in runs.items()} for g, runs in out.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--first", default="ocr")
    ap.add_argument("--second", default="docling-ocr")
    ap.add_argument("--sets", nargs="+", default=list(SETS), choices=SETS)
    ap.add_argument("--results", type=Path, default=HERE / "results.json")
    args = ap.parse_args()
    results = json.loads(args.results.read_text(encoding="utf-8"))
    for name in args.sets:
        if results["sets"][name]["gold_sha256"] != goldset.digest(goldset.load(name)):
            raise SystemExit(f"{name}: the gold is not the gold of {args.results}")
    results["second_reader"] = {
        "first": args.first,
        "second": args.second,
        "sets": {s: score(s, args.first, args.second) for s in args.sets},
    }
    args.results.write_text(
        json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
