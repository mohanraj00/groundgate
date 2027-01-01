r"""The recheck on pairs of an old and a new edition, for each reader (#883).

    uv run python bench/readers/change_pairs.py            # the counts in results.json
    uv run python bench/report.py --readers bench/readers/results.json \
        --out bench/readers/RESULTS.md

``change_pairs.json`` has the documents, the facts, the changes and the expected result of each
pair. All of it is written by hand, and no part comes from a run of a reader or of the recheck.
The pair ``year-4`` came after the first run: the gate does not admit the fact that ``year-1``
changes, so ``year-1`` cannot show a missed change.

| Kind | Pairs | The new edition | Expected |
|---|---:|---|---|
| `recapture` | 30 | the same content with another text size, page length or font | no lost quote |
| `recapture: scan` | 10 | the same page as an image | no lost quote |
| `amendment` | 31 | one line changes or goes away | only the facts in ``lost`` lose their quote |
| `move` | 30 | one section is at another place | no lost quote |

For each pair, the reader reads the old edition, and the gate decides one candidate for each fact
with the default policy. Then ``recheck`` checks the admitted facts on the reading of the new
edition. A fact that the gate does not admit from the old edition has no result.

- A **false lost quote** is a fact that must keep its quote, with the outcome ``lost``.
- A **missed change** is a fact that must lose its quote, with the outcome ``same`` or ``moved``.

A third result is possible for both: ``ambiguous``, ``changed_decision`` or ``not_checked``. Such a
fact goes to a person, so the counts give it alone.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import draw  # noqa: E402
from reading import READERS  # noqa: E402

Json = dict[str, Any]
FILE = HERE / "change_pairs.json"
AUDITED = ("pdf", "ocr", "audit")
KEPT = ("same", "moved")


class Style(NamedTuple):
    size: float = 10
    margin: float = 60
    height: float = 400
    font: str = "regular"
    bold: str = "bold"


OLD = Style()
FORMS = {
    "size": Style(size=12, margin=90),
    "length": Style(height=792),
    "font": Style(font="serif", bold="serif-bold", margin=72, height=440),
}


class Pair(NamedTuple):
    id: str
    kind: str
    document: str
    form: str  # the form of the new edition: "old", a name of FORMS or "scan"
    lines: list[str]  # the lines of the new edition
    lost: list[str]


def load() -> Json:
    found: Json = json.loads(FILE.read_text(encoding="utf-8"))
    return found


def _sections(lines: list[str]) -> list[list[str]]:
    out: list[list[str]] = [[]]
    for line in lines:
        if line.startswith("## "):
            out.append([])
        out[-1].append(line)
    return out


def _moved(lines: list[str], section: str, before: str | None) -> list[str]:
    parts = _sections(lines)
    part = next(p for p in parts if p[0] == section)
    parts.remove(part)
    at = len(parts) if before is None else next(i for i, p in enumerate(parts) if p[0] == before)
    parts.insert(at, part)
    return [line for p in parts for line in p]


def pairs(data: Json) -> Iterator[Pair]:
    docs = data["documents"]
    for row in data["recaptures"]:
        name = row["document"]
        for form in (*FORMS, "scan"):
            kind = "recapture: scan" if form == "scan" else "recapture"
            lines = docs[name]["lines"]
            yield Pair(f"recapture-{name}-{form}", kind, name, form, lines, row["lost"])
    for row in data["amendments"]:
        name = row["id"].rpartition("-")[0]
        lines = docs[name]["lines"]
        at = lines.index(row["line"])
        new = [*lines[:at], *([] if row["now"] is None else [row["now"]]), *lines[at + 1 :]]
        yield Pair(f"amendment-{row['id']}", "amendment", name, "old", new, row["lost"])
    for row in data["moves"]:
        name = row["id"].rpartition("-")[0]
        lines = _moved(docs[name]["lines"], row["section"], row["before"])
        yield Pair(f"move-{row['id']}", "move", name, "old", lines, row["lost"])


def pages(lines: list[str], style: Style) -> list[draw.Page]:
    """The lines as pages. A paragraph wraps at the margin, and a table row stays on one line."""
    out = [draw.Page(height=style.height)]
    y = style.margin * 0.6
    right = out[0].width - style.margin

    def down(step: float) -> float:
        nonlocal y
        y += step
        if y > style.height - style.margin * 0.6:
            out.append(draw.Page(height=style.height))
            y = style.margin * 0.6 + style.size
        return y

    table = False
    for line in lines:
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.strip("| ").split("|")]
            font = style.font if table else style.bold
            down(style.size * 1.8)
            out[-1].text(style.margin, y, cells[0], style.size, font=font)
            for c, cell in enumerate(cells[1:], 1):
                x = style.margin + 120 + c * 110
                out[-1].text(x, y, cell, style.size, font=font, right=True)
            table = True
            continue
        table = False
        mark, _, title = line.partition(" ")
        if mark in ("#", "##"):
            size = style.size * (1.5 if mark == "#" else 1.2)
            down(size * 2)
            out[-1].text(style.margin, y, title, size, font=style.bold)
            continue
        row = ""
        down(style.size * 0.6)
        for word in line.split():
            longer = f"{row} {word}".strip()
            if draw.width(longer, style.size, style.font) > right - style.margin:
                down(style.size * 1.3)
                out[-1].text(style.margin, y, row, style.size, font=style.font)
                longer = word
            row = longer
        down(style.size * 1.3)
        out[-1].text(style.margin, y, row, style.size, font=style.font)
    return out


def edition(lines: list[str], form: str) -> bytes:
    drawn = pages(lines, FORMS.get(form, OLD))
    return draw.pdf(draw.scan(drawn, 200) if form == "scan" else drawn)


def _slug(label: str) -> str:
    return label.lower().replace(" ", "_")


def _table(lines: list[str]) -> list[str]:
    """The headings of the values in the table of a document."""
    first = next(line for line in lines if line.startswith("|"))
    return [cell.strip() for cell in first.strip("| ").split("|")][1:]


def schema(doc: Json) -> Json:
    fields: Json = {}
    for label, key, at in doc["facts"].values():
        field: Json = {"type": "number", "aliases": [label]}
        if key is not None:
            field["keys"] = _table(doc["lines"])
        if "[$" in at:
            field["unit"] = "USD"
        fields[_slug(label)] = field
    return {"fields": fields}


def _item(text: str, start: int, end: int, **more: Any) -> Json:
    a = len(text[:start].encode("utf-8"))
    quote = text[start:end]
    return {"start": a, "end": a + len(quote.encode("utf-8")), "text": quote, **more}


def _pattern(text: str) -> str:
    return r"\s+".join(re.escape(word) for word in text.split())


def candidates(doc: Json, text: str) -> list[Json]:
    """One candidate for each fact whose printed text is one time in the old text."""
    out = []
    for name, (label, key, at) in doc["facts"].items():
        before, rest = at.split("[")
        value, after = rest.split("]")
        space = [r"\s+" if s[:1] == " " or s[-1:] == " " else "" for s in (before, after)]
        pattern = (f"(?<!\\S)({_pattern(before)}){space[0]}({_pattern(value)})"
                   f"{space[1]}{_pattern(after)}") if before.strip() else ""  # fmt: skip
        found = list(re.finditer(pattern, text))
        if len(found) != 1:
            continue
        start = found[0].start(1)
        words = re.compile(_pattern(label)).match(text, start)
        assert words is not None
        cited = [_item(text, *found[0].span(2)), _item(text, *words.span(), role="field")]
        row: Json = {"id": name, "field": _slug(label), "value": value.strip("$"),
                     "evidence": cited}  # fmt: skip
        if value.startswith("$"):
            row["unit"] = "USD"
        if key is not None:
            heads = list(re.finditer(_pattern(" ".join(_table(doc["lines"]))), text[:start]))
            if len(heads) != 1:
                continue
            where = text.index(key, heads[0].start())
            row["key"] = key
            cited.append(_item(text, where, where + len(key), role="key"))
        out.append(row)
    return out


def _put(store: Any, reader: str, data: bytes, folder: Path, name: str) -> tuple[str, Json]:
    """Write the reading of ``data`` into the store. Give its key and its pin."""
    from groundgate.store.packets import write_reading

    path = folder / f"{name}.pdf"
    path.write_bytes(data)
    extracted, document = READERS[reader](path, None)
    k = write_reading(store, data, "pdf", document.reader, document.options, extracted, document)
    pin = {"groundgate_pin": 1, "source_sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
           "retrieved": "2026-12-01", "origin": "supplied"}  # fmt: skip
    return k, pin


def check(reader: str, pair: Pair) -> Json:
    """The outcome of each fact of one pair."""
    from groundgate.store import FolderStore
    from groundgate.store.packets import admit_packet
    from groundgate.store.recheck import _Reading, recheck

    doc = load()["documents"][pair.document]
    with tempfile.TemporaryDirectory() as name, FolderStore(Path(name) / "store") as store:
        folder = Path(name)
        k, pin = _put(store, reader, edition(doc["lines"], "old"), folder, "old")
        old = _Reading(store, k)
        packet, receipt = admit_packet(
            store, old.text, schema(doc), candidates(doc, old.text), reading=k, pin=pin,
            doubt=old.document.doubt or None, places=old.places,
            completeness=old.obj["completeness"],
        )  # fmt: skip
        decided = {d.candidate_id: d.outcome for d in receipt.decisions}
        found = {"facts": {f: decided.get(f, "no candidate") for f in doc["facts"]}, "report": {}}
        if "admitted" in decided.values():
            new, pin = _put(store, reader, edition(pair.lines, pair.form), folder, "new")
            report = recheck(store, packet, new, pin)
            found["report"] = {
                f["candidate_id"]: [f["outcome"], f["reason"]] for f in report["facts"]
            }
        return found


def count(pair: Pair, found: Json) -> tuple[Counter[str], list[Json]]:
    """The counts of one pair, and each fact with another outcome than the expected one."""
    out: Counter[str] = Counter(pairs=1, facts=len(found["facts"]), admitted=len(found["report"]))
    other = []
    for fact, (outcome, reason) in found["report"].items():
        changed = fact in pair.lost
        good = ("lost",) if changed else KEPT
        bad = KEPT if changed else ("lost",)
        name = "changed" if changed else "unchanged"
        out[name] += 1
        if outcome in good:
            out[f"{name}_right"] += 1
            continue
        out[("missed_change" if changed else "false_lost") if outcome in bad
            else f"{name}_other"] += 1  # fmt: skip
        other.append({"pair": pair.id, "fact": fact, "changed": changed, "outcome": outcome,
                      "reason": reason})  # fmt: skip
    return out, other


def score(reader: str, rows: list[Pair], jobs: int) -> Json:
    with ProcessPoolExecutor(jobs) as pool:
        found = list(pool.map(partial(check, reader), rows))
    kinds: dict[str, Counter[str]] = {}
    other: list[Json] = []
    for pair, result in zip(rows, found, strict=True):
        counts, more = count(pair, result)
        kinds.setdefault(pair.kind, Counter()).update(counts)
        other += more
    return {"kinds": {k: dict(sorted(c.items())) for k, c in kinds.items()}, "other": other}


def set_digest() -> str:
    """The digest of the hand-written file. A change of a pair or a result changes it."""
    raw = json.dumps(load(), sort_keys=True, ensure_ascii=False).encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def main() -> None:
    import reader_bench

    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--readers", nargs="+", default=list(AUDITED), choices=list(READERS))
    ap.add_argument("--results", type=Path, default=HERE / "results.json")
    ap.add_argument("--jobs", type=int, default=3)
    args = ap.parse_args()
    data = load()
    rows = list(pairs(data))
    results = json.loads(args.results.read_text(encoding="utf-8"))
    results["change_pairs"] = {
        "about": data["about"],
        "set_sha256": set_digest(),
        "run": reader_bench.origin(),
        "readers": {reader: score(reader, rows, args.jobs) for reader in args.readers},
    }
    reader_bench._dump(args.results, results)


if __name__ == "__main__":
    main()
