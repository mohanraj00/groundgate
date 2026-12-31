"""The format of a bench set for readers: ``reader-set@1``.

A set is one JSON file in ``sets/``. The file of a generated set has only ``made``, the module
of this folder whose ``gold()`` gives the set, and ``gold_sha256``, the digest of that set. Thus a
change of a generator, or of a package that it uses, cannot change a frozen set with no notice.

A set has this form. It names each document, and it gives what a correct reading
of the document has. Nothing in it comes from a run of a reader that the bench measures.

```json
{"format": "reader-set@1", "name": "...", "about": "...",
 "documents": [
  {"id": "...", "groups": ["..."],
   "source": {"url": "https://...", "sha256": "..."},
   "pages": [1, 4],
   "values": [{"id": "...", "page": 4, "text": "4,166", "number": "-4166",
               "boxes": [[x0, top, x1, bottom]], "row": "...", "column": "..."}],
   "schema": {"fields": {}}, "facts": [{"field": "...", "key": null, "value": "...", "unit": null}],
   "content": [1, 4], "blank": [5],
   "reasons": {"4": "ocr_off"},
   "hidden": [{"page": 1, "text": "...", "number": "..."}]}]}
```

- ``source`` has ``url`` and ``sha256``, or ``made`` with the name of a generator of ``MADE`` and
  the ``sha256`` of the file that it gives. The hash is null when the file has rendered images,
  because the pixels can change with the renderer.
- ``pages`` are the pages to read, or null for all pages.
- ``values``: each printed value. ``text`` is the exact text. A run of spaces in it matches any run
  of spaces. ``number`` is the value as the page prints it, with its sign, or null. ``boxes`` are
  the places where the page prints that text and the label does not tell them apart. An empty list
  says that the place is not known, and the bench then checks the page only. ``row`` and ``column``
  are the texts of the row label and the column heading, when the value is in a table cell. A column
  with headings on more than one level has a list of them.
- ``schema`` and ``facts`` give the gate metrics of the extractor ``structure``.
- ``content`` are the pages that print something, and ``blank`` the pages that print nothing. A
  reader that gets no text from a page with content must give that page as missing (SPEC §4.16),
  and it must not give a blank page as missing.
- ``reasons``: the reason (SPEC §4.16) of a page that gives no text, by page number.
- ``hidden``: text in the file that a person cannot see. ``number`` is its value, when it has one.
- ``groups`` divide a set in the report, for example one group for each level of damage.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import sys
from http.client import HTTPException
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
SETS = HERE / "sets"
CACHE = HERE / ".cache"
FORMAT = "reader-set@1"

# The modules of this folder that make documents: ``make(document ID)`` gives the bytes of a PDF.
MADE = ("smoke", "reports", "forms", "faults", "long_statements", "signed_amounts")


class SourceError(ValueError):
    """The document is not available, or it is not the pinned document."""


def names() -> list[str]:
    return sorted(p.stem for p in SETS.glob("*.json"))


def reading_file(name: str, reader: str, doc: str) -> Path:
    """The file that keeps a reading of one document of the set ``name``."""
    return CACHE / "readings" / name / reader / f"{doc}.json"


def load(name: str) -> dict[str, Any]:
    path = SETS / f"{name}.json"
    found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if found.get("format") != FORMAT or found.get("name") != name:
        raise SystemExit(f"{path}: not a {FORMAT} file with the name {name}")
    if "made" in found:
        pin, found = found["gold_sha256"], _module(found["made"]).gold()
        if digest(found) != pin:
            raise SystemExit(f"{path}: the generator gives {digest(found)}, and the pin is {pin}")
    ids = [d["id"] for d in found["documents"]]
    if len(set(ids)) != len(ids):
        raise SystemExit(f"{path}: a document ID occurs two times")
    return found


def _module(name: str) -> Any:
    if name not in MADE:
        raise SourceError(f"no generator has the name {name}")
    return importlib.import_module(name)


def freeze(name: str) -> None:
    """Write the pin of the generated set ``name``."""
    pin = digest(_module(name).gold())
    save({"format": FORMAT, "name": name, "made": name, "gold_sha256": pin})


def save(gold: dict[str, Any]) -> None:
    path = SETS / f"{gold['name']}.json"
    path.parent.mkdir(exist_ok=True)
    head = json.dumps({k: v for k, v in gold.items() if k != "documents"}, ensure_ascii=False)
    if "documents" in gold:  # one line for each document
        lines = ",\n".join(json.dumps(d, ensure_ascii=False) for d in gold["documents"])
        head = f'{head[:-1]}, "documents": [\n{lines}\n]}}'
    path.write_text(head + "\n", encoding="utf-8")


def digest(gold: dict[str, Any]) -> str:
    raw = json.dumps(gold, sort_keys=True, ensure_ascii=False).encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def source(doc: dict[str, Any]) -> bytes:
    """The bytes of the document, from its generator, the cache or its URL. ``SourceError`` when
    the bytes do not have the pinned hash."""
    origin = doc["source"]
    if "made" in origin:
        data = _module(origin["made"]).make(doc["id"])
    else:
        path = CACHE / "pdf" / f"{origin['sha256']}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        sys.path.insert(0, str(HERE.parent))
        from fetch import download  # bench/fetch.py

        try:
            data = download(origin["url"], path)
        except (OSError, HTTPException) as e:  # the second one: the connection stopped
            raise SourceError(f"{doc['id']}: the download failed ({type(e).__name__})") from e
    want = origin["sha256"]
    got = hashlib.sha256(data).hexdigest()
    if want is not None and got != want:
        if "made" not in origin:
            path.unlink()
        raise SourceError(f"{doc['id']}: the file has sha256 {got}, and the pin is {want}")
    return bytes(data)
