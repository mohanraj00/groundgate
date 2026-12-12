"""A self-contained HTML review page for a receipt.

The page shows the document with every evidence span highlighted by outcome, and one card per
decision saying what was decided and why. It lists the packs that the receipt names, and marks
each admitted value that read a pack with a draft route. It has no scripts and loads nothing: a
Content-Security-Policy forbids both, so a hostile document cannot run code in the reviewer's
browser even if it slipped past escaping.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from html import escape
from itertools import pairwise
from typing import Any

from .admit import verify
from .canonical import Offsets, digest
from .codes import DESCRIPTIONS
from .model import Policy, Schema
from .pack import BUILT_IN_SHA256, built_in_pack
from .read.layout import Layout

OUTCOMES = ("needs_verification", "rejected", "admitted")
LABELS = {
    "needs_verification": "Needs verification",
    "rejected": "Rejected",
    "admitted": "Admitted",
}
_SURROGATE = re.compile("[\ud800-\udfff]")
_C0 = re.compile("[\x01-\x08\x0b-\x1f\x7f]")  # tab, LF and CR stay
_NO_REFERENCE = re.compile("[\x00\x80-\x9f]")
SEVERITY = {"admitted": 0, "needs_verification": 1, "rejected": 2}


ROLES = ("sign", "scale", "unit", "field", "key")  # SPEC §2.5 role items
NOT_IN_DOCUMENT = ("reference", "external", "knowledge")  # sources whose spans are elsewhere


@dataclass
class _Part:
    j: int
    role: str
    passed: bool
    found: bool  # the receipt gives the part a span
    span: tuple[int, int] | None  # code points in the decision's text
    cited: str | None  # the text at the span, when the report has that text


@dataclass
class _Item:
    n: int
    decision: Mapping[str, Any]
    candidate: Any
    span: tuple[int, int] | None  # code points in the decision's text
    in_document: bool = True  # the spans are in the document text
    cited: str | None = None  # the text at the value span, when the report has that text
    parts: list[_Part] = field(default_factory=list)


@dataclass
class _Pack:
    entry: Mapping[str, Any]  # the entry in the receipt member packs
    measured: int  # the number of measured routes in the pack's status table


def _e(s: object) -> str:
    # A lone surrogate (half an emoji from a model) cannot be written as UTF-8: show U+FFFD.
    # A page on stdout can reach a terminal (#544), so no control character stays raw. A C0
    # control becomes a character reference, which a browser shows as the raw character. A
    # browser reads NUL and most C1 references as other characters, so these show U+FFFD.
    html = escape(_NO_REFERENCE.sub("\ufffd", _SURROGATE.sub("\ufffd", str(s))), quote=True)
    return _C0.sub(lambda m: f"&#x{ord(m[0]):x};", html)


def _wrap(name: object) -> str:
    """Escaped identifier that may line-break after underscores."""
    return _e(name).replace("_", "_<wbr>")


def _short(sha: object) -> str:
    s = str(sha)
    return s[:19] + "…" if len(s) > 20 else s


def render(
    receipt: Mapping[str, Any],
    text: str,
    candidates: Sequence[object],
    *,
    schema: Schema | Mapping[str, Any] | None = None,
    policy: Policy | Mapping[str, Any] | None = None,
    layout: Layout | None = None,
    title: str | None = None,
    judgments: Sequence[object] | None = None,
    references: Sequence[object] | None = None,
    document_source: str | None = None,
    packs: Sequence[object] = (),
    pack_dir: str | os.PathLike[str] | None = None,
    doubt: Sequence[object] | None = None,
    pin: Mapping[str, Any] | None = None,
    places: Sequence[object] | None = None,
    completeness: Mapping[str, Any] | None = None,
    outline: Sequence[object] | None = None,
    failures: Mapping[str, int] | None = None,
) -> str:
    """Render ``receipt`` over ``text``. ``candidates`` supply the quotes shown on each card.

    With ``schema`` (and ``policy``, ``judgments``, ``references``, ``document_source``, ``packs``,
    ``doubt``, ``pin``, ``places``, ``completeness`` and ``outline`` if they were used), the
    receipt is re-derived first and the page says whether it matched. Without them the page
    says it is unverified. ``pack_dir`` is a folder of pack files, and ``verify`` reads it
    with the same rules (docs/design/packs.md §11). The page shows the cited text of a
    reference decision only when ``references`` holds that reference. ``failures`` is the number
    of review answers with each cause of a wrong value (``groundgate.review.measures.failures``).
    """
    verified = (
        None
        if schema is None
        else verify(
            receipt,
            text,
            schema,
            candidates,
            policy,
            judgments,
            references=references,
            document_source=document_source,
            packs=packs,
            pack_dir=pack_dir,
            doubt=doubt,
            pin=pin,
            places=places,
            completeness=completeness,
            outline=outline,
        ).ok
    )
    texts: dict[str, tuple[str, Offsets]] = {}
    for r in references or ():
        if (
            isinstance(r, Mapping)
            and isinstance(r.get("id"), str)
            and isinstance(r.get("text"), str)
        ):
            texts.setdefault(r["id"], (r["text"], Offsets(r["text"])))
    document = (text, Offsets(text))
    by_sha = {digest("candidate", c): c for c in candidates}
    items = []
    for n, d in enumerate(receipt.get("decisions", [])):
        # The spans of a decision are in the text of its value item: the document, or a
        # reference. External and knowledge decisions have no spans.
        source, ref = d.get("source"), d.get("ref")
        in_document = source not in NOT_IN_DOCUMENT
        own: tuple[str, Offsets] | None = None
        if in_document:
            own = document
        elif source == "reference" and isinstance(ref, str):
            own = texts.get(ref)
        span = _span(own, d.get("evidence"))
        item = _Item(n, d, by_sha.get(d.get("candidate_sha256")), span, in_document)
        item.cited = _cited(own, span)
        raw = d.get("parts")
        for j, p in enumerate(raw if isinstance(raw, list) else []):
            if not isinstance(p, Mapping):
                continue
            role = str(p.get("role")) if p.get("role") in ROLES else "other"
            found = p.get("start") is not None or p.get("end") is not None
            pspan = _span(own, p)
            part = _Part(j, role, p.get("passed") is True, found, pspan, _cited(own, pspan))
            item.parts.append(part)
        items.append(item)

    doc = receipt.get("document", {})
    heading = title or doc.get("id") or "Admission report"
    summary = receipt.get("summary", {})
    parts = [_HEAD.format(title=_e(heading))]
    parts.append('<header class="top"><div class="brand">groundgate report</div>')
    parts.append(f"<h1>{_e(heading)}</h1>")
    parts.append('<div class="stats">')
    for o in ("admitted", "needs_verification", "rejected"):
        parts.append(
            f'<span class="stat {o}"><b>{int(summary.get(o, 0))}</b> {LABELS[o].lower()}</span>'
        )
    parts.append("</div>")
    if verified is True:
        status = '<span class="ok">✓ receipt verified</span>: re-derived from its inputs'
    elif verified is False:
        status = '<span class="bad">✗ receipt does not match its inputs</span>'
    else:
        status = "receipt not verified"
    parts.append(
        f'<p class="meta">{status} · spec {_e(receipt.get("groundgate"))} · '
        f'<span title="{_e(receipt.get("receipt_sha256"))}">receipt '
        f"{_e(_short(receipt.get('receipt_sha256')))}</span> · "
        f'<span title="{_e(doc.get("sha256"))}">document {_e(_short(doc.get("sha256")))}</span>'
        "</p>"
    )
    reading = _reading_line(receipt.get("completeness"))
    if reading is not None:
        parts.append(f'<p class="meta">{reading}</p>')
    if failures:
        causes = ", ".join(f"{_e(name)} {int(n)}" for name, n in failures.items())
        parts.append(f'<p class="meta">causes of wrong values in the review: {causes}</p>')
    coverage = receipt.get("coverage", [])
    if coverage:
        parts.append('<ul class="coverage">')
        for c in coverage:
            parts.append(
                f"<li><b>{_e(c.get('field'))}</b> <code>{_e(c.get('code'))}</code> "
                f"{_e(DESCRIPTIONS.get(str(c.get('code')), ''))}</li>"
            )
        parts.append("</ul>")
    parts.append(_packs(receipt, items))
    parts.append("</header>")

    parts.append('<main><aside class="decisions">')
    parts.append('<div class="filters">Show')
    for o in OUTCOMES:
        parts.append(
            f'<label class="{o}"><input type="checkbox" id="show-{o}" checked> {LABELS[o]}</label>'
        )
    parts.append("</div>")
    for o in (*OUTCOMES, "other"):
        group = sorted(
            (i for i in items if _outcome(i) == o),
            key=lambda i: (i.span is None, i.span or (0, 0), i.n),
        )
        if not group:
            continue
        label = LABELS.get(o, "Unrecognised outcome")
        parts.append(f'<section class="group {o}"><h2>{label} <span>{len(group)}</span></h2>')
        parts.extend(_card(i, layout) for i in group)
        parts.append("</section>")
    parts.append('</aside><article class="doc">')
    parts.append(_document(text, items, layout))
    parts.append("</article></main></body></html>\n")
    return "".join(parts)


def _measured(entry: Mapping[str, Any]) -> int:
    """The number of measured routes of a pack that the receipt names. Only a built-in pack with
    its released digest can have a measured row (SPEC §4.8, check L8). So each other pack, also
    a pack that this report cannot find, is draft in every route."""
    pid, version = entry.get("id"), entry.get("version")
    if not isinstance(pid, str) or not isinstance(version, str):
        return 0
    if BUILT_IN_SHA256.get((pid, version)) != entry.get("sha256"):
        return 0
    pack = built_in_pack(pid, version)
    rows = pack.get("status", []) if pack is not None else []
    return sum(1 for r in rows if isinstance(r, Mapping) and r.get("status") == "measured")


def _draft_reads(d: Mapping[str, Any]) -> list[object]:
    """The packs that the decision member ``packs`` names, when the decision admitted its value.

    A route is one pack, kind, field and code, and a route with no status row is draft
    (docs/design/extensions.md §8). The receipt does not say which route admitted the value, so
    each pack that the decision read has a draft route that can apply. The report marks the value
    then. It can mark one value too many, never one too few."""
    raw = d.get("packs")
    if d.get("outcome") != "admitted" or not isinstance(raw, list):
        return []
    return raw


def _packs(receipt: Mapping[str, Any], items: list[_Item]) -> str:
    """The packs that the receipt names, with their version, digest and status."""
    raw = receipt.get("packs")
    packs = [
        _Pack(e, _measured(e))
        for e in (raw if isinstance(raw, list) else [])
        if isinstance(e, Mapping)
    ]
    marked = sum(1 for i in items if _draft_reads(i.decision))
    if not packs and not marked:
        return ""
    out = ['<div class="packs"><b>Packs</b>']
    if packs:
        out.append("<ul>")
        for p in packs:
            e = p.entry
            if p.measured:
                routes = "1 measured route" if p.measured == 1 else f"{p.measured} measured routes"
                status = f"{routes}, the other routes draft"
            else:
                status = "draft"
            out.append(
                f"<li><code>{_e(e.get('id'))}</code> {_e(e.get('type'))} "
                f"{_e(e.get('version'))} "
                f'<span title="{_e(e.get("sha256"))}">{_e(_short(e.get("sha256")))}</span> '
                f'<span class="pill draft">{status}</span></li>'
            )
        out.append("</ul>")
    else:
        out.append(" none")
    if marked == 0:
        count = "No admitted value read a pack with a draft route."
    elif marked == 1:
        count = "1 admitted value read a pack with a draft route. Its card has the mark "
    else:
        count = f"{marked} admitted values read a pack with a draft route. Each of their cards "
        count += "has the mark "
    if marked:
        count += '<span class="pill draft">draft pack</span>.'
    out.append(
        f'<p class="note">{count} A mark means that groundgate read the pack for the value. '
        "It does not mean that the pack changed the outcome.</p></div>"
    )
    return "".join(out)


def _span(own: tuple[str, Offsets] | None, obj: object) -> tuple[int, int] | None:
    """The code-point span of ``obj`` in its text, or None when it has no valid span there."""
    if own is None or not isinstance(obj, Mapping):
        return None
    s, e = obj.get("start"), obj.get("end")
    if type(s) is not int or type(e) is not int:
        return None
    a, b = own[1].to_char(s), own[1].to_char(e)
    return None if a is None or b is None or a > b else (a, b)


def _cited(own: tuple[str, Offsets] | None, span: tuple[int, int] | None) -> str | None:
    return None if own is None or span is None else own[0][span[0] : span[1]]


def _evidence(c: object) -> list[Mapping[str, Any]]:
    """The candidate's evidence items. One item object counts as a list that holds it."""
    ev = c.get("evidence") if isinstance(c, Mapping) else None
    if isinstance(ev, Mapping):
        return [ev]
    return [i for i in ev if isinstance(i, Mapping)] if isinstance(ev, list) else []


def _item_texts(c: object) -> dict[str, list[str | None]]:
    """The quoted texts of the candidate's document and reference items, by role, in list order.
    A candidate can have several field items (SPEC §4.6)."""
    texts: dict[str, list[str | None]] = {}
    for i in _evidence(c):
        if i.get("source", "document") in ("document", "reference"):
            text = i.get("text")
            texts.setdefault(str(i.get("role", "value")), []).append(
                text if isinstance(text, str) else None
            )
    return texts


def _nth(texts: dict[str, list[str | None]], role: str, n: int = 0) -> str | None:
    same = texts.get(role, [])
    return same[n] if n < len(same) else None


def _outcome(item: _Item) -> str:
    o = item.decision.get("outcome")
    return o if isinstance(o, str) and o in LABELS else "other"


def _card(item: _Item, layout: Layout | None) -> str:
    d, c = item.decision, item.candidate
    outcome = _outcome(item)
    value = d.get("value")
    raw_value = c.get("value") if isinstance(c, Mapping) else None
    shown = value if value is not None else raw_value
    unit = d.get("unit") or (c.get("unit") if isinstance(c, Mapping) else None)
    cid = c.get("id") if isinstance(c, Mapping) else None
    tip = f' title="candidate {_e(cid)}"' if cid is not None else ""
    reads = _draft_reads(d)
    draft = '<span class="pill draft">draft pack</span>' if reads else ""
    out = [f'<div class="card {outcome}"{tip}>']
    out.append(
        f'<div class="row"><code class="field">{_wrap(d.get("field") or "(no field)")}</code>'
        f'<span class="pills">{draft}<span class="pill {outcome}">'
        f"{_e(LABELS.get(outcome, d.get('outcome')))}</span></span></div>"
    )
    val = "(no value)" if shown is None else f"{shown}"
    key = d.get("key")
    out.append(
        f'<div class="value">{_e(val)}'
        + (f' <span class="unit">{_e(unit)}</span>' if unit else "")
        + (f' <span class="unit">for {_e(key)}</span>' if key else "")
        + "</div>"
    )
    codes = d.get("codes", [])
    if codes:
        out.append('<ul class="codes">')
        for code in codes:
            out.append(f"<li><code>{_e(code)}</code> {_e(DESCRIPTIONS.get(str(code), ''))}</li>")
        out.append("</ul>")
    if reads:
        names = ", ".join(f"<code>{_e(r)}</code>" for r in reads)
        out.append(
            f'<p class="reads">read packs with a draft route: {names}. A pack that was read '
            "may not have changed the outcome.</p>"
        )
    source = d.get("source")
    if source == "reference":
        out.append(f'<p class="where">from reference <code>{_e(d.get("ref"))}</code></p>')
    elif source == "external":
        out.append(f'<p class="where">from an external page <code>{_e(d.get("url"))}</code></p>')
    elif source == "knowledge":
        out.append('<p class="where">from the extractor\'s knowledge</p>')
    texts = _item_texts(c)
    quote = _nth(texts, "value")
    where = []
    if item.cited is not None:
        line = f"cited “{_e(_clip(item.cited))}”"
        if quote is not None and quote != item.cited:
            line += f", quoted “{_e(_clip(quote))}”"
        out.append(f'<p class="quote">{line}</p>')
    elif quote is not None:
        out.append(f'<p class="quote">quoted “{_e(_clip(quote))}”</p>')
    if source in ("external", "knowledge"):
        for i in _evidence(c):
            if i.get("source") == "external" and isinstance(i.get("text"), str):
                out.append(
                    f'<p class="quote">quoted “{_e(_clip(i["text"]))}” from '
                    f"<code>{_e(i.get('url'))}</code></p>"
                )
            elif i.get("source") == "knowledge" and isinstance(i.get("text"), str):
                out.append(f'<p class="quote">stated “{_e(_clip(i["text"]))}”</p>')
    if item.parts:
        out.append('<ul class="parts">')
        seen: dict[str, int] = {}
        for p in item.parts:
            state = (
                '<span class="ok">passed</span>' if p.passed else '<span class="bad">failed</span>'
            )
            line = f"<b>{_e(p.role)}</b> {state}"
            pquote = _nth(texts, p.role, seen.get(p.role, 0))
            seen[p.role] = seen.get(p.role, 0) + 1
            if p.cited is not None:
                line += f", cited “{_e(_clip(p.cited))}”"
                if pquote is not None and pquote != p.cited:
                    line += f", quoted “{_e(_clip(pquote))}”"
            elif pquote is not None:
                line += f", quoted “{_e(_clip(pquote))}”"
            if not p.found:
                line += ", not found"
            if item.in_document and p.span is not None:
                line += f' · <a href="#p{item.n}-{p.j}">show</a>'
            out.append(f"<li>{line}</li>")
        out.append("</ul>")
    missing = d.get("missing")
    if isinstance(missing, list) and missing:
        out.append(f'<p class="missing">missing: {_e(", ".join(map(str, missing)))}</p>')
    located = _locator(d.get("locator"))
    if item.in_document and item.span is not None:
        if located is not None:
            where.append(located)
        elif layout is not None and isinstance(d.get("evidence"), Mapping):
            page = layout.page_at(d["evidence"]["start"])
            if page is not None:
                where.append(f"page {page}")
        where.append(f'<a href="#d{item.n}">show in document</a>')
    else:
        where.append("no location in the document")
    out.append(f'<p class="where">{" · ".join(where)}</p>')
    proposer = []
    if isinstance(c, Mapping):
        if isinstance(c.get("proposer"), str):
            proposer.append(_e(c["proposer"]))
        if isinstance(c.get("alignment_status"), str):
            proposer.append(f"LangExtract alignment {_e(c['alignment_status'])}")
    if proposer:
        out.append(f'<p class="where">{" · ".join(proposer)}</p>')
    out.append("</div>")
    return "".join(out)


def _reading_line(obj: object) -> str | None:
    """The completeness of the reading (SPEC §4.16) as one line, or None. The receipt is
    untrusted, so each member is checked and the line names at most 20 pages."""
    if not isinstance(obj, Mapping) or not isinstance(obj.get("status"), str):
        return None
    missing = obj.get("missing")
    pages = [
        f"{m['page']} ({_e(m.get('reason'))})"
        for m in (missing if isinstance(missing, list) else [])
        if isinstance(m, Mapping) and type(m.get("page")) is int
    ]
    line = f"reading: {_e(obj['status'].replace('_', ' '))}"
    if pages:
        more = f" and {len(pages) - 20} more" if len(pages) > 20 else ""
        line += f" · pages with no text: {', '.join(pages[:20])}{more}"
    audited = obj.get("audited")
    if isinstance(audited, list):
        n = len(audited)
        line += f" · text layer compared with OCR on {n} page{'' if n == 1 else 's'}"
    return line


def _locator(obj: object) -> str | None:
    """The page and the box of a locator (SPEC §4.15) in PDF points, or None."""
    if not isinstance(obj, Mapping):
        return None
    page, box = obj.get("page"), obj.get("box")
    if type(page) is not int or not isinstance(box, list) or len(box) != 4:
        return None
    if any(type(v) is not int or v < 0 for v in box):
        return None
    points = ", ".join(f"{v // 100}.{v % 100:02d}" for v in box)
    return f"page {page} · box {points} pt"


def _clip(s: str, n: int = 120) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _document(text: str, items: list[_Item], layout: Layout | None) -> str:
    spans = [i for i in items if i.in_document and i.span is not None]
    parts = [(i, p) for i in items if i.in_document for p in i.parts if p.span is not None]
    bounds = sorted(
        {0, len(text)}
        | {x for i in spans for x in i.span or ()}
        | {x for _, p in parts for x in p.span or ()}
    )
    starts: dict[int, list[str]] = {}
    for i in spans:
        assert i.span is not None
        starts.setdefault(i.span[0], []).append(f"d{i.n}")
    for i, p in parts:
        assert p.span is not None
        starts.setdefault(p.span[0], []).append(f"p{i.n}-{p.j}")
    page_numbers = [p.number for p in layout.pages] if layout else []  # none: unnumbered
    breaks = 0

    def body(chunk: str) -> str:
        nonlocal breaks
        pieces = chunk.split("\f")
        html = _e(pieces[0])
        for piece in pieces[1:]:
            breaks += 1
            label = f"page {page_numbers[breaks]}" if breaks < len(page_numbers) else ""
            html += f'<span class="page" data-page="{_e(label)}"></span>{_e(piece)}'
        return html

    out = []
    first = page_numbers[0] if page_numbers else None
    if first is not None:
        out.append(f'<span class="page first" data-page="page {_e(first)}"></span>')
    for a, b in pairwise(bounds):
        if here := starts.get(a):
            ids = "".join(f'<span class="anchor" id="{n}"></span>' for n in here)
            out.append(f'<span class="anchors">{ids}</span>')
        covering = [i for i in spans if i.span and i.span[0] <= a and b <= i.span[1]]
        naming = [(i, p) for i, p in parts if p.span and p.span[0] <= a and b <= p.span[1]]
        if not covering and not naming:
            out.append(body(text[a:b]))
            continue
        classes = []
        if covering:
            classes.append(_outcome(max(covering, key=lambda i: SEVERITY.get(_outcome(i), 0))))
        if naming:
            extra = {f"part-{p.role}" for _, p in naming} | {
                f"part-{_outcome(i)}" for i, _ in naming
            }
            if any(not p.passed for _, p in naming):
                extra.add("part-failed")
            classes += ["part", *sorted(extra)]
        tip = "\n".join(
            [_tooltip(i.decision) for i in covering]
            + [
                f"{p.role} of {_tooltip(i.decision)}" + ("" if p.passed else " (failed)")
                for i, p in naming
            ]
        )
        out.append(f'<mark class="{" ".join(classes)}" title="{_e(tip)}">{body(text[a:b])}</mark>')
    return "".join(out)


def _tooltip(d: Mapping[str, Any]) -> str:
    unit = f" {d['unit']}" if d.get("unit") else ""
    key = f" for {d['key']}" if d.get("key") else ""
    codes = f" ({', '.join(d['codes'])})" if d.get("codes") else ""
    outcome = LABELS.get(str(d.get("outcome")), "")
    draft = ", read a draft pack" if _draft_reads(d) else ""
    return f"{d.get('field')} = {d.get('value')}{unit}{key}: {outcome}{codes}{draft}"


_HEAD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
  content="default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">
<title>{title}</title>
<style>
:root {{
  --bg: #ffffff; --fg: #1f2328; --muted: #59636e; --line: #d1d9e0; --panel: #f6f8fa;
  --ok: #1a7f37; --ok-bg: #dafbe1; --warn: #9a6700; --warn-bg: #fff1b8;
  --bad: #cf222e; --bad-bg: #ffe2e0; --focus: #0969da;
  color-scheme: light dark;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #0d1117; --fg: #e6edf3; --muted: #9198a1; --line: #30363d; --panel: #151b23;
    --ok: #3fb950; --ok-bg: #12361f; --warn: #d29922; --warn-bg: #3b2e0a;
    --bad: #f85149; --bad-bg: #4a1519; --focus: #4493f8;
  }}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--fg); height: 100vh; display: flex;
  flex-direction: column; overflow-wrap: anywhere;
  font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
code {{ font: 12.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
.top {{ padding: 20px 24px 16px; border-bottom: 1px solid var(--line); }}
.brand {{ color: var(--muted); font-size: 12px; letter-spacing: .06em; text-transform: uppercase; }}
h1 {{ margin: 4px 0 10px; font-size: 22px; font-weight: 600; overflow-wrap: anywhere; }}
.stats {{ display: flex; flex-wrap: wrap; gap: 8px; }}
.stat {{ padding: 3px 10px; border-radius: 999px; font-size: 13px; }}
.stat b {{ font-size: 15px; }}
.stat.admitted, .pill.admitted {{ background: var(--ok-bg); color: var(--ok); }}
.stat.needs_verification, .pill.needs_verification {{ background: var(--warn-bg);
  color: var(--warn); }}
.stat.rejected, .pill.rejected {{ background: var(--bad-bg); color: var(--bad); }}
.meta {{ margin: 10px 0 0; color: var(--muted); font-size: 12.5px; }}
.ok {{ color: var(--ok); font-weight: 600; }} .bad {{ color: var(--bad); font-weight: 600; }}
.coverage {{ margin: 12px 0 0; padding: 8px 12px 8px 28px; border-radius: 6px;
  background: var(--bad-bg); color: var(--fg); }}
main {{ flex: 1; min-height: 0; display: grid;
  grid-template-columns: minmax(300px, 400px) minmax(0, 1fr); }}
.decisions {{ border-right: 1px solid var(--line); background: var(--panel); padding: 12px;
  overflow: auto; }}
.doc {{ padding: 20px 28px 60vh; white-space: pre-wrap; overflow-wrap: anywhere; overflow: auto;
  font: 14px/1.6 Charter, "Iowan Old Style", Georgia, serif; }}
.filters {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; color: var(--muted);
  font-size: 12.5px; margin-bottom: 8px; }}
.filters label {{ color: var(--fg); cursor: pointer; }}
.group h2 {{ font-size: 13px; margin: 14px 2px 6px; color: var(--muted); font-weight: 600; }}
.card {{ background: var(--bg); border: 1px solid var(--line); border-left: 4px solid;
  border-radius: 6px; padding: 10px 12px; margin-bottom: 8px; }}
.card.admitted {{ border-left-color: var(--ok); }}
.card.needs_verification {{ border-left-color: var(--warn); }}
.card.rejected {{ border-left-color: var(--bad); }}
.row {{ display: flex; justify-content: space-between; gap: 8px; align-items: center; }}
.field {{ overflow-wrap: normal; min-width: 0; }}
.pill {{ flex-shrink: 0; font-size: 11.5px; padding: 1px 8px; border-radius: 999px;
  white-space: nowrap; }}
.value {{ font-size: 18px; font-weight: 600; margin: 4px 0; overflow-wrap: anywhere; }}
.unit {{ color: var(--muted); font-weight: 400; font-size: 14px; }}
.codes {{ list-style: none; margin: 6px 0; padding: 0; font-size: 12.5px; }}
.codes li {{ margin: 3px 0; }}
.codes code {{ font-size: 11.5px; padding: 0 4px; border-radius: 4px; background: var(--panel);
  border: 1px solid var(--line); }}
.quote {{ margin: 6px 0; font-size: 12.5px; color: var(--muted); overflow-wrap: anywhere; }}
.where {{ margin: 4px 0 0; font-size: 12px; color: var(--muted); }}
.parts {{ margin: 6px 0; padding-left: 18px; font-size: 12.5px; color: var(--muted); }}
.parts b {{ color: var(--fg); font-weight: 600; }}
.pills {{ display: flex; gap: 4px; flex-shrink: 0; }}
.pill.draft {{ background: var(--warn-bg); color: var(--warn); }}
.packs {{ margin: 10px 0 0; font-size: 12.5px; }}
.packs ul {{ margin: 4px 0; padding-left: 18px; }}
.packs li {{ margin: 2px 0; }}
.note {{ margin: 4px 0 0; color: var(--muted); }}
.reads {{ margin: 6px 0; font-size: 12.5px; color: var(--warn); }}
.missing {{ margin: 6px 0; font-size: 12.5px; color: var(--warn); }}
a {{ color: var(--focus); }}
mark {{ color: inherit; border-radius: 2px; padding: 1px 0; }}
mark.admitted {{ background: var(--ok-bg); box-shadow: inset 0 -2px var(--ok); }}
mark.needs_verification {{ background: var(--warn-bg); box-shadow: inset 0 -2px var(--warn); }}
mark.rejected {{ background: var(--bad-bg); box-shadow: inset 0 -2px var(--bad); }}
mark.part {{ text-underline-offset: 3px; text-decoration-thickness: 2px;
  text-decoration-color: var(--focus); text-decoration-style: solid; }}
mark.part-failed {{ text-decoration-color: var(--bad); text-decoration-style: wavy; }}
mark.part:not(.admitted):not(.needs_verification):not(.rejected) {{ background: none; }}
.anchor {{ scroll-margin-top: 40vh; }}
.anchors:has(.anchor:target) + mark {{ outline: 2px solid var(--focus); outline-offset: 2px; }}
.page {{ display: block; border-top: 1px dashed var(--line); margin: 18px 0 8px; }}
.page::after {{ content: attr(data-page); display: block; color: var(--muted);
  font: 11px ui-monospace, Menlo, monospace; margin-top: 2px; }}
.page.first {{ border-top: 0; margin-top: 0; }}
body:has(#show-admitted:not(:checked)) .group.admitted,
body:has(#show-needs_verification:not(:checked)) .group.needs_verification,
body:has(#show-rejected:not(:checked)) .group.rejected {{ display: none; }}
body:has(#show-admitted:not(:checked)) mark.admitted,
body:has(#show-needs_verification:not(:checked)) mark.needs_verification,
body:has(#show-rejected:not(:checked)) mark.rejected {{ background: none; box-shadow: none; }}
mark.part-other,
body:has(#show-admitted:checked) mark.part-admitted,
body:has(#show-needs_verification:checked) mark.part-needs_verification,
body:has(#show-rejected:checked) mark.part-rejected {{ text-decoration-line: underline; }}
@media (max-width: 800px) {{
  body {{ height: auto; display: block; }}
  main {{ grid-template-columns: minmax(0, 1fr); }}
  .decisions, .doc {{ overflow: visible; border-right: 0; }}
  .top, .doc {{ padding-left: 16px; padding-right: 16px; }}
}}
</style></head><body>
"""
