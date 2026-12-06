"""Send the doubtful values to a person, keep the answers, and export the facts with citations.

The script works in a new temporary folder. It admits the values of a made-up service
agreement into a store, writes a review task for each flagged value, gives the answers of the
reviewer "ana" through the same calls that the review page makes, resolves the answers, and
exports the facts. The script calls no model and uses no network. To answer the tasks in a
browser, run ``groundgate review serve`` or ``examples/review-page/run.py`` on the same store.

    uv run python examples/review-export/run.py
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from groundgate.cli import main as cli
from groundgate.review.resolve import lines, write_resolution
from groundgate.review.serve import Review
from groundgate.review.tasks import write_tasks
from groundgate.store import FolderStore
from groundgate.store.packets import admit_packet

TEXT = (
    "Service agreement summary\n\n"
    "The monthly fee is $1,200. The setup fee is about $300. "
    "A late charge of $45 applies after the due date.\n"
)
SCHEMA = {
    "fields": {
        "monthly_fee": {"type": "integer", "unit": "USD"},
        "setup_fee": {"type": "integer", "unit": "USD"},
        "late_charge": {"type": "integer", "unit": "USD"},
    }
}


def candidate(cid: str, field: str, value: str, quote: str) -> dict[str, object]:
    return {"id": cid, "field": field, "value": value, "unit": "USD", "evidence": [{"text": quote}]}


CANDIDATES = [
    candidate("monthly", "monthly_fee", "1200", "$1,200"),
    candidate("setup", "setup_fee", "300", "$300"),  # "about" makes it a qualified value
    candidate("late", "late_charge", "54", "$45"),  # two digits in the wrong order
    {  # the right value, but from a web page, not from this document
        "id": "late-web",
        "field": "late_charge",
        "value": "45",
        "unit": "USD",
        "evidence": [
            {
                "source": "external",
                "url": "https://example.org/terms/",
                "retrieved": "2026-09-30",
                "text": "The late charge is $45.",
            }
        ],
    },
]


def main() -> None:
    with tempfile.TemporaryDirectory() as work, FolderStore(Path(work) / "store") as store:
        packet, receipt = admit_packet(store, TEXT, SCHEMA, CANDIDATES, document_id="svc-0021")
        print("# 1. The gate decides each value.\n")
        for d in receipt.decisions:
            print(f"{d.field:<12} {d.value:>5}  {d.outcome:<19} {' '.join(d.codes)}".rstrip())

        print("\n# 2. A task for each value that a person must check.\n")
        fields = {}
        for task_key, task in write_tasks(store, packet).tasks:
            fields[task_key] = task["slot"]["field"]
            print(task["question"])

        print("\n# 3. The answers of the reviewer ana.\n")
        review = Review(store, "ana")
        tasks = {fields[t["task"]]: t["task"] for t in review.queue()["tasks"]}
        answer = {"decision": None, "codes_kept": [], "reason_seen": False, "keys": 1, "ms": 2400}
        review.answer({**answer, "task": tasks["setup_fee"], "verdict": "confirm"})
        at = TEXT.index("$45")
        span = {"start": at, "end": at + 3}
        left = review.answer({**answer, "task": tasks["late_charge"], "verdict": "correct", **span})
        print("setup_fee: confirm")
        print("late_charge: correct, with the span of $45 in the document")
        print(f"open tasks: {len(left['tasks'])}")

        print("\n# 4. Resolve the answers.\n")
        resolved = write_resolution(store, packet, reviewers=["ana"])
        if resolved.key is None or resolved.resolution is None:
            raise SystemExit(f"the resolution failed: {resolved.problems}")
        for line in lines(resolved.resolution):
            print(line)

        print("\n# 5. Export the facts with their citations (facts@2).\n")
        out = Path(work) / "facts.json"
        export = ["export", "--store", str(store.root), packet, "--resolution", resolved.key]
        if cli([*export, "-o", str(out)]) != 0:
            raise SystemExit("the export failed")
        facts = json.loads(out.read_text(encoding="utf-8"))
        print(f"format: {facts['format']}")
        for fact in facts["facts"]:
            span = fact["citation"]["span"]
            cited = TEXT.encode()[span["start"] : span["end"]].decode()
            print(f"{fact['field']:<12} {fact['value']:>5}  {fact['status']:<10} cites {cited!r}")
        if [f["status"] for f in facts["facts"]] != ["corrected", "admitted", "confirmed"]:
            raise SystemExit("the export differs from the README")


if __name__ == "__main__":
    main()
