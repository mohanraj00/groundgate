"""Turn a source file into the NFC text groundgate admits against, plus page geometry for PDFs.

>>> doc = read("label.pdf")             # doctest: +SKIP
>>> doc.text                            # what the extractor and groundgate both read
>>> doc.layout.locate(start, end)       # page boxes for a decision's evidence span

Supported: PDF with a text layer (``groundgate[pdf]``), HTML, XML (including DailyMed SPL),
DOCX and XLSX (``read/office.py``, the standard library only), and plain text. With
``ocr=True``, a scanned PDF page gets OCR with the ``tesseract`` program and ``groundgate[ocr]``
(``read/ocr.py``). OCR is off by default: an OCR word can be wrong, and ``admit`` does not read
``doubt``.
"""

from __future__ import annotations

import os
import site
import sys
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..canonical import digest, is_nfc
from ..completeness import completeness_of
from .layout import Box, Layout, Page, Word
from .markup import html_text, xml_text

__all__ = [
    "READER",
    "Box",
    "Extracted",
    "Layout",
    "Page",
    "ReadError",
    "ReadLimitError",
    "Word",
    "read",
    "reader",
    "source_format",
]

READER = "groundgate.read"

TEXT_SUFFIXES = {".txt", ".text", ".md", ".markdown"}
HTML_SUFFIXES = {".html", ".htm", ".xhtml"}
OFFICE_SUFFIXES = {".docx", ".xlsx"}


class ReadError(ValueError):
    """The file cannot be turned into text."""


class ReadLimitError(ReadError):
    """A read went above an outer limit of ``read/bound.py``: ``limit`` is ``time``, ``memory``
    or ``response``. ``receipt`` is the ``read-refusal@1`` object of the refusal (#791)."""

    def __init__(self, message: str, limit: str, receipt: dict[str, Any]) -> None:
        super().__init__(message)
        self.limit = limit
        self.receipt = receipt


# The source formats that ``read`` knows, by the suffix of the file. A reading records the
# name (docs/design/store.md §5.1, #570), because the same bytes give a different text as a
# text file and as an HTML file.
SOURCE_FORMATS = ("docx", "html", "pdf", "text", "xlsx", "xml")


def source_format(path: str | Path) -> str:
    """The source format of ``path`` from its suffix: ``pdf``, ``xml``, ``html``, ``docx``,
    ``xlsx`` or ``text``. An unknown suffix raises ``ReadError``."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".pdf", ".xml"):
        return suffix[1:]
    if suffix in HTML_SUFFIXES:
        return "html"
    if suffix in OFFICE_SUFFIXES:
        return suffix[1:]
    if suffix in TEXT_SUFFIXES:
        return "text"
    raise ReadError(f"{path}: unsupported file type {suffix or '(none)'}")


@dataclass(frozen=True)
class Extracted:
    text: str
    layout: Layout | None = None  # PDFs only
    warnings: tuple[str, ...] = ()
    ocr: str | None = None  # the tesseract version, when OCR read a page
    # The completeness of the reading (SPEC §4.16). ``read`` always gives it. A reading of an
    # older version from a store has none.
    completeness: dict[str, Any] | None = None


def reader(ocr: str | None = None) -> dict[str, str]:
    """The reader that a reading records. A read with OCR names the tesseract version too, so
    a new tesseract version gives a new reading key."""
    from .. import __version__

    if ocr is None:
        return {"name": READER, "version": __version__}
    return {"name": f"{READER}+tesseract", "version": f"{__version__}+tesseract.{ocr}"}


def _decode(data: bytes, path: Path) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ReadError(f"{path} is not UTF-8") from e
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read(
    path: str | Path,
    pages: Iterable[int] | None = None,
    *,
    data: bytes | None = None,
    ocr: bool = False,
) -> Extracted:
    """Extract ``path``. ``pages`` (1-based) selects PDF pages; other formats ignore it.

    If ``data`` is given, ``read`` extracts those bytes and does not open ``path``. The suffix
    of ``path`` still selects the format, and errors still name ``path``. If ``ocr`` is True, a
    PDF page with no text layer and an image gets OCR. Other formats ignore it.

    A PDF, HTML, XML, DOCX or XLSX file is read in a child process with a time limit and a
    memory limit (``read/bound.py``). Above a limit, ``read`` raises ``ReadLimitError``."""
    path = Path(path)
    kind = source_format(path)
    if kind == "text":
        return _read_here(path, pages, data=data, ocr=ocr)
    from .bound import run

    if data is None:
        data = _source(path, kind)
    choice = None if pages is None else list(pages)
    return run(path, kind, choice, source=data, ocr=ocr, document=False)[0]


def _site_folders() -> list[str]:
    """The site folders in ``sys.path`` of this process, in their order.

    A folder counts if ``site`` names it, or if its name is ``site-packages`` or
    ``dist-packages``. The name finds the folder of a virtual environment when this process runs
    with ``-S``, and a folder that a ``.pth`` file added. The user site and the folders of
    ``PYTHONPATH`` do not count, because ``-I`` removes them from the child."""

    def folder(path: str) -> str:
        return os.path.normcase(os.path.abspath(path))

    known = {folder(p) for p in site.getsitepackages()}
    removed = {folder(site.getusersitepackages())}
    if not sys.flags.ignore_environment:
        variable = os.environ.get("PYTHONPATH", "")
        removed.update(folder(p) for p in variable.split(os.pathsep) if p)
    return [
        p
        for p in map(os.path.abspath, filter(None, sys.path))
        if folder(p) in known
        or (os.path.basename(p) in ("site-packages", "dist-packages") and folder(p) not in removed)
    ]


def _child_argv(module: str) -> list[str]:
    """The argv of a ``python -I -S -B`` child that runs ``module`` as ``__main__``.

    ``-I`` removes the user site, the environment variables and the current folder from
    ``sys.path``. ``-S`` stops the ``.pth`` files of the site folders, and ``-B`` stops the write
    of bytecode files (#951). ``-S`` removes the site folders too, so the child gets them from
    this process, with no call to ``site.main``. The folder of this package goes in front of them
    if it is not one of them. A ``pip install --user`` install then works in the child too."""
    root = str(Path(__file__).absolute().parents[2])
    folders = _site_folders()
    if root not in folders:
        folders.insert(0, root)
    code = (
        "import runpy, sys\n"
        f"sys.path.extend({folders!r})\n"
        f"runpy.run_module({module!r}, run_name='__main__', alter_sys=True)\n"
    )
    return [sys.executable, "-I", "-S", "-B", "-c", code]


def _source(path: Path, kind: str) -> bytes:
    """The bytes of ``path``. A PDF above the file limit stops before the parent reads it."""
    if kind == "pdf":
        from .pdf_limits import MAX_FILE

        if path.stat().st_size > MAX_FILE:
            raise ReadError(f"{path}: the PDF has more than {MAX_FILE} bytes")
    return path.read_bytes()


def _read_here(
    path: Path, pages: Iterable[int] | None, *, data: bytes | None, ocr: bool
) -> Extracted:
    """``read`` in this process, with no outer limit. The child of ``read/bound.py`` calls it."""
    kind = source_format(path)
    if kind == "pdf":
        from .ocr import Scan
        from .pdf import read_pdf

        scan = Scan()
        text, page_list, words, warnings = read_pdf(path, pages, data=data, scan=scan, ocr=ocr)
        if not is_nfc(text):  # pragma: no cover - words are normalised one by one
            raise ReadError(f"{path}: extracted text is not NFC")
        layout = Layout(digest("document", {"text": text}), tuple(page_list), tuple(words))
        complete = completeness_of(text, scan.missing.items())
        return Extracted(text, layout, tuple(warnings), scan.version, complete)
    if data is None:
        data = path.read_bytes()
    if kind == "xml":
        import xml.etree.ElementTree as ET

        try:
            text = xml_text(data)
        except ET.ParseError as e:
            raise ReadError(f"{path}: not well-formed XML ({e})") from e
        except ReadError as e:  # a refusal of markup.py has no file name
            raise ReadError(f"{path}: {e}") from e
    elif kind == "html":
        try:
            text = html_text(_decode(data, path))
        except ReadError as e:
            raise ReadError(f"{path}: {e}") from e
    elif kind in ("docx", "xlsx"):
        from .office import office_nodes

        text, _ = office_nodes(data, path)
    else:
        text = _decode(data, path)
    empty = () if text.strip() else (f"{path.name}: no text was extracted",)
    text = unicodedata.normalize("NFC", text)
    return Extracted(text, warnings=empty, completeness=completeness_of(text))
