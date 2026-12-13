"""Read a PDF with Docling, as a reading that ``admit`` and the store take (#878). Experimental.

>>> from groundgate.adapters.docling import read_docling      # doctest: +SKIP
>>> extracted, document = read_docling("report.pdf", artifacts="models")

Docling (https://github.com/docling-project/docling) finds the blocks and the tables of a page
with two models. This adapter writes the text itself from the items of the ``DoclingDocument``, in
reading order, so the places, the doubt and the nodes refer to the same text. It does not use the
Markdown export.

``convert`` is the mapping. It takes plain JSON and imports no package: the exported
``DoclingDocument``, and the words of each page with their boxes. ``read_docling`` runs Docling in
the child process of ``read/bound.py`` and gives the result of ``convert``.

A word of the text is not in doubt only when the same word is in the text layer of the page at the
place of its item. Each other word is in doubt: an OCR word has the confidence of the engine, and a
word that no page word gives has the confidence 0.
"""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..canonical import digest, is_nfc
from ..completeness import completeness_of
from ..read import Extracted, ReadError
from ..read.layout import Box, Layout, Page, Word
from ..read.nodes import Raw, chars_of_bytes, finish

PIPELINE = "standard"
TITLE, SECTION = "title", "section_header"
HIDDEN_LAYERS = ("invisible", "notes")  # content that a person does not see on the page
NEAR = 2.0  # points: a page word belongs to an item when its middle is this near to the box
INVISIBLE = 3  # the text rendering mode of a PDF that draws nothing
_CELLS = {"word_cells", "textline_cells"}
MAX_DEPTH = 100  # groups in groups
MAX_CELLS = 1_000_000  # grid cells of one table
Rect = tuple[float, float, float, float]  # x0, top, x1, bottom
Sizes = Mapping[int, tuple[float, float]]  # the width and the height of each page


@dataclass(frozen=True)
class PageWord:
    """A word of the page. ``confidence`` is None for a word of the text layer."""

    text: str
    rect: Rect
    confidence: float | None = None


@dataclass
class _Cell:
    text: str
    rect: Rect | None
    members: dict[str, Any] = field(default_factory=dict)


@dataclass
class _Block:
    kind: str  # heading, paragraph, item or table
    page: int
    rect: Rect | None
    text: str = ""
    level: int = 1
    group: str = ""  # the list of an item
    rows: list[list[_Cell]] = field(default_factory=list)


def convert(
    document: Mapping[str, Any],
    words: Mapping[int, Sequence[PageWord]],
    marked: Iterable[int] = (),
    drawn: Iterable[int] = (),
    *,
    ocr: bool = False,
) -> tuple[Extracted, list[dict[str, Any]], list[dict[str, Any]]]:
    """The ``Extracted``, the nodes and the doubt of an exported ``DoclingDocument``. ``words`` has
    the words of each page, ``marked`` the pages that have an image, and ``drawn`` the pages that
    draw something else, such as lines. A page with no text in the result is missing when it has
    one of these. ``ocr`` says if the read had OCR."""
    marked, drawn = set(marked), set(drawn)
    try:
        sizes = {
            int(p["page_no"]): (float(p["size"]["width"]), float(p["size"]["height"]))
            for p in document["pages"].values()
        }
        blocks = sorted(_blocks(document, sizes), key=lambda b: b.page)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as e:
        raise ReadError(f"not a DoclingDocument that this adapter reads ({e!r})") from e
    out = _Writer()
    pages: list[Page] = []
    warnings: list[str] = []
    missing: dict[int, str] = {}
    unknown = sorted({b.page for b in blocks} - set(sizes))
    if unknown:
        raise ReadError(f"not a DoclingDocument that this adapter reads (no page {unknown[0]})")
    for number in sorted(sizes):
        if pages:
            out.add("\n\f")
        start = out.size
        found = _Matcher(words.get(number, ()))
        for n, block in enumerate(b for b in blocks if b.page == number):
            if n:
                out.add("\n\n")
            out.block(block, found, number)
        width, height = sizes[number]
        pages.append(Page(number, width, height, start, out.size))
        left = found.left()
        if out.size == start:
            if number in marked and not left:
                missing[number] = "ocr_no_text" if ocr else "ocr_off"
            elif left or number in drawn:
                missing[number] = "no_text_layer"
        elif left:
            warnings.append(f"page {number}: docling left out {left} of the words of the page")
    text = "".join(out.parts)
    if not is_nfc(text):  # pragma: no cover - each token is NFC, with a separator between two
        raise ReadError("the text of the docling adapter is not NFC")
    layout = Layout(digest("document", {"text": text}), tuple(pages), tuple(out.words))
    chars = chars_of_bytes(text.encode("utf-8"), [p for r in out.raws for p in (r.start, r.end)])
    for raw in out.raws:
        raw.start, raw.end = chars[raw.start], chars[raw.end]
    extracted = Extracted(
        text, layout, tuple(warnings), None, completeness_of(text, missing.items())
    )
    return extracted, finish(text, out.raws), out.doubt


class _Writer:
    """The text, the words, the doubt and the raw nodes. Each offset is a UTF-8 byte."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.size = 0
        self.words: list[Word] = []
        self.doubt: list[dict[str, Any]] = []
        self.raws: list[Raw] = []
        self.group: tuple[str, int] | None = None  # the open list, and its raw node

    def add(self, text: str) -> None:
        self.parts.append(text)
        self.size += len(text.encode("utf-8"))

    def _tokens(self, text: str, rect: Rect | None, found: _Matcher, page: int) -> None:
        for n, token in enumerate(text.split()):
            if n:
                self.add(" ")
            start = self.size
            self.add(token)
            place, confidence = found.take(token, rect)
            if place is not None:
                self.words.append(Word(start, self.size, Box(page, *place)))
            if confidence is not None and confidence < 1:
                self.doubt.append({"start": start, "end": self.size, "confidence": confidence})

    def _node(self, kind: str, parent: int | None, members: dict[str, Any] | None = None) -> int:
        self.raws.append(Raw(kind, "layout", self.size, parent, self.size, members=members))
        return len(self.raws) - 1

    def block(self, block: _Block, found: _Matcher, page: int) -> None:
        if block.kind != "item":
            self.group = None
        if block.kind == "table":
            self._table(block, found, page)
            return
        parent = None
        if block.kind == "item":
            if self.group is None or self.group[0] != block.group:
                self.group = block.group, self._node("list", None)
            parent = self.group[1]
        members = {"level": block.level} if block.kind == "heading" else None
        node = self._node(block.kind, parent, members)
        self._tokens(block.text, block.rect, found, page)
        self.raws[node].end = self.size
        if parent is not None:
            self.raws[parent].end = self.size

    def _table(self, block: _Block, found: _Matcher, page: int) -> None:
        table = self._node("table", None)
        for r, cells in enumerate(block.rows):
            if r:
                self.add("\n")
            row = self._node("row", table)
            for c, cell in enumerate(cells):
                if c:
                    self.add("\t")
                node = self._node("cell", row, cell.members)
                self._tokens(cell.text, cell.rect or block.rect, found, page)
                self.raws[node].end = self.size
            self.raws[row].end = self.size
        self.raws[table].end = self.size


class _Matcher:
    """The words of one page. ``take`` gives each page word to one token only."""

    def __init__(self, words: Sequence[PageWord]) -> None:
        self.words = [(_plain(w.text), w) for w in words]
        self.used = [not text for text, _ in self.words]
        self.by_first: dict[str, list[int]] = {}
        for n, (text, _) in enumerate(self.words):
            if text:
                self.by_first.setdefault(text[0], []).append(n)

    def take(self, token: str, rect: Rect | None) -> tuple[Rect | None, float | None]:
        """The box and the confidence of ``token``: the first run of page words that are not
        used, are in ``rect`` and spell the token. With no run, the box of the item and 0."""
        want = _plain(token)
        for first in self.by_first.get(want[:1], ()):
            run, rest = [], want
            for n in range(first, len(self.words)):
                text, word = self.words[n]
                if self.used[n] or not rest.startswith(text) or not _inside(word.rect, rect):
                    break
                run.append(n)
                rest = rest[len(text) :]
                if not rest:
                    break
            if run and not rest:
                for n in run:
                    self.used[n] = True
                taken = [self.words[n][1] for n in run]
                levels = [w.confidence for w in taken if w.confidence is not None]
                return _around([w.rect for w in taken]), min(levels) if levels else None
        return rect, 0

    def left(self) -> int:
        return self.used.count(False)


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKC", "".join(text.split()))


def _inside(word: Rect, rect: Rect | None) -> bool:
    if rect is None:
        return False
    x, y = (word[0] + word[2]) / 2, (word[1] + word[3]) / 2
    return rect[0] - NEAR <= x <= rect[2] + NEAR and rect[1] - NEAR <= y <= rect[3] + NEAR


def _around(rects: Sequence[Rect]) -> Rect:
    x0, top, x1, bottom = zip(*rects, strict=True)
    return min(x0), min(top), max(x1), max(bottom)


def top_left(box: Mapping[str, Any], height: float) -> Rect:
    """A Docling box as points from the top-left of the page."""
    x0, x1 = sorted((float(box["l"]), float(box["r"])))
    a, b = float(box["t"]), float(box["b"])
    if box.get("coord_origin", "TOPLEFT") == "BOTTOMLEFT":
        a, b = height - a, height - b
    top, bottom = sorted((a, b))
    return round(x0, 2), round(top, 2), round(x1, 2), round(bottom, 2)


def _blocks(document: Mapping[str, Any], sizes: Sizes) -> Iterator[_Block]:
    """The blocks in reading order. An item on two pages gives one block for each page."""
    seen: set[str] = set()
    stack = [(child["$ref"], 0) for child in reversed(_roots(document))]
    while stack:
        ref, depth = stack.pop()
        if ref in seen:
            continue
        if depth > MAX_DEPTH:
            raise ReadError(f"more than {MAX_DEPTH} groups in groups")
        seen.add(ref)
        _, kind, at = ref.split("/")
        item = document[kind][int(at)]
        stack += [(child["$ref"], depth + 1) for child in reversed(item.get("children") or [])]
        if item.get("content_layer") in HIDDEN_LAYERS:
            continue
        if kind == "texts":
            yield from _text_blocks(item, sizes)
        elif kind == "tables" and item.get("prov"):
            yield _table_block(item, sizes)


def _roots(document: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    furniture = (document.get("furniture") or {}).get("children") or []
    return [*document["body"]["children"], *furniture]


def _text_blocks(item: Mapping[str, Any], sizes: Sizes) -> Iterator[_Block]:
    label, places = item["label"], item.get("prov") or []
    kind = {TITLE: "heading", SECTION: "heading", "list_item": "item"}.get(label, "paragraph")
    level = min(6, int(item.get("level") or 1) + 1) if label == SECTION else 1
    # ``orig`` is the text of the page, with the marker of a list item
    whole = item.get("orig") or item.get("text") or ""
    for n, place in enumerate(places):
        page = int(place["page_no"])
        text = whole
        if len(places) > 1:  # the character spans are for ``text``
            start, end = place["charspan"]
            text = item["text"][start:] if n == len(places) - 1 else item["text"][start:end]
        if text.strip():
            rect = top_left(place["bbox"], sizes[page][1])
            group = (item.get("parent") or {}).get("$ref", "")
            yield _Block(kind, page, rect, _nfc(text), level, group)


def _table_block(item: Mapping[str, Any], sizes: Sizes) -> _Block:
    place = item["prov"][0]  # the cells have no page: a table is on one page
    page = int(place["page_no"])
    height = sizes[page][1]
    data = item["data"]
    rows, columns = int(data["num_rows"]), int(data["num_cols"])
    if not 0 <= rows * columns <= MAX_CELLS:
        raise ReadError(f"a table has more than {MAX_CELLS} cells")
    grid: dict[tuple[int, int], _Cell | None] = {}
    for cell in data["table_cells"]:
        r0, r1 = int(cell["start_row_offset_idx"]), int(cell["end_row_offset_idx"])
        c0, c1 = int(cell["start_col_offset_idx"]), int(cell["end_col_offset_idx"])
        if not (0 <= r0 < r1 <= rows and 0 <= c0 < c1 <= columns):
            raise ReadError("a table cell is outside the grid")
        box = cell.get("bbox")
        header = bool(cell.get("column_header") or cell.get("row_header"))
        made = _Cell(
            _nfc(cell["text"]),
            None if box is None else top_left(box, height),
            {"row": r0, "column": c0, "rows": r1 - r0, "columns": c1 - c0, "header": header},
        )
        for at in ((r, c) for r in range(r0, r1) for c in range(c0, c1)):
            if at in grid:
                raise ReadError("two table cells are at one place")
            grid[at] = None
        grid[r0, c0] = made
    out = []
    for r in range(rows):
        line = []
        for c in range(columns):
            empty = {"row": r, "column": c, "rows": 1, "columns": 1, "header": None}
            found = grid.get((r, c), _Cell("", None, empty))
            if found is not None:  # None: a cell above or to the left covers the place
                line.append(found)
        out.append(line)
    return _Block("table", page, top_left(place["bbox"], height), rows=out)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


# The run of Docling. Only ``read_docling`` and the child process use the code below.


def read_docling(
    path: str | Path,
    pages: Iterable[int] | None = None,
    *,
    artifacts: str | Path,
    ocr: bool = False,
    data: bytes | None = None,
) -> tuple[Extracted, Any]:
    """Read a PDF with the standard pipeline of Docling. Give the ``Extracted`` and the
    ``Document``, as ``read_document`` does.

    ``artifacts`` is the folder of ``docling-tools models download``. A read never downloads a
    model. With ``ocr=True``, Docling runs the ``tesseract`` program on the parts of a page with
    no text layer. The read runs in a child process with the limits of ``read/bound.py``. A
    missing package raises ``ImportError``, and a fault of Docling raises ``ReadError``.
    """
    from ..read import _source
    from ..read.bound import run

    path = Path(path)
    if path.suffix.lower() != ".pdf":
        raise ReadError(f"{path}: the docling adapter reads only PDF files")
    source = _source(path, "pdf") if data is None else data
    choice = None if pages is None else sorted(set(pages))
    folder = Path(artifacts).resolve()
    if not folder.is_dir():
        raise ReadError(f"{artifacts}: no folder with the models of docling")
    extracted, document = run(
        path, "pdf", choice, source=source, ocr=ocr, document=True, docling=folder
    )
    return extracted, document


def put_docling_reading(
    store: Any,
    path: str | Path,
    pages: Iterable[int] | None = None,
    *,
    artifacts: str | Path,
    ocr: bool = False,
) -> tuple[str, Extracted]:
    """Read a PDF as ``read_docling`` does, and write the source, the text, the layout, the
    document and a ``reading@2`` object to ``store``. Give the key of the reading and the
    ``Extracted``. ``admit --store --reading`` takes the key, and it does not run Docling."""
    from ..store.packets import write_reading

    path = Path(path)
    if not path.is_file():
        raise ReadError(f"{path} is not a regular file")
    source = path.read_bytes()
    extracted, document = read_docling(path, pages, artifacts=artifacts, ocr=ocr, data=source)
    read_by, options = document.reader, document.options
    return write_reading(store, source, "pdf", read_by, options, extracted, document), extracted


def reader(version: str, ocr: str | None) -> dict[str, str]:
    """The reader that a reading records: this adapter, Docling and the tesseract program."""
    from .. import __version__

    name, found = "groundgate.adapters.docling", f"{__version__}+docling.{version}"
    if ocr is None:
        return {"name": name, "version": found}
    return {"name": f"{name}+tesseract", "version": f"{found}+tesseract.{ocr}"}


def weights(artifacts: Path) -> list[dict[str, str]]:
    """The name and the SHA-256 of each weight file in ``artifacts``, in name order."""
    out = []
    for file in sorted(artifacts.rglob("*")):
        if file.suffix in (".safetensors", ".onnx", ".pt", ".pth") and file.is_file():
            found = hashlib.sha256()
            with file.open("rb") as fp:
                while block := fp.read(2**20):
                    found.update(block)
            name = file.relative_to(artifacts).as_posix()
            out.append({"name": name, "sha256": f"sha256:{found.hexdigest()}"})
    return out


def page_words(page: Mapping[str, Any], height: float) -> list[PageWord]:
    """The words of an exported Docling page (``SegmentedPdfPage``): the visible words of the text
    layer, and the words of the OCR engine, with the confidence from 0 to 1."""
    out = []
    for name in ("word_cells", "textline_cells"):
        for cell in page.get(name) or []:
            engine = bool(cell.get("from_ocr"))
            if engine != (name == "textline_cells"):
                continue  # OCR gives its words as line cells, and the text layer as word cells
            if cell.get("rendering_mode") == INVISIBLE:
                continue  # a person does not see it, so a token with this text stays in doubt
            r = cell["rect"]
            xs, ys = [r[f"r_x{n}"] for n in range(4)], [r[f"r_y{n}"] for n in range(4)]
            box = {"l": min(xs), "r": max(xs), "t": min(ys), "b": max(ys)}
            rect = top_left({**box, "coord_origin": r["coord_origin"]}, height)
            level = min(1.0, max(0.0, float(cell.get("confidence", 0)))) if engine else None
            out.append(PageWord(_nfc(cell["text"]), rect, level))
    return out


def _drawn(data: bytes, pages: list[int]) -> list[int]:
    """The pages of ``pages`` that draw something, such as lines. The words and the images of a
    page come from docling, which does not give the shapes."""
    if not pages:
        return []
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        return [n for n in pages if next(pdf[n - 1].get_objects(max_depth=1), None) is not None]
    finally:
        pdf.close()


def _read_docling_here(
    path: Path, pages: list[int] | None, *, ocr: bool, artifacts: Path, data: bytes
) -> tuple[Extracted, Any]:
    """``read_docling`` in this process, with no outer limit. The child of ``read/bound.py`` calls
    it."""
    import os
    from importlib.metadata import version
    from io import BytesIO

    os.environ["HF_HUB_OFFLINE"] = "1"
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import ConversionStatus, DocumentStream, InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    from ..read.document import FORMAT, Document
    from ..read.ocr import INSTALL, LANGUAGE, find_program, version_of
    from ..store import key

    tesseract = None
    if ocr:
        program = find_program("tesseract")
        if program is None:
            raise ReadError(f"{path}: OCR needs tesseract: {INSTALL}")
        tesseract = version_of(program)
    options = PdfPipelineOptions(
        artifacts_path=artifacts,
        do_ocr=ocr,
        do_table_structure=True,
        generate_parsed_pages=True,
        # A processor gives the same numbers each time. A GPU can give other numbers.
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU),
    )
    if ocr:
        options.ocr_options = TesseractCliOcrOptions(lang=[LANGUAGE], tesseract_cmd=program)
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )
    wanted = {} if pages is None else {"page_range": (min(pages, default=1), max(pages, default=1))}
    result = converter.convert(
        DocumentStream(name="source.pdf", stream=BytesIO(data)), raises_on_error=False, **wanted
    )
    if result.status != ConversionStatus.SUCCESS:
        why = "; ".join(e.error_message for e in result.errors) or result.status.value
        raise ReadError(f"{path}: docling did not read the file ({why[:500]})")
    document = result.document.export_to_dict()
    words: dict[int, list[PageWord]] = {}
    marked = []
    for page in result.pages:
        if page.parsed_page is None or page.size is None:
            raise ReadError(f"{path}: docling gave no words for page {page.page_no}")
        cells = page.parsed_page.model_dump(mode="json", include=_CELLS)
        words[page.page_no] = page_words(cells, page.size.height)
        if page.parsed_page.bitmap_resources:
            marked.append(page.page_no)
    drawn = _drawn(data, [n for n, found in words.items() if not found and n not in marked])
    if pages is not None:
        document = _only(document, set(pages))
    extracted, nodes, doubt = convert(document, words, marked, drawn, ocr=ocr)
    obj = {
        "format": FORMAT,
        "source": key("source@1", data),
        "reader": reader(version("docling-slim"), tesseract),
        "options": {
            "pages": pages,
            "docling": {"pipeline": PIPELINE, "ocr": ocr, "models": weights(artifacts)},
        },
        "text": key("text@1", extracted.text.encode("utf-8")),
        "nodes": nodes,
        "doubt": doubt,
    }
    made = Document.from_dict(obj, extracted.text)
    return replace(extracted, ocr=tesseract), made


def _only(document: dict[str, Any], pages: set[int]) -> dict[str, Any]:
    """``document`` with only ``pages``. Docling reads a range, so it can have pages between."""
    keep = {n: p for n, p in document["pages"].items() if int(p["page_no"]) in pages}
    out = {**document, "pages": keep}
    for name in ("texts", "tables"):
        out[name] = [
            {**i, "prov": [p for p in i.get("prov") or [] if p["page_no"] in pages]}
            for i in document.get(name) or []
        ]
    return out
