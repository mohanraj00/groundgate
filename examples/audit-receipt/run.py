"""Audit a past decision: derive its receipt again, byte for byte, from the stored inputs.

The script works in a new temporary folder. Step 1 is the run of last year: it admits the
values of a made-up grant letter and keeps the packet in a store. Step 2 is the audit: it reads
the inputs back, decides again, and compares the bytes of the new receipt with the stored
receipt. Step 3 shows what the audit finds when a copy of the receipt was changed. The script
calls no model and uses no network.

    uv run python examples/audit-receipt/run.py
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
from pathlib import Path

import groundgate as gg
from groundgate.cli import main as cli
from groundgate.store import FolderStore
from groundgate.store.packets import admit_packet, load_packet

TEXT = (
    "Grant award letter\n\n"
    "The total award is $250,000 for the period of performance.\n"
    "Indirect costs are limited to 10% of direct costs.\n"
    "The first payment of up to $60,000 is due on approval of the work plan.\n"
)
SCHEMA = {
    "fields": {
        "total_award": {"type": "integer", "unit": "USD", "aliases": ["total award"]},
        "first_payment": {"type": "integer", "unit": "USD", "aliases": ["first payment"]},
    }
}
CANDIDATES = [
    {
        "id": "award",
        "field": "total_award",
        "value": "250000",
        "unit": "USD",
        "evidence": [
            {"source": "document", "role": "value", "text": "$250,000"},
            {"source": "document", "role": "field", "text": "total award"},
        ],
    },
    {
        "id": "payment",
        "field": "first_payment",
        "value": "60000",
        "unit": "USD",
        "evidence": [
            {"source": "document", "role": "value", "text": "$60,000"},
            {"source": "document", "role": "field", "text": "first payment"},
        ],
    },
]


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def main() -> None:
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "store"

        print("# 1. Last year: admit the values and keep the packet.\n")
        with FolderStore(root) as store:
            packet, receipt = admit_packet(
                store, TEXT, SCHEMA, CANDIDATES, document_id="grant-0193"
            )
            manifest = json.loads(store.get("packet@1", packet))
            stored = store.get("receipt@1", manifest["receipt"])
        for d in receipt.decisions:
            print(f"{d.field:<14} {d.value:>7}  {d.outcome:<19} {' '.join(d.codes)}".rstrip())
        print(f"\npacket:  {packet}")
        print(f"receipt: {sha(stored)}\n")

        print("# 2. The audit: read the inputs back and decide again.\n")
        with FolderStore(root) as store:
            found = load_packet(store, packet)
        document_id = found.receipt["document"]["id"]
        again = gg.admit(
            found.text, found.schema, found.candidates, document_id=document_id, **found.inputs()
        )
        derived = gg.jcs(again.to_dict()).encode("utf-8")
        print(f"receipt derived again: {sha(derived)}")
        print(f"same bytes: {derived == stored}\n")
        if derived != stored:
            raise SystemExit("the receipt did not derive again byte for byte")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli(["verify", "--store", str(root), packet])
        print(f"$ groundgate verify --store store {packet[:23]}...")
        print(out.getvalue())
        if code != 0:
            raise SystemExit("verify failed on the stored packet")

        print("# 3. A copy of the receipt says that the first payment was admitted.\n")
        changed = json.loads(stored)
        for decision in changed["decisions"]:
            if decision["field"] == "first_payment":
                decision["outcome"] = "admitted"
                decision["codes"] = []
        check = gg.verify(changed, found.text, found.schema, found.candidates, **found.inputs())
        print(f"verify: {check.ok}")
        for problem in check.problems:
            print(f"  {problem}")
        if check.ok:
            raise SystemExit("verify did not find the changed receipt")


if __name__ == "__main__":
    main()
