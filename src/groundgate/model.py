"""Schema, policy, decision and receipt types (SPEC §2, §5)."""

from __future__ import annotations

import copy
import datetime
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from dataclasses import replace as _replace
from decimal import Decimal
from importlib import resources
from typing import Any, Literal

from .canonical import SAFE_INT, SPEC_VERSION
from .fold import fold_text
from .pack import (
    BASE,
    BASE_ID,
    BUILT_IN,
    added_words,
    built_in_pack,
    check_retired,
    checked_copy,
    combine,
    is_field_name,
    pack_digest,
)
from .pack import PacketError as PacketError
from .text import BASE_VOCABULARY, SCALED_DIGITS, Vocabulary, normalize_ws, parse_value
from .unicode13 import VERSION as UNICODE_VERSION

FieldType = Literal["number", "integer", "string", "date", "passage"]
Comparator = Literal["eq", "gt", "ge", "lt", "le", "approx", "range"]
Outcome = Literal["admitted", "needs_verification", "rejected"]
Action = Literal["admit", "review", "reject"]

_TYPES = ("number", "integer", "string", "date", "passage")
_NOT_IN_PASSAGE = ("unit", "minimum", "maximum", "keys", "aliases", "columns", "markers")
# the date formats of SPEC §4.11 (#612), in the order of its table
DATE_FORMATS = ("YYYY-MM-DD", "D/M/YYYY", "M/D/YYYY", "D.M.YYYY", "D Month YYYY", "Month D, YYYY")
_NORMAL_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


def normal_date(raw: object) -> str | None:
    """``raw`` when it is a real date in the normal form ``YYYY-MM-DD`` (SPEC §4.11), else None."""
    if not isinstance(raw, str) or _NORMAL_DATE.match(raw) is None:
        return None
    try:
        datetime.date(int(raw[:4]), int(raw[5:7]), int(raw[8:]))
    except ValueError:  # not a real date, or the year 0000
        return None
    return raw


def _formats(name: str, raw: object) -> list[str]:
    """The ``formats`` of a date field: a non-empty list of distinct names of SPEC §4.11."""
    if (
        not isinstance(raw, list)
        or not raw
        or not all(isinstance(x, str) and x in DATE_FORMATS for x in raw)
        or len(set(raw)) != len(raw)
    ):
        raise PacketError(
            f"field {name!r} formats must be a non-empty list of distinct names of SPEC §4.11"
        )
    return list(raw)


_COMPARATORS = ("eq", "gt", "ge", "lt", "le", "approx", "range")
MAX_OPTIONS = 1000  # the options of one closed field (SPEC §2.3, #530)


def _options(name: str, raw: object, kind: object) -> list[str] | None:
    """The options of a closed string field (SPEC §2.3, #530), or None."""
    if raw is None:
        return None
    if kind != "string":
        raise PacketError(f"field {name!r} has options, and only a string field has them")
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_OPTIONS:
        raise PacketError(f"field {name!r} options must be a list of 1 to {MAX_OPTIONS} strings")
    if not all(isinstance(x, str) for x in raw):
        raise PacketError(f"field {name!r} options must be a list of 1 to {MAX_OPTIONS} strings")
    seen = [normalize_ws(x) for x in raw]
    if "" in seen or len(set(seen)) != len(seen):
        raise PacketError(f"field {name!r} options must be distinct, non-blank text")
    return list(raw)


def _bound(name: str, raw: object, what: str = "field bound") -> Decimal | None:
    """A decimal string or an integer that reads as a number (SPEC §2.3, §4.1), or None."""
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, str)):
        raise PacketError(f"{what} {name} must be a decimal string or integer")
    if isinstance(raw, int) and abs(raw) > SAFE_INT:
        raise PacketError(f"{what} {name}: integer is outside [-(2^53-1), 2^53-1]")
    value = parse_value(str(raw))
    if value is None:
        raise PacketError(f"{what} {name}={raw!r} is not a decimal")
    return value


def _digit_limit(name: str, value: Decimal | None, where: str) -> None:
    """Refuse a relation factor or tolerance with more than ``SCALED_DIGITS`` digits before the
    decimal point (SPEC §2.3, #582). The count reads the parsed digits: no arithmetic runs."""
    if value and value.adjusted() >= SCALED_DIGITS:
        raise PacketError(
            f"{where}: a {name} has at most {SCALED_DIGITS:,} digits before the decimal point"
        )


@dataclass(frozen=True)
class Field:
    name: str
    type: FieldType = "number"
    unit: str | None = None
    comparator: Comparator = "eq"
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    required: bool = False
    multiple: bool = False
    keys: tuple[str, ...] | None = None
    aliases: tuple[str, ...] | None = None
    columns: tuple[str, ...] | None = None  # the column words of the field (SPEC §2.3, spec 0.12)
    markers: tuple[str, ...] | None = None  # the marker words of the field (spec 0.12)
    description: str | None = None
    formats: tuple[str, ...] | None = None  # the date formats of a date field (SPEC §4.11)
    date_minimum: str | None = None  # the bounds of a date field, in the normal form
    date_maximum: str | None = None
    _raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)
    template: str | None = None  # "<pack id>/<field name>" of a kind pack (SPEC §2.3, §4.9)
    record: str | None = None  # the record field of a member field (SPEC §4.12, #613)
    options: tuple[str, ...] | None = None  # the options of a closed string field (#530)
    unit_heading: bool = False  # a unit item passes at the heading cell (SPEC §4.6, #920)
    # the heading line of a heading cell can start a page (SPEC §4.6, #934)
    unit_heading_page_start: bool = False
    # the dashes of SPEC §4.5 match each other in the label of a passage (SPEC §4.17, #942)
    label_any_dash: bool = False
    printed_null_words: bool = False  # a printed None is a value (SPEC §3.1, #963)

    @classmethod
    def from_dict(cls, name: str, d: object) -> Field:
        if not isinstance(d, dict):
            raise PacketError(f"field {name!r} must be an object")
        unknown = set(d) - {
            "type",
            "unit",
            "comparator",
            "minimum",
            "maximum",
            "required",
            "multiple",
            "keys",
            "aliases",
            "columns",
            "markers",
            "description",
            "template",
            "formats",
            "options",
            "unit_heading",
            "unit_heading_page_start",
            "label_any_dash",
            "printed_null_words",
        }
        if unknown:
            raise PacketError(f"field {name!r} has unknown keys {sorted(unknown)}")
        raw = {
            "type": d.get("type", "number"),
            "unit": d.get("unit"),
            "comparator": d.get("comparator", "eq"),
            "minimum": d.get("minimum"),
            "maximum": d.get("maximum"),
            "required": d.get("required", False),
            "multiple": d.get("multiple", False),
            "keys": d.get("keys"),
            "aliases": d.get("aliases"),
            "columns": d.get("columns"),
            "markers": d.get("markers"),
        }
        if "description" in d:
            description = d["description"]
            if not isinstance(description, str) or not description.strip():
                raise PacketError(f"field {name!r} description must be a non-blank string")
            raw["description"] = description
        if "template" in d:
            if not isinstance(d["template"], str):
                raise PacketError(f"field {name!r} template must be a string (L10)")
            raw["template"] = d["template"]
        if raw["type"] not in _TYPES:
            raise PacketError(f"field {name!r} has unknown type {raw['type']!r}")
        if raw["comparator"] not in _COMPARATORS:
            raise PacketError(f"field {name!r} has unknown comparator {raw['comparator']!r}")
        if raw["unit"] is not None and not isinstance(raw["unit"], str):
            raise PacketError(f"field {name!r} unit must be a string or null")
        if raw["type"] == "passage" and (  # SPEC §4.17 (#638)
            "template" in d
            or "formats" in d
            or "unit_heading" in d
            or "unit_heading_page_start" in d
            or raw["comparator"] != "eq"
            or any(raw[m] is not None for m in _NOT_IN_PASSAGE)
        ):
            # the schema with defaults filled in has each of these members with its default
            raise PacketError(
                f"field {name!r} is a passage field: it has only type, required, multiple, "
                "description and label_any_dash"
            )
        is_date = raw["type"] == "date"
        if is_date:  # SPEC §4.11 (#612)
            raw["formats"] = _formats(name, d.get("formats"))
            if raw["unit"] is not None:
                raise PacketError(f"field {name!r} is a date field: its unit must be null")
            if raw["comparator"] != "eq":
                raise PacketError(f"field {name!r} is a date field: its comparator must be eq")
            for bound in ("minimum", "maximum"):
                if raw[bound] is not None and normal_date(raw[bound]) is None:
                    raise PacketError(f"field {name!r} {bound} must be a date as YYYY-MM-DD")
        elif "formats" in d:
            raise PacketError(f"field {name!r} has formats, and only a date field has them")
        options = _options(name, d.get("options"), raw["type"])
        if options is not None:  # a schema with no options keeps its digest (#530)
            raw["options"] = options
        heading = d.get("unit_heading", False)
        if not isinstance(heading, bool) or (heading and raw["unit"] is None):
            raise PacketError(
                f"field {name!r} unit_heading must be a boolean, and true with a unit"
            )
        if heading:  # a schema without it keeps its digest (#920)
            raw["unit_heading"] = True
        page_start = d.get("unit_heading_page_start", False)
        if "unit_heading_page_start" in d and (not isinstance(page_start, bool) or not heading):
            raise PacketError(
                f"field {name!r} unit_heading_page_start must be a boolean, on a field with "
                "unit_heading true"
            )
        if page_start:  # a schema without it keeps its digest (#934)
            raw["unit_heading_page_start"] = True
        any_dash = d.get("label_any_dash", False)
        if "label_any_dash" in d and (not isinstance(any_dash, bool) or raw["type"] != "passage"):
            raise PacketError(
                f"field {name!r} label_any_dash must be a boolean, on a passage field"
            )
        if any_dash:  # a schema without it keeps its digest (#942)
            raw["label_any_dash"] = True
        printed = d.get("printed_null_words", False)
        if "printed_null_words" in d and (not isinstance(printed, bool) or raw["type"] != "string"):
            raise PacketError(
                f"field {name!r} printed_null_words must be a boolean, on a string field"
            )
        if printed:  # a schema without it keeps its digest (#963)
            raw["printed_null_words"] = True
        for flag in ("required", "multiple"):
            if not isinstance(raw[flag], bool):
                raise PacketError(f"field {name!r} {flag} must be a boolean")
        for member in ("keys", "aliases", "columns", "markers"):
            _words(name, member, raw[member])
            if raw[member] is not None:
                raw[member] = list(raw[member])
        keys, aliases = raw["keys"], raw["aliases"]
        columns, markers = raw["columns"], raw["markers"]
        return cls(
            name=name,
            type=raw["type"],
            unit=raw["unit"],
            comparator=raw["comparator"],
            minimum=None if is_date else _bound(f"{name}.minimum", raw["minimum"]),
            maximum=None if is_date else _bound(f"{name}.maximum", raw["maximum"]),
            required=raw["required"],
            multiple=raw["multiple"],
            keys=None if keys is None else tuple(keys),
            aliases=None if aliases is None else tuple(aliases),
            columns=None if columns is None else tuple(columns),
            markers=None if markers is None else tuple(markers),
            description=raw.get("description"),
            formats=tuple(raw["formats"]) if is_date else None,
            date_minimum=raw["minimum"] if is_date else None,
            date_maximum=raw["maximum"] if is_date else None,
            unit_heading=heading,
            unit_heading_page_start=page_start,
            label_any_dash=any_dash,
            printed_null_words=printed,
            _raw=raw,
            template=raw.get("template"),
            options=None if options is None else tuple(options),
        )


@dataclass(frozen=True)
class Relation:
    """A relation between fields (SPEC §2.3): the total equals the sum of each part times its
    factor, within the tolerance and the places of the values (SPEC §3.4)."""

    id: str
    total: str
    parts: tuple[tuple[str, Decimal], ...]  # (field name, factor)
    tolerance: Decimal = Decimal(0)

    @property
    def fields(self) -> tuple[str, ...]:
        return (self.total, *(name for name, _ in self.parts))


def _relation_field(where: str, name: object, fields: dict[str, Field]) -> Field:
    if not isinstance(name, str) or name not in fields:
        raise PacketError(f"{where} names {name!r}, which is not a field of the schema")
    f = fields[name]
    if f.type in ("string", "date", "passage") or f.multiple or f.record is not None:
        raise PacketError(
            f"{where}: field {name!r} is a string, date, passage, multiple or member field"
        )
    return f


def _relations(raw: object, fields: dict[str, Field]) -> tuple[tuple[Relation, ...], list[Any]]:
    """The schema's relations, and their form after defaults (SPEC §2.3, #321)."""
    if not isinstance(raw, list):
        raise PacketError("schema relations must be a list")
    out: list[Relation] = []
    filled: list[Any] = []
    for n, r in enumerate(raw):
        if not isinstance(r, dict) or set(r) - {"id", "total", "parts", "tolerance"}:
            raise PacketError(f"relation {n} must be an object with id, total, parts, tolerance")
        rid = r.get("id")
        if not isinstance(rid, str) or not rid.strip():
            raise PacketError(f"relation {n} id must be a non-blank string")
        where = f"relation {rid!r}"
        if any(x.id == rid for x in out):
            raise PacketError(f"{where}: another relation has the same id")
        total = _relation_field(where, r.get("total"), fields)
        parts_raw = r.get("parts")
        if not isinstance(parts_raw, list) or not parts_raw:
            raise PacketError(f"{where} parts must be a non-empty list")
        parts: list[tuple[str, Decimal]] = []
        parts_filled: list[dict[str, Any]] = []
        for part in parts_raw:
            if not isinstance(part, dict) or set(part) - {"field", "factor"}:
                raise PacketError(f"{where}: a part must be an object with only field and factor")
            f = _relation_field(where, part.get("field"), fields)
            given = part.get("factor", "1")
            factor = _bound("factor", given, where)
            _digit_limit("factor", factor, where)
            if factor is None or factor == 0:
                raise PacketError(f"{where}: a factor must be a decimal that is not zero")
            if "factor" not in part and f.unit != total.unit:
                raise PacketError(f"{where}: part {f.name!r} has another unit and no factor")
            parts.append((f.name, factor))
            parts_filled.append({"field": f.name, "factor": given})
        names = [total.name, *(name for name, _ in parts)]
        if len(set(names)) != len(names):
            raise PacketError(f"{where} names one field twice")
        if len({fields[name].keys is None for name in names}) > 1:
            raise PacketError(f"{where}: some of its fields have keys, and others do not")
        given_tolerance = r.get("tolerance", "0")
        tolerance = _bound("tolerance", given_tolerance, where)
        _digit_limit("tolerance", tolerance, where)
        if tolerance is None or tolerance < 0:
            raise PacketError(f"{where} tolerance must be a decimal that is not negative")
        out.append(Relation(rid, total.name, tuple(parts), tolerance))
        filled.append(
            {"id": rid, "total": total.name, "parts": parts_filled, "tolerance": given_tolerance}
        )
    return tuple(out), filled


@dataclass(frozen=True)
class RecordField:
    """A field that holds an array of records (SPEC §4.12, #613). Each member is a field of the
    schema with the name ``<record field>.<member>``."""

    name: str
    members: tuple[str, ...]
    required: bool = False

    def member(self, name: str) -> str:
        return f"{self.name}.{name}"


CHECK_KINDS = ("replace", "unique", "agree")  # the closed list of SPEC §4.13


@dataclass(frozen=True)
class Check:
    """A check across the documents of a set (SPEC §4.13, #613)."""

    id: str
    check: str
    field: str
    member: str
    compare: tuple[str, ...] = ()


_MAX_MEMBERS = 64


def _record(name: str, d: dict[str, Any]) -> tuple[RecordField, dict[str, Field], dict[str, Any]]:
    """A record field, its member fields and its form after defaults (SPEC §4.12)."""
    if set(d) - {"type", "members", "required", "description"}:
        raise PacketError(f"record field {name!r} has keys other than members and required")
    raw: dict[str, Any] = {"type": "record", "required": d.get("required", False)}
    if not isinstance(raw["required"], bool):
        raise PacketError(f"record field {name!r} required must be a boolean")
    if "description" in d:
        if not isinstance(d["description"], str) or not d["description"].strip():
            raise PacketError(f"field {name!r} description must be a non-blank string")
        raw["description"] = d["description"]
    given = d.get("members")
    if not isinstance(given, dict) or not 1 <= len(given) <= _MAX_MEMBERS:
        raise PacketError(f"record field {name!r} members must be an object of 1 to 64 members")
    fields: dict[str, Field] = {}
    for member, md in given.items():
        if not is_field_name(member):
            raise PacketError(f"member name {member!r} breaks the rule of SPEC §2.3")
        if not isinstance(md, dict):
            raise PacketError(f"member {name}.{member} must be an object")
        if md.get("keys") is not None or md.get("multiple", False) is not False or "template" in md:
            raise PacketError(f"member {name}.{member} has keys, multiple or a template")
        f = Field.from_dict(f"{name}.{member}", md)
        if f.type == "passage":
            raise PacketError(f"member {name}.{member} is a passage field (SPEC §4.17)")
        fields[f.name] = _replace(f, record=name)
    raw["members"] = {f.name.split(".", 1)[1]: f._raw for f in fields.values()}
    members = tuple(raw["members"])
    return RecordField(name, members, raw["required"]), fields, raw


def _checks(
    raw: object, records: dict[str, RecordField], fields: dict[str, Field]
) -> tuple[Check, ...]:
    """The schema's checks across the documents of a set (SPEC §4.13)."""
    if not isinstance(raw, list):
        raise PacketError("schema checks must be a list")
    out: list[Check] = []
    for n, c in enumerate(raw):
        if not isinstance(c, dict) or set(c) - {"id", "check", "field", "member", "compare"}:
            raise PacketError(f"check {n} must be an object with id, check, field and member")
        cid = c.get("id")
        if not isinstance(cid, str) or not cid.strip() or any(x.id == cid for x in out):
            raise PacketError(f"check {n} id must be a unique non-blank string")
        kind, name = c.get("check"), c.get("field")
        rf = records.get(name) if isinstance(name, str) else None
        if kind not in CHECK_KINDS:
            raise PacketError(f"check {cid!r} has a kind that is not replace, unique or agree")
        if rf is None:
            raise PacketError(f"check {cid!r} field is not a record field of the schema")
        member = c.get("member")
        if member not in rf.members or not fields[rf.member(member)].required:
            raise PacketError(f"check {cid!r} member is not a required member of its field")
        compare = c.get("compare")
        if kind == "agree":
            if (
                not isinstance(compare, list)
                or not compare
                or len(set(map(repr, compare))) != len(compare)
                or any(x not in rf.members or x == member for x in compare)
            ):
                raise PacketError(f"check {cid!r} compare must list other members, each one time")
        elif "compare" in c:
            raise PacketError(f"check {cid!r}: only an agree check has compare")
        out.append(Check(cid, kind, rf.name, member, tuple(compare or ())))
    return tuple(out)


@dataclass(frozen=True)
class Schema:
    fields: dict[str, Field]
    units: dict[str, tuple[list[str], list[str]]]
    _raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)
    relations: tuple[Relation, ...] = ()
    # the packs that apply, as the receipt names them (SPEC §2.3, §5), sorted by id
    packs: tuple[dict[str, str], ...] = ()
    vocabulary: Vocabulary = field(default=BASE_VOCABULARY, compare=False, repr=False)
    # each pack id with the words that it adds to the base (SPEC §5, decision packs)
    marks: tuple[tuple[str, frozenset[str]], ...] = field(default=(), compare=False, repr=False)
    # the checked copy of each given pack, sorted by id, so that ``copy`` can rebuild the schema
    given: tuple[dict[str, Any], ...] = field(default=(), compare=False, repr=False)
    records: dict[str, RecordField] = field(default_factory=dict)  # SPEC §4.12
    checks: tuple[Check, ...] = ()  # SPEC §4.13

    @classmethod
    def from_dict(cls, d: object, packs: Sequence[object] = ()) -> Schema:
        """The schema, with the vocabulary packs that ``packs`` gives (SPEC §2.3, §4.8). The
        schema names each pack in its member ``packs``, and the caller gives each one."""
        if not isinstance(d, dict) or not isinstance(d.get("fields"), dict):
            raise PacketError("schema must be an object with a 'fields' object")
        members = {"fields", "units", "relations", "checks", "packs"}
        if set(d) - members:
            raise PacketError(f"schema has unknown keys {sorted(set(d) - members)}")
        resolved, vocabulary, marks, kinds, given = _resolve_packs(d.get("packs", []), packs)
        fields: dict[str, Field] = {}
        records: dict[str, RecordField] = {}
        raw_fields: dict[str, Any] = {}
        for name, f in d["fields"].items():
            if isinstance(f, dict) and f.get("type") == "record":
                if not is_field_name(name):
                    raise PacketError(f"field name {name!r} breaks the rule of SPEC §2.3")
                records[name], member_fields, raw_fields[name] = _record(name, f)
                fields.update(member_fields)
            else:
                fields[name] = _field(name, f, kinds)
                raw_fields[name] = fields[name]._raw
        user_units = d.get("units", {})
        if not isinstance(user_units, dict):
            raise PacketError("schema units must be an object")
        units = {code: (list(p), list(s)) for code, (p, s) in vocabulary.units.items()}
        raw_units: dict[str, Any] = {}
        for code, forms in user_units.items():
            if not isinstance(forms, dict) or set(forms) - {"prefix", "suffix"}:
                raise PacketError(f"unit {code!r} must be an object with prefix/suffix lists")
            prefix, suffix = forms.get("prefix", []), forms.get("suffix", [])
            for lst in (prefix, suffix):
                if not isinstance(lst, list) or not all(
                    isinstance(x, str) and x.strip() for x in lst
                ):  # a blank form matches at every point (#423)
                    raise PacketError(f"unit {code!r} surfaces must be non-blank strings")
            units[code] = (list(prefix), list(suffix))
            raw_units[code] = {"prefix": list(prefix), "suffix": list(suffix)}
        raw: dict[str, Any] = {"fields": raw_fields, "units": raw_units}
        relations, filled = _relations(d.get("relations", []), fields)
        if filled:  # a schema without relations keeps its digest (SPEC §2.3)
            raw["relations"] = filled
        checks = _checks(d.get("checks", []), records, fields)
        if checks:  # a schema without checks keeps its digest (SPEC §4.13)
            raw["checks"] = copy.deepcopy(d["checks"])
        if resolved:
            raw["packs"] = [{k: e[k] for k in ("id", "version", "sha256")} for e in resolved]
        return cls(
            fields=fields,
            units=units,
            _raw=raw,
            relations=relations,
            packs=tuple(resolved),
            vocabulary=vocabulary,
            marks=marks,
            given=given,
            records=records,
            checks=checks,
        )

    def to_dict(self) -> dict[str, Any]:
        """The schema with defaults filled in: the object ``schema_sha256`` covers."""
        return self._raw

    def copy(self) -> Schema:
        """A new schema from a deep copy of this one and of its packs. A later change of this
        schema, of its fields or of its packs has no effect on the copy."""
        return Schema.from_dict(copy.deepcopy(self._raw), copy.deepcopy(list(self.given)))


_PIN = re.compile(r"sha256:[0-9a-f]{64}\Z")
_VOCABULARIES: dict[tuple[str, ...], Vocabulary] = {}  # by the digests of the packs
_MAX_VOCABULARIES = 64


def _pack_entries(entries: object) -> dict[str, dict[str, str]]:
    """The schema member ``packs``: each pack by id and version, with an optional pin."""
    if not isinstance(entries, list):
        raise PacketError("schema packs must be a list")
    out: dict[str, dict[str, str]] = {}
    for e in entries:
        if not isinstance(e, dict) or set(e) - {"id", "version", "sha256"}:
            raise PacketError("a schema packs entry is an object with id, version and sha256")
        if not all(isinstance(e.get(k), str) for k in ("id", "version")):
            raise PacketError("a schema packs entry needs an id and a version")
        if "sha256" in e and not (isinstance(e["sha256"], str) and _PIN.match(e["sha256"])):
            raise PacketError(f"schema packs: the sha256 of {e['id']!r} is not a digest")
        if e["id"] == BASE_ID:
            raise PacketError(f"schema packs: {e['id']!r} is the base pack, which always applies")
        if e["id"] in out and out[e["id"]] != e:
            raise PacketError(f"schema packs: {e['id']!r} is named twice (L7)")
        out[e["id"]] = dict(e)
    return out


def check_template(name: str, t: dict[str, Any]) -> None:
    """Check each member that a template gives, with the rules of a field (SPEC §2.3, §4.9).
    A template has no defaults of its own, so an absent member is not checked."""
    if "type" in t and t["type"] not in _TYPES:
        raise PacketError(f"field {name!r} has unknown type {t['type']!r}")
    if "comparator" in t and t["comparator"] not in _COMPARATORS:
        raise PacketError(f"field {name!r} has unknown comparator {t['comparator']!r}")
    if "unit" in t and t["unit"] is not None and not isinstance(t["unit"], str):
        raise PacketError(f"field {name!r} unit must be a string or null")
    if "description" in t and (
        not isinstance(t["description"], str) or not t["description"].strip()
    ):
        raise PacketError(f"field {name!r} description must be a non-blank string")
    if "aliases" in t:
        _words(name, "aliases", t["aliases"])


def _words(name: str, member: str, words: object) -> None:
    """The rule of keys, aliases, columns and markers: null or a non-empty list of distinct,
    non-blank strings."""
    if words is None:
        return
    if not isinstance(words, list) or not words or not all(isinstance(k, str) for k in words):
        raise PacketError(f"field {name!r} {member} must be null or a list of strings")
    seen = [fold_text(normalize_ws(k)) for k in words]  # the fold of SPEC §4 (#356)
    if "" in seen or len(set(seen)) != len(seen):
        raise PacketError(f"field {name!r} {member} must be distinct, non-blank text")


def _with_template(name: str, f: object, kinds: dict[str, dict[str, Any]]) -> object:
    """The field with each member that it does not give filled from its template (SPEC §2.3,
    L10). A member that the field gives wins, but a type or a unit must not differ."""
    if not isinstance(f, dict) or "template" not in f:
        return f
    ref = f["template"]
    if not isinstance(ref, str) or "/" not in ref:
        raise PacketError(f"field {name!r}: the template must be '<pack id>/<field>' (L10)")
    pid, tname = ref.split("/", 1)
    if pid not in kinds:
        raise PacketError(f"field {name!r}: {pid!r} is not a kind pack in the schema packs (L10)")
    template = kinds[pid].get("fields", {}).get(tname)
    if template is None:
        raise PacketError(f"field {name!r}: the kind pack {pid!r} has no template {tname!r} (L10)")
    for k in ("type", "unit"):
        if k in f and k in template and f[k] != template[k]:
            raise PacketError(f"field {name!r}: its {k} differs from the template's (L10)")
    return {**copy.deepcopy(template), **f}


def _field(name: str, f: object, kinds: dict[str, dict[str, Any]]) -> Field:
    """A field of the schema. A field that takes a template and then breaks a rule of a field
    makes the packet invalid under L10 (SPEC §2.3)."""
    if not is_field_name(name):
        raise PacketError(f"field name {name!r} breaks the rule of SPEC §2.3")
    merged = _with_template(name, f, kinds)
    if merged is f:
        return Field.from_dict(name, f)
    try:
        return Field.from_dict(name, merged)
    except PacketError as e:
        raise PacketError(f"{e}, after the field takes its template (L10)") from None


def _resolve_packs(
    entries: object, given: Sequence[object]
) -> tuple[
    list[dict[str, str]],
    Vocabulary,
    tuple[tuple[str, frozenset[str]], ...],
    dict[str, dict[str, Any]],
    tuple[dict[str, Any], ...],
]:
    """Check each given pack and the union (SPEC §4.8, §4.9). Return the receipt entries, the
    vocabulary, the words of each vocabulary pack and the kind packs that the schema names."""
    if isinstance(given, (str, bytes, dict)) or not isinstance(given, Sequence):
        raise PacketError("packs must be a list of pack objects")
    by_id: dict[str, tuple[dict[str, Any], str]] = {}
    for obj in given:
        p = checked_copy(obj)
        sha = pack_digest(p)
        if p["id"] in by_id:
            other, other_sha = by_id[p["id"]]
            if other["version"] != p["version"]:
                raise PacketError(f"packs: {p['id']!r} is given in two versions (L7)")
            if other_sha != sha:
                raise PacketError(f"packs: two copies of {p['id']!r} have two digests (L7)")
        by_id[p["id"]] = (p, sha)
    built: set[str] = set()

    def load(pid: str, version: str) -> None:
        """A built-in pack that the schema or a kind pack names; the packet never gives it."""
        if pid in BUILT_IN and pid not in by_id:
            p = built_in_pack(pid, version)
            if p is None:
                raise PacketError(f"packs: {pid!r} {version} is not a built-in version")
            check_retired(pid, version)
            by_id[pid] = (p, pack_digest(p))
            built.add(pid)

    named = _pack_entries(entries)
    for pid, e in named.items():
        load(pid, e["version"])
    for pid, e in named.items():
        if pid not in by_id or by_id[pid][0]["version"] != e["version"]:
            raise PacketError(f"schema packs: {pid!r} {e['version']} is not given")
        if "sha256" in e and e["sha256"] != by_id[pid][1]:
            raise PacketError(f"schema packs: {pid!r} has the digest {by_id[pid][1]}, not the pin")
    kinds = {pid: by_id[pid][0] for pid in named if by_id[pid][0]["type"] == "kind"}
    needed: set[str] = set()
    for kid, k in kinds.items():
        for e in k.get("needs", []):
            load(e["id"], e["version"])
            p = by_id.get(e["id"], ({}, ""))[0]
            if not p:
                raise PacketError(f"packs: {kid!r} needs {e['id']!r}, which is not given (L9)")
            if p["type"] != "vocabulary":
                raise PacketError(f"packs: {kid!r} needs {e['id']!r}, a kind pack (L9)")
            if p["version"] != e["version"]:
                raise PacketError(f"packs: {e['id']!r} is named in two versions (L7)")
            needed.add(e["id"])
    for pid in by_id:
        if pid not in named and pid not in needed:
            raise PacketError(f"packs: {pid!r} is given, but the schema does not name it")
    if not by_id:
        return [], BASE_VOCABULARY, (), {}, ()
    ids = sorted(by_id)
    copies = tuple(by_id[i][0] for i in ids if i not in built)
    resolved = [
        {"id": i, "type": by_id[i][0]["type"], "version": by_id[i][0]["version"], "sha256": s}
        for i in ids
        for s in (by_id[i][1],)
    ]
    ids = [i for i in ids if by_id[i][0]["type"] == "vocabulary"]
    if not ids:
        return resolved, BASE_VOCABULARY, (), kinds, copies
    key = tuple(by_id[i][1] for i in ids)
    vocabulary = _VOCABULARIES.get(key)
    if vocabulary is None:
        vocabulary = Vocabulary(combine(BASE, [by_id[i][0] for i in ids]))
        if len(_VOCABULARIES) >= _MAX_VOCABULARIES:
            _VOCABULARIES.clear()
        _VOCABULARIES[key] = vocabulary
    marks = tuple((i, added_words(BASE, by_id[i][0])) for i in ids)
    return resolved, vocabulary, marks, kinds, copies


@dataclass(frozen=True)
class JudgePolicy:
    """The one judge whose recorded judgments a decision reads, and its thresholds (SPEC §2.4)."""

    id: str
    digest: str
    clear_key: float | None = None  # clear.KEY_NOT_AT_VALUE
    doubt_field: float | None = None  # doubt.field_match

    @classmethod
    def from_dict(cls, d: object) -> JudgePolicy:
        if not isinstance(d, dict):
            raise PacketError("policy judge must be an object or null")
        unknown = set(d) - {"id", "digest", "clear", "doubt"}
        if unknown:
            raise PacketError(f"policy judge has unknown keys {sorted(unknown)}")
        for k in ("id", "digest"):
            if not isinstance(d.get(k), str) or not d[k].strip():
                raise PacketError(f"policy judge {k} must be a non-blank string")
        found: dict[str, float | None] = {}
        for k, name in (("clear", "KEY_NOT_AT_VALUE"), ("doubt", "field_match")):
            block = d.get(k, {})
            if not isinstance(block, dict) or set(block) - {name}:
                raise PacketError(f"policy judge {k} can hold only {name}")
            t = block.get(name)
            if name in block and not _probability(t):
                raise PacketError(f"policy judge {k}.{name} must be a number in [0, 1]")
            found[k] = t
        return cls(d["id"], d["digest"], found["clear"], found["doubt"])

    def to_dict(self) -> dict[str, Any]:
        clear = {} if self.clear_key is None else {"KEY_NOT_AT_VALUE": self.clear_key}
        doubt = {} if self.doubt_field is None else {"field_match": self.doubt_field}
        return {"id": self.id, "digest": self.digest, "clear": clear, "doubt": doubt}


def _probability(x: object) -> bool:
    return not isinstance(x, bool) and isinstance(x, (int, float)) and 0 <= x <= 1


@dataclass(frozen=True)
class Sources:
    """What happens to a candidate that only outside evidence supports (SPEC §2.4)."""

    allow: tuple[str, ...] = ()  # external.allow
    other: Action = "review"  # external.other
    knowledge: Action = "review"

    @classmethod
    def from_dict(cls, d: object) -> Sources:
        if not isinstance(d, dict) or set(d) - {"external", "knowledge"}:
            raise PacketError("policy sources can hold only external and knowledge")
        ext = d.get("external", {})
        if not isinstance(ext, dict) or set(ext) - {"allow", "other"}:
            raise PacketError("policy sources.external can hold only allow and other")
        allow = ext.get("allow", [])
        if not isinstance(allow, list) or not all(isinstance(a, str) and a.strip() for a in allow):
            raise PacketError("policy sources.external.allow must be a list of non-blank strings")
        other = ext.get("other", "review")
        if other not in ("review", "reject"):
            raise PacketError("policy sources.external.other must be review or reject")
        knowledge = d.get("knowledge", "review")
        if knowledge not in ("admit", "review", "reject"):
            raise PacketError("policy sources.knowledge must be admit, review or reject")
        return cls(tuple(allow), other, knowledge)

    def to_dict(self) -> dict[str, Any]:
        return {
            "external": {"allow": list(self.allow), "other": self.other},
            "knowledge": self.knowledge,
        }


# The extra checks that a policy can name (SPEC §2.4, #912), in code point order.
EXTRA_CHECKS = ("doubt_beside_value", "heading_unit_between", "rejected_member", "signed_currency")


@dataclass(frozen=True)
class Policy:
    min_confidence: float | None = None
    unit_window: int = 24
    reanchor: bool = True
    judge: JudgePolicy | None = None
    sources: Sources = Sources()
    min_read_confidence: float = 1  # last, so the order of the other members stays (#535)
    proposers: dict[str, str] = field(default_factory=dict, hash=False)  # SPEC §2.4, #509
    extra_checks: tuple[str, ...] = ()  # names of EXTRA_CHECKS, sorted (SPEC §2.4, #912)
    unicode: str | None = None  # "13.0": only settled characters (SPEC §2.4, #953)

    @classmethod
    def from_dict(cls, d: object) -> Policy:
        if not isinstance(d, dict):
            raise PacketError("policy must be an object")
        unknown = set(d) - {
            "min_confidence",
            "min_read_confidence",
            "unit_window",
            "reanchor",
            "judge",
            "sources",
            "proposers",
            "extra_checks",
            "unicode",
        }
        if unknown:
            raise PacketError(f"policy has unknown keys {sorted(unknown)}")
        mc = d.get("min_confidence")
        if mc is not None and (
            isinstance(mc, bool) or not isinstance(mc, (int, float)) or not 0 <= mc <= 1
        ):
            raise PacketError("policy min_confidence must be a number in [0, 1] or null")
        mr = d.get("min_read_confidence", 1)
        if not _probability(mr):
            raise PacketError("policy min_read_confidence must be a number in [0, 1]")
        uw = d.get("unit_window", 24)
        if isinstance(uw, bool) or not isinstance(uw, int) or uw < 0:
            raise PacketError("policy unit_window must be a non-negative integer")
        ra = d.get("reanchor", True)
        if not isinstance(ra, bool):
            raise PacketError("policy reanchor must be a boolean")
        judge = d.get("judge")
        jp = None if judge is None else JudgePolicy.from_dict(judge)
        sources = Sources.from_dict(d.get("sources", {}))
        proposers = d.get("proposers", {})
        if not isinstance(proposers, dict) or not all(
            isinstance(who, str) and normalize_ws(who) and action in ("admit", "corroborate")
            for who, action in proposers.items()
        ):
            raise PacketError(
                "policy proposers must map each non-blank proposer id to admit or corroborate"
            )
        extra = d.get("extra_checks", [])
        if (
            not isinstance(extra, (list, tuple))
            or not all(isinstance(x, str) and x in EXTRA_CHECKS for x in extra)
            or len(set(extra)) != len(extra)
        ):
            raise PacketError(
                f"policy extra_checks must be a list of different names of {list(EXTRA_CHECKS)}"
            )
        if "unicode" in d and d["unicode"] != UNICODE_VERSION:
            raise PacketError(f'policy unicode must be "{UNICODE_VERSION}"')
        return cls(
            min_confidence=mc,
            min_read_confidence=mr,
            unit_window=uw,
            reanchor=ra,
            judge=jp,
            sources=sources,
            proposers=dict(proposers),
            extra_checks=tuple(sorted(extra)),
            unicode=d.get("unicode"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_confidence": self.min_confidence,
            "min_read_confidence": self.min_read_confidence,
            "unit_window": self.unit_window,
            "reanchor": self.reanchor,
            "judge": None if self.judge is None else self.judge.to_dict(),
            "sources": self.sources.to_dict(),
            "proposers": dict(self.proposers),
            # absent without a name, so the digest of each earlier policy stays (SPEC §2.4)
            **({"extra_checks": sorted(self.extra_checks)} if self.extra_checks else {}),
            **({"unicode": self.unicode} if self.unicode is not None else {}),
        }


@dataclass(frozen=True)
class Decision:
    candidate_id: object
    candidate_sha256: str
    field: str | None
    outcome: Outcome
    codes: tuple[str, ...]
    value: str | None
    unit: str | None
    evidence: tuple[int, int] | None  # UTF-8 byte span in the value item's text
    key: str | None = None
    source: str | None = None  # the kind of the item the decision rests on
    ref: str | None = None
    url: str | None = None
    parts: tuple[Part, ...] = ()
    missing: tuple[str, ...] = ()
    packs: tuple[str, ...] = ()  # the ids of the packs that the decision read (SPEC §5)
    evidence_units: EvidenceUnits | None = None  # only after a failed unit check (SPEC §5)
    proposer: str | None = None  # the candidate's non-blank proposer (SPEC §5, #509)
    record: str | None = None  # the record of a member field (SPEC §4.12, #613)
    # With places in the packet (SPEC §4.15, #614), ``located`` is True and ``locator`` is the
    # page and the box of the value span in hundredths of a point, or None.
    located: bool = False
    locator: tuple[int, tuple[int, int, int, int]] | None = None
    # A decision of a passage field (SPEC §4.17, #638) has ``is_passage`` True, and
    # ``passage_sha256`` is the digest of the passage text, or None when it is rejected.
    is_passage: bool = False
    passage_sha256: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "candidate_id": self.candidate_id,
            "candidate_sha256": self.candidate_sha256,
            "field": self.field,
            "key": self.key,
            "proposer": self.proposer,
            "outcome": self.outcome,
            "codes": list(self.codes),
            "value": self.value,
            "unit": self.unit,
            "source": self.source,
            "ref": self.ref,
            "url": self.url,
            "evidence": None
            if self.evidence is None
            else {"start": self.evidence[0], "end": self.evidence[1]},
            "parts": [p.to_dict() for p in self.parts],
            "missing": list(self.missing),
            "packs": list(self.packs),
        }
        if self.evidence_units is not None:  # other decisions keep their bytes (#362)
            out["evidence_units"] = self.evidence_units.to_dict()
        if self.record is not None:  # other decisions keep their bytes (#613)
            out["record"] = self.record
        if self.is_passage:  # a decision of another field keeps its bytes (#638)
            out["passage_sha256"] = self.passage_sha256
        if self.located:  # a receipt of a packet with no places keeps its bytes (#614)
            out["locator"] = (
                None
                if self.locator is None
                else {"page": self.locator[0], "box": list(self.locator[1])}
            )
        return out


@dataclass(frozen=True)
class EvidenceUnits:
    """The units that groundgate finds for the value's token when the unit check does not pass
    (SPEC §5, spec 0.10, #362). A report only: it changes no outcome and no code."""

    token: tuple[int, int]  # UTF-8 byte span in the value item's text
    next: tuple[str, ...]  # the codes with a form next to the token, sorted
    per: bool  # the suffix of ``next`` is a per-unit
    headers: tuple[tuple[str, tuple[str, ...], bool], ...]  # (form, allowed codes, cut), by form
    statements: tuple[str, ...]  # the codes of the currency statements, sorted
    currency: tuple[str, ...]  # each code that is the heading currency for itself, sorted

    def to_dict(self) -> dict[str, Any]:
        return {
            "token": {"start": self.token[0], "end": self.token[1]},
            "next": list(self.next),
            "per": self.per,
            "headers": [
                {"form": form, "allows": list(allows), **({"cut": True} if cut else {})}
                for form, allows, cut in self.headers
            ],
            "statements": list(self.statements),
            "currency": list(self.currency),
        }


@dataclass(frozen=True)
class Part:
    """A role item that reached the role checks (SPEC §5)."""

    role: str
    span: tuple[int, int] | None  # UTF-8 byte span, None when the item was not found
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        start, end = (None, None) if self.span is None else self.span
        return {"role": self.role, "start": start, "end": end, "passed": self.passed}


@dataclass(frozen=True)
class Judgment:
    """A recorded judgment that applied to a decision (SPEC §5)."""

    candidate_sha256: str
    question: str
    answer: str | None
    p: float

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"candidate_sha256": self.candidate_sha256, "question": self.question}
        if self.question == "key":
            out["answer"] = self.answer
        return {**out, "p": self.p}


@dataclass(frozen=True)
class RelationResult:
    """A relation that applied at one relation key (SPEC §3.4, §5)."""

    id: str
    key: str | None
    holds: bool
    difference: str | None  # canonical decimal, or None past the digit limit (#582)
    allowance: str | None  # canonical decimal, or None past the digit limit (#582)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "key": self.key,
            "holds": self.holds,
            "difference": self.difference,
            "allowance": self.allowance,
        }


@dataclass(frozen=True)
class RecordLine:
    """The receipt line of one record (SPEC §4.12, §5, #613)."""

    field: str
    record: str
    outcome: Outcome
    codes: tuple[str, ...]
    source: str | None
    ref: str | None
    replaced: bool
    members: tuple[tuple[str, str | None], ...]  # (member, value) in the order of the schema
    # (member, codes) of the rejected decisions of a corroborate proposer (spec 0.13, #736)
    rejected: tuple[tuple[str, tuple[str, ...]], ...] = ()
    # (member, (start, end)) of each unread member, in UTF-8 bytes (spec 1.0, #820)
    unread: tuple[tuple[str, tuple[int, int]], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "field": self.field,
            "record": self.record,
            "outcome": self.outcome,
            "codes": list(self.codes),
            "source": self.source,
            "ref": self.ref,
            "replaced": self.replaced,
            "members": dict(self.members),
        }
        if self.rejected:  # only with RECORD_MEMBER_REJECTED (SPEC §5)
            out["rejected"] = {m: list(codes) for m, codes in self.rejected}
        if self.unread:  # only with RECORD_MEMBER_UNREAD (SPEC §5)
            out["unread"] = {m: {"start": a, "end": b} for m, (a, b) in self.unread}
        return out


@dataclass(frozen=True)
class CheckResult:
    """The result of one check across the documents of a set (SPEC §4.13, §5, #613)."""

    id: str
    records: tuple[str, ...]  # the records that the check gave a code, sorted

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "holds": not self.records, "records": list(self.records)}


@dataclass(frozen=True)
class Receipt:
    document_id: str | None
    document_sha256: str
    schema_sha256: str
    policy_sha256: str
    decisions: tuple[Decision, ...]
    coverage: tuple[tuple[str, str], ...]  # (field, code)
    receipt_sha256: str
    judgments: tuple[Judgment, ...] = ()  # the judgments that applied (SPEC §5)
    document_source: str | None = None
    references: tuple[tuple[str, str, str | None], ...] = ()  # (id, sha256, source)
    relations: tuple[RelationResult, ...] | None = None  # None when the schema has no relations
    packs: tuple[dict[str, str], ...] = ()  # the packs that applied, sorted by id (SPEC §5)
    doubt_sha256: str | None = None  # None when the packet has no doubt span (SPEC §5)
    profile: dict[str, str] | None = None  # None when the packet gives no profile (SPEC §5)
    pin: dict[str, Any] | None = None  # None when the packet gives no pin (SPEC §4.14, §5)
    places_sha256: str | None = None  # None when the packet gives no places (SPEC §4.15, §5)
    # None when the packet gives no completeness (SPEC §4.16, §5)
    completeness: dict[str, Any] | None = None
    outline_sha256: str | None = None  # None when the packet gives no outline (SPEC §4.17)
    set_positions: tuple[tuple[str, int], ...] = ()  # (reference id, set) (SPEC §4.13)
    records: tuple[RecordLine, ...] | None = None  # None when the schema has no record field
    checks: tuple[CheckResult, ...] | None = None  # None when the schema has no checks
    # (name, count) of each extra check that the policy does not name and that would send admitted
    # values to review (#912). It is not a member of the receipt, so body() leaves it out.
    unset_checks: tuple[tuple[str, int], ...] = field(default=(), compare=False)

    def body(self) -> dict[str, Any]:
        counts = {"admitted": 0, "needs_verification": 0, "rejected": 0}
        for d in self.decisions:
            counts[d.outcome] += 1
        at = dict(self.set_positions)
        return {
            "groundgate": SPEC_VERSION,
            "document": {
                "id": self.document_id,
                "sha256": self.document_sha256,
                "source": self.document_source,
                "doubt_sha256": self.doubt_sha256,
            },
            "references": [
                {"id": i, "sha256": h, "source": s, **({"set": at[i]} if i in at else {})}
                for i, h, s in self.references
            ],
            "packs": [dict(p) for p in self.packs],
            **({} if self.profile is None else {"profile": dict(self.profile)}),
            **({} if self.pin is None else {"pin": dict(self.pin)}),
            **({} if self.places_sha256 is None else {"places_sha256": self.places_sha256}),
            **(
                {}
                if self.completeness is None
                else {
                    "completeness": {
                        "status": self.completeness["status"],
                        "missing": [dict(m) for m in self.completeness["missing"]],
                        **(
                            {"audited": list(self.completeness["audited"])}
                            if "audited" in self.completeness
                            else {}
                        ),
                    }
                }
            ),
            **({} if self.outline_sha256 is None else {"outline_sha256": self.outline_sha256}),
            "schema_sha256": self.schema_sha256,
            "policy_sha256": self.policy_sha256,
            "decisions": [d.to_dict() for d in self.decisions],
            "coverage": [{"field": f, "code": c} for f, c in self.coverage],
            "judgments": [j.to_dict() for j in self.judgments],
            **(
                {}
                if self.relations is None
                else {"relations": [r.to_dict() for r in self.relations]}
            ),
            **({} if self.records is None else {"records": [r.to_dict() for r in self.records]}),
            **({} if self.checks is None else {"checks": [c.to_dict() for c in self.checks]}),
            "summary": counts,
        }

    def to_dict(self) -> dict[str, Any]:
        return {**self.body(), "receipt_sha256": self.receipt_sha256}


def candidate_schema() -> dict[str, Any]:
    """The JSON Schema of one candidate (SPEC §2.5). Step 1 of SPEC §3 is the definition."""
    raw = resources.files(__package__).joinpath("candidate.schema.json").read_text("utf-8")
    return json.loads(raw)  # type: ignore[no-any-return]


_ROLE_HELP = (
    "What the quote supports. value: the number itself. sign: brackets or a loss word that make "
    "it negative. scale: words such as 'in thousands'. unit: a unit or $ sign that is not next "
    "to the number. field: words that name the field, such as a row label."
)
_KEY_HELP = " key: words that name the key, such as a column heading."


def _closed(props: dict[str, Any], description: str | None = None) -> dict[str, Any]:
    """An object with every member required and no other members."""
    out: dict[str, Any] = {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }
    if description:
        out["description"] = description
    return out


def extractor_schema(
    schema: Schema | dict[str, Any],
    reference_ids: list[str] | None = None,
    packs: Sequence[object] = (),
) -> dict[str, Any]:
    """A JSON Schema for an extractor's structured output: {"candidates": [...]} for one schema.

    It uses only the JSON Schema subset of the strict structured-output modes, and every
    candidate that it accepts passes step 1 of SPEC §3. Three step 1 rules stay outside it: two
    items with the same role other than field, more than 8 field items, and a blank text, url or
    retrieved. A field with
    no keys gets no role "key", because a key item on it always fails (SPEC §4.6). ``packs``
    are the vocabulary packs that the schema names (SPEC §4.8).
    """
    s = schema if isinstance(schema, Schema) else Schema.from_dict(schema, packs)
    if not s.fields:
        raise PacketError("the schema has no fields, so an extractor can send no candidate")
    if reference_ids is not None and (
        not reference_ids
        or not all(isinstance(r, str) and r.strip() for r in reference_ids)
        or len(set(reference_ids)) != len(reference_ids)
    ):
        raise PacketError("reference_ids must be a non-empty list of unique non-blank strings")
    quote = {"type": "string", "description": "Copied verbatim from the text."}
    # a field with no keys gets no role "key": a key item on it always fails (SPEC 4.6, #256).
    # When the schema has both kinds of field, the evidence of a field with no keys is a second
    # definition, with the suffix "_no_key".
    keyed = sorted({f.keys is not None for f in s.fields.values()}, reverse=True)
    suffix = {k: "" if k == keyed[0] else "_no_key" for k in keyed}
    kinds: dict[str, dict[str, Any]] = {}
    for k in keyed:
        role = {
            "enum": ["value", "sign", "scale", "unit", "field", *(["key"] if k else [])],
            "description": _ROLE_HELP + (_KEY_HELP if k else ""),
        }
        kinds["document" + suffix[k]] = _closed(
            {"source": {"const": "document"}, "role": role, "text": quote},
            "A quote from the document.",
        )
        if reference_ids:
            kinds["reference" + suffix[k]] = _closed(
                {
                    "source": {"const": "reference"},
                    "ref": {"enum": list(reference_ids)},
                    "role": role,
                    "text": quote,
                },
                "A quote from a reference text that the app gave.",
            )
    kinds["external"] = _closed(
        {
            "source": {"const": "external"},
            "url": {"type": "string"},
            "retrieved": {"type": "string", "description": "The date that you read the page."},
            "text": {"type": "string", "description": "Copied verbatim from the page."},
        },
        "A quote from a web page that states the value.",
    )
    kinds["knowledge"] = _closed(
        {
            "source": {"const": "knowledge"},
            "text": {"type": "string", "description": "Your statement of the fact and its basis."},
        },
        "Your own knowledge, when no text states the value.",
    )
    # one evidence definition for each kind of field: strict modes count each anyOf against a
    # limit per request
    shared = ("external", "knowledge")
    evidence = {
        "evidence" + suffix[k]: {
            "type": "array",
            "items": {
                "anyOf": [
                    {"$ref": f"#/$defs/{n}"}
                    for n in kinds
                    if n in shared or n in ("document" + suffix[k], "reference" + suffix[k])
                ]
            },
        }
        for k in keyed
    }
    cands = []
    for f in s.fields.values():
        if f.type == "string":
            value = {"type": "string", "description": "The value as the text states it."}
        elif f.type == "passage":
            value = {"type": "string", "description": "The label of the section, such as 4.2."}
        elif f.type == "date":
            value = {"type": "string", "description": "The date as YYYY-MM-DD."}
        else:
            value = {
                "type": "string",
                "description": "The number with its sign and scale, without $, commas or a unit.",
            }
        names = f"Names in the document: {', '.join(f.aliases)}." if f.aliases else None
        description = "\n".join(part for part in (f.description, names) if part is not None)
        cands.append(
            _closed(
                {
                    "field": {"const": f.name},
                    "value": value,
                    "unit": {"type": "null"} if f.unit is None else {"const": f.unit},
                    "key": {"type": "null"} if f.keys is None else {"enum": list(f.keys)},
                    "evidence": {"$ref": f"#/$defs/evidence{suffix[f.keys is not None]}"},
                },
                description or None,
            )
        )
    # no "$schema" member: the Claude CLI's --json-schema check does not load draft 2020-12 (#197)
    return {
        **_closed(
            {
                "candidates": {
                    "type": "array",
                    "items": cands[0] if len(cands) == 1 else {"anyOf": cands},
                }
            }
        ),
        "$defs": {**kinds, **evidence},
    }
