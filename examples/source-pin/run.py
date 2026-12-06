"""Pin a source document, then find an edition change with ``groundgate store check``.

The script works in a new temporary folder and prints each command before its output. It calls
no model and uses no network: the URL in the pin is a record, and nothing fetches it.

    uv run python examples/source-pin/run.py
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
from pathlib import Path

from groundgate.cli import main

URL = "https://example.org/permits/fees.txt"
EDITION_1 = "Revised October 2026"
EDITION_2 = "Revised March 2027"
SCHEMA = {
    "fields": {
        "application_fee": {"type": "integer", "unit": "USD", "aliases": ["Application fee"]},
        "renewal_fee": {"type": "integer", "unit": "USD", "aliases": ["Renewal fee"]},
    }
}


def notice(edition: str, application: int, renewal: int) -> str:
    """A made-up fee notice. The edition line is the marker that the pin records."""
    return (
        "Schedule of Permit Fees\n"
        f"{edition}\n\n"
        f"Application fee\t${application}\n"
        f"Renewal fee\t${renewal}\n"
    )


def candidates(application: int, renewal: int) -> list[dict[str, object]]:
    """The values that an extractor proposes for one edition, each with its quotes."""
    out: list[dict[str, object]] = []
    for field, label, value in (
        ("application_fee", "Application fee", application),
        ("renewal_fee", "Renewal fee", renewal),
    ):
        out.append(
            {
                "id": field,
                "field": field,
                "value": str(value),
                "unit": "USD",
                "evidence": [
                    {"source": "document", "role": "value", "text": f"${value}"},
                    {"source": "document", "role": "field", "text": label},
                ],
            }
        )
    return out


def run(*args: str, want: int = 0) -> str:
    """Run one groundgate command, print it and its output, and return the output. Stop if the
    exit code is not ``want``."""
    print("$ groundgate " + " ".join(f'"{a}"' if " " in a else a for a in args))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(list(args))
    text = out.getvalue()
    print(text, end="")
    print(f"(exit {code})\n")
    if code != want:
        raise SystemExit(f"the command gave exit {code}, not {want}")
    return text.strip()


def write(name: str, value: object) -> None:
    body = value if isinstance(value, str) else json.dumps(value, indent=1) + "\n"
    Path(name).write_text(body, encoding="utf-8", newline="\n")


def main_() -> None:
    home = Path.cwd()
    with tempfile.TemporaryDirectory() as work:
        os.chdir(work)
        try:
            steps()
        finally:
            os.chdir(home)


def steps() -> None:
    write("schema.json", SCHEMA)
    fetched = ["--origin", "fetched", "--url", URL]

    print("# 1. Pin the October 2026 edition, read it and admit its values.\n")
    write("fees.txt", notice(EDITION_1, 90, 45))
    write("candidates-1.json", candidates(90, 45))
    pin = ["--retrieved", "2026-11-02", "--edition", EDITION_1]
    write("pin-1.json", run("store", "pin", "--store", "store", "fees.txt", *fetched, *pin) + "\n")
    reading = run("read", "--store", "store", "fees.txt", "-o", "doc.txt")
    store = ["--store", "store", "--reading", reading]
    run("admit", "doc.txt", "schema.json", "candidates-1.json", *store, "--pin", "pin-1.json")
    run("store", "check", "--store", "store")

    print("# 2. The publisher puts a new edition at the same URL. The weekly job reads it")
    print("#    again and admits its values with the pin that it keeps for this source.\n")
    write("fees.txt", notice(EDITION_2, 110, 45))
    write("candidates-2.json", candidates(110, 45))
    reading = run("read", "--store", "store", "fees.txt", "-o", "doc.txt")
    store = ["--store", "store", "--reading", reading]
    run("admit", "doc.txt", "schema.json", "candidates-2.json", *store, "--pin", "pin-1.json")
    found = run("store", "check", "--store", "store", want=1)
    if "edition_marker_missing" not in found or "has other bytes" not in found:
        raise SystemExit("store check did not find the edition change")

    print("# 3. Pin the new edition, admit again, and verify the new packet.\n")
    pin = ["--retrieved", "2027-03-09", "--edition", EDITION_2]
    write("pin-2.json", run("store", "pin", "--store", "store", "fees.txt", *fetched, *pin) + "\n")
    packet = run(
        "admit", "doc.txt", "schema.json", "candidates-2.json", *store, "--pin", "pin-2.json"
    )
    run("verify", "--store", "store", packet)


if __name__ == "__main__":
    main_()
