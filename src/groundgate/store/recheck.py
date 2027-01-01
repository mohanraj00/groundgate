"""The recheck of the admitted facts of an old packet on a new capture of the same source, in the
format ``recheck@1`` (docs/design/recheck.md, #874). It changes no decision."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ..admit import verify
from ..canonical import SPEC_VERSION, Offsets, digest
from ..codes import FLAG
from ..model import PacketError
from ..passage import document_outline
from ..pin import check_pin, pin_digest, source_digest
from ..places import Places, layout_places
from ..text import normalize_ws, quote_pattern, sentence, verbatim_equal
from . import KEY, NotFound, Store, StoreError
from .packets import (
    READER,
    Packet,
    admit_packet,
    load_packet,
    load_reading,
    read_source,
    reading_format,
)

OUTCOMES = ("not_checked", "lost", "ambiguous", "changed_decision", "moved", "same")
MAX_PROBES = 200  # matches of one quote that the gate decides
REGION_LINES = 8  # lines at each end of a search region
WINDOW_LINES = 3  # lines before or after the line of a quote
SENTENCE = 200  # code points of the sentence before a value
_GROUP = {"CONFLICTING_CANDIDATES", "NOT_CORROBORATED", "OTHER_SPAN", "RELATION_FAILED",
          "RECORD_NOT_ADMITTED"}  # fmt: skip
_OWN = set(FLAG) - _GROUP
Json = dict[str, Any]
Span = tuple[int, int]  # code points


class _Text:
    """One text, with its byte offsets and code point offsets."""

    def __init__(self, text: str) -> None:
        self.text = text
        self._offsets = Offsets(text)

    def points(self, span: object) -> Span | None:
        """The code points of a byte span, or None for a span that is not valid (SPEC §2.2)."""
        if not isinstance(span, Mapping):
            return None
        start, end = span.get("start"), span.get("end")
        if type(start) is not int or type(end) is not int or start >= end:
            return None
        a, b = self._offsets.to_char(start), self._offsets.to_char(end)
        return None if a is None or b is None else (a, b)

    def span(self, at: Span) -> Json:
        return {"start": self._offsets.to_bytes(at[0]), "end": self._offsets.to_bytes(at[1])}

    def matches(self, quote: str, region: Span | None = None, limit: int = 0) -> list[Span]:
        """The matches of ``quote`` in ``region`` (SPEC §4.6), or the first ``limit`` of them."""
        if not quote.strip():
            return []
        found = []
        for m in quote_pattern(quote).finditer(self.text, *(region or (0, len(self.text)))):
            found.append((m.start(), m.end()))
            if len(found) == limit:
                break
        return found

    def one(self, quote: str, region: Span | None = None) -> Span | None:
        """The match of ``quote``, if the region has exactly one."""
        found = self.matches(quote, region, 2)
        return found[0] if len(found) == 1 else None

    def lines(self, at: Span, before: int = 0, after: int = 0) -> Span:
        """The lines of ``at``, with ``before`` lines before them and ``after`` lines after."""
        start = self.text.rfind("\n", 0, at[0]) + 1
        end = self.text.find("\n", at[1])
        for _ in range(before):
            start = self.text.rfind("\n", 0, max(start - 1, 0)) + 1
        for _ in range(after):
            end = -1 if end < 0 else self.text.find("\n", end + 1)
        return start, len(self.text) if end < 0 else end


def _region(old: _Text, new: _Text, at: Span) -> Span | None:
    """The new place of a search region, by its first and its last lines (section 3)."""
    if at == (0, len(old.text)):
        return 0, len(new.text)
    lines = [n for n in old.text[at[0] : at[1]].split("\n") if n.strip()]
    ends = []
    for side in (0, 1):
        for n in range(1, min(REGION_LINES, len(lines)) + 1):
            part = "\n".join(lines[-n:] if side else lines[:n])
            if old.one(part) is not None:
                found = new.one(part)
                if found is None:
                    return None
                ends.append(found[side])
                break
        else:
            return None
    return (ends[0], ends[1]) if ends[0] < ends[1] else None


def _context(old: _Text, new: _Text, quote: str, at: Span, found: list[Span], region: Span) -> (
    Span | None
):  # fmt: skip
    """The new place of the old ``quote`` at ``at`` by rules 2 and 3 of section 3."""
    if len(found) == 1:
        return found[0]
    sides = [(0, 0), *((n, 0) for n in range(1, WINDOW_LINES + 1)),
             *((0, n) for n in range(1, WINDOW_LINES + 1))]  # fmt: skip
    for before, after in sides:
        window = old.lines(at, before, after)
        part = old.text[slice(*window)]
        there = new.one(part, region) if old.one(part) is not None else None
        if there is None:
            continue
        here = [m for m in old.matches(quote, window) if m[0] <= at[0]]
        inside = new.matches(quote, there)
        if here and len(inside) == len(old.matches(quote, window)):
            return inside[len(here) - 1]
    return None


def _load(store: Store, k: str) -> Json:
    """A reading whose reader and options have the form that the recheck reads."""
    obj = load_reading(store, k)
    by, options = obj["reader"], obj["options"]
    if (
        not isinstance(by, Mapping)
        or set(by) != {"name", "version"}
        or not all(isinstance(v, str) for v in by.values())
        or not isinstance(options, Mapping)
        or "pages" not in options
    ):
        raise StoreError(f"the reader or the options of the reading {k} are not valid")
    return obj


class _Reading:
    """The new reading: its text and the inputs of ``admit`` that it gives."""

    def __init__(self, store: Store, k: str) -> None:
        self.obj = _load(store, k)
        self.text = store.get("text@1", self.obj["text"]).decode("utf-8")
        self.document: Any = None
        if self.obj["document"] is not None:
            from ..read.document import Document

            model = json.loads(store.get("document@1", self.obj["document"]))
            self.document = Document.from_dict(model, self.text)
        self.places: list[list[int]] | None = None
        if self.obj["layout"] is not None:
            from ..read.layout import Layout

            layout = json.loads(store.get("layout@1", self.obj["layout"]))
            self.places = layout_places(Layout.from_dict(layout))


class _Places:
    """The place of a value in one reading (section 6). With no reading, only the text gives it."""

    def __init__(self, text: _Text, reading: _Reading | None) -> None:
        self._text = text
        document = None if reading is None else reading.document
        self._pages = None
        if reading is not None and reading.places is not None:
            self._pages = Places(reading.places)
        self._headings: list[tuple[int, int, str]] | None = None
        if document is not None:
            data = text.text.encode("utf-8")
            self._headings = [
                (n["start"], n["level"], normalize_ws(data[n["start"] : n["end"]].decode("utf-8")))
                for n in document_outline(document)
                if n["level"] is not None
            ]

    def of(self, decision: Mapping[str, Any]) -> Json | None:
        if decision["source"] != "document" or decision["evidence"] is None:
            return None
        at = self._text.points(decision["evidence"])
        assert at is not None  # the receipt derives from the text
        text, (first, last) = self._text.text, self._text.lines((at[0], at[0]))
        row = column = before = None
        if "\t" in text[first:last]:
            row = normalize_ws(text[first:last].split("\t", 1)[0])
            column = text.count("\t", first, at[0])
            start = max(first, text.rfind("\t", first, at[0]) + 1)
        else:
            start = first
            before = normalize_ws(text[sentence(text, at[0])[0] : at[0]])[-SENTENCE:]
        headings = None
        if self._headings is not None:
            above: list[tuple[int, str]] = []
            for byte, level, words in self._headings:
                if byte > decision["evidence"]["start"]:
                    break
                above = [*(h for h in above if h[0] < level), (level, words)]
            headings = [words for _, words in above]
        page = None if self._pages is None else self._pages.pages(**decision["evidence"])
        return {
            "page": None if page is None else page[0],
            "headings": headings,
            "row": row,
            "column": column,
            "line": normalize_ws(text[start : at[0]]),
            "sentence": before,
        }


def _same_place(a: Json | None, b: Json | None) -> bool:
    if a is None or b is None:
        return a is b
    if a["row"] != b["row"] or a["column"] != b["column"]:
        return False
    if a["line"] != b["line"] and (a["sentence"] is None or a["sentence"] != b["sentence"]):
        return False
    return all(a[m] is None or b[m] is None or a[m] == b[m] for m in ("page", "headings"))


def _in_order(candidates: Sequence[object], decisions: Sequence[Json]) -> list[Json]:
    """The decision of each candidate, in the order of the candidates (SPEC §5)."""
    order = sorted(range(len(candidates)), key=lambda i: (digest("candidate", candidates[i]), i))
    out: list[Json] = [{}] * len(candidates)
    for i, decision in zip(order, decisions, strict=True):
        out[i] = decision
    return out


class _Moved:
    """A candidate on the new text. ``place`` says what rule 4 of section 3 has to do."""

    def __init__(self, old: _Text, new: _Text, candidate: object, decision: Json) -> None:
        self.candidate, self.lost_region, self.lost, self.ambiguous = candidate, False, False, False
        self.probes: list[Span] = []
        if not isinstance(candidate, Mapping) or "CANDIDATE_INVALID" in decision["codes"]:
            return  # the gate rejects it again, and reads no offset of it
        out = dict(candidate)
        whole = (0, len(new.text))
        region = whole
        if out.get("search_region") is not None:
            at = old.points(out.pop("search_region"))
            there = None if at is None else _region(old, new, at)
            self.lost_region = there is None
            region = there or whole
            if region != whole:
                out["search_region"] = new.span(region)
        given = candidate.get("evidence")
        if given is None:
            self.candidate = out
            return
        items, self._value = [], None
        for raw in [given] if isinstance(given, Mapping) else given:
            item = dict(raw)
            if item.get("source", "document") != "document":
                items.append(item)
                continue
            is_value = item.get("role", "value") == "value"
            cited = old.points(item)
            item.pop("start", None), item.pop("end", None)
            at = old.points(decision["evidence"]) if is_value else None
            at = at or cited
            quote = item.get("text")
            if not isinstance(quote, str) or not quote.strip():
                if at is None:
                    continue  # a span that is not valid, with no text
                quote = item["text"] = old.text[slice(*at)]
            if at is not None:
                within = region if is_value else whole
                found = new.matches(quote, within, MAX_PROBES + 1)
                cited_text = old.text[slice(*at)]
                if not found and verbatim_equal(cited_text, quote):
                    quote = cited_text  # it breaks a word at a line end, and the quote joins it
                    found = new.matches(quote, within, MAX_PROBES + 1)
                place = _context(old, new, quote, at, found, within)
                if place is not None:
                    item = {**new.span(place), **item}
                elif found:
                    item["text"] = quote  # the gate finds this text with no offset
                if place is None and is_value:
                    self.lost = not found
                    self.ambiguous = len(found) > MAX_PROBES
                    self.probes = [] if self.ambiguous else found
            if is_value:
                self._value = len(items)
            items.append(item)
        out["evidence"] = items[0] if isinstance(given, Mapping) and items else items
        self.candidate = out

    def at(self, span: Json) -> object:
        """The candidate with the value item at ``span``."""
        assert isinstance(self.candidate, dict)
        evidence = self.candidate["evidence"]
        if isinstance(evidence, Mapping):
            return {**self.candidate, "evidence": {**span, **evidence}}
        items = [{**span, **e} if i == self._value else e for i, e in enumerate(evidence)]
        return {**self.candidate, "evidence": items}


def _judgments(given: Iterable[object], text: str, candidates: Sequence[object]) -> list[Json]:
    """The judgments that name the new text and a new candidate (section 4). The admission finds
    the candidate by its id, so the id and the digest must be of the same candidate."""
    names = [
        (c.get("id") if isinstance(c, Mapping) else None, digest("candidate", c))
        for c in candidates
    ]
    here = digest("document", {"text": text})
    out = []
    for row in given:
        if (
            not isinstance(row, Mapping)
            or set(row) != {"document_sha256", "candidate_sha256", "judgment"}
            or not isinstance(row["judgment"], Mapping)
        ):
            raise PacketError(
                "a judgment of a recheck must be an object with document_sha256, "
                "candidate_sha256 and judgment"
            )
        cid = row["judgment"].get("candidate_id")
        named = any(
            type(i) is type(cid) and i == cid and d == row["candidate_sha256"] for i, d in names
        )
        if row["document_sha256"] == here and named:
            out.append(dict(row["judgment"]))
    return out


def _kept(old: Packet) -> list[object]:
    """The judgments of ``old`` in the form of section 4, for the same text."""
    names = {
        (type(c["id"]), c["id"]): digest("candidate", c)
        for c in old.candidates
        if isinstance(c, Mapping) and type(c.get("id")) in (str, int)
    }
    return [
        {
            "document_sha256": digest("document", {"text": old.text}),
            "candidate_sha256": names.get((type(j["candidate_id"]), j["candidate_id"])),
            "judgment": j,
        }
        for j in old.judgments or ()
    ]


def _applied(receipt: Mapping[str, Any]) -> set[tuple[str, str]]:
    return {(j["candidate_sha256"], j["question"]) for j in receipt["judgments"]}


_DECISION = ("candidate_id", "candidate_sha256", "field", "key", "outcome", "codes", "value",
             "unit", "source", "evidence")  # fmt: skip


def _is_receipt(obj: object) -> bool:
    """If ``obj`` has the members that a report of a receipt that does not verify reads."""
    if not isinstance(obj, Mapping) or not isinstance(obj.get("document"), Mapping):
        return False
    decisions, pin = obj.get("decisions"), obj.get("pin")
    return (
        "sha256" in obj["document"]
        and (pin is None or (isinstance(pin, Mapping) and {"source_sha256", "sha256"} <= set(pin)))
        and isinstance(decisions, list)
        and all(isinstance(d, Mapping) and set(_DECISION) <= set(d) for d in decisions)
    )


def _verified(old: Packet) -> bool:
    try:
        return verify(old.receipt, old.text, old.schema, old.candidates, **old.inputs()).ok
    except PacketError:  # an input is not valid
        return False


def _reader(reading: Json | None) -> Json | None:
    """The reader of a reading, for the report."""
    return None if reading is None else {**reading["reader"], "options": reading["options"]}


def _identity(reading: Json) -> tuple[tuple[str, str, Json], str | None]:
    """The reader of a reading, and the OCR version if OCR read a page."""
    version, _, engine = reading["reader"]["version"].partition("+tesseract.")
    options = {m: v for m, v in reading["options"].items() if m != "pages"}
    return (reading["reader"]["name"].partition("+")[0], version, options), engine or None


def _other_reader(a: Json, b: Json) -> bool:
    """If two readings come from different readers (section 9). The pages are a choice of the
    call, and the marks ``+tesseract`` and ``+open-table`` depend on the source, so they do not
    count. Two OCR versions do."""
    one, two = (_identity(r) for r in (a, b))
    if one[0] != two[0]:
        return True
    return None not in (one[1], two[1]) and one[1] != two[1]


def _stop(
    store: Store, old: Packet | None, receipt: Json, pin: Json | None, new: _Reading,
    read: Json | None, drift: bool,
) -> str | None:  # fmt: skip
    """The reason that stops the call before the admission, or None (section 2). ``read`` is the
    old reading."""
    if receipt.get("groundgate") != SPEC_VERSION:
        return "spec_version"
    if "profile" in receipt:
        return "profile"
    if old is None or not _verified(old):
        return "old_packet"
    try:
        source = store.get("source@1", new.obj["source"])
    except NotFound:
        return "capture"
    if pin is not None and source_digest(source) != pin["source_sha256"]:
        return "capture"
    if read is not None and read["source"] != new.obj["source"] and _other_reader(read, new.obj):
        return "reader"
    status = (new.obj.get("completeness") or {}).get("status")
    if not drift and (status != "complete" or new.obj["options"]["pages"] is not None):
        return "reading_not_complete"
    ocr = new.obj["reader"]["name"].endswith("+tesseract")
    if new.document is None and (ocr or old.outline is not None):
        return "no_document_model"
    return None


def _old_source(store: Store, packet: Json, receipt: Json) -> str | None:
    if receipt.get("pin") is not None:
        return str(receipt["pin"]["source_sha256"])
    if packet.get("reading") is None:
        return None
    try:
        source = load_reading(store, packet["reading"])["source"]
        return source_digest(store.get("source@1", source))
    except (NotFound, StoreError):
        return None


def recheck(
    store: Store,
    packet: str,
    reading: str,
    pin: Mapping[str, Any],
    judgments: Iterable[object] = (),
) -> Json:
    """Admit the candidates of ``packet`` again on ``reading``, the reading of a new capture of
    the source, and give the ``recheck@1`` report: one outcome for each admitted fact of
    ``packet``.

    ``packet`` and ``reading`` are keys of ``store``. ``pin`` is the source pin of the new capture
    (SPEC §4.14), and the store must hold its bytes as the source of the reading. Each item of
    ``judgments`` has the members ``document_sha256``, ``candidate_sha256`` and ``judgment``
    (docs/design/recheck.md, section 4). The call writes the new packet to the store. It raises
    ``StoreError`` or ``PacketError`` if there is nothing to report on."""
    given = check_pin(pin)
    return _report(store, *_old(store, packet), reading, given, judgments)


def drift(store: Store, packet: str, judgments: Iterable[object] = ()) -> Json:
    """Read the source of ``packet`` again with the installed reader, and give the ``recheck@1``
    report on each admitted fact of ``packet``. The source is the same, so each other outcome
    than ``same`` comes from the reader (docs/design/recheck.md, section 9).

    The call gets the bytes, the pages and the options from the stored reading of ``packet``. It
    does not use the reading cache, so the reader always runs. It writes the new reading and the
    new packet to ``store``. If the text does not change and ``judgments`` is empty, the
    judgments of ``packet`` stay valid. It raises ``StoreError`` if
    ``packet`` names no reading, or if the source is not in the store, and ``ReadError`` if the
    installed reader refuses the source."""
    found, receipt, old = _old(store, packet)
    if not isinstance(found["packet"].get("reading"), str):
        raise StoreError(f"the packet {packet} names no reading, so its source is not known")
    read = _load(store, found["packet"]["reading"])
    options, name = read["options"], read["reader"]["name"]
    if name.partition("+")[0] != READER:
        raise StoreError(
            f"another reader made the reading {found['packet']['reading']}: read the source again "
            "with its adapter, and give the new reading to recheck"
        )
    kind = reading_format(read)
    if kind is None:
        raise StoreError(
            f"the reading {found['packet']['reading']} names no source format: read the file "
            "again, and give the new reading to recheck"
        )
    ocr = options.get("ocr", name.endswith("+tesseract"))
    suffix = "txt" if kind == "text" else kind
    reading, _ = read_source(
        store,
        Path(f"source.{suffix}"),
        store.get("source@1", read["source"]),
        options["pages"],
        ocr=ocr,
        audit="audit" in options,
        signs="signs" in options,
        document=ocr
        or read["document"] is not None
        or (old is not None and old.outline is not None),
        cache=False,  # a library of the reader can change, and the reader keeps its version
    )
    pin = None if old is None else old.pin
    return _report(store, found, receipt, old, reading, pin, judgments, drift=True)


def _old(store: Store, packet: str) -> tuple[Json, Json, Packet | None]:
    """The key and the object of the old packet, its receipt, and its inputs or None."""
    if not isinstance(packet, str) or not KEY.fullmatch(packet):
        raise ValueError("the packet is not a store key")
    found = json.loads(store.get("packet@1", packet))
    if not isinstance(found, dict) or not isinstance(found.get("receipt"), str):
        raise StoreError(f"the packet@1 object {packet} has no receipt")
    receipt = json.loads(store.get("receipt@1", found["receipt"]))
    if not _is_receipt(receipt):
        raise StoreError(f"the receipt@1 object {found['receipt']} is not a receipt")
    try:
        old: Packet | None = load_packet(store, packet)
    except (StoreError, NotFound):
        old = None  # an input is gone, or it does not agree with its key
    return {"key": packet, "packet": found}, receipt, old


def _report(
    store: Store, named: Json, receipt: Json, old: Packet | None, reading: str,
    given: Json | None, judgments: Iterable[object], drift: bool = False,
) -> Json:  # fmt: skip
    """The report on the old packet. ``given`` is the new pin. Only ``drift`` can give None."""
    packet, found = named["key"], named["packet"]
    new = _Reading(store, reading)
    try:
        read = None if found.get("reading") is None else _load(store, found["reading"])
    except (NotFound, StoreError):
        read = None
    why = _stop(store, old, receipt, given, new, read, drift)
    source = (
        given["source_sha256"] if given else source_digest(store.get("source@1", new.obj["source"]))
    )
    report: Json = {
        "format": "recheck@1",
        "spec": SPEC_VERSION,
        "covers": "old_facts",
        "old": {
            "packet": packet,
            "receipt_sha256": receipt.get("receipt_sha256"),
            "document_sha256": receipt["document"]["sha256"],
            "source_sha256": _old_source(store, found, receipt),
            "pin_sha256": (receipt.get("pin") or {}).get("sha256"),
            "reader": _reader(read),
        },
        "new": {
            "packet": None,
            "receipt_sha256": None,
            "document_sha256": digest("document", {"text": new.text}),
            "source_sha256": source,
            "pin_sha256": None if given is None else pin_digest(given),
            "reading": reading,
            "reader": _reader(new.obj),
        },
        "judgments": {"used": 0, "unused": 0},
        "counts": dict.fromkeys(OUTCOMES, 0),
        "facts": [],
    }
    admitted = [d for d in receipt["decisions"] if d["outcome"] == "admitted"]
    if why is not None or old is None:
        report["facts"] = [_row(d, None, "not_checked", why, None, None, None) for d in admitted]
        report["counts"]["not_checked"] = len(admitted)
        return report

    old_text, new_text = _Text(old.text), _Text(new.text)
    before = _in_order(old.candidates, receipt["decisions"])
    moved = [_Moved(old_text, new_text, c, d) for c, d in zip(old.candidates, before, strict=True)]
    rows = list(judgments)
    if drift and new.text == old.text:  # each offset and each judgment stays valid
        for m, candidate in zip(moved, old.candidates, strict=True):
            m.candidate, m.probes = candidate, []
            m.lost_region = m.lost = m.ambiguous = False
        rows = rows or _kept(old)
    inputs: Json = {
        "references": old.references,
        "document_source": old.document_source if given is None or drift else given["url"],
        "packs": old.packs,
        "doubt": None if new.document is None else new.document.doubt or None,
        "pin": given,
        "places": new.places,
        "completeness": None if drift and old.completeness is None else new.obj.get("completeness"),
        "outline": None if old.outline is None else document_outline(new.document),
    }
    _probe(old, new_text, moved, inputs)
    candidates = [m.candidate for m in moved]
    used = _judgments(rows, new.text, candidates)
    report["judgments"] = {"used": len(used), "unused": len(rows) - len(used)}
    k, made = admit_packet(
        store, new.text, old.schema, candidates, old.policy, receipt["document"]["id"],
        used or None, reading=reading, **inputs,
    )  # fmt: skip
    fresh = made.to_dict()
    report["new"].update(packet=k, receipt_sha256=fresh["receipt_sha256"])

    after = _in_order(candidates, fresh["decisions"])
    old_places = _Places(old_text, _old_reading(store, old))
    new_places = _Places(new_text, new)
    asked, answered = _applied(receipt), _applied(fresh)
    judge = (old.policy or {}).get("judge")
    clears = "KEY_NOT_AT_VALUE" in ((judge or {}).get("clear") or {})
    at = {id(d): i for i, d in enumerate(before)}
    for decision in admitted:
        i = at[id(decision)]
        now = after[i]
        need = {q for c, q in asked if c == decision["candidate_sha256"]} if judge else set()
        if clears and "KEY_NOT_AT_VALUE" in now["codes"]:
            need.add("key")
        if now["outcome"] == "rejected":
            need = set()  # a judgment never overturns a rejection
        was, here = old_places.of(decision), new_places.of(now)
        reason = None
        if moved[i].lost_region:
            outcome, reason = "not_checked", "search_region"
        elif any((now["candidate_sha256"], q) not in answered for q in need):
            outcome, reason = "not_checked", "judgment"
        elif moved[i].lost:
            outcome = "lost"
        elif moved[i].ambiguous:
            outcome = "ambiguous"
        elif now["outcome"] != "admitted" or now["value"] != decision["value"]:
            outcome = "changed_decision"
        else:
            outcome = "same" if _same_place(was, here) else "moved"
        report["counts"][outcome] += 1
        report["facts"].append(_row(decision, now, outcome, reason, old_text, was, here))
    return report


def _old_reading(store: Store, old: Packet) -> _Reading | None:
    """The old reading, or None. A reading that is not in the store gives no page and no
    headings, and the place then has null for them."""
    if old.reading is None:
        return None
    try:
        return _Reading(store, old.reading)
    except (NotFound, StoreError, ValueError):
        return None


def _probe(old: Packet, new: _Text, moved: Sequence[_Moved], inputs: Json) -> None:
    """Rule 4 of section 3: the gate decides each match of a quote that has no one place."""
    from ..admit import admit

    probes = [(m, span) for m in moved for span in m.probes]
    if not probes:
        return
    given = [m.at(new.span(span)) for m, span in probes]
    receipt = admit(new.text, old.schema, given, old.policy, **inputs).to_dict()
    passed: dict[int, list[object]] = {}
    for (m, _), candidate, d in zip(
        probes, given, _in_order(given, receipt["decisions"]), strict=True
    ):
        if d["outcome"] != "rejected" and not _OWN & set(d["codes"]):
            passed.setdefault(id(m), []).append(candidate)
    for m in moved:
        hits = passed.get(id(m), [])
        if len(hits) == 1:
            m.candidate = hits[0]
        m.ambiguous = m.ambiguous or len(hits) > 1


def _row(
    old: Json, new: Json | None, outcome: str, reason: str | None, text: _Text | None,
    was: Json | None, here: Json | None,
) -> Json:  # fmt: skip
    record = {"record": old["record"]} if old.get("record") is not None else {}
    at = None
    if text is not None and old["source"] == "document":
        at = text.points(old["evidence"])
    return {
        "outcome": outcome,
        "reason": reason,
        "candidate_id": old["candidate_id"],
        "field": old["field"],
        "key": old["key"],
        "value": old["value"],
        "unit": old["unit"],
        **record,
        "quote": None if text is None or at is None else text.text[slice(*at)],
        "old": {
            "candidate_sha256": old["candidate_sha256"],
            "span": old["evidence"] if old["source"] == "document" else None,
            "locator": old.get("locator"),
            "place": was,
        },
        "new": None
        if new is None
        else {
            "candidate_sha256": new["candidate_sha256"],
            "outcome": new["outcome"],
            "codes": new["codes"],
            "span": new["evidence"] if new["source"] == "document" else None,
            "locator": new.get("locator"),
            "place": here,
        },
    }
