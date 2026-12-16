"""The review page: a local server for the tasks in a store (docs/design/review.md §8, §9).

``Review`` holds the tasks of each packet in the store and the queue of one reviewer. It shows a
task with its source, checks a correction with the same ``admit`` call as ``review resolve``,
checks each answer against its task, and appends the answer to the answer log of the reviewer.
``server`` puts it behind an HTTP server with the nine rules of §9:

1. The server binds to 127.0.0.1, and refuses a request whose ``Host`` is not 127.0.0.1 and the
   port.
2. Each API request sends the random token of the start URL in a header.
3. A POST is ``application/json`` of 64 KiB at most.
4. Each response has the CSP of §9 rule 4, except the frame of an HTML source (rule 6).
5. The page puts document text into the page only with ``textContent``.
6. An HTML source goes into a frame with ``sandbox=""`` and its own CSP. The frame URL holds a
   ticket for one use, not the token.
7. The server reads an object only by a store key. No path or URL comes from a document or a
   request. A request names a task only by its task ID, and no response gives a store key.
8. Each answer is checked against its task before the write.
9. A document that a reading read with OCR shows a crop of the scan at each place (§7). The crop
   URL holds a ticket for one use and one place. A child process renders the crop with the
   limits of ``groundgate.read.crop``.

A calibrate task (§11, ``groundgate.review.labels``) is served only when the packet gives it. It
shows no code and no outcome, and it takes an ``answer@2`` label. ``only`` limits the queue to
the tasks of one calibrate work folder.

The store data and each request are untrusted. The token holder can answer as any reviewer name,
and a lead answer is not an authenticated act: the server is for one local user.
"""

from __future__ import annotations

import bisect
import contextlib
import hashlib
import hmac
import importlib.util
import json
import re
import secrets
import threading
import unicodedata
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from typing import Any

from ..canonical import jcs
from ..codes import DESCRIPTIONS, INFO
from ..escape import escape
from ..model import PacketError, Schema
from ..read import READER, ReadError
from ..read.layout import Layout
from ..read.markup import html_text
from ..text import (
    Token,
    bracket_sign,
    brackets_around,
    canonical,
    gain_word,
    item_scale,
    loss_sign,
    normalize_ws,
    option_index,
    parse_value,
    quote_pattern,
    scale_by,
    scale_powers,
    scaled_value,
    sentence,
    token_scale,
    tokens,
    using,
)
from .blind import blind_tasks, is_label_task
from .labels import QUESTIONS, label_tasks
from .model_text import FORMAT, check_model_text, model_text_task, statement_views
from .resolve import (
    CLOSED_SET_REFUSAL,
    CORRECTIONS,
    EVERY_TASK,
    VERDICTS,
    AnswerError,
    _admit_only,
    _check,
    _correct,
    _read,
    closed_set_verdicts,
    resolve,
)
from .tasks import (
    DEFAULT_POLICY,
    Slot,
    _number,
    _Source,
    check_policy,
    checked_packet,
    make_tasks,
    slots,
)

__all__ = [
    "CSP",
    "ID_KEY_BYTES",
    "MAX_BODY",
    "TASK_LABEL",
    "TOKEN_HEADER",
    "Refused",
    "Review",
    "frame_csp",
    "server",
    "task_id",
]

MAX_BODY = 64 * 1024
TOKEN_HEADER = "X-Groundgate-Token"
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "frame-src 'self'; img-src 'self'; form-action 'none'; base-uri 'none'; "
    "frame-ancestors 'none'"
)
# the page and its script and style hold no data, so they need no token; the API does
STATIC = {
    "/": ("review.html", "text/html"),
    "/review.js": ("review.js", "text/javascript"),
    "/review.css": ("review.css", "text/css"),
}
_KEY = re.compile(r"sha256:[0-9a-f]{64}")
ORDERS = ("conflicts", "page")  # the orders of the queue of the review page (#915)
# the forms of a task with two or more choices (#916): the page of 1.3.0, each choice with its
# place in the table, the choices only after a selection, and one of the three by a hash
FORMS = ("today", "context", "place", "mixed")
FORM_LABEL = b"groundgate-review-form:916-forms:"
_CONTEXT_LINES = 60  # the lines above a value that the context of a choice reads
_CONTEXT_CHARS = 120  # the characters of each part of the context
# the codes of a failed scale or unit citation: the second group of the order conflicts (#915)
_CITATION_CODES = frozenset({"SCALE_CITATION_INVALID", "UNIT_CITATION_INVALID"})
_ID = re.compile(r"task:[0-9a-f]{64}")  # a task ID
TASK_LABEL = b"groundgate-review-task/1:"
ID_KEY_BYTES = 32
LOG_REFUSED = "the answer log cannot take the answer now"
_API = re.compile(r"/api/(task|reason)/(.*)")
_TICKET = re.compile(r"/frame/([A-Za-z0-9_-]{22})")
_CROP = re.compile(r"/crop/([A-Za-z0-9_-]{22})")
CROP_CSP = "default-src 'none'"
NO_OCR = "Install groundgate[ocr] to see the scan"
SCAN_GONE = "The scan is gone: the source was forgotten. The page shows the text only."
CONTEXT_LINES = 5  # the lines before and after a value in the text view
SPAN_LINES = 12  # a place with more lines than this shows its two ends, and the middle is closed
SCALE_LINES = 10  # the lines above a selected number where the page looks for a scale (#496)
MAX_TICKETS = 32
MAX_CROPS = 64  # the crops of one task view; a new view ends the tickets of the last one
CROP_CHILDREN = 4  # the crop processes that run at one time
MAX_PARTS = 8
ROLES = ("sign", "scale", "unit", "field", "key")
_SETTLED = frozenset({"admitted", "confirmed", "chosen", "corrected", "not_in_document"})
_MARK = '<mark style="background:#ffe066;outline:3px solid #c92a2a">'
# A frame cannot go to another host (§9 rule 6). The CSP stops each load, but not a meta refresh
# or a link that the person clicks. An attribute name has no escape form, so these two patterns
# find each http-equiv attribute and each href attribute, also an SVG animation of an href.
_EQUIV = re.compile(r"http-equiv", re.IGNORECASE)
_HREF = re.compile(r"\bhref\b", re.IGNORECASE)
# Elements whose text is not markup, where a box would show as text or break the element.
_RAW = ("script", "style", "title", "textarea", "xmp", "noscript", "noembed", "noframes",
        "iframe", "plaintext", "template")  # fmt: skip
_LIMIT = 2**31  # keys and ms


def frame_csp(origin: str) -> str:
    """The CSP of the frame of an HTML source (§9 rule 6). It replaces the CSP of rule 4 for the
    frame response, and it lets only the review page at ``origin`` hold the frame."""
    return (
        "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'; "
        f"frame-ancestors {origin}; sandbox"
    )


class Refused(Exception):
    """A request that the server refuses. ``code`` is the HTTP status. ``kind`` names the cause
    for the review API (SPEC §4.20), and ``codes`` holds its reason codes."""

    def __init__(
        self, code: int, message: str, kind: str = "", codes: Collection[str] = ()
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.kind = kind
        self.codes = list(codes)


def _printable(value: object) -> str:
    text = value if isinstance(value, str) else repr(value)
    text = escape(text)
    return text if len(text) <= 300 else text[:297] + "..."


class _Units:
    """Offsets in one text: UTF-8 bytes (the unit of a span, SPEC §2.2), code points (Python)
    and UTF-16 code units (the browser)."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.source = _Source(text)
        self.astral = [i for i, ch in enumerate(text) if ord(ch) > 0xFFFF]

    def chars(self, start: int, end: int) -> tuple[int, int] | None:
        """The byte span as code points, or None when it is not a span of the text."""
        return self.source.chars((start, end))

    def u16(self, cp: int) -> int:
        return cp + bisect.bisect_left(self.astral, cp)

    def from_u16(self, u: int) -> int | None:
        """The code point at UTF-16 offset ``u``, or None inside a surrogate pair or out of
        range."""
        lo, hi = 0, len(self.text)
        while lo <= hi:
            mid = (lo + hi) // 2
            at = self.u16(mid)
            if at == u:
                return mid
            if at < u:
                lo = mid + 1
            else:
                hi = mid - 1
        return None

    def to_bytes(self, cp: int) -> int:
        return len(self.text[:cp].encode("utf-8"))


@dataclass
class _Doc:
    """One packet of the store, decided again, with its tasks."""

    key: str
    packet: Any
    schema: Schema
    layout: Layout | None
    units: _Units
    by_key: dict[str, tuple[Slot, dict[str, Any]]]  # each task that the packet gives
    labels: dict[str, tuple[Slot, dict[str, Any]]]  # each calibrate task of the store (§11)
    tasks: list[str]  # the tasks of this packet in the store
    ids: list[object]
    document: str
    kind: str = "text"  # pdf, html or text
    html: str | None = None
    open: list[str] = field(default_factory=list)  # the tasks in the queue
    words: dict[int, list[Any]] = field(default_factory=dict)  # PDF words by page
    scan: str | None = None  # the source key when a reading read the document with OCR (§7)
    # the model-text@1 objects of the packet with their keys, and each one by its task key (§7)
    inputs: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    texts: dict[str, dict[str, Any]] = field(default_factory=dict)
    held: int = 0  # the label tasks that the page leaves out (SPEC §4.18)


def _html_gives(source: str, text: str) -> bool:
    """True if ``source``, read as HTML, gives ``text``. A source that the HTML reader refuses
    gives no text."""
    try:
        return unicodedata.normalize("NFC", html_text(source)) == text
    except ReadError:
        return False


def _named(record: Mapping[str, Any]) -> bool:
    """True if an answer record gives its task and its verdict as strings. ``resolve`` refuses
    the other records, but a set or a dict key must not fail on them first."""
    return isinstance(record.get("task"), str) and isinstance(record.get("verdict"), str)


class ReviewCache:
    """What a ``Review`` can keep from one load to the next (#697). A store key names each
    entry, and an object never changes, so no entry goes stale:

    - ``objects``: for each object key that a load read, its kind and its JSON value when it
      is a ``task@1`` or a ``model-text@1`` object, else ``None``.
    - ``docs``: each packet decided again, under its packet key, the keys of its tasks and the
      keys of its model texts. The entry also records each key that the decision got from the
      store, and if the store had that object.

    A load reads only the objects that the cache does not have. It decides a packet again if an
    object that the decision got has gone from the store, or has come into it. So a ``forget``
    takes effect at the next load. A load drops each entry of an object that the store does not
    list, and, with no ``only``, each packet that it did not load. The answer logs are never in
    the cache. One cache serves one store, and one load at a time."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[str, Any] | None] = {}
        self.docs: dict[tuple[Any, ...], tuple[_Doc | None, dict[str, bool], str]] = {}


class _Gets:
    """A store that records the key of each ``get``, and if the store had the object."""

    def __init__(self, store: Any) -> None:
        self._store = store
        self.seen: dict[str, bool] = {}

    def get(self, kind: str, key: str) -> bytes:
        from ..store import StoreError

        try:
            data: bytes = self._store.get(kind, key)
        except StoreError:
            self.seen[key] = False
            raise
        self.seen[key] = True
        return data

    def __getattr__(self, name: str) -> Any:
        return getattr(self._store, name)


def choice_context(text: str, at: int) -> dict[str, str | None]:
    """The row name, the column heading and the group heading of the value at ``at``, as the
    form ``context`` shows them beside a choice (#916). This is a view of the text, not a
    decision. The table is the run of lines with a tab that ends at the line of the value, up to
    ``_CONTEXT_LINES`` lines. The row name is the first cell of that line, when the value is in
    another cell. The column heading is the cell of the column of the value in the top line of
    the table. The group heading is the nearest line of the table above the value with one cell
    that has text, else the line with no tab directly above the table. A value in a line with
    no tab has no table, so it gets no context."""

    def part(cell: str) -> str | None:
        cell = cell.strip(" \t\f\r")
        return cell[:_CONTEXT_CHARS] or None

    start = text.rfind("\n", 0, at) + 1
    end = text.find("\n", at)
    line = text[start : len(text) if end < 0 else end]
    if "\t" not in line:
        return {"row": None, "column": None, "group": None}
    col = text.count("\t", start, at)
    row = part(line.split("\t")[0]) if col > 0 else None
    lines: list[str] = []  # the lines of the table above the value, nearest first
    above = None  # the line directly above the table
    pos = start
    while pos > 0 and len(lines) < _CONTEXT_LINES:
        a = text.rfind("\n", 0, pos - 1) + 1
        prev = text[a : pos - 1]
        pos = a
        if "\t" not in prev:
            above = prev
            break
        lines.append(prev)
    top = lines[-1].split("\t") if lines else []
    column = part(top[col]) if col < len(top) else None
    group = None
    for prev in lines[:-1]:
        filled = [c for c in prev.split("\t") if c.strip(" \f\r")]
        if len(filled) == 1:
            group = part(filled[0])
            break
    if group is None and above is not None:
        group = part(above)
    return {"row": row, "column": column, "group": group}


def task_id(key: bytes, task_key: str) -> str:
    """The ID of a task: ``task:`` and HMAC-SHA-256 of the task key with the key of the
    service. Without the key of the service, the ID tells nothing of the task."""
    data = TASK_LABEL + task_key.encode("ascii")
    return "task:" + hmac.new(key, data, hashlib.sha256).hexdigest()


def _task_key(task: Mapping[str, Any]) -> str:
    from ..store import key

    return key("task@1", jcs(task).encode("utf-8"))


class Review:
    """The tasks of a store and the queue of one reviewer. Each method takes the request data
    and gives a JSON value, or raises ``Refused``. The caller holds one lock around each call.

    ``store`` lists its objects and logs, as a ``FolderStore`` does: ``Review`` lists its task
    objects and answer logs, so a store without ``object_keys``, ``object_bytes`` and
    ``log_names`` raises ``StoreError`` (#837). A packet
    whose receipt does not match its inputs, or whose input is not in the store, gives no task
    and a line in ``skipped``.

    ``cache`` keeps the objects and the packets of the store from one load to the next, so a
    load reads only the new objects. The review API keeps one for each service. Without it,
    each load reads each object one time."""

    def __init__(
        self,
        store: Any,
        reviewer: str,
        policy: Mapping[str, Any] | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
        only: Collection[str] | None = None,
        page: bool = True,
        cache: ReviewCache | None = None,
        order: str = "conflicts",
        form: str = "today",
        form_key: bytes | None = None,
    ) -> None:
        if order not in ORDERS:
            raise ValueError(f"the order must be one of {list(ORDERS)}")
        if form not in FORMS:
            raise ValueError(f"the form must be one of {list(FORMS)}")
        if form_key is not None and (not isinstance(form_key, bytes) or len(form_key) < 16):
            raise ValueError("a form key must have 16 bytes or more")
        if not isinstance(reviewer, str) or not reviewer.strip():
            raise ValueError("a reviewer name must have a character that is not a space")
        from ..store import LISTING, need_calls, reviewer_key

        reviewer_key(reviewer)  # a name that is not NFC or not UTF-8 raises before a write
        need_calls(store, "Review", *LISTING)
        self.store = store
        self.reviewer = reviewer
        self.policy = check_policy(dict(DEFAULT_POLICY) if policy is None else policy)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self.docs: dict[str, _Doc] = {}
        self.tasks: dict[str, str] = {}  # task key -> packet key
        self.skipped: list[str] = []
        self.tickets: dict[str, tuple[str, str | None]] = {}  # frame ticket -> packet, value
        self.crops: dict[str, tuple[str, int, tuple[float, ...]]] = {}  # -> source, page, box
        self._page = page  # False for the review API: it keeps each task and its groups
        self.order = order  # the order of the queue (#915)
        self.form = form  # the form of a task with two or more choices (#916)
        # the key of the form mixed: with no key, a new one for each Review, so that a reviewer
        # cannot get the form of a task from the proposals of its packet
        self._form_key = secrets.token_bytes(32) if form_key is None else form_key
        self._only = None if only is None else frozenset(only)  # calibrate label: its tasks
        self._cache = ReviewCache() if cache is None else cache  # the review API keeps one
        self._load()

    # Loading

    def _load(self) -> None:
        keys, _ = self.store.object_keys()
        # A listing reads each object folder at a different time, so it can give a task without
        # a task that was written before it. `review tasks` writes the audit tasks of a packet
        # before its other tasks. So a second listing gives each blind task of a review task of
        # the first listing, and the review group never comes before its blind tasks (§4.20).
        later, _ = self.store.object_keys()
        first = set(keys)
        present = first | set(later)
        cache = self._cache
        cache.objects = {k: v for k, v in cache.objects.items() if k in present}
        self._present = present
        self._inputs: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        for k in sorted(present):  # each model text, as `all_model_texts` gives them
            obj = self._object(k)
            if obj is not None and obj[0] == FORMAT:
                value = obj[1]
                if isinstance(value, dict) and isinstance(value.get("packet"), str):
                    self._inputs.setdefault(value["packet"], []).append((k, value))
        found: dict[str, list[str]] = {}
        for k in [*keys, *(k for k in later if k not in first)]:
            if self._only is not None and k not in self._only:
                continue
            obj = self._object(k)
            if obj is None or obj[0] != "task@1":
                continue
            task = obj[1]
            if not isinstance(task, dict) or (k not in first and task.get("mode") != "audit"):
                continue
            pk = task.get("packet")
            if isinstance(pk, str) and _KEY.fullmatch(pk):
                found.setdefault(pk, []).append(k)
        used: set[tuple[Any, ...]] = set()
        for pk in sorted(found):
            try:
                doc = self._kept_doc(pk, found[pk], used)
            except Exception as exc:  # a packet in the store is untrusted input (§9)
                self.skipped.append(f"packet {pk}: {_printable(str(exc))}")
                continue
            if doc.held:
                self.skipped.append(
                    f"packet {pk}: {doc.held} label tasks of the blind audit, because the packet "
                    "has other tasks"
                )
            other = len(found[pk]) - len(doc.tasks) - doc.held
            if other:
                self.skipped.append(f"packet {pk}: {other} task objects of another packet")
            self.docs[pk] = doc
            for tk in doc.tasks:
                self.tasks[tk] = pk
            self._refresh(pk)
        if self._only is None:  # a packet that this load did not use leaves the cache
            cache.docs = {n: kept for n, kept in cache.docs.items() if n in used}

    def _object(self, k: str) -> tuple[str, Any] | None:
        """The kind and the JSON value of the object ``k`` when it is a ``task@1`` or a
        ``model-text@1`` object, else ``None``. The cache gives it, or the store does: then the
        cache keeps it. An object that the store cannot read is not kept, so the next load reads
        it again."""
        from ..store import StoreError, key

        if k in self._cache.objects:
            return self._cache.objects[k]
        try:
            data = self.store.object_bytes(k)
        except StoreError:
            return None
        found: tuple[str, Any] | None = None
        for kind in ("task@1", FORMAT):
            if key(kind, data) == k:
                try:
                    found = (kind, json.loads(data))
                except (ValueError, RecursionError):  # deep nesting fits in a store object
                    found = None
                break
        self._cache.objects[k] = found
        return found

    def _kept_doc(self, pk: str, stored: list[str], used: set[tuple[Any, ...]]) -> _Doc:
        """The packet ``pk`` decided again, from the cache when each object that its decision
        got from the store is still there, and each object that it did not find is still gone.
        A decision that fails is kept too, with its message, but not a failure of the store."""
        from ..store import StoreError

        inputs = self._inputs.get(pk, [])
        name = (pk, tuple(sorted(set(stored))), tuple(k for k, _ in inputs), self._page)
        used.add(name)
        kept = self._cache.docs.get(name)
        if kept is not None and all((k in self._present) == had for k, had in kept[1].items()):
            if kept[0] is None:
                raise ValueError(kept[2])
            return replace(kept[0], open=[])
        gets = _Gets(self.store)
        try:
            doc = self._doc(pk, stored, gets)
        except StoreError:
            self._cache.docs.pop(name, None)
            raise
        except Exception as exc:
            self._cache.docs[name] = (None, gets.seen, str(exc))
            raise
        self._cache.docs[name] = (doc, gets.seen, "")
        return replace(doc, open=[])

    def _doc(self, pk: str, stored: list[str], store: Any = None) -> _Doc:
        from ..store import StoreError
        from ..store.packets import load_reading

        store = self.store if store is None else store
        packet, schema, layout, problems = checked_packet(store, pk)
        if problems or schema is None:
            raise ValueError("the receipt does not match its inputs")
        every = make_tasks(pk, packet.receipt, packet.text, schema, EVERY_TASK,
                           references=packet.references, layout=layout, stored=True)  # fmt: skip
        by_slot = {(s.field, s.key, s.decisions): s for s in slots(packet.receipt, schema)}
        by_key: dict[str, tuple[Slot, dict[str, Any]]] = {}
        for t in every:
            s = t["slot"]
            slot = by_slot.get((s["field"], s["key"], tuple(s["decisions"])))
            if slot is not None:
                by_key[_task_key(t)] = (slot, t)
        for bkey, found in blind_tasks(pk, schema).items():  # SPEC §4.18: label tasks
            by_key.setdefault(bkey, found)
        texts: dict[str, dict[str, Any]] = {}
        inputs = self._inputs.get(pk, [])
        for mkey, obj in inputs:  # a bad input raises: the packet gives no task (§9)
            mt = check_model_text(obj, pk, packet.text, schema)
            t = model_text_task(pk, mkey, mt, layout)
            by_key[_task_key(t)] = (Slot(mt["name"], None, ()), t)
            texts[_task_key(t)] = mt
        labels: dict[str, tuple[Slot, dict[str, Any]]] = {}
        if set(stored) - set(by_key):  # a calibrate task must come from this packet too
            labels = label_tasks(pk, packet.receipt, packet.text, schema,
                                 references=packet.references, layout=layout,
                                 raw_schema=packet.schema)  # fmt: skip
        tasks = sorted(k for k in set(stored) if k in by_key or k in labels)
        # SPEC §4.18: a label task is blind. The page gives no group of blind tasks, and each
        # other task can show a value, such as the choices of a review or an audit task. So the
        # page gives a label task only when the packet has no other task. The review API keeps
        # each task: its groups keep the blind tasks apart (§4.20).
        label = [k for k in tasks if k not in labels and is_label_task(by_key[k][1])]
        held = label if self._page and len(label) < len(tasks) else []
        document = packet.receipt.get("document", {}).get("id")
        doc = _Doc(
            key=pk,
            packet=packet,
            schema=schema,
            layout=layout,
            units=_Units(packet.text),
            by_key=by_key,
            labels=labels,
            tasks=[k for k in tasks if k not in held],
            held=len(held),
            ids=[c.get("id") for c in packet.candidates if isinstance(c, Mapping)],
            document="" if document is None else _printable(document),
            inputs=inputs,
            texts=texts,
        )
        if layout is not None:
            doc.kind = "pdf"
            for w in layout.words:
                doc.words.setdefault(w.box.page, []).append(w)
            with contextlib.suppress(StoreError):
                reading = load_reading(store, packet.reading) if packet.reading else {}
                reader, source = reading.get("reader"), reading.get("source")
                if (isinstance(reader, Mapping) and reader.get("name") == f"{READER}+tesseract"
                        and isinstance(source, str) and _KEY.fullmatch(source)):  # fmt: skip
                    doc.scan = source
        elif packet.reading is not None:
            try:
                raw = store.get("source@1", load_reading(store, packet.reading)["source"])
                text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
            except (StoreError, UnicodeDecodeError):
                text = None  # the text view still works
            if (
                text is not None
                and unicodedata.normalize("NFC", text) != packet.text
                and _html_gives(text, packet.text)
            ):
                doc.kind, doc.html = "html", text
        return doc

    def _logs(self, pk: str, strict: bool = False) -> dict[str, list[dict[str, Any]]]:
        """The answer log of each reviewer of the packet. A log whose records name another
        reviewer than its file is left out. A log that the store cannot read is left out too,
        or, with ``strict``, raises ``StoreError``: the group of an actor must count each log
        (SPEC §4.20)."""
        from ..store import StoreError, reviewer_key

        names, _ = self.store.log_names()
        out: dict[str, list[dict[str, Any]]] = {}
        for log in names:
            if log[0] != "answers" or log[1] != pk:
                continue
            try:
                records = self.store.read(log)
            except StoreError:
                if strict:
                    raise
                continue
            name = records[0].get("reviewer") if records else None
            if not isinstance(name, str):
                continue
            try:
                named = reviewer_key(name) == log[2]
            except ValueError:  # a name that is not NFC, or that has no UTF-8, names no log
                named = False
            if named:
                out[name] = records
        return out

    def _refresh(self, pk: str) -> None:
        """The queue of the packet: each task that this reviewer did not answer, and whose slot
        an answer does not settle (§8, Order)."""
        logs = self._logs(pk)
        answered = {r.get("task") for r in logs.get(self.reviewer, []) if _named(r)}
        settled = self.settled(pk, logs, self.policy)
        doc = self.docs[pk]
        doc.open = [k for k in doc.tasks if k not in answered and k not in settled]

    def settled(
        self, pk: str, logs: Mapping[str, list[dict[str, Any]]], policy: Mapping[str, Any]
    ) -> set[str]:
        """The tasks of the packet whose slot an answer of ``logs`` settles under ``policy``,
        a checked ``review-policy@1`` object."""
        doc = self.docs[pk]
        latest: dict[object, set[object]] = {}  # task -> the latest verdict of each reviewer
        for records in logs.values():
            last = {r.get("task"): r.get("verdict") for r in records if _named(r)}
            for task, verdict in last.items():
                latest.setdefault(task, set()).add(verdict)
        settled: set[str] = set()
        try:  # an answer to a calibrate task settles no slot
            resolution, _ = resolve(pk, doc.packet, doc.schema, policy, logs,
                                    layout=doc.layout, model_texts=doc.inputs)  # fmt: skip
        except (AnswerError, PacketError, ValueError):
            resolution = {"slots": []}  # a bad log settles nothing; resolve names it
        for s in resolution["slots"]:
            if s["status"] in _SETTLED and latest.get(s["task"], set()) - {"unsure"}:
                settled.add(s["task"])
        return settled

    # The API

    def queue(self, name: Callable[[str], str] | None = None) -> dict[str, Any]:
        """The open tasks, grouped by document and in page order. With ``name``, a task has
        the name ``name(key)`` in place of its key, and the order reads the names of the
        packet and of the task: an order by a key would tell a part of that key.

        With the order ``conflicts`` (#915), the tasks of the page order go in three groups:
        the conflicts, then the failed scale and unit citations, then the rest. A stable sort
        keeps the documents together and in page order inside each group. A blind task keeps
        its place of the page order, so the order tells nothing about it."""
        rows = []
        for pk, doc in self.docs.items():
            for tk in doc.open:
                d, _, at, _, page = self.place(pk, tk)
                at_key = (d, pk, at, tk) if name is None else (d, name(pk), at, name(tk))
                rows.append((at_key, page, pk, tk))
        rows.sort(key=lambda r: r[0])
        if self.order == "conflicts":
            groups = {i: self._group(pk, tk) for i, (_, _, pk, tk) in enumerate(rows)}
            places = [i for i, g in groups.items() if g is not None]
            moved = sorted(places, key=lambda i: groups[i] or 0)  # a stable sort
            ordered = list(rows)
            for place, i in zip(places, moved, strict=True):
                ordered[place] = rows[i]
            rows = ordered
        return {
            "reviewer": self.reviewer,
            "tasks": [{"task": at_key[3], "document": at_key[0], "page": page}
                      for at_key, page, _, _ in rows],
        }  # fmt: skip

    def form_of(self, doc: _Doc, tk: str, task: Mapping[str, Any]) -> str:
        """The form of the task (#916). A blind task, a task with one choice and a task that is
        not a review task keep the form ``today``. With ``mixed``, HMAC-SHA-256 of the task key
        with the form key gives one of the three forms, so the form of a task is fixed before an
        answer. The task key comes from the proposals, and the form key is secret, so the form
        tells nothing of the proposals."""
        if tk in doc.labels or task["mode"] != "review" or len(task["choices"]) < 2:
            return "today"
        if tk in doc.texts or task["item"] == "closed_set":
            return "today"
        if self.form != "mixed":
            return self.form
        digest = hmac.new(self._form_key, FORM_LABEL + tk.encode("ascii"), hashlib.sha256)
        h = int.from_bytes(digest.digest()[:8], "big")
        return FORMS[h % 3]

    def _group(self, pk: str, tk: str) -> int | None:
        """The group of a task in the order ``conflicts`` (#915): 0 for a conflict, 1 for a
        failed scale or unit citation, 2 for the rest. A blind task has no group: it keeps its
        place."""
        doc = self.docs[pk]
        if tk in doc.labels:
            return None
        task = doc.by_key[tk][1]
        if task["mode"] == "audit":
            return None
        decisions = doc.packet.receipt["decisions"]
        codes = {c for ch in task["choices"] for c in decisions[ch["decision"]]["codes"]}
        if "CONFLICTING_CANDIDATES" in codes:
            return 0
        return 1 if codes & _CITATION_CODES else 2

    def place(self, pk: str, tk: str) -> tuple[str, str, int, str, int | None]:
        """The queue order of a task (document, packet, first offset, task), and its page."""
        doc = self.docs[pk]
        places = (doc.by_key.get(tk) or doc.labels[tk])[1]["places"]
        first = places[0]["start"] if places else len(doc.units.source.data)
        page = places[0]["page"] if places else None
        return doc.document, pk, first, tk, page

    def _task(self, tk: object) -> tuple[str, _Doc, Slot, dict[str, Any]]:
        if not isinstance(tk, str) or not _KEY.fullmatch(tk):
            raise Refused(400, "the task is not a store key")
        pk = self.tasks.get(tk)
        if pk is None:
            raise Refused(404, "the task is not a task of this store")
        doc = self.docs[pk]
        slot, task = doc.by_key.get(tk) or doc.labels[tk]
        return tk, doc, slot, task

    def view(self, tk: object) -> dict[str, Any]:
        """The task and its source, with each offset in UTF-16 code units."""
        tk, doc, slot, task = self._task(tk)
        u = doc.units
        form = self.form_of(doc, tk, task)
        places = []  # (start, end in code points, kind, choice numbers)
        for p in task["places"]:
            span = u.chars(p["start"], p["end"])
            if span is None:
                continue
            ns = [
                n
                for n, c in enumerate(task["choices"], 1)
                if c["evidence"] == {"start": p["start"], "end": p["end"]}
            ]
            places.append((span, p, ns))
        choices = []
        for n, c in enumerate(task["choices"], 1):
            quote = None
            for span, _, ns in places:
                if n in ns:
                    quote = u.text[span[0] : min(span[1], span[0] + 300)]
                    break
            choices.append({"n": n, "decision": c["decision"], "shown": c["shown"],
                            "quote": quote})  # fmt: skip
            if form == "context":  # the place of the choice in its table (#916)
                span = None if c["evidence"] is None else u.chars(
                    c["evidence"]["start"], c["evidence"]["end"])  # fmt: skip
                choices[-1]["context"] = None if span is None else choice_context(u.text, span[0])
                choices[-1]["unit"] = c.get("unit")
            if task["item"] == "closed_set":
                choices[-1]["option_index"] = option_index(c["value"], task["options"])
        mine = [r for r in self._logs(doc.key).get(self.reviewer, []) if r.get("task") == tk]
        label = None
        if tk in doc.labels:  # the page asks a calibrate question (§11)
            question = QUESTIONS[task["template"]]
            keys = doc.schema.fields[task["slot"]["field"]].keys if question == "key" else None
            label = {"question": question, "keys": list(keys or ())}
        return {
            "task": tk,
            "document": doc.document,
            "item": task["item"],
            "mode": task["mode"],
            "form": form,
            "question": task["question"],
            # the question of a calibrate task holds the description already
            "definition": None
            if label or tk in doc.texts
            else doc.schema.fields[slot.field].description,
            "parts": task["parts"],
            "choices": choices,
            "answered": mine[-1].get("verdict") if mine else None,
            "label": label,
            # a model text task (§7): each statement with its cited text and its marks
            "statements": statement_views(doc.texts[tk], u.text) if tk in doc.texts else None,
            # a closed_set task (§7): each option of the field
            "options": task.get("options"),
            # the form place marks no value in the frame of an HTML source (#916)
            "view": self._source(doc, task, places, frame_mark=form != "place"),
        }

    def _source(
        self, doc: _Doc, task: Mapping[str, Any], places: list[Any], *, frame_mark: bool = True
    ) -> dict[str, Any]:
        u = doc.units
        marks = [(span, "value" if ns else "part", ns) for span, _, ns in places]
        if doc.kind == "pdf" and doc.layout is not None:
            numbers = sorted({p["page"] for _, p, _ in places if p["page"] is not None})
            note, scan = self._scan(doc)
            self.crops.clear()  # the page shows one task, so each ticket of this view works
            pages = []
            for page in doc.layout.pages:
                if numbers and page.number not in numbers:
                    continue
                words = []
                for w in doc.words.get(page.number, []):
                    span = u.chars(w.start, w.end)
                    if span is None:
                        continue
                    b = w.box
                    words.append([u.u16(span[0]), u.text[span[0] : span[1]],
                                  b.x0, b.top, b.x1, b.bottom])  # fmt: skip
                boxes, crops = [], []
                for _, p, ns in places:
                    on = [b for b in doc.layout.locate(p["start"], p["end"])
                          if b.page == page.number]  # fmt: skip
                    for b in on:
                        kind = "value" if ns else "part"
                        boxes.append([b.x0, b.top, b.x1, b.bottom, kind, ns])
                    if scan is not None and on and len(self.crops) == MAX_CROPS:
                        note = f"The page shows the scan of the first {MAX_CROPS} places only."
                    elif scan is not None and on:  # one ticket for each place on this page
                        crops.append(self._crop_ticket(scan, page.number, on))
                pages.append({"page": page.number, "width": page.width, "height": page.height,
                              "words": words, "marks": boxes, "crops": crops})  # fmt: skip
            shown: dict[str, Any] = {"kind": "pdf", "pages": pages}
            if note is not None:
                shown["note"] = note
            return shown
        out: dict[str, Any] = {"kind": doc.kind, "blocks": self._blocks(u, task["item"], marks)}
        if doc.kind == "html" and doc.html is not None:
            value = next((u.text[s[0] : s[1]] for s, kind, _ in marks if kind == "value"), None)
            value = value or next((u.text[s[0] : s[1]] for s, _, _ in marks), None)
            if not frame_mark:
                value = None
            _, marked, count = _marked(doc.html, value)
            ticket = secrets.token_urlsafe(16)
            self.tickets[ticket] = (doc.key, value)
            while len(self.tickets) > MAX_TICKETS:
                del self.tickets[next(iter(self.tickets))]
            out["frame"] = f"/frame/{ticket}"
            if marked:
                out["note"] = "The box in the original page marks the value."
            elif not frame_mark:
                out["note"] = "The original page has no mark in this form."
            elif value is None:
                out["note"] = "The task has no value to mark in the original page."
            else:
                out["note"] = (
                    f"The value occurs {count} times in the original page, so it is not marked "
                    "there. The text below marks it."
                )
        return out

    @staticmethod
    def _blocks(u: _Units, item: str, marks: list[Any]) -> list[dict[str, Any]]:
        """The lines around each place, as blocks of text. A long span shows the lines at its
        two ends, and its middle is a closed block. Without a place, the whole text is one
        block."""
        text = u.text
        if not marks:
            return [{"start": 0, "text": text, "closed": False, "marks": []}]
        starts = [0] + [i + 1 for i, ch in enumerate(text) if ch == "\n"]

        def line(cp: int) -> int:
            return bisect.bisect_right(starts, cp) - 1

        def begin(n: int) -> int:
            return starts[max(n, 0)]

        def finish(n: int) -> int:
            return starts[n + 1] if n + 1 < len(starts) else len(text)

        opened: list[tuple[int, int]] = []
        closed: list[tuple[int, int]] = []
        for (s, e), _, _ in marks:
            a, b = line(s), line(max(e - 1, s))
            if item == "span" and b - a > SPAN_LINES:
                head, tail = finish(a + CONTEXT_LINES), begin(b - CONTEXT_LINES)
                opened += [(begin(a - CONTEXT_LINES), head), (tail, finish(b + CONTEXT_LINES))]
                closed.append((head, tail))
            else:
                opened.append((begin(a - CONTEXT_LINES), finish(b + CONTEXT_LINES)))
        merged: list[list[int]] = []
        for a, b in sorted(opened):
            if merged and a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        pieces = [(a, b, False) for a, b in merged]
        for a, b in closed:  # the part of a closed middle that no open block shows
            at = a
            for c, d in merged:
                if d <= at or c >= b:
                    continue
                if c > at:
                    pieces.append((at, c, True))
                at = max(at, d)
            if at < b:
                pieces.append((at, b, True))
        blocks = []
        for a, b, shut in sorted(pieces):
            inside = [
                [u.u16(max(s, a)), u.u16(min(e, b)), kind, ns]
                for (s, e), kind, ns in marks
                if s < b and e > a
            ]
            blocks.append({"start": u.u16(a), "text": text[a:b], "closed": shut, "marks": inside})
        return blocks

    def _scan(self, doc: _Doc) -> tuple[str | None, str | None]:
        """The note of the page and the source key for the crops of an OCR document (§7, §8).
        Without the ``ocr`` extra, or after ``forget`` of the source, the page shows no crop."""
        from ..store import StoreError

        if doc.scan is None:
            return None, None
        if importlib.util.find_spec("pypdfium2") is None:
            return NO_OCR, None
        try:
            self.store.get("source@1", doc.scan)
        except StoreError:
            return SCAN_GONE, None
        return None, doc.scan

    def _crop_ticket(self, source: str, page: int, boxes: list[Any]) -> str:
        box = (min(b.x0 for b in boxes), min(b.top for b in boxes),
               max(b.x1 for b in boxes), max(b.bottom for b in boxes))  # fmt: skip
        ticket = secrets.token_urlsafe(16)
        self.crops[ticket] = (source, page, box)
        return f"/crop/{ticket}"

    def crop_source(self, ticket: str) -> tuple[bytes, int, tuple[float, ...]]:
        """The source bytes, the page and the box of a crop ticket (§9 rule 9). A ticket works
        one time. The caller renders the crop with ``groundgate.read.crop.run`` outside the
        lock."""
        from ..store import StoreError

        found = self.crops.pop(ticket, None)
        if found is None:
            raise Refused(404, "the crop ticket is not valid")
        source, page, box = found
        try:
            return self.store.get("source@1", source), page, box
        except StoreError as exc:
            raise Refused(410, "the scan is gone") from exc

    def frame(self, ticket: str) -> str | None:
        """The HTML source of a frame ticket, with the value in a box when it occurs one time.
        A ticket works one time."""
        found = self.tickets.pop(ticket, None)
        html = None if found is None else self.docs[found[0]].html
        return None if found is None or html is None else _inert(_marked(html, found[1])[0])

    def reason(self, tk: object) -> dict[str, Any]:
        """The codes of the task and the outcome of each choice (§8, The reason is closed)."""
        tk, doc, _, task = self._task(tk)
        if tk in doc.labels:  # a calibrate task is blind: it shows no gate output
            return {"codes": [], "choices": []}
        decisions = doc.packet.receipt["decisions"]
        return {
            "codes": [{"code": c, "text": DESCRIPTIONS.get(c, "")} for c in task["codes"]],
            "choices": [
                {"n": n, "outcome": decisions[c["decision"]]["outcome"],
                 "codes": list(decisions[c["decision"]]["codes"])}
                for n, c in enumerate(task["choices"], 1)
            ],
        }  # fmt: skip

    def _span(self, doc: _Doc, start: object, end: object) -> tuple[int, int, int, int]:
        """A selection in UTF-16 offsets as code points and as UTF-8 bytes (§9 rule 8)."""
        if type(start) is not int or type(end) is not int:
            raise Refused(400, "start and end must be integers")
        a, b = doc.units.from_u16(start), doc.units.from_u16(end)
        if a is None or b is None or not a < b:
            raise Refused(400, "the selection is not a span inside the text")
        return a, b, doc.units.to_bytes(a), doc.units.to_bytes(b)

    def _part_scale(self, doc: _Doc, body: Mapping[str, Any]) -> int | None:
        """The power of ten of the first scale part of a request that gives one, or None."""
        parts = body.get("parts")
        for p in parts[:MAX_PARTS] if isinstance(parts, list) else []:
            if isinstance(p, Mapping) and p.get("role") == "scale":
                a, b, _, _ = self._span(doc, p.get("start"), p.get("end"))
                power = item_scale(doc.units.text, a, b)
                if power is not None:
                    return power
        return None

    def _part_sign(
        self, doc: _Doc, body: Mapping[str, Any], tok: Token, prefixes: list[str]
    ) -> bool:
        """Whether a sign part of a request makes the number negative, as admit reads a sign
        item (SPEC §4.6): brackets around the number inside the part, or a loss word before it
        in the same sentence. Call it with the vocabulary of the packet."""
        text = doc.units.text
        parts = body.get("parts")
        for p in parts[:MAX_PARTS] if isinstance(parts, list) else []:
            if not isinstance(p, Mapping) or p.get("role") != "sign":
                continue
            a, b, _, _ = self._span(doc, p.get("start"), p.get("end"))
            br = brackets_around(text, tok, prefixes)
            if br is not None and a <= br[0] and br[1] <= b:
                return True
            if b <= tok.start and loss_sign(text, a, b, tok.start):
                between = text[a : tok.start]
                if (
                    a >= sentence(text, tok.start)[0]
                    and not tokens(text, a, tok.start, include_starting_sign=True)
                    and "\n" not in between
                    and "\t" not in between
                    and not gain_word(text, a, tok.start)
                ):
                    return True
        return False

    def _candidate(
        self, doc: _Doc, slot: Slot, task: Mapping[str, Any], body: Mapping[str, Any]
    ) -> dict[str, Any]:
        """The person's candidate from a selection (§8, A correction is a selection)."""
        with using(doc.schema.vocabulary):  # the scale words of the packet's packs
            return self._read_candidate(doc, slot, task, body)

    def _read_candidate(
        self, doc: _Doc, slot: Slot, task: Mapping[str, Any], body: Mapping[str, Any]
    ) -> dict[str, Any]:
        a, b, start, end = self._span(doc, body.get("start"), body.get("end"))
        spec = doc.schema.fields[slot.field]
        typed = body.get("value")
        if typed is not None and (not isinstance(typed, str) or len(typed) > 1000):
            raise Refused(400, "the typed value must be a string of 1000 characters at most")
        typed = typed.strip() if typed else None
        candidate: dict[str, Any] = {"field": slot.field}
        if task["item"] == "number":
            if typed:
                number = parse_value(typed)
                if number is None:
                    raise Refused(400, "the typed value is not a number")
            else:
                found = [t for t in tokens(doc.units.text, a, b) if t.value is not None]
                if not found or found[0].value is None:
                    raise Refused(400, "the selection has no number: select it, or type it")
                # The value in full (§8): a scale word or suffix inside the selection scales it,
                # else a cited scale part (#496).
                scaled = scaled_value(doc.units.text[:b], found[0])
                power = self._part_scale(doc, body) if scaled is None else None
                if power is not None:
                    scaled = scale_by(found[0].value, power)
                    if scaled is None:
                        raise Refused(400, "the scaled value has more than 1,000,000 digits")
                number = found[0].value if scaled is None else scaled
            candidate["value"] = canonical(number)
            units = [c["unit"] for c in task["choices"] if isinstance(c["unit"], str)]
            unit = spec.unit or (units[0] if units else None)
            if unit is not None:
                candidate["unit"] = unit
        else:
            candidate["value"] = typed or normalize_ws(doc.units.text[a:b]).strip()
        if slot.key is not None:
            candidate["key"] = slot.key
        evidence = [{"start": start, "end": end}]
        parts = body.get("parts") or []
        if not isinstance(parts, list) or len(parts) > MAX_PARTS:
            raise Refused(400, f"parts must be a list of {MAX_PARTS} parts at most")
        for p in parts:
            if not isinstance(p, Mapping) or p.get("role") not in ROLES:
                raise Refused(400, f"each part needs a role: one of {', '.join(ROLES)}")
            _, _, ps, pe = self._span(doc, p.get("start"), p.get("end"))
            evidence.append({"role": p["role"], "start": ps, "end": pe})
        n = 1
        while f"review-{n}" in doc.ids:
            n += 1
        candidate["id"] = f"review-{n}"
        candidate["proposer"] = f"person:{self.reviewer}"
        candidate["evidence"] = evidence
        return candidate

    def _ask(
        self,
        doc: _Doc,
        slot: Slot,
        task: Mapping[str, Any],
        body: Mapping[str, Any],
        candidate: Mapping[str, Any],
        blind: bool = False,
    ) -> list[dict[str, str]]:
        """The parts of a number correction that do not agree, each with its part and the words
        that the page shows (#496). The page asks again before it saves. The value must be the
        selected number with the scale and the sign of the text near it: a scale in the
        selection, a cited scale part, or a scale word on the lines above it. A choice of the
        task that differs only in its sign is also a question, but not with ``blind``: then the
        person did not get the choices (SPEC §4.20)."""
        if task["item"] != "number":
            return []
        if blind:
            task = {**task, "choices": []}
        with using(doc.schema.vocabulary):  # the scale and loss words of the packet's packs
            return self._ask_number(doc, slot, task, body, candidate)

    def _ask_number(
        self,
        doc: _Doc,
        slot: Slot,
        task: Mapping[str, Any],
        body: Mapping[str, Any],
        candidate: Mapping[str, Any],
    ) -> list[dict[str, str]]:
        a, b, _, _ = self._span(doc, body.get("start"), body.get("end"))
        text = doc.units.text
        found = [t for t in tokens(text, a, b) if t.value is not None]
        value = Decimal(candidate["value"])  # canonical() of a parsed number: finite
        if not found or value == 0:
            return []
        # each number that the value matches at some scale. admit takes one of them by its unit,
        # so the scale and sign questions read each one.
        abs_value = value.copy_abs()
        matched = [
            t for t in found if t.value is not None and abs_value in _scaled(t.value.copy_abs())
        ]
        spec = doc.schema.fields[slot.field]
        out = []
        cited = self._part_scale(doc, body) is not None  # a part with no scale asks too
        for m in (matched or found[:1]) if not cited and spec.unit != "%" else []:
            # the first number as written with a scale above it gets the question
            assert m.value is not None
            near = _near_scale(text, m) if token_scale(text[:b], m) is None else None
            if near is not None and abs_value == m.value.copy_abs():
                power, line = near
                full = scale_by(abs_value, power)
                if full is None:  # past the digit limit there is no value in full (#580)
                    continue
                out.append({"part": "scale", "text": (
                    f"The value is the number as written, {text[m.start : m.end]}, but the text "
                    f'above it gives a scale: "{line}". If the scale applies, select the scale '
                    f'words, or type the value in full: {canonical(full)}, with "-" for a '
                    "negative value."
                )})  # fmt: skip
                break
        # as admit reads it: brackets make a sign only on a field with a unit, or a cited sign part
        signs = doc.schema.units.get(spec.unit, ([], []))[0] if spec.unit is not None else None
        prefixes = signs if signs is not None else []
        for m in matched:  # the first number with the other sign gets the question
            assert m.value is not None
            negative = (
                m.value < 0
                or bracket_sign(text, m, signs)
                or self._part_sign(doc, body, m, prefixes)
            )
            if (value < 0) != negative:
                out.append({"part": "sign", "text": (
                    f"The value is {_sign(value)}, but the text writes the number "
                    f"{text[m.start : m.end]} as {'negative' if negative else 'positive'}."
                )})  # fmt: skip
                break
        for n, c in enumerate(task["choices"], 1):
            try:
                other = Decimal(c["value"])
            except (InvalidOperation, TypeError):
                continue
            if not other.is_finite() or other == 0 or (other < 0) == (value < 0):
                continue
            if other.copy_abs() in _scaled(value.copy_abs()) or value.copy_abs() in _scaled(
                other.copy_abs()
            ):
                out.append({"part": "sign", "text": (
                    f"The value is {_sign(value)}, but value {n} of the task is "
                    f"{_sign(other)}: {c['shown']}. Read the sign that the field description "
                    "asks for. Keep the sign in the selection and type the value you mean."
                )})  # fmt: skip
        return out

    def check(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """Run the ``admit`` call of ``review resolve`` for a correction, and give the outcome
        (§6.2). This writes nothing."""
        tk, doc, slot, task = self._task(body.get("task"))
        verdict = body.get("verdict")
        if tk in doc.labels:
            raise Refused(400, "a calibrate task takes no correction")
        if tk in doc.texts:
            raise Refused(400, "a model text task takes no correction")
        if task["item"] == "closed_set" and task["mode"] != "audit":
            raise Refused(400, "a closed_set task takes no correction: the options are closed")
        if not isinstance(verdict, str) or verdict not in CORRECTIONS:
            raise Refused(400, "the verdict must be correct or adjust_span")
        candidate = self._candidate(doc, slot, task, body)

        def fail(message: str) -> AnswerError:
            return AnswerError(self.reviewer, None, message)

        decisions = doc.packet.receipt["decisions"]
        # a label task of the blind audit: the check reads the person's candidate only
        hide = range(len(decisions)) if is_label_task(task) else ()
        try:
            found = _correct(slot, candidate, doc.packet, decisions, _admit_only(doc.packet),
                             fail, hide)  # fmt: skip
        except AnswerError as exc:
            raise Refused(400, exc.reason) from exc
        d = found.decision
        shown = d.get("value")
        if task["item"] == "number" and isinstance(shown, str):
            value = candidate["evidence"][0]
            with contextlib.suppress(PacketError):
                span = (value["start"], value["end"])
                shown = _number(shown, d.get("unit"), span, doc.units.source)
        return {
            "outcome": d["outcome"],
            "codes": [{"code": c, "text": DESCRIPTIONS.get(c, "")} for c in d["codes"]],
            "keep": [c for c in d["codes"] if c not in INFO],
            "missing": list(d.get("missing") or []),
            "shown": shown,
            "ask": self._ask(doc, slot, task, body, candidate),
        }

    def answer(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """Write the answer of ``body`` (``write``), and give the queue."""
        self.write(body)
        return self.queue()

    def write(
        self, body: Mapping[str, Any], blind: bool = False, hide: Collection[int] = ()
    ) -> tuple[dict[str, Any], str]:
        """Check an answer against its task (§9 rule 8), then append it to the answer log of the
        reviewer. A correction counts only when the gate does not reject it and the person kept
        each code that is not informational (§6.2). The result is the record and its
        ``entry_sha256``. With ``blind``, the person did not get the choices of the task, so no
        message speaks of them. ``hide`` holds the receipt indexes of the decisions whose
        candidates the check leaves out too: for a blind task of the review API, the decisions
        of the other blind tasks (SPEC §4.20). The resolution still reads each candidate."""
        from ..store import StoreError, reviewer_key

        tk, doc, slot, task = self._task(body.get("task"))
        verdict = body.get("verdict")
        if not isinstance(verdict, str) or verdict not in VERDICTS:
            raise Refused(400, "the verdict is not an answer verdict")
        if tk in doc.labels and verdict in CORRECTIONS:
            raise Refused(400, "a calibrate task takes no correction")
        if task["item"] == "closed_set" and verdict not in closed_set_verdicts(task):
            raise Refused(400, CLOSED_SET_REFUSAL[task["mode"] == "audit"])
        if tk in doc.texts and verdict != "confirm":
            raise Refused(400, "an answer to a model text task has the verdict confirm")
        candidate = None
        kept = body.get("codes_kept") or []
        for name in ("keys", "ms"):
            if type(body.get(name)) is int and body[name] >= _LIMIT:
                raise Refused(400, f"{name} must be less than 2^31")
        if verdict in CORRECTIONS:
            candidate = self._candidate(doc, slot, task, body)
        record: dict[str, Any] = {
            "format": "answer@1",
            "task": tk,
            "reviewer": self.reviewer,
            "verdict": verdict,
            "decision": body.get("decision"),
            "candidate": candidate,
            "codes_kept": kept,
            "statements": body.get("statements") if tk in doc.texts else None,
            "nodes": None,
            "reason_seen": body.get("reason_seen"),
            "keys": body.get("keys"),
            "ms": body.get("ms"),
            "time": self._clock().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        if tk in doc.labels or verdict == "wrong":  # §5.3: answer@2
            record["format"] = "answer@2"
            record["field_keys"] = body.get("field_keys")
        if body.get("failure") is not None:  # an answer with no cause keeps its bytes (#881)
            record["failure"] = body["failure"]
        decisions = doc.packet.receipt["decisions"]
        if is_label_task(task):  # the person's candidate only, as ``audit labels`` reads it
            hide = range(len(decisions))
        try:
            checked = _check(self.reviewer, record, doc.by_key, doc.schema, doc.ids,
                             chained=False, labels=doc.labels)  # fmt: skip
            if checked.answer is None:
                read = _read(checked, doc.schema, doc.packet, decisions,
                             _admit_only(doc.packet), {}, hide)  # fmt: skip
                assert read.correction is not None
                d = read.correction.decision
                extra = [c for c in kept if c not in d["codes"]]
                if extra:
                    raise Refused(400, "the correction has no code " + ", ".join(extra))
                if d["outcome"] == "rejected":
                    raise Refused(409, "the gate rejects this correction: " + ", ".join(d["codes"]),
                                  "correction_rejected", d["codes"])  # fmt: skip
                if read.target is None:
                    left = [c for c in d["codes"] if c not in INFO and c not in kept]
                    raise Refused(409, "keep each code of the correction: " + ", ".join(left),
                                  "codes_not_kept", left)  # fmt: skip
        except AnswerError as exc:
            raise Refused(400, f"the answer breaks its task: {exc.reason}") from exc
        if candidate is not None and body.get("parts_seen") is not True:
            ask = self._ask(doc, slot, task, body, candidate, blind)
            if ask:
                words = " ".join(x["text"] for x in ask)
                raise Refused(409, "the parts of the correction do not agree: " + words,
                              "parts_disagree")  # fmt: skip
        try:
            head = self.store.append(("answers", doc.key, reviewer_key(self.reviewer)), record)
        except (StoreError, ValueError) as exc:  # ValueError: a number out of the JSON range
            raise Refused(
                409, f"the answer log cannot take the answer: {_printable(str(exc))}", "log_refused"
            ) from exc
        self._refresh(doc.key)
        return record, head


def _near_scale(text: str, tok: Token) -> tuple[int, str] | None:
    """The nearest scale word or currency scale above a number on its page (#496): on its line
    before it, or on one of the ``SCALE_LINES`` lines above it. Its power of ten, and the words
    of its line. This is a question for the person, not a decision of the gate."""
    end = tok.start
    for _ in range(SCALE_LINES + 1):
        start = text.rfind("\n", 0, end) + 1
        page = text.rfind("\f", start, end)
        start = max(start, page + 1)
        power = item_scale(text, start, end)
        if power is not None:
            line = normalize_ws(text[start:end]).strip()
            return power, line if len(line) <= 80 else line[:77] + "..."
        if page >= 0 or start == 0:
            return None
        end = start - 1
    return None


def _scaled(amount: Decimal) -> set[Decimal]:
    """``amount`` at each scale that the reader knows, and not scaled."""
    return {v for p in scale_powers() if (v := scale_by(amount, p)) is not None}


def _sign(value: Decimal) -> str:
    return "negative" if value < 0 else "positive"


def _inert(source: str) -> str:
    """``source`` with no meta refresh and no link, so that the frame cannot go to another host.
    This changes each http-equiv and href attribute name, also in the text."""
    return _HREF.sub("data-href", _EQUIV.sub("data-equiv", source))


def _marked(source: str, value: str | None) -> tuple[str, bool, int]:
    """``source`` with a box around ``value`` when the value occurs one time and not inside a
    tag. Return the HTML, whether it has the box, and the count of occurrences."""
    if value is None or not value.strip():
        return source, False, 0
    found = list(quote_pattern(value).finditer(source))
    if len(found) != 1:
        return source, False, len(found)
    m = found[0]
    at = m.start()
    if source.rfind("<", 0, at) > source.rfind(">", 0, at):
        return source, False, 1  # inside a tag: a box there would change the tag
    if source.rfind("<!--", 0, at) > source.rfind("-->", 0, at):
        return source, False, 1  # inside a comment
    low = source[:at].lower()
    for name in _RAW:
        opened = [o.start() for o in re.finditer(rf"<{name}[\t\n\f\r />]", low)]
        if opened and opened[-1] > low.rfind(f"</{name}"):
            return source, False, 1  # inside an element whose text is not markup
    return source[: m.start()] + _MARK + m.group() + "</mark>" + source[m.end() :], True, 1


def server(
    review: Review, port: int = 0, *, id_key: bytes | None = None
) -> tuple[ThreadingHTTPServer, str]:
    """The review server on 127.0.0.1 and its start URL, which holds the token after #.

    The page gets no key of the store. A store key is a hash of its object, and the object of
    a task holds the packet key, which comes from the proposed value. With a key, a person can
    make an object for each guess of the value and compare the hashes (#768). So each task has
    a task ID, ``task_id`` with ``id_key``, in each response and each request. ``id_key`` is
    random for each start when the caller gives none."""
    if id_key is not None and len(id_key) < ID_KEY_BYTES:
        raise ValueError(f"the key of the task IDs must have {ID_KEY_BYTES} bytes or more")
    secret = secrets.token_bytes(ID_KEY_BYTES) if id_key is None else id_key
    token = secrets.token_urlsafe(32)
    lock = threading.Lock()
    children = threading.BoundedSemaphore(CROP_CHILDREN)
    host = ""  # 127.0.0.1 and the bound port, set once the server binds

    def ident(key: str) -> str:
        return task_id(secret, key)

    def named(name: object) -> str:
        """The task key of the task ID of a request. The server makes the ID of each task
        and compares. It never looks for a name of a request in the store, so a store key in
        a request gives the same refusal for a task and for no task."""
        if not isinstance(name, str) or not _ID.fullmatch(name):
            raise Refused(400, "the task is not a task ID")
        found = [tk for tk in review.tasks if hmac.compare_digest(ident(tk), name)]
        if not found:
            raise Refused(404, "the task is not a task of this store")
        return found[0]

    def with_key(body: Mapping[str, Any]) -> dict[str, Any]:
        return {**body, "task": named(body.get("task"))}

    def answer(body: Mapping[str, Any]) -> dict[str, Any]:
        review.answer(with_key(body))  # its result has the task keys
        return review.queue(ident)

    class Handler(BaseHTTPRequestHandler):
        timeout = 30  # a client that sends less than its Content-Length holds a thread no longer

        def send(
            self,
            body: str | bytes,
            kind: str = "application/json",
            code: int = 200,
            csp: str = CSP,
        ) -> None:
            raw = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind if isinstance(body, bytes) else
                             f"{kind}; charset=utf-8")  # fmt: skip
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Content-Security-Policy", csp)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def refuse(self, code: int, why: str) -> None:
            self.close_connection = True
            self.send(json.dumps({"error": why}), code=code)

        def allowed(self, api: bool) -> bool:
            """Refuse a request for another host, and an API request without the token."""
            if self.headers.get("Host") != host:
                self.refuse(421, "the Host header must be 127.0.0.1 and the port")
                return False
            sent = self.headers.get(TOKEN_HEADER, "")
            if api and not hmac.compare_digest(sent.encode(), token.encode()):
                self.refuse(403, "open the start URL with its token")
                return False
            return True

        def run(self, call: Callable[[], Any]) -> None:
            try:
                with lock:
                    result = call()
            except Refused as exc:  # the store message of a log names the packet key
                self.refuse(exc.code, LOG_REFUSED if exc.kind == "log_refused" else exc.message)
                return
            except Exception:  # never send a trace with store data to the page
                self.refuse(500, "the server failed on this request")
                return
            self.send(json.dumps(result))

        def do_GET(self) -> None:
            path = self.path
            if path in STATIC:
                if self.allowed(api=False):
                    name, kind = STATIC[path]
                    self.send(files(__package__).joinpath(name).read_text("utf-8"), kind)
                return
            ticket = _TICKET.fullmatch(path)
            if ticket is not None:  # a frame cannot send the header; its ticket works one time
                if not self.allowed(api=False):
                    return
                with lock:
                    page = review.frame(ticket.group(1))
                if page is None:
                    self.refuse(404, "the frame ticket is not valid")
                else:
                    self.send(page, "text/html", csp=frame_csp(f"http://{host}"))
                return
            ticket = _CROP.fullmatch(path)
            if ticket is not None:  # an img element cannot send the header either (§9 rule 9)
                if self.allowed(api=False):
                    self.crop(ticket.group(1))
                return
            if not self.allowed(api=True):
                return
            if path == "/api/queue":
                self.run(lambda: review.queue(ident))
                return
            found = _API.fullmatch(path)
            if found is None:
                self.refuse(404, "no such path")
            elif found.group(1) == "task":
                self.run(lambda: {**review.view(named(found.group(2))), "task": found.group(2)})
            else:
                self.run(lambda: review.reason(named(found.group(2))))

        def crop(self, ticket: str) -> None:
            from ..read import crop

            # The permit comes before the source, so at most CROP_CHILDREN copies of a PDF are
            # in memory. The child process holds no lock, so a slow crop stops no other request.
            with children:
                try:
                    with lock:
                        source, page, box = review.crop_source(ticket)
                except Refused as exc:
                    self.refuse(exc.code, exc.message)
                    return
                try:
                    image = crop.run(source, page, box)
                except crop.CropError:
                    self.refuse(502, "the scan cannot be shown")
                    return
                finally:
                    del source
            self.send(image, "image/png", csp=CROP_CSP)

        def do_POST(self) -> None:
            if not self.allowed(api=True):
                return
            kind = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if kind != "application/json":
                self.refuse(415, "the body must be application/json")
                return
            length = self.headers.get("Content-Length", "")
            # only digits: int() also takes "+5", "1_0" and spaces
            if not (length.isascii() and length.isdigit()):
                self.refuse(411, "the request needs a Content-Length")
                return
            size = int(length)
            if size > MAX_BODY:
                self.refuse(413, f"the body must be {MAX_BODY} bytes at most")
                return
            try:
                body = json.loads(self.rfile.read(size))
            except (ValueError, RecursionError):  # deep nesting fits in 64 KiB
                self.refuse(400, "the body is not JSON")
                return
            if not isinstance(body, dict):
                self.refuse(400, "the body must be a JSON object")
            elif self.path == "/api/check":
                self.run(lambda: review.check(with_key(body)))
            elif self.path == "/api/answer":
                self.run(lambda: answer(body))
            else:
                self.refuse(404, "no such path")

        def log_message(self, *args: Any) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    host = f"127.0.0.1:{httpd.server_port}"
    return httpd, f"http://{host}/#{token}"
