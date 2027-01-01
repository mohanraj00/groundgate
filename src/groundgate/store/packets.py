"""Readings and packets in a store (SPEC §9.3; verify and report: docs/design/store.md §9).

``put_reading`` reads a file and writes the source, the text, the layout and a ``reading@2``
object. ``admit_packet`` runs ``admit`` and writes the inputs, the receipt and a ``packet@1``
object. ``load_packet`` gets each input of a packet back, so that ``verify`` and ``report`` can
decide again from the packet key alone.

The store data is untrusted. ``load_packet`` calculates each key again, parses each JSON object
as canonical JSON, and checks the packet members before it gets an object. An object that is
not in the store raises ``InputGone``: "input deleted" with the key, the time and the reason of
the deleted log, or "input missing" when the log has no record of the key.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeGuard

from ..admit import admit
from ..canonical import SPEC_VERSION, jcs
from ..completeness import check_completeness
from ..escape import escape
from ..model import PacketError, Receipt
from . import KEY, NotFound, Store, StoreError, _canonical, key

__all__ = [
    "InputGone",
    "Packet",
    "admit_packet",
    "check_packet",
    "load_packet",
    "load_reading",
    "put_reading",
]

READER = "groundgate.read"
_PACKET = (
    "candidates",
    "document",
    "format",
    "judgments",
    "packs",
    "policy",
    "reading",
    "receipt",
    "references",
    "run",
    "schema",
    "spec",
)
# A packet with doubt spans has the member ``doubt`` too: the key of a ``doubt@1`` object (#573).
# A packet with no doubt has no member, so its key stays the key of an older packet.
# A packet with a source pin has the member ``pin`` too: the key of a ``pin@1`` object (#616).
# A packet with no pin has no member, for the same reason.
# A packet with places has the member ``places``: the key of a ``places@1`` object (#614).
# A packet with a completeness has the member ``completeness``: the key of a
# ``completeness@1`` object (#615).
# A packet with an outline has the member ``outline``: the key of an ``outline@1`` object (#638).
_OPTIONAL = ("doubt", "pin", "places", "completeness", "outline")
_READING = ("document", "format", "layout", "options", "reader", "source", "text")
_READING2 = (*_READING, "warnings")
# ``put_reading`` also writes the completeness of the reading (SPEC §4.16, #615) and the
# source format (#570). A reading@2 object of an older version has no such members.
_READING2_OPTIONAL = ("completeness", "source_format")
# The source formats that the reading cache gives (#570). Only these readings can hit.
_CACHED_FORMATS = ("html", "pdf", "text", "xml")
# The reading kinds. ``put_reading`` writes ``reading@2``, which keeps the warnings of ``read``.
READINGS = ("reading@1", "reading@2")


class InputGone(StoreError):
    """An object that a packet or a reading names is not in the store. ``deleted`` is the record
    of the deleted log for the key, or ``None`` when the log has no record: then the input is
    missing. This is not a mismatch: ``verify`` cannot decide again without the input."""

    def __init__(self, kind: str, key: str, deleted: Mapping[str, Any] | None) -> None:
        self.kind = kind
        self.key = key
        self.deleted = deleted
        if deleted is None:
            message = f"input missing: the {kind} object {key} is not in the store"
        else:
            message = (
                f"input deleted: the {kind} object {key} was deleted at "
                f"{_printable(deleted.get('time'))}, reason: {_printable(deleted.get('reason'))}"
            )
        super().__init__(message)


@dataclass(frozen=True)
class Packet:
    """The inputs of one ``admit`` call, from the store. The members are the arguments of
    ``verify`` and ``render``. ``layout`` is the layout of the reading as a dict, if the packet
    names a reading of a PDF and ``load_packet`` got it. ``run`` is the key of the run record,
    or ``None``. ``doubt`` is the doubt list of ``admit``, or ``None`` when the packet has
    none."""

    key: str
    receipt: dict[str, Any]
    text: str
    schema: Any
    candidates: Any
    policy: Any
    judgments: Any
    references: list[Any] | None
    document_source: str | None
    packs: list[Any]
    reading: str | None
    layout: dict[str, Any] | None = None
    run: str | None = None
    doubt: list[Any] | None = None
    pin: dict[str, Any] | None = None  # the source pin of ``admit``, or None (SPEC §4.14)
    places: list[Any] | None = None  # the places of ``admit``, or None (SPEC §4.15)
    completeness: dict[str, Any] | None = None  # of ``admit``, or None (SPEC §4.16)
    outline: list[Any] | None = None  # the outline of ``admit``, or None (SPEC §4.17)

    def inputs(self) -> dict[str, Any]:
        """The keyword arguments of ``verify`` and ``render`` after the first four."""
        return {
            "policy": self.policy,
            "judgments": self.judgments,
            "references": self.references,
            "document_source": self.document_source,
            "packs": self.packs,
            "doubt": self.doubt,
            "pin": self.pin,
            "places": self.places,
            "completeness": self.completeness,
            "outline": self.outline,
        }


def printable(value: object, limit: int | None = 200) -> str:
    """A value from the store as text with no control character, for a message. With a
    ``limit``, a longer text is cut."""
    text = value if isinstance(value, str) else repr(value)
    text = escape(text)
    return text if limit is None or len(text) <= limit else text[: limit - 3] + "..."


_printable = printable


def _json(value: Any, what: str) -> bytes:
    try:
        return jcs(value).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise PacketError(f"the {what} has no canonical JSON form: {exc}") from exc


def _same(a: Any, b: Any) -> bool:
    """``a`` and ``b`` are equal and have the same JSON types. A float 5.0 is not the integer
    5, and a tuple is not a list."""
    if isinstance(a, dict):
        return (
            isinstance(b, dict)
            and a.keys() == b.keys()
            and all(_same(v, b[k]) for k, v in a.items())
        )
    if isinstance(a, list):
        return (
            isinstance(b, list)
            and len(a) == len(b)
            and all(_same(x, y) for x, y in zip(a, b, strict=True))
        )
    return type(a) is type(b) and a == b


def _gone(store: Store, kind: str, k: str) -> InputGone:
    record = None
    for entry in store.read(("deleted",)):
        if entry.get("key") == k:
            record = entry
    return InputGone(kind, k, record)


def _get(store: Store, kind: str, k: str) -> bytes:
    """The bytes of an object, with its key calculated again."""
    try:
        data = store.get(kind, k)
    except NotFound:
        raise _gone(store, kind, k) from None
    if not isinstance(data, bytes) or key(kind, data) != k:
        raise StoreError(f"the {kind} object {k} does not match its key")
    return data


def _get_json(store: Store, kind: str, k: str) -> Any:
    raw = _get(store, kind, k)
    try:
        return _canonical(raw.decode("utf-8"), f"the {kind} object {k}")
    except (UnicodeDecodeError, ValueError) as exc:
        raise StoreError(str(exc)) from exc


def _key_or_none(obj: Mapping[str, Any], name: str, what: str) -> str | None:
    value = obj[name]
    if value is not None and not (isinstance(value, str) and KEY.fullmatch(value)):
        raise StoreError(f"the {what} member {name} is not a store key or null")
    return value


def _key_list(obj: Mapping[str, Any], name: str, what: str) -> list[str]:
    value = obj[name]
    if not isinstance(value, list) or not all(
        isinstance(v, str) and KEY.fullmatch(v) for v in value
    ):
        raise StoreError(f"the {what} member {name} is not a list of store keys")
    return value


def packet_members(obj: object) -> TypeGuard[dict[str, Any]]:
    """``obj`` has the members of ``packet@1``, with or without the members ``doubt`` and
    ``pin``."""
    return isinstance(obj, dict) and sorted(k for k in obj if k not in _OPTIONAL) == list(_PACKET)


def _members(obj: object, names: tuple[str, ...], kind: str, k: str) -> Mapping[str, Any]:
    if not isinstance(obj, dict) or sorted(obj) != list(names):
        raise StoreError(f"the {kind} object {k} does not have the members of {kind}")
    if obj["format"] != kind:
        raise StoreError(f"the {kind} object {k} has the format {_printable(obj['format'])}")
    return obj


# Readings


def put_reading(
    store: Store,
    path: str | Path,
    pages: Sequence[int] | None = None,
    *,
    ocr: bool = False,
    audit: bool = False,
    signs: bool = False,
    document: bool = False,
) -> tuple[str, Any]:
    """Read the file at ``path`` as ``groundgate read`` does, and write the source, the text,
    the layout (PDF only) and a ``reading@2`` object. Return the reading key and the result of
    ``read``. The file must be a regular file. ``put_reading`` reads its bytes one time and
    gives them to ``read``, so ``source@1`` and ``text@1`` come from the same bytes.

    If the file is a PDF, text, HTML or XML file and the store has a reading cache
    (``views/readings.json``, from ``store rebuild``) with one reading of the same source, reader
    version, options and source format, ``put_reading`` uses that reading and does not run
    ``read``. The reading names its source format (#570), because the same bytes as text and as
    HTML give other text. A reading of 0.15 or older names no format, so only its layout shows
    a PDF. ``put_reading`` always reads a ``.docx`` or ``.xlsx`` file. A new reader version
    misses the cache. The reading keeps the warnings of ``read``, so a cache hit gives the same
    warnings as a new read (#523). A ``reading@1`` does not keep them, so it never gives a hit.
    ``ocr`` is the option of ``read``. With ``ocr=True``, ``put_reading`` does not use
    the cache, because a cached reading can come from a read with no OCR. A reading with OCR
    records the tesseract version in its reader, so a later read never uses it from the cache.

    With ``document=True``, ``put_reading`` also writes the ``document@1`` object of the file
    (docs/design/document-model.md) and the reading names it (#407). Then ``put_reading`` does
    not use the cache, as with OCR. The cache gives a hit only for one reading of a source, reader
    and options, so after a reading with a document, a read with no document misses too.

    ``audit`` is the option of ``read_document``. It needs ``document=True``, because the audit
    gives its result in the ``doubt`` of the document (#879). ``signs`` is the same for the struck
    places of an HTML file (#962)."""
    from ..read import ReadError

    if audit and not document:
        raise ValueError("the audit gives its result in the document model: give document=True")
    if signs and not document:
        raise ValueError("the signs are in the document model: give document=True")
    path = Path(path)
    if not path.is_file():
        raise ReadError(f"{path} is not a regular file")
    return read_source(
        store, path, path.read_bytes(), pages, ocr=ocr, audit=audit, signs=signs, document=document
    )


def read_source(
    store: Store,
    path: Path,
    source: bytes,
    pages: Sequence[int] | None,
    *,
    ocr: bool,
    audit: bool,
    signs: bool,
    document: bool,
    cache: bool = True,
) -> tuple[str, Any]:
    """``put_reading`` of the bytes ``source``. ``path`` gives the format and a name for the
    errors, and no file is opened. With ``cache=False``, the reader always runs."""
    from ..read import read, reader
    from ..read import source_format as read_format

    want: dict[str, Any] = {
        "source": key("source@1", source),
        "reader": reader(),
        "options": {"pages": None if pages is None else list(pages)},
    }
    source_format = read_format(path)
    use = cache and not ocr and not document
    hit = _cached_reading(store, source_format, want) if use else None
    if hit is not None:
        store.put("source@1", source)
        return hit
    model = None
    if document:
        from ..read.document import read_document

        doc, model = read_document(path, pages, ocr=ocr, audit=audit, signs=signs, data=source)
    else:
        doc = read(path, pages=pages, data=source, ocr=ocr)
    options = want["options"] if model is None else model.options
    return write_reading(store, source, source_format, reader(doc.ocr), options, doc, model), doc


def write_reading(
    store: Store,
    source: bytes,
    source_format: str,
    read_by: Mapping[str, str],
    options: Mapping[str, Any],
    doc: Any,
    model: Any = None,
) -> str:
    """Write the source, the text, the layout, the document and the ``reading@2`` object of one
    read. ``doc`` is the ``Extracted``, and ``model`` the ``Document`` or None. Give the key."""
    store.put("source@1", source)
    layout = None
    if doc.layout is not None:
        layout = store.put("layout@1", _json(doc.layout.to_dict(), "layout"))
    reading = {
        "format": "reading@2",
        "source": key("source@1", source),
        "reader": dict(read_by),
        "options": dict(options),
        "text": store.put("text@1", doc.text.encode("utf-8")),
        "layout": layout,
        "document": None if model is None else store.put("document@1", model.to_json()),
        "warnings": list(doc.warnings),
        "completeness": doc.completeness,
        "source_format": source_format,
    }
    return store.put("reading@2", _json(reading, "reading"))


def _cached_reading(
    store: Store, source_format: str, want: dict[str, Any]
) -> tuple[str, Any] | None:
    """The reading key and the result of ``read`` from the reading cache, or ``None`` on a miss.
    The cache and the objects are untrusted. Each value that does not agree with ``want`` is a
    miss, and so is a row with no ``reading@2`` of ``source_format`` or more than one. Only a
    PDF, text, HTML or XML file can hit. A text, HTML or XML file with no text never hits,
    because the warning of ``read`` names the file."""
    view = getattr(store, "read_view", None)
    if view is None or source_format not in _CACHED_FORMATS:
        return None
    try:
        cache = json.loads(view("readings.json"))
        rows = cache["readings"] if cache.get("format") == "reading-cache@1" else []
        name = jcs(want)
        for row in rows:
            if jcs({m: row.get(m) for m in want}) != name:
                continue
            found = row.get("readings")
            if not isinstance(found, list) or not all(isinstance(k, str) for k in found):
                return None
            current = []
            for k in found:
                obj = load_reading(store, k)
                if obj["format"] == "reading@2" and reading_format(obj) == source_format:
                    current.append(k)
            if len(current) != 1:
                return None
            return _stored_reading(store, current[0], name, source_format)
    except (StoreError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return None  # a deep nest in the view or an object is a miss too
    return None


def reading_format(obj: Mapping[str, Any]) -> str | None:
    """The source format of a checked reading object, or ``None`` if it does not show one. A
    reading of 0.15 or older has no member ``source_format``. Only its layout shows a PDF."""
    if "source_format" in obj:
        return str(obj["source_format"])  # load_reading checked it
    return "pdf" if obj["layout"] is not None else None


def _stored_reading(store: Store, k: str, name: str, source_format: str) -> tuple[str, Any] | None:
    """The reading of key ``k`` as the result of ``read``, if its members give ``name`` and
    ``source_format``."""
    from ..canonical import digest, is_nfc
    from ..read import Extracted, Layout

    obj = load_reading(store, k)
    if jcs({m: obj[m] for m in ("source", "reader", "options")}) != name:
        return None
    if obj["format"] != "reading@2" or obj["document"] is not None:
        return None
    if reading_format(obj) != source_format:
        return None
    text = store.get("text@1", obj["text"]).decode("utf-8")
    if not is_nfc(text):
        return None
    layout = None
    if source_format == "pdf":
        if obj["layout"] is None:
            return None
        layout = Layout.from_dict(_get_json(store, "layout@1", obj["layout"]))
        if layout.document_sha256 != digest("document", {"text": text}):
            return None
    elif obj["layout"] is not None or not text.strip():
        # Only a reading of a PDF has a layout. The warning of a file with no text names the
        # file, so read runs again (#683).
        return None
    try:  # a reading with no completeness, or with a wrong one, is a miss
        complete = check_completeness(obj.get("completeness"), text)
    except PacketError:
        return None
    return k, Extracted(text, layout, tuple(obj["warnings"]), completeness=complete)


def reading2_names(obj: object) -> tuple[str, ...]:
    """The members that a ``reading@2`` object must have: the members of 0.14, and each optional
    member that ``obj`` has."""
    extra = tuple(m for m in _READING2_OPTIONAL if isinstance(obj, dict) and m in obj)
    return tuple(sorted((*_READING2, *extra)))


def load_reading(store: Store, k: str) -> dict[str, Any]:
    """The ``reading@2`` or ``reading@1`` object of key ``k``, with its members checked. Its
    ``format`` member names the kind."""
    kind = "reading@2"
    try:
        _get(store, kind, k)
    except InputGone:
        raise
    except StoreError:  # the bytes do not have this key as reading@2
        kind = "reading@1"
    found = _get_json(store, kind, k)
    from ..read import SOURCE_FORMATS

    names = reading2_names(found) if kind == "reading@2" else _READING
    obj = _members(found, names, kind, k)
    if kind == "reading@2":
        if not isinstance(obj.get("completeness", {}), dict):
            raise StoreError(f"the reading@2 object {k} member completeness is not an object")
        if obj.get("source_format", "pdf") not in SOURCE_FORMATS:
            raise StoreError(
                f"the reading@2 object {k} member source_format is not a source format"
            )
        warnings = obj["warnings"]
        if not isinstance(warnings, list) or not all(isinstance(w, str) for w in warnings):
            raise StoreError(f"the reading@2 object {k} member warnings is not a list of strings")
    for name in ("source", "text"):
        if _key_or_none(obj, name, "reading") is None:
            raise StoreError(f"the reading member {name} is not a store key")
    _key_or_none(obj, "layout", "reading")
    _key_or_none(obj, "document", "reading")
    return dict(obj)


# Packets


def check_packet(
    text: str,
    schema: Mapping[str, Any],
    candidates: Sequence[object],
    policy: Mapping[str, Any] | None = None,
    document_id: str | None = None,
    judgments: Sequence[object] | None = None,
    *,
    references: Sequence[object] | None = None,
    document_source: str | None = None,
    packs: Sequence[object] = (),
    doubt: Sequence[object] | None = None,
    pin: Mapping[str, Any] | None = None,
    places: Sequence[object] | None = None,
    completeness: Mapping[str, Any] | None = None,
    outline: Sequence[object] | None = None,
) -> Receipt:
    """Do the checks of ``admit_packet`` and return the receipt, but write nothing. If
    ``check_packet`` raises no error, ``admit_packet`` with the same inputs gives the same
    receipt. Batch admit checks each document with it before it writes a packet."""
    return _checked(
        text,
        schema,
        candidates,
        policy,
        document_id,
        judgments,
        references=references,
        document_source=document_source,
        packs=packs,
        doubt=doubt,
        pin=pin,
        places=places,
        completeness=completeness,
        outline=outline,
    )[0]


def _checked(
    text: str,
    schema: Mapping[str, Any],
    candidates: Sequence[object],
    policy: Mapping[str, Any] | None,
    document_id: str | None,
    judgments: Sequence[object] | None,
    *,
    references: Sequence[object] | None,
    document_source: str | None,
    packs: Sequence[object],
    doubt: Sequence[object] | None,
    pin: Mapping[str, Any] | None = None,
    places: Sequence[object] | None = None,
    completeness: Mapping[str, Any] | None = None,
    outline: Sequence[object] | None = None,
) -> tuple[Receipt, dict[str, Any]]:
    for value, what in ((schema, "schema"), (policy, "policy")):
        if value is not None and not isinstance(value, Mapping):
            raise PacketError(f"give the {what} as a dict to store it")
    receipt = admit(
        text,
        schema,
        candidates,
        policy,
        document_id,
        judgments,
        references=references,
        document_source=document_source,
        packs=packs,
        doubt=doubt,
        pin=pin,
        places=places,
        completeness=completeness,
        outline=outline,
    )
    given: dict[str, Any] = {
        "schema": schema,
        "policy": policy,
        "references": list(references) if references is not None else [],
        "packs": list(packs),
        "candidates": candidates,
        "judgments": judgments,
        "document_id": document_id,
        "doubt": list(doubt) if doubt else None,
        "pin": None if pin is None else dict(pin),
        "places": None if places is None else list(places),
        "completeness": None if completeness is None else dict(completeness),
        "outline": None if outline is None else list(outline),
    }
    back = json.loads(_json(given, "inputs"))
    if not _same(given, back):
        again = admit(
            text,
            back["schema"],
            back["candidates"],
            back["policy"],
            back["document_id"],
            back["judgments"],
            references=None if references is None else back["references"],
            document_source=document_source,
            packs=back["packs"],
            doubt=back["doubt"],
            pin=back["pin"],
            places=back["places"],
            completeness=back["completeness"],
            outline=back["outline"],
        )
        if again.to_dict() != receipt.to_dict():
            raise PacketError(
                "the store keeps canonical JSON, and in canonical JSON the inputs give another "
                "receipt. Write each whole number with no fraction (5, not 5.0)."
            )
    return receipt, given


def admit_packet(
    store: Store,
    text: str,
    schema: Mapping[str, Any],
    candidates: Sequence[object],
    policy: Mapping[str, Any] | None = None,
    document_id: str | None = None,
    judgments: Sequence[object] | None = None,
    *,
    references: Sequence[object] | None = None,
    document_source: str | None = None,
    packs: Sequence[object] = (),
    reading: str | None = None,
    doubt: Sequence[object] | None = None,
    pin: Mapping[str, Any] | None = None,
    places: Sequence[object] | None = None,
    completeness: Mapping[str, Any] | None = None,
    outline: Sequence[object] | None = None,
) -> tuple[str, Receipt]:
    """Run ``admit``, then write the text, the schema, the policy, each reference, each pack,
    the candidates, the judgments, the doubt spans, the receipt and a ``packet@1`` object.
    Return the packet key and the receipt. The same inputs give the same packet key.

    The arguments are the arguments of ``admit``, with ``schema`` and ``policy`` as dicts and
    ``packs`` as the packs of the app. ``reading`` is the key of a reading of the same text.
    ``doubt`` is the ``doubt`` of ``admit``: a packet with doubt spans names a ``doubt@1``
    object. ``pin`` is the source pin of ``admit`` (SPEC §4.14): a packet with a pin names a
    ``pin@1`` object. ``places`` is the places list of ``admit`` (SPEC §4.15): a packet with
    places names a ``places@1`` object. ``completeness`` is the completeness of ``admit``
    (SPEC §4.16): a packet with it names a ``completeness@1`` object. ``admit_packet`` does not
    take it from the reading: give the member ``completeness`` of the reading. The one input that
    it takes from the reading is the doubt of an audit: if the reading is audited and ``doubt`` is
    None, it uses the doubt of the document model. If ``doubt`` is given, it must have each of
    these spans, or ``admit_packet`` raises ``PacketError`` (#879). ``outline`` is
    the outline of ``admit`` (SPEC §4.17): a packet with it names an ``outline@1`` object. The
    store keeps canonical JSON, where the number 5.0 is
    5. If that change gives another receipt, ``admit_packet`` raises ``PacketError`` and writes
    nothing, because ``verify`` from the store would then fail."""

    def run(doubt: Sequence[object] | None) -> tuple[Receipt, dict[str, Any]]:
        return _checked(
            text,
            schema,
            candidates,
            policy,
            document_id,
            judgments,
            references=references,
            document_source=document_source,
            packs=packs,
            doubt=doubt,
            pin=pin,
            places=places,
            completeness=completeness,
            outline=outline,
        )

    receipt, given = run(doubt)
    if reading is not None:
        if not isinstance(reading, str) or not KEY.fullmatch(reading):
            raise PacketError(f"{_printable(reading)} is not a store key")
        obj = load_reading(store, reading)
        if obj["text"] != key("text@1", text.encode("utf-8")):
            raise PacketError(f"the reading {reading} is of another text")
        audited = _audit_doubt(store, obj, text)
        if audited and doubt is None:
            receipt, given = run(audited)
        elif audited:
            kept = {(d["start"], d["end"], d["confidence"]) for d in given["doubt"] or ()}
            if any((d["start"], d["end"], d["confidence"]) not in kept for d in audited):
                raise PacketError("the doubt must have each doubt span of the audited reading")
    return _put_packet(store, text, given, receipt, document_source, reading, None), receipt


def _audit_doubt(store: Store, reading: Mapping[str, Any], text: str) -> list[dict[str, Any]]:
    """The doubt spans of an audited reading (#879) or of a reading with signs (#962), or no
    span for another reading."""
    signed = "signs" in (reading.get("options") or {})
    if not signed and "audited" not in (reading.get("completeness") or {}):
        return []
    from ..read.document import Document, DocumentError

    if reading["document"] is None:
        raise PacketError("a reading with an audit or with signs needs its document model")
    try:
        model = Document.from_dict(_get_json(store, "document@1", reading["document"]), text)
    except DocumentError as exc:
        raise PacketError(f"the document model of the audited reading: {exc}") from exc
    if signed:
        if model.signs is None:
            raise PacketError("the document model of the reading has no signs")
    elif "audit" not in model.options:
        raise PacketError("the document model of the audited reading has no audit")
    return list(model.doubt)


def _put_packet(
    store: Store,
    text: str,
    given: Mapping[str, Any],
    receipt: Receipt,
    document_source: str | None,
    reading: str | None,
    run: str | None,
) -> str:
    """Write the inputs in ``given``, the receipt and a ``packet@1`` object, and return the
    packet key. The caller checked that these inputs give ``receipt``."""

    def put(kind: str, value: Any) -> str:
        return store.put(kind, _json(value, kind))

    policy, judgments = given["policy"], given["judgments"]
    packet = {
        "format": "packet@1",
        "spec": SPEC_VERSION,
        "document": {
            "id": given["document_id"],
            "source": document_source,
            "text": store.put("text@1", text.encode("utf-8")),
        },
        "reading": reading,
        "schema": put("schema@1", given["schema"]),
        "policy": None if policy is None else put("policy@1", policy),
        "references": [put("reference@1", r) for r in given["references"]],
        "packs": [put("pack@1", p) for p in given["packs"]],
        "candidates": put("candidates@1", given["candidates"]),
        "judgments": None if judgments is None else put("judgments@1", judgments),
        "receipt": put("receipt@1", receipt.to_dict()),
        "run": run,
    }
    if given.get("doubt"):
        packet["doubt"] = put("doubt@1", given["doubt"])
    if given.get("pin") is not None:
        packet["pin"] = put("pin@1", given["pin"])
    if given.get("places") is not None:
        packet["places"] = put("places@1", given["places"])
    if given.get("completeness") is not None:
        packet["completeness"] = put("completeness@1", given["completeness"])
    if given.get("outline") is not None:
        packet["outline"] = put("outline@1", given["outline"])
    return put("packet@1", packet)


def load_packet(store: Store, k: str, *, layout: bool = False) -> Packet:
    """Get the packet of key ``k`` and each input that it names. With ``layout``, also get the
    layout of its reading. The packet member ``spec`` must be the ``groundgate`` member of the
    receipt, and ``verify`` checks that spec version against its own. An object that is not in
    the store raises ``InputGone``, and data that does not match its key or its format raises
    ``StoreError``."""
    if not isinstance(k, str) or not KEY.fullmatch(k):
        raise ValueError(f"{_printable(k)} is not a store key")
    found = _get_json(store, "packet@1", k)
    extra = [m for m in _OPTIONAL if isinstance(found, dict) and m in found]
    obj = _members(found, tuple(sorted((*_PACKET, *extra))), "packet@1", k)
    document = obj["document"]
    if not isinstance(document, dict) or sorted(document) != ["id", "source", "text"]:
        raise StoreError("the packet member document does not have the members id, source, text")
    if document["source"] is not None and not isinstance(document["source"], str):
        raise StoreError("the packet member document.source is not a string or null")
    text_key = _key_or_none(document, "text", "packet document")
    if text_key is None:
        raise StoreError("the packet member document.text is not a store key")
    for name in ("schema", "candidates", "receipt"):
        if _key_or_none(obj, name, "packet") is None:
            raise StoreError(f"the packet member {name} is not a store key")
    for name in ("reading", "policy", "judgments", "run"):
        _key_or_none(obj, name, "packet")
    doubt_key = _key_or_none(obj, "doubt", "packet") if "doubt" in obj else None
    pin_key = _key_or_none(obj, "pin", "packet") if "pin" in obj else None
    places_key = _key_or_none(obj, "places", "packet") if "places" in obj else None
    complete_key = _key_or_none(obj, "completeness", "packet") if "completeness" in obj else None
    outline_key = _key_or_none(obj, "outline", "packet") if "outline" in obj else None
    references = _key_list(obj, "references", "packet")
    packs = _key_list(obj, "packs", "packet")
    if not isinstance(obj["spec"], str):
        raise StoreError("the packet member spec is not a string")

    receipt = _get_json(store, "receipt@1", obj["receipt"])
    if not isinstance(receipt, dict):
        raise StoreError(f"the receipt@1 object {obj['receipt']} is not a JSON object")
    if receipt.get("groundgate") != obj["spec"]:
        raise StoreError("the packet and its receipt name different spec versions")
    named = receipt.get("document")
    if not isinstance(named, dict) or named.get("id") != document["id"]:
        raise StoreError("the packet and its receipt name different document ids")
    try:
        text = _get(store, "text@1", text_key).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise StoreError(f"the text@1 object {text_key} is not UTF-8") from exc
    layout_dict = None
    if layout and obj["reading"] is not None:
        found = load_reading(store, obj["reading"])
        if found["text"] != text_key:
            raise StoreError(f"the reading {obj['reading']} is of another text")
        if found["layout"] is not None:
            layout_dict = _get_json(store, "layout@1", found["layout"])
    return Packet(
        key=k,
        receipt=receipt,
        text=text,
        schema=_get_json(store, "schema@1", obj["schema"]),
        candidates=_get_json(store, "candidates@1", obj["candidates"]),
        policy=None if obj["policy"] is None else _get_json(store, "policy@1", obj["policy"]),
        judgments=(
            None if obj["judgments"] is None else _get_json(store, "judgments@1", obj["judgments"])
        ),
        references=[_get_json(store, "reference@1", r) for r in references] or None,
        document_source=document["source"],
        packs=[_get_json(store, "pack@1", p) for p in packs],
        reading=obj["reading"],
        layout=layout_dict,
        run=obj["run"],
        doubt=None if doubt_key is None else _get_json(store, "doubt@1", doubt_key),
        pin=None if pin_key is None else _get_json(store, "pin@1", pin_key),
        places=None if places_key is None else _get_json(store, "places@1", places_key),
        completeness=(
            None if complete_key is None else _get_json(store, "completeness@1", complete_key)
        ),
        outline=None if outline_key is None else _get_json(store, "outline@1", outline_key),
    )
