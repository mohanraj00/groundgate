"""Measure the miss rate and the admitted error rate of an extractor on one document family.

The family is made-up invoices, and the extractor is simulated: it makes known errors on some
invoices. The script works in a new temporary folder:

1. It writes a profile, a gold set of 20 labelled invoices and a split file, and runs
   ``groundgate calibrate measure``.
2. It decides 12 more invoices as production documents, adds each receipt to a blind audit log,
   picks the audit documents, writes the labels of a person who did not see the values, and
   runs ``calibrate measure`` again with ``--audit``.

The script calls no model and uses no network.

    uv run python examples/measure-family/run.py
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import groundgate as gg
from groundgate.cli import main as cli

PROFILE = {
    "groundgate_profile": 1,
    "id": "invoice-total",
    "version": "1.0.0",
    "description": "Made-up invoices with a subtotal, a tax and a total due.",
    "kind": None,
    "schema": {
        "fields": {
            "total_due": {
                "type": "integer",
                "minimum": "0",
                "unit": "USD",
                "aliases": ["Total due"],
            },
        }
    },
    "policy": {},
    "routes": [],
    "gold_sha256": None,
}
# The errors of the simulated extractor, by invoice number.
SUBTOTAL_AS_TOTAL = {3, 9, 26}  # it cites the subtotal line as the total
WRONG_DIGIT = {5, 14}  # it changes one digit
MISSED = {7}  # it proposes nothing


def invoice(n: int) -> tuple[str, int]:
    """The text and the total due of invoice ``n``."""
    subtotal = 400 + 37 * n
    tax = subtotal // 10
    total = subtotal + tax
    text = f"Invoice INV-{n:03d}\n\nSubtotal: ${subtotal:,}\nTax: ${tax:,}\nTotal due: ${total:,}\n"
    return text, total


def propose(n: int) -> list[dict[str, Any]]:
    """The candidates of the simulated extractor for invoice ``n``."""
    if n in MISSED:
        return []
    _, total = invoice(n)
    subtotal = 400 + 37 * n
    value, quote, label = total, f"${total:,}", "Total due"
    if n in SUBTOTAL_AS_TOTAL:
        value, quote, label = subtotal, f"${subtotal:,}", "Subtotal"
    elif n in WRONG_DIGIT:
        value = total + 10
    evidence = [
        {"source": "document", "role": "value", "text": quote},
        {"source": "document", "role": "field", "text": label},
    ]
    return [{"id": f"total-{n}", "field": "total_due", "value": str(value), "unit": "USD",
             "evidence": evidence}]  # fmt: skip


def write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = value if isinstance(value, str) else json.dumps(value, indent=1) + "\n"
    path.write_text(body, encoding="utf-8", newline="\n")


def run(*args: str) -> str:
    """Run one groundgate command, print it, and return its output. Stop on a failure."""
    print("$ groundgate " + " ".join(args))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli(list(args))
    if code != 0:
        raise SystemExit(f"the command gave exit {code}")
    return out.getvalue()


def show(report: dict[str, Any], miss_rate: str) -> None:
    """Print the measure of the route. Stop if it differs from the README."""
    field = report["fields"]["total_due"]
    checked = field["routes"]["checked"]
    print(f"  scored labels {field['scored']}, missed {field['missed']}, "
          f"miss rate {field['miss_rate']}, review share {field['review_share']}")  # fmt: skip
    print(f"  admitted {checked['admitted']}, errors {checked['errors']}, "
          f"bound {checked['bound']}, status {checked['status']}")  # fmt: skip
    if (field["miss_rate"], checked["errors"]) != (miss_rate, 0):
        raise SystemExit("the measure differs from the README")


def main() -> None:
    home = Path.cwd()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)  # so that the printed commands have short paths
        try:
            steps(Path())
        finally:
            os.chdir(home)


def steps(work: Path) -> None:
    write(work / "profile.json", PROFILE)
    profile = str(work / "profile.json")

    print("# 1. The gold set: 20 invoices with labels. 4 calibrate, 16 test.\n")
    gold, labels, split = work / "gold", {}, {}
    for n in range(1, 21):
        name = f"inv-{n:03d}"
        text, total = invoice(n)
        write(gold / "docs" / f"{name}.txt", text)
        write(gold / "candidates" / f"{name}.json", propose(n))
        labels[name] = {"total_due": str(total)}
        split[name] = "calibration" if n <= 4 else "test"
    write(gold / "labels.json", {"groundgate_gold": 1, "labels": labels})
    write(work / "split.json", {"groundgate_split": 1, "documents": split})
    measure = ["calibrate", "measure", "--profile", profile, "--gold", str(gold),
               "--split", str(work / "split.json"), "--date", "2026-12-01"]  # fmt: skip
    run(*measure, "--out", str(work / "gold-report"))
    show(json.loads((work / "gold-report" / "report.json").read_text(encoding="utf-8")), "0.25")

    print("\n# 2. Production: 12 more invoices, each one in the blind audit log.\n")
    audit = work / "audit"
    write(audit / "audit.json", {"groundgate_audit": 1, "seed": "2026-12-audit"})
    for n in range(21, 33):
        name = f"inv-{n:03d}"
        text, _ = invoice(n)
        receipt = gg.admit(text, None, propose(n), document_id=name, profile=PROFILE)
        write(work / "receipts" / f"{name}.json", receipt.to_dict())
        write(audit / "docs" / f"{name}.txt", text)
        write(audit / "candidates" / f"{name}.json", propose(n))
        with contextlib.redirect_stdout(io.StringIO()):
            cli(["calibrate", "audit", "add", "--audit", str(audit), "--name", name,
                 "--receipt", str(work / "receipts" / f"{name}.json")])  # fmt: skip
    print("$ groundgate calibrate audit add ... (12 times)")
    run("calibrate", "audit", "pick", "--audit", str(audit), "--profile", profile,
        "--out", str(work / "pick.json"))  # fmt: skip
    pick = json.loads((work / "pick.json").read_text(encoding="utf-8"))
    print(f"  picked {len(pick['picks'])} documents, {len(pick['tasks'])} tasks")

    # The labeler reads each picked document and writes the right total. The task gives
    # no proposed value, so the label is blind.
    rows = []
    for task in pick["tasks"]:
        _, total = invoice(int(task["document"][4:]))
        rows.append(gg.jcs({"groundgate_audit_label": 1, "document": task["document"],
                            "profile": task["profile"], "field": task["field"],
                            "key": task["key"], "value": str(total),
                            "labeler": "ana", "date": "2026-12-03"}))  # fmt: skip
    write(audit / "labels.jsonl", "".join(row + "\n" for row in rows))

    print("\n# 3. Measure again, with the blind audit labels.\n")
    run(*measure, "--audit", str(audit), "--out", str(work / "audit-report"))
    report = json.loads((work / "audit-report" / "report.json").read_text(encoding="utf-8"))
    show(report, "0.1786")
    (route,) = report["audit"]["routes"]
    print(f"  audit: {report['audit']['documents']} documents, admitted {route['admitted']}, "
          f"errors {route['errors']}, bound {route['bound']}, next rate "
          f"{report['audit']['rate']}")  # fmt: skip


if __name__ == "__main__":
    main()
