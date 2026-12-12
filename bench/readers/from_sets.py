"""Make two gold files of this bench from sets that already have checked labels.

    uv run python bench/readers/from_sets.py

| File | From | The label gives |
|---|---|---|
| `sets/fields.json` | the development split of `bench/requested4` | the value, the page and the printed form |
| `sets/statements.json` | `bench/acfr` and `bench/acfr2` | the value |

No value comes from a run of this bench. The labels have no box. So this script looks for the
printed form on the page with the text search of pdfium, which is not a reader of the bench. For
`statements` it takes the first statement page that prints the amount. Each place of the form on
the page is a gold box, because the label does not tell them apart.

The script needs the pinned PDFs in `.cache/pdf/<sha256>.pdf`.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import goldset
from metrics import number

BENCH = goldset.HERE.parent
Json = dict[str, Any]
# a number as a page prints it: groups with a comma or a space, and a decimal part
_PRINTED = re.compile(r"[0-9]{1,3}(?:[, ][0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?")

_PLAIN = re.compile(r"[0-9][0-9,]*(?:\.[0-9]+)?")


def printed(note: str, value: str) -> str | None:
    """The first number after ``Printed:`` that is the value of the label, in units, thousands or
    millions. The sign is not compared, because a label gives a cost as a positive amount."""
    if not re.fullmatch(r"-?[0-9.]+", value):
        return value
    want = abs(Decimal(value))
    for pattern in (_PRINTED, _PLAIN):  # "-40 105" is two numbers and not a group of digits
        for m in pattern.finditer(note.partition("Printed:")[2]):
            got = Decimal(re.sub("[, ]", "", m.group()))
            if any(got * 10**scale == want for scale in (0, 3, 6)):
                return m.group()
    return None


def forms(value: str) -> list[str]:
    """How a statement can print the amount ``value``: in units, thousands or millions."""
    whole = abs(int(Decimal(value)))
    return [f"{whole // 10**s:,}" for s in (0, 3, 6) if whole % 10**s == 0]


def boxes(path: Path, page: int, text: str) -> tuple[list[list[float]], str | None]:
    """The box of each place of ``text`` on the page, and the number there with its sign."""
    import pypdfium2

    middle = r"\s*".join(map(re.escape, text.split()))
    pattern = re.compile(rf"(?<![\w])(?<![0-9][.,]){middle}(?![\w])(?![.,][0-9])")
    document: Any = pypdfium2.PdfDocument(path)
    try:
        sheet = document[page - 1]
        if sheet.get_rotation():
            return [], None
        left, _, _, top = sheet.get_cropbox()
        layer = sheet.get_textpage()
        full = layer.get_text_range()
        found, signed = [], set()
        for m in pattern.finditer(full):
            chars = [
                layer.get_charbox(i, loose=True) for i in range(*m.span()) if not full[i].isspace()
            ]
            x0, y0 = min(c[0] for c in chars), min(c[1] for c in chars)
            x1, y1 = max(c[2] for c in chars), max(c[3] for c in chars)
            found.append([round(v, 2) for v in (x0 - left, top - y1, x1 - left, top - y0)])
            signed.add(number(m.group(), full[max(0, m.start() - 4) : m.start()]))
        return found, signed.pop() if len(signed) == 1 else None
    finally:
        document.close()


def _value(path: Path, page: int, text: str, n: int) -> Json:
    places, signed = boxes(path, page, text)
    return {"id": f"v{n}", "page": page, "text": text, "number": signed, "boxes": places}


def _pdf(sha256: str) -> Path:
    return goldset.CACHE / "pdf" / f"{sha256.removeprefix('sha256:')}.pdf"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _doc(name: str, group: str, url: str, path: Path, values: list[Json], **more: Any) -> Json:
    pages = sorted({v["page"] for v in values})
    source = {"url": url, "sha256": path.stem}
    return {
        "id": name,
        "groups": [group],
        "source": source,
        "pages": pages,
        "values": values,
        **more,
    }


def fields() -> Json:
    home = BENCH / "requested4"
    manifest = _read(home / "manifest.json")
    labels = {d["id"]: d["fields"] for d in _read(home / "labels.json")["documents"]}
    docs = []
    for member in manifest["documents"]:
        if member["split"] != "development":
            continue
        path = _pdf(member["source_sha256"])
        values: list[Json] = []
        facts = []
        for label in labels[member["id"]]:
            if label["status"] != "present":
                continue
            one = label["values"][0]
            text = printed(label["note"], one["value"])
            if text is None:
                print(f"{member['id']} {label['field']}: no printed form in the note")
                continue
            values.append(_value(path, label["page"], text, len(values)))
            facts.append({"field": label["field"], "key": label["key"], **one})
        if values:
            schema = manifest["schemas"][member["kind"]]
            docs.append(
                _doc(member["id"], member["kind"], member["source"], path, values,
                     schema=schema, facts=facts)
            )  # fmt: skip
    about = (
        "Requested fields of public PDFs: the development split of bench/requested4, with the "
        "pages that have a labeled value."
    )
    return {"format": goldset.FORMAT, "name": "fields", "about": about, "documents": docs}


def statements() -> Json:
    docs = []
    for name in ("acfr", "acfr2"):
        sys.path.insert(0, str(BENCH / name))
        spec = importlib.util.spec_from_file_location(f"{name}_m", BENCH / name / "measure.py")
        assert spec is not None and spec.loader is not None
        measure = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(measure)
        labels = _read(BENCH / name / "labels.json")
        right = [f for key, f in measure.facts().items() if labels[key]["verdict"] == "right"]
        schema = _read(BENCH / name / "schema.json")
        for source in _read(BENCH / name / "sources.json")["sources"]:
            path = _pdf(source["sha256"])
            values: list[Json] = []
            facts = []
            for fact in right:
                if fact["doc"] != source["id"]:
                    continue
                places = [
                    (page, text)
                    for text in forms(fact["value"])
                    for page in source["select"]["pages"]
                    if boxes(path, page, text)[0]
                ]
                if not places:
                    print(f"{source['id']} {fact['field']}: the amount is not on a page")
                    continue
                page, text = places[0]
                values.append(_value(path, page, text, len(values)))
                facts.append({k: fact[k] for k in ("field", "key", "value")} | {"unit": "USD"})
            if values:
                docs.append(
                    _doc(source["id"], name, source["url"], path, values,
                         schema=schema, facts=facts)
                )  # fmt: skip
    about = (
        "Totals in the statement tables of state annual reports: the values of bench/acfr and "
        "bench/acfr2 that a person found right."
    )
    return {"format": goldset.FORMAT, "name": "statements", "about": about, "documents": docs}


if __name__ == "__main__":
    for make in (fields, statements):
        gold = make()
        values = [v for d in gold["documents"] for v in d["values"]]
        goldset.save(gold)
        print(
            f"{gold['name']}: {len(gold['documents'])} documents, {len(values)} values, "
            f"{sum(len(v['boxes']) == 1 for v in values)} with one place, "
            f"{sum(not v['boxes'] for v in values)} with no place"
        )
