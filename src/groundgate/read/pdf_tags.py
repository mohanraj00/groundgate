"""The header mark of a PDF table cell from the tagged structure (#827). Needs
``pip install groundgate[pdf]``.

A tagged PDF puts its text in marked content with an ``MCID``, and the structure tree gives the
element of each ``MCID``: the page's ``StructParents`` number selects an array of the
``ParentTree``, and the ``MCID`` is the index into it. The reader marks a cell only from the
``TH`` and ``TD`` elements that the author wrote. It never infers a mark from the layout:

- A cell gets ``header: true`` when each character of each word is in a ``TH`` element, and
  ``header: false`` when each is in a ``TD`` element. The nearest ``TH`` or ``TD`` above the
  element of the ``MCID`` counts, after the ``RoleMap``.
- A cell with characters of ``TH`` and of ``TD``, or with a character that has no ``MCID``, in an
  ``Artifact`` at any level of the marked content, in a form XObject or on a page with no
  ``StructParents``, gets null.
- The walk of the tree keeps a list, not the call stack, has a depth and a node limit, and stops
  at a cycle. A malformed tree, a cycle or a limit gives no tags for the document: each cell gets
  null, as a PDF with no tags does. It never gives an error or a part of the marks.

The text, the words and their boxes do not change.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, BinaryIO

from .pdf_outline import MAX_REFS, resolve

MAX_NODES = 2**20  # the objects that the walk of one document resolves
MAX_MEMBERS = 2**23  # the ParentTree array members that the walk reads, also when keys repeat
MAX_DEPTH = 256  # the depth of the number tree, of a parent chain and of marked content
MAX_ROLES = 32  # the steps of one RoleMap chain
CELL_KINDS = ("TH", "TD")
_STOP = ("Table", "StructTreeRoot")  # a parent chain ends here with no cell

TagKey = tuple[int, int]  # the StructParents number of the page and the MCID


def _null(x: Any) -> bool:
    """True for the PDF ``null``, which pdfminer gives as a keyword inside an array."""
    from pdfminer.psparser import PSKeyword

    return isinstance(x, PSKeyword) and x.name == b"null"


class _Malformed(Exception):
    """The tree breaks a rule or a limit of this module."""


def cell_kinds(fp: BinaryIO) -> dict[TagKey, str]:
    """``TH`` or ``TD`` for each key whose element is in a table cell, from the structure tree
    of the PDF in ``fp``. A key in no cell is not in the result. No tree, a malformed tree, a
    cycle or a limit gives an empty result."""
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import PDFException
    from pdfminer.psexceptions import PSException

    fp.seek(0)
    try:
        doc = PDFDocument(PDFParser(fp))
        return _Walk(doc.catalog).kinds()
    except (_Malformed, PDFException, PSException, TypeError, ValueError, KeyError, AttributeError):
        return {}
    finally:
        fp.seek(0)


class _Walk:
    def __init__(self, catalog: dict[str, Any]) -> None:
        self.catalog = catalog
        self.nodes = 0
        self.members = 0
        self.memo: dict[int, str] = {}  # element object id -> "TH", "TD" or ""
        self.roles: dict[str, Any] = {}

    def resolve(self, x: Any) -> Any:
        """``x`` with its indirect references resolved. A chain of more than ``MAX_REFS``
        references, as a cycle, makes the tree malformed, so no value is lost in silence."""
        from pdfminer.pdftypes import PDFObjRef

        self.charge()
        for _ in range(MAX_REFS):
            if not isinstance(x, PDFObjRef):
                return x
            x = x.resolve()
        if isinstance(x, PDFObjRef):
            raise _Malformed("reference chain")
        return x

    def charge(self) -> None:
        """Count one resolved object. Above ``MAX_NODES`` the tree is malformed."""
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise _Malformed("node limit")

    def kinds(self) -> dict[TagKey, str]:
        root = self.resolve(self.catalog.get("StructTreeRoot"))
        if root is None:
            return {}
        if not isinstance(root, dict):
            raise _Malformed("StructTreeRoot")
        roles = self.resolve(root.get("RoleMap"))
        if roles is not None and not isinstance(roles, dict):
            raise _Malformed("RoleMap")
        self.roles = roles or {}
        out: dict[TagKey, str] = {}
        for number, value in self.numbers(root.get("ParentTree")):
            array = self.resolve(value)
            if not isinstance(array, list):
                continue  # the parent of an object, not of marked content
            for mcid, element in enumerate(array):
                self.members += 1  # each member, also when keys repeat and name one array
                if self.members > MAX_MEMBERS:
                    raise _Malformed("member limit")
                if element is None or _null(element):
                    continue
                kind = self.kind(element)
                if kind:
                    out[number, mcid] = kind
        return out

    def numbers(self, tree: Any) -> Iterable[tuple[int, Any]]:
        """The entries of a number tree. Each node is visited once."""
        from pdfminer.pdftypes import PDFObjRef

        todo: list[tuple[Any, int]] = [(tree, 0)]
        seen: set[int] = set()
        while todo:
            ref, depth = todo.pop()
            if depth > MAX_DEPTH:
                raise _Malformed("number tree depth")
            if isinstance(ref, PDFObjRef):
                if ref.objid in seen:
                    raise _Malformed("number tree cycle")
                seen.add(ref.objid)
            node = self.resolve(ref)
            if node is None and depth == 0:
                return
            if not isinstance(node, dict):
                raise _Malformed("number tree node")
            nums = self.resolve(node.get("Nums"))
            if nums is not None:
                if not isinstance(nums, list):
                    raise _Malformed("Nums")
                for i in range(0, len(nums) - 1, 2):  # a last key with no value gives nothing
                    key = self.resolve(nums[i])
                    if type(key) is not int:
                        raise _Malformed("number tree key")
                    yield key, nums[i + 1]
            kids = self.resolve(node.get("Kids"))
            if kids is not None:
                if not isinstance(kids, list):
                    raise _Malformed("Kids")
                todo.extend((k, depth + 1) for k in reversed(kids))

    def kind(self, element: Any) -> str:
        """``TH``, ``TD`` or "" for the nearest cell element at or above ``element``."""
        from pdfminer.pdftypes import PDFObjRef
        from pdfminer.psparser import LIT

        chain: list[int] = []
        x, kind = element, ""
        while True:
            if isinstance(x, PDFObjRef):
                if x.objid in self.memo:
                    kind = self.memo[x.objid]
                    break
                if x.objid in chain:
                    raise _Malformed("parent cycle")
                chain.append(x.objid)
            if len(chain) > MAX_DEPTH:
                raise _Malformed("parent depth")
            obj = self.resolve(x)
            if not isinstance(obj, dict):
                raise _Malformed("element")
            if obj.get("Type") is LIT("StructTreeRoot") or "ParentTree" in obj:
                break
            name = self.role(self.resolve(obj.get("S")))
            if name in CELL_KINDS:
                kind = name
                break
            if name in _STOP or obj.get("P") is None:
                break
            x = obj.get("P")
        for objid in chain:
            self.memo[objid] = kind
        return kind

    def role(self, name: Any) -> str:
        """The standard type of a structure type, after the RoleMap."""
        from pdfminer.psparser import PSLiteral

        seen: list[str] = []
        while True:
            if not isinstance(name, PSLiteral) or not isinstance(name.name, str):
                raise _Malformed("structure type")
            text = name.name
            if text in CELL_KINDS or text in _STOP or text not in self.roles:
                return text
            if text in seen or len(seen) >= MAX_ROLES:
                raise _Malformed("RoleMap cycle")
            seen.append(text)
            name = self.resolve(self.roles[text])


def device_class() -> type:
    """A ``PDFPageAggregator`` that stamps each character with its key, or None (``key``)."""
    from pdfminer.converter import PDFPageAggregator

    class _Tagged(PDFPageAggregator):
        parents: int | None = None
        marked: list[tuple[str, int | None]]
        over = 0  # the marked content above MAX_DEPTH
        figures = 0  # the open form XObjects

        def begin_page(self, page: Any, ctm: Any) -> None:
            super().begin_page(page, ctm)
            number = resolve(page.attrs.get("StructParents"))
            self.parents = number if type(number) is int else None
            self.marked, self.over, self.figures = [], 0, 0

        def begin_tag(self, tag: Any, props: Any = None) -> None:
            if len(self.marked) >= MAX_DEPTH:
                self.over += 1
                return
            mcid = props.get("MCID") if isinstance(props, dict) else None
            self.marked.append((tag.name, mcid if type(mcid) is int else None))

        def end_tag(self) -> None:
            if self.over:
                self.over -= 1
            elif self.marked:
                self.marked.pop()

        def begin_figure(self, name: str, bbox: Any, matrix: Any) -> None:
            super().begin_figure(name, bbox, matrix)
            self.figures += 1

        def end_figure(self, name: str) -> None:
            super().end_figure(name)
            self.figures -= 1

        def render_char(self, *args: Any, **kwargs: Any) -> float:
            adv: float = super().render_char(*args, **kwargs)
            char = self.cur_item._objs[-1]
            setattr(char, "_groundgate_key", self.key())  # noqa: B010  (LTChar has no such slot)
            return adv

        def key(self) -> TagKey | None:
            if self.over or self.figures or self.parents is None:
                return None
            if any(name == "Artifact" for name, _ in self.marked):
                return None  # an Artifact at any level, also around an MCID
            for _, mcid in reversed(self.marked):
                if mcid is not None:
                    return self.parents, mcid
            return None

    return _Tagged


def word_kind(chars: Iterable[Any], kinds: dict[TagKey, str]) -> str | None:
    """``TH`` or ``TD`` when each character of a word has a key of that kind, else None."""
    found = {kinds.get(getattr(c, "_groundgate_key", None) or (-1, -1)) for c in chars}
    return found.pop() if len(found) == 1 and None not in found else None


def cell_header(words: Iterable[str | None]) -> bool | None:
    """The header mark of a cell from the kinds of its words."""
    found = set(words)
    if found == {"TH"}:
        return True
    if found == {"TD"}:
        return False
    return None
