"""Compare the readers of the bench with their newest releases (#887).

    python bench/readers/watch.py                    # print the text of the issue, or nothing
    python bench/readers/watch.py --month 2026-12 --open   # also write the issue of the month

``tracked.json`` names each reader with its package or repository, its pinned version and its
licence. The script needs no package and no model. With ``--open``, it starts ``gh``, and the token
of ``gh`` needs ``issues: write``. ``.github/workflows/reader-releases.yml``
runs it each month.

The answers of the package index and of GitHub are untrusted input, and they go into an issue. So
a version must have the form of a version, a date the form of a date, and a licence keeps only
plain characters and at most 80 of them.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
FORMAT = "tracked-readers@1"
LIMIT = 64 * 2**20  # bytes of one answer: the index gives each file of each release
_VERSION = re.compile(r"v?([0-9][0-9A-Za-z.+!_-]{0,63})")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_NAME = re.compile(r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)?")
Json = dict[str, Any]
Fetch = Callable[[str], Any]


class WatchError(ValueError):
    """The list or an answer does not have the form that the script needs."""


def load(path: Path = HERE / "tracked.json") -> list[Json]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("format") != FORMAT:
        raise WatchError(f"{path.name}: the format must be {FORMAT}")
    for reader in raw["readers"]:
        places = [reader[k] for k in ("pypi", "github") if k in reader]
        if set(reader) - {"pypi", "github"} != {"name", "pin", "licence"} or len(places) != 1:
            raise WatchError(f"{path.name}: {reader.get('name')} needs name, pin, licence and "
                             "one of pypi and github")  # fmt: skip
        if not _NAME.fullmatch(places[0]):
            raise WatchError(f"{path.name}: {places[0]!r} is not a package or a repository")
    readers: list[Json] = raw["readers"]
    return readers


def fetch(url: str) -> Any:
    """The JSON at ``url``. Only the API of GitHub gets the token."""
    headers = {"Accept": "application/json", "User-Agent": "reader-release-watch"}
    token = os.environ.get("GH_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as got:
        data = got.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise WatchError(f"{url}: the answer has more than {LIMIT} bytes")
    return json.loads(data)


def _plain(text: object) -> str:
    """The first line of a licence text, with plain characters only."""
    line = next((x for x in str(text or "").splitlines() if x.strip()), "")
    return re.sub(r"[^A-Za-z0-9 .,+()/-]", "", line).strip()[:80].strip() or "unknown"


def newest(reader: Json, get: Fetch = fetch) -> Json:
    """The newest release of ``reader``: its version, its date and its licence."""
    if "pypi" in reader:
        found = get(f"https://pypi.org/pypi/{reader['pypi']}/json")
        info, files = found["info"], found["urls"]
        version, when = info["version"], files[0]["upload_time_iso_8601"] if files else ""
        licence = info.get("license_expression") or info.get("license")
    else:
        base = f"https://api.github.com/repos/{reader['github']}"
        found = get(f"{base}/releases/latest")
        version, when = found["tag_name"], found["published_at"]
        # The licence at the tag: the default branch can have another one.
        ref = urllib.parse.quote(str(version), safe="")
        licence = get(f"{base}/license?ref={ref}")["license"]["spdx_id"]
    named, day = _VERSION.fullmatch(str(version)), _DATE.match(str(when))
    if named is None or day is None:
        raise WatchError(f"{reader['name']}: the newest release has no version or no date")
    return {"version": named.group(1), "date": day.group(), "licence": _plain(licence)}


def order(version: str) -> tuple[int, ...]:
    """The numbers of a release version, with no zeros at the end: 5.5 and 5.5.0 are equal. The
    two sources give the newest release that is not a test version."""
    numbers = [int(n) for n in re.findall(r"[0-9]+", version)]
    while numbers and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers)


def compare(readers: Sequence[Json], found: Sequence[Json]) -> list[Json]:
    """The readers with a release that is newer than the pin."""
    return [
        {"name": reader["name"], "pin": reader["pin"], **new, "old_licence": reader["licence"]}
        for reader, new in zip(readers, found, strict=True)
        if order(new["version"]) > order(reader["pin"])
    ]


def body(rows: Sequence[Json]) -> str:
    """The text of the issue."""
    lines = [
        "These readers of the reader bench have a release that is newer than the pin in "
        "`bench/readers/tracked.json`.",
        "",
        "| Reader | Pinned | New | Release date | Licence |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {r['name']} | {r['pin']} | {r['version']} | {r['date']} | {r['licence']} |"
        for r in rows
    ]
    for r in rows:
        if r["licence"] != r["old_licence"]:
            lines += ["", f"**The licence text of {r['name']} changed**, from "
                          f"`{r['old_licence']}` to `{r['licence']}`. Read it before an "
                          "upgrade."]  # fmt: skip
    lines += ["", "To move a pin, run the bench with the new version, and commit the new "
                  "`results.json` and `tracked.json` in one PR."]  # fmt: skip
    return "\n".join(lines) + "\n"


def _gh(args: list[str], text: str = "") -> str:
    run = subprocess.run(["gh", *args], input=text, capture_output=True, text=True, check=False)
    if run.returncode != 0:
        raise WatchError(f"gh {args[0]} {args[1]} failed: {run.stderr.strip()[:500]}")
    return run.stdout


def write_issue(month: str, text: str, gh: Callable[[list[str], str], str] = _gh) -> str:
    """Update the issue of ``month``, or open it when it does not exist. Only an issue that the
    workflow opened counts, because each person can open an issue with the same title."""
    title = f"New releases of the bench readers, {month}"
    listed = gh(["issue", "list", "--state", "all", "--limit", "100", "--app", "github-actions",
                 "--search", f'in:title "{title}"', "--json", "number,title"], "")  # fmt: skip
    numbers = [i["number"] for i in json.loads(listed) if i["title"] == title]
    if numbers:
        number = str(min(numbers))
        gh(["issue", "edit", number, "--body-file", "-"], text)
        return f"updated the issue {number}"
    return gh(["issue", "create", "--title", title, "--label", "benchmark",
               "--body-file", "-"], text).strip()  # fmt: skip


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--month", help="the month of the issue, for example 2026-12")
    p.add_argument("--open", action="store_true", help="write the issue with gh")
    args = p.parse_args(argv)
    if args.open and not re.fullmatch(r"[0-9]{4}-[0-9]{2}", args.month or ""):
        p.error("--open needs --month YYYY-MM")
    readers = load()
    rows = compare(readers, [newest(reader) for reader in readers])
    if not rows:
        print("no reader has a newer release", file=sys.stderr)
        return 0
    text = body(rows)
    print(text)
    if args.open:
        print(write_issue(args.month, text), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
