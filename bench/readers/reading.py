"""One reading of one document, in the form that the metrics read.

    python bench/readers/reading.py READER FILE.pdf [PAGES]

The command reads the file ``REPEATS`` times in this process and writes one JSON object to
stdout. The bench starts one process for each document and reader, so the peak memory is the
memory of that reading, with the child processes of the reader.

A reader is a function in ``READERS``. It takes the path and the pages, and it gives the
``Extracted`` and the ``Document`` of ``groundgate.read.document``. An adapter of an outside
reader gives the same two objects, so the metrics do not know which reader gave them. The two
readers of docling need the folder of its models in the variable ``DOCLING_MODELS``.
"""

from __future__ import annotations

import hashlib
import json
import os
import resource
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPEATS = 3  # R7: the same bytes give the same text digest in 3 reads


def _pdf(path: Path, pages: list[int] | None) -> tuple[Any, Any]:
    from groundgate.read.document import read_document

    return read_document(path, pages)


def _ocr(path: Path, pages: list[int] | None) -> tuple[Any, Any]:
    from groundgate.read.document import read_document

    return read_document(path, pages, ocr=True)


def _audit(path: Path, pages: list[int] | None) -> tuple[Any, Any]:
    from groundgate.read.document import read_document

    return read_document(path, pages, audit=True)


def _docling(path: Path, pages: list[int] | None, ocr: bool = False) -> tuple[Any, Any]:
    from groundgate.adapters.docling import read_docling

    return read_docling(path, pages, artifacts=os.environ["DOCLING_MODELS"], ocr=ocr)


def _docling_ocr(path: Path, pages: list[int] | None) -> tuple[Any, Any]:
    return _docling(path, pages, ocr=True)


def _glm(path: Path, pages: list[int] | None) -> tuple[Any, Any]:
    import challenger

    return challenger.read("glm-ocr", path, pages)


def _paddle(path: Path, pages: list[int] | None) -> tuple[Any, Any]:
    import challenger

    return challenger.read("paddleocr-vl", path, pages)


READERS: dict[str, Callable[[Path, list[int] | None], tuple[Any, Any]]] = {
    "pdf": _pdf,
    "ocr": _ocr,
    "audit": _audit,
    "docling": _docling,
    "docling-ocr": _docling_ocr,
    "glm-ocr": _glm,
    "paddleocr-vl": _paddle,
}
OWN = ("pdf", "ocr", "audit")  # the readers of groundgate, which need no model


def to_json(extracted: Any, document: Any) -> dict[str, Any]:
    """The text, the words with their places, the doubt, the completeness and the nodes."""
    layout = extracted.layout
    return {
        "text": extracted.text,
        "words": []
        if layout is None
        else [
            [w.start, w.end, w.box.page, w.box.x0, w.box.top, w.box.x1, w.box.bottom]
            for w in layout.words
        ],
        "spans": []
        if layout is None
        else [[p.number, p.start, p.end] for p in layout.pages],  # the text of each page
        "doubt": document.doubt,
        "completeness": extracted.completeness,
        "reader": document.reader,
        "document": document.to_dict(),
    }


def peak_bytes() -> int:
    """The highest resident memory of this process or of one of its children."""
    unit = 1 if sys.platform == "darwin" else 1024
    both = (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
    return max(resource.getrusage(who).ru_maxrss for who in both) * unit


def read(reader: str, path: Path, pages: list[int] | None) -> dict[str, Any]:
    """The first reading of ``path``, the text digest and the seconds of each read, and the peak
    memory. A refusal of the reader gives ``refused``, with the limit when an outer limit
    stopped the read."""
    from groundgate.read import ReadError

    digests, seconds, first = [], [], None
    for _ in range(int(os.environ.get("BENCH_REPEATS", REPEATS))):
        start = time.perf_counter()
        try:
            extracted, document = READERS[reader](path, pages)
        except ReadError as e:
            return {"refused": str(e).replace(str(path), path.name), "limit": _limit(e)}
        seconds.append(round(time.perf_counter() - start, 4))
        digests.append(hashlib.sha256(extracted.text.encode()).hexdigest())
        first = first or to_json(extracted, document)
    assert first is not None
    return {**first, "digests": digests, "seconds": seconds, "peak_bytes": peak_bytes()}


def _limit(error: Exception) -> str | None:
    return getattr(error, "limit", None)


def main() -> None:
    reader, path = sys.argv[1], Path(sys.argv[2])
    pages = [int(p) for p in sys.argv[3].split(",")] if len(sys.argv) > 3 else None
    json.dump(read(reader, path, pages), sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
