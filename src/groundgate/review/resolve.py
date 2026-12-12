"""The resolution of one packet (docs/design/review.md §5.4, §6).

``resolve`` is a pure function of the packet, the review policy, the tasks and the answer logs.
It reads no clock and calls no model, so the same inputs give the same bytes. It runs ``admit``
one time for each ``correct`` or ``adjust_span`` answer (§6.2). ``write_resolution`` gets the
packet and the answer logs from a store, decides the packet again with ``verify``, keeps each
correction as a packet in the store, and writes the ``resolution@1`` object.

The answer logs are untrusted input. An answer that breaks its task stops the resolution with
``AnswerError``, which names the reviewer and the sequence of the record (§6.3 point 5).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..canonical import digest, jcs
from ..codes import INFO
from ..escape import escape
from ..model import PacketError, Schema
from ..read.layout import Layout
from .blind import VERDICTS as BLIND_VERDICTS
from .blind import blind_tasks, is_label_task
from .labels import TEMPLATES, label_tasks
from .model_text import (
    STATEMENT_VERDICTS,
    check_model_text,
    model_text_task,
    stored_model_texts,
)
from .tasks import DEFAULT_POLICY, Slot, check_policy, checked_packet, make_tasks, slots

__all__ = [
    "AnswerError",
    "Resolved",
    "Seen",
    "lines",
    "resolve",
    "write_resolution",
]

# Each slot that a rule of §5.2 can select gets a task. The receipt sets the mode of each task,
# so this policy gives the task of each slot under any policy (§6.3 point 1).
EVERY_TASK: dict[str, Any] = {
    **DEFAULT_POLICY,
    "audit": {"rate": "1", "seed": ""},
    "rejected": True,
}

CORRECTIONS = frozenset({"correct", "adjust_span"})
VERDICTS = frozenset({"confirm", "choose", "not_in_document", "unsure", "wrong"}) | CORRECTIONS
# §7: the option list is closed, so a closed_set task takes no typed value and no new span
CLOSED_SET_VERDICTS = frozenset({"confirm", "choose", "not_in_document", "unsure"})
CLOSED_SET_REFUSAL = (
    "a closed_set task takes only confirm, choose, not_in_document and unsure",
    "a closed_set audit task takes only confirm, choose, correct, not_in_document and unsure",
)


def closed_set_verdicts(task: Mapping[str, Any]) -> frozenset[str]:
    """The verdicts of a closed_set task (§7). A task with the mode ``audit`` is blind in the
    review API, so it also takes ``correct``: the value names one option of the field, and the
    gate checks it as each other correction (SPEC §4.20, #696)."""
    if task.get("mode") == "audit":
        return CLOSED_SET_VERDICTS | {"correct"}
    return CLOSED_SET_VERDICTS


CHAIN = frozenset({"sequence", "previous", "entry_sha256"})  # the store adds these members
# The members of each answer format before the store adds the chain members. answer@2 adds the
# verdict wrong and the member field_keys (§5.3).
_ANSWER_1 = frozenset(
    {
        "format", "task", "reviewer", "verdict", "decision", "candidate", "codes_kept",
        "statements", "nodes", "reason_seen", "keys", "ms", "time",
    }
)  # fmt: skip
ANSWER_MEMBERS = {"answer@1": _ANSWER_1, "answer@2": _ANSWER_1 | {"field_keys"}}
# The optional member ``failure`` of each format (§5.3, #881): the cause of a wrong value
FAILURES = {
    "character": "the reading has a wrong character",
    "table_structure": "the reading puts a cell in the wrong row, column or heading",
    "reading_order": "the reading has the text in the wrong order",
    "missing_region": "the reading does not have a part of the page",
    "hidden_text": "the reading has text that a person cannot see",
    "place": "the value is right, and its place is wrong",
    "extractor": "the reading is right, and the extractor gave a wrong value",
}
# The verdicts that change or remove the shown value, so that the value can have a cause
FAILURE_VERDICTS = CORRECTIONS | {"choose", "not_in_document", "wrong"}
_REASONS = {
    "not_in_document": "a reviewer says that the document does not give it",
    "rejected": "the gate rejected each candidate, and the review policy makes no task",
    "open": "no answer settles the task yet",
    "disputed": "the reviewers do not agree",
}

# The correction call: the candidates and the judgments in, the receipt and its store key out.
Correct = Callable[[list[Any], list[Any] | None], tuple[dict[str, Any], str]]


class AnswerError(ValueError):
    """An answer breaks its task (§6.3 point 5). ``reviewer`` and ``sequence`` name the record."""

    def __init__(self, reviewer: str, sequence: object, message: str) -> None:
        self.reviewer = reviewer
        self.sequence = sequence
        self.reason = _escape(message)  # the message without the reviewer and the sequence
        # The message can quote an error of admit about the candidate: escape it too.
        super().__init__(
            f"answer {_printable(sequence)} of the reviewer {_printable(reviewer)}: "
            + _escape(message)
        )


def _escape(text: str) -> str:
    """``text`` with each control character as an escape."""
    return escape(text)


def _printable(value: object) -> str:
    """A value from the store as text with no control character, for a message."""
    text = _escape(value if isinstance(value, str) else repr(value))
    return text if len(text) <= 200 else text[:197] + "..."


@dataclass(frozen=True)
class _Correction:
    receipt: str  # the store key of the correction receipt
    decision: dict[str, Any]  # the decision of the person's candidate
    counts: bool  # §6.2 rules 1 to 3


@dataclass(frozen=True)
class _Answer:
    reviewer: str
    verdict: str
    target: tuple[Any, ...] | None  # None: no answer (unsure, or a correction that does not count)
    keeps: bool  # an audit answer that keeps the admitted value: unsure, a confirm, or a
    # correct with the admitted value (rule 7)
    decision: int | None = None
    correction: _Correction | None = None


@dataclass(frozen=True)
class _Checked:
    """A record that passed each check of its task. A correction has not run ``admit`` yet."""

    name: str
    sequence: object
    task_key: str
    slot: Slot
    task: dict[str, Any]
    answer: _Answer | None  # None for a correction
    verdict: str = ""
    candidate: Mapping[str, Any] | None = None
    kept: tuple[str, ...] = ()
    memo: tuple[str, str] = ("", "")
    label: bool = False  # an answer to a calibrate task: a label, not part of the resolution


@dataclass(frozen=True)
class Seen:
    """One answer record that ``resolve`` checked and read: the reviewer, the record, the key
    and the task of the record, and what the answer counts as under §6.1."""

    reviewer: str
    record: Mapping[str, Any]
    task_key: str
    task: dict[str, Any]
    answer: _Answer


def _store_key(kind: str, value: Any) -> str:
    from ..store import key

    return key(kind, jcs(value).encode("utf-8"))


def _key(slot_key: object, field: Any) -> str | None:
    """The key of a slot as ``slots`` gives it: null for a field without keys."""
    return slot_key if isinstance(slot_key, str) and field.keys is not None else None


def resolve(
    packet_key: str,
    packet: Any,
    schema: Schema,
    policy: Mapping[str, Any],
    logs: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    layout: Layout | None = None,
    correct: Correct | None = None,
    seen: list[Seen] | None = None,
    model_texts: Sequence[tuple[str, Mapping[str, Any]]] = (),
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """The ``resolution@1`` object of the packet, and each task that it names by key.

    ``packet`` is a ``groundgate.store.packets.Packet`` whose receipt matches its inputs, and
    ``schema`` is its schema. ``logs`` maps each reviewer name to the records of its answer
    log, in log order. ``correct`` runs ``admit`` for a correction and gives the receipt and
    its store key. Without it, ``resolve`` runs ``admit`` and keeps nothing. If ``seen`` is a
    list, ``resolve`` adds a ``Seen`` for each record, in code point order of the reviewer
    name and then in log order (``review measures`` reads them). ``model_texts`` holds each
    ``model-text@1`` object of the packet with its store key: each one gives a task and a
    slot after the slots of the receipt (§7).
    """
    policy = check_policy(policy)
    receipt = packet.receipt
    decisions = receipt["decisions"]
    run = correct or _admit_only(packet)
    texts = {"references": packet.references, "layout": layout}
    every = make_tasks(packet_key, receipt, packet.text, schema, EVERY_TASK, stored=True, **texts)
    made = {
        _store_key("task@1", t)
        for t in make_tasks(packet_key, receipt, packet.text, schema, policy, **texts)
    }
    by_slot: dict[tuple[str, str | None, tuple[int, ...]], tuple[str, dict[str, Any]]] = {}
    by_key: dict[str, tuple[Slot, dict[str, Any]]] = {}
    all_slots = slots(receipt, schema)
    for t in every:
        s = t["slot"]
        by_slot[s["field"], s["key"], tuple(s["decisions"])] = (_store_key("task@1", t), t)
    for slot in all_slots:
        found = by_slot.get((slot.field, slot.key, slot.decisions))
        if found is not None:
            by_key[found[0]] = (slot, found[1])

    texts_: list[tuple[str, Slot, dict[str, Any]]] = []  # the model text tasks
    for mkey, obj in model_texts:
        mt = check_model_text(obj, packet_key, packet.text, schema)
        task_ = model_text_task(packet_key, mkey, mt, layout)
        slot_ = Slot(mt["name"], None, ())
        tkey_ = _store_key("task@1", task_)
        by_key[tkey_] = (slot_, task_)
        texts_.append((tkey_, slot_, task_))

    for bkey, found_ in blind_tasks(packet_key, schema).items():  # labels, not slots
        by_key.setdefault(bkey, found_)

    ids = [c.get("id") for c in packet.candidates if isinstance(c, Mapping)]
    latest: dict[str, dict[str, _Answer]] = {}  # task key -> reviewer -> latest answer
    answered: set[str] = set()
    heads = []
    cache: dict[tuple[str, str], _Correction] = {}
    checked = []
    labels: dict[str, tuple[Slot, dict[str, Any]]] | None = None
    for name in sorted(logs):  # check each record before the first call to admit
        records = logs[name]
        if labels is None and any(
            isinstance(r, Mapping) and not (isinstance(r.get("task"), str) and r["task"] in by_key)
            for r in records
        ):
            labels = label_tasks(packet_key, receipt, packet.text, schema, **texts,
                                  raw_schema=packet.schema)  # fmt: skip
        checked += [(r, _check(name, r, by_key, schema, ids, labels=labels)) for r in records]
        if records:
            heads.append({"reviewer": name, "head": records[-1]["entry_sha256"]})
    for record, c in checked:
        if c.label:  # a calibrate label settles no slot, and the measures leave it out
            continue
        answer = c.answer or _read(c, schema, packet, decisions, run, cache)
        answered.add(c.task_key)
        latest.setdefault(c.task_key, {})[c.name] = answer
        if seen is not None:
            seen.append(Seen(c.name, record, c.task_key, c.task, answer))

    out_slots = []
    named: dict[str, dict[str, Any]] = {}
    packet_receipt = _store_key("receipt@1", receipt)
    for slot in all_slots:
        found = by_slot.get((slot.field, slot.key, slot.decisions))
        tkey: str | None = None
        task: dict[str, Any] | None = None
        if found is not None and (found[0] in made or found[0] in answered):
            tkey, task = found
            named[tkey] = task
        answers = latest.get(tkey, {}) if tkey is not None else {}
        status, source = _settle(slot, decisions, task, answers, policy)
        value: dict[str, Any] = {"value": None, "unit": None, "evidence": None}
        rkey = packet_receipt
        if isinstance(source, _Correction):
            value = _value(source.decision)
            rkey = source.receipt
        elif isinstance(source, int):
            value = _value(decisions[source])
        out_slots.append(
            {"field": slot.field, "key": slot.key, "decisions": list(slot.decisions),
             "status": status, **value, "receipt": rkey, "task": tkey,
             "statements": None, "nodes": None}
        )  # fmt: skip
    for tkey_, slot_, task_ in sorted(texts_, key=lambda x: (x[1].field, x[0])):
        named[tkey_] = task_
        status, first = _agreed(latest.get(tkey_, {}), policy)
        verdicts = None
        if first is not None and first.target is not None:
            status = "confirmed"
            verdicts = [{"statement": n, "verdict": v} for n, v in enumerate(first.target[1])]
        out_slots.append(
            {"field": slot_.field, "key": None, "decisions": [], "status": status,
             "value": None, "unit": None, "evidence": None, "receipt": packet_receipt,
             "task": tkey_, "statements": verdicts, "nodes": None}
        )  # fmt: skip
    resolution = {
        "format": "resolution@1",
        "packet": packet_key,
        "policy": _store_key("review-policy@1", policy),
        "answers": heads,
        "slots": out_slots,
    }
    return resolution, named


def _value(d: Mapping[str, Any]) -> dict[str, Any]:
    evidence = d.get("evidence")
    return {
        "value": d["value"],
        "unit": d.get("unit"),
        "evidence": None
        if evidence is None
        else {"start": evidence["start"], "end": evidence["end"]},
    }


def _settle(
    slot: Slot,
    decisions: Sequence[Mapping[str, Any]],
    task: Mapping[str, Any] | None,
    answers: Mapping[str, _Answer],
    policy: Mapping[str, Any],
) -> tuple[str, int | _Correction | None]:
    """The status of a slot, and the source of its value: a decision index of the packet, a
    correction, or None (§6.1)."""
    passed = [i for i in slot.decisions if decisions[i]["outcome"] != "rejected"]
    if task is None:
        if not passed:
            return "rejected", None
        return "admitted", passed[0]
    audit = task["mode"] == "audit"
    if audit and all(a.keeps for a in answers.values()):  # rule 7
        return "admitted", passed[0]
    state, first = _agreed(answers, policy)
    if first is None:
        return state, None
    if first.verdict in CORRECTIONS:
        return "corrected", first.correction
    if first.verdict == "not_in_document":
        return "not_in_document", None
    if audit:  # §6.3 point 3
        return "admitted", first.decision
    return ("confirmed" if len(task["choices"]) == 1 else "chosen"), first.decision


def _agreed(
    answers: Mapping[str, _Answer], policy: Mapping[str, Any]
) -> tuple[str, _Answer | None]:
    """The answer that settles a task under rules 2, 5 and 6 of §6.1: the first answer, in
    reviewer order, with the target that the reviewers agree on. With no such answer, the
    status is ``open`` or ``disputed``."""
    counted = {r: a for r, a in answers.items() if a.target is not None}  # rule 2, §6.3 point 7
    targets = {a.target for a in counted.values()}
    if not targets:
        return "open", None
    if len(targets) == 1:
        if len(counted) < policy["agree"]:  # rule 5
            return "open", None
        (target,) = targets
    else:  # rule 6
        leads = {counted[r].target for r in policy["leads"] if r in counted}
        if len(leads) != 1:
            return "disputed", None
        (target,) = leads
    first = next(a for r, a in sorted(counted.items()) if a.target == target)  # §6.3 point 6
    return "", first


def _statements(
    name: str,
    sequence: object,
    task_key: str,
    slot: Slot,
    task: dict[str, Any],
    record: Mapping[str, Any],
    fail: Callable[[str], AnswerError],
) -> _Checked:
    """Check the answer to a model text task (§7): the verdict ``confirm``, and one verdict
    for each statement of the task, in order. An answer with only ``unsure`` does not count."""
    if record["verdict"] != "confirm" or record["decision"] is not None:
        raise fail("an answer to a model text task has the verdict confirm and no decision")
    if record["candidate"] is not None or record["codes_kept"] or record["nodes"] is not None:
        raise fail("an answer to a model text task has no candidate, code or node")
    if record.get("field_keys") is not None:
        raise fail("only a calibrate key task takes field_keys")
    given = record["statements"]
    count = task["model_text"]["statements"]
    if not isinstance(given, list) or len(given) != count:
        raise fail(f"the answer needs one verdict for each of the {count} statements")
    verdicts = []
    for n, s in enumerate(given):
        if not isinstance(s, Mapping) or set(s) != {"statement", "verdict"}:
            raise fail("a statement verdict has the members statement and verdict")
        if type(s["statement"]) is not int or s["statement"] != n:
            raise fail("the statement verdicts are not in the order of the statements")
        if s["verdict"] not in STATEMENT_VERDICTS:
            raise fail("a statement verdict is supported, unsupported or unsure")
        verdicts.append(s["verdict"])
    target = None if set(verdicts) == {"unsure"} else ("statements", tuple(verdicts))
    return _Checked(name, sequence, task_key, slot, task, _Answer(name, "confirm", target, False))


def _check(
    name: str,
    record: Mapping[str, Any],
    by_key: Mapping[str, tuple[Slot, dict[str, Any]]],
    schema: Schema,
    ids: Sequence[object],
    *,
    chained: bool = True,
    labels: Mapping[str, tuple[Slot, dict[str, Any]]] | None = None,
) -> _Checked:
    """Check one record of the answer log of ``name`` against its task. Read each answer that
    is not a correction. With ``chained``, the record must have the members that the store adds.
    ``labels`` holds the calibrate tasks of the packet (``label_tasks``)."""
    sequence = record.get("sequence") if isinstance(record, Mapping) else None

    def fail(message: str) -> AnswerError:
        return AnswerError(name, sequence, message)

    form = record.get("format") if isinstance(record, Mapping) else None
    if not isinstance(form, str) or form not in ANSWER_MEMBERS:
        raise fail("the record format is not answer@1 or answer@2")
    members = ANSWER_MEMBERS[form] | (CHAIN if chained else frozenset())
    if not isinstance(record, Mapping) or set(record) - {"failure"} != members:
        raise fail(f"the record does not have the members of {form}")
    if record["reviewer"] != name:
        raise fail("the record names another reviewer than its log")
    task_key = record["task"]
    label = labels is not None and isinstance(task_key, str) and task_key in labels
    if not isinstance(task_key, str) or not (task_key in by_key or label):
        raise fail("the task is not a task of a slot of this packet")
    slot, task = labels[task_key] if label and labels is not None else by_key[task_key]
    verdict = record["verdict"]
    if not isinstance(verdict, str) or verdict not in VERDICTS:
        raise fail(f"the verdict is not an {form} verdict")
    if verdict == "wrong" and form == "answer@1":
        raise fail("the verdict wrong needs answer@2")
    field_keys = record.get("field_keys")
    kept = record["codes_kept"]
    if not isinstance(kept, list) or not all(isinstance(c, str) for c in kept):
        raise fail("codes_kept is not a list of codes")
    if len(set(kept)) != len(kept):
        raise fail("codes_kept names a code two times")
    if kept and verdict not in CORRECTIONS:
        raise fail("only a correction keeps codes")
    failure = record.get("failure")
    if failure is not None:
        if not isinstance(failure, str) or failure not in FAILURES:
            raise fail(f"the failure is not one of {', '.join(FAILURES)}")
        if verdict not in FAILURE_VERDICTS:
            raise fail(f"a {verdict} answer has no failure")
        if label or is_label_task(task):
            raise fail("a label has no failure")
    for name_ in ("keys", "ms"):
        if type(record[name_]) is not int or record[name_] < 0:
            raise fail(f"{name_} is not an integer of 0 or more")
    if not isinstance(record["reason_seen"], bool) or not isinstance(record["time"], str):
        raise fail("reason_seen or time has the wrong type")
    if task["item"] == "model_text":
        return _statements(name, sequence, task_key, slot, task, record, fail)
    if record["statements"] is not None or record["nodes"] is not None:
        raise fail("statements and nodes are only for a model text or a structure task")
    blind = is_label_task(task)  # SPEC §4.18: the answer is a label and settles no slot
    if blind and verdict not in BLIND_VERDICTS:
        raise fail("a label task of the blind audit takes only correct, not_in_document, unsure")
    if task["item"] == "closed_set" and verdict not in closed_set_verdicts(task):
        raise fail(CLOSED_SET_REFUSAL[task["mode"] == "audit"])
    choices = [c["decision"] for c in task["choices"]]
    decision = record["decision"]
    if verdict == "choose":
        if type(decision) is not int or decision not in choices:
            raise fail("the decision is not a choice of the task")
    elif decision is not None:
        raise fail(f"a {verdict} answer has no decision")
    if verdict not in CORRECTIONS and record["candidate"] is not None:
        raise fail(f"a {verdict} answer has no candidate")
    found = slot, task
    if blind and field_keys is not None:
        raise fail("only a calibrate key task takes field_keys")
    if blind and verdict != "correct":
        answer = _Answer(name, verdict, None, verdict == "unsure")
        return _Checked(name, sequence, task_key, *found, answer, verdict, label=True)
    if label:
        return _label(name, sequence, task_key, slot, task, verdict, field_keys, schema, fail)
    if field_keys is not None:
        raise fail("only a calibrate key task takes field_keys")
    if verdict == "wrong":  # §6.1: no value, so the slot stays open
        return _Checked(name, sequence, task_key, *found, _Answer(name, verdict, None, False))
    if verdict == "unsure":
        return _Checked(name, sequence, task_key, *found, _Answer(name, verdict, None, True))
    if verdict == "not_in_document":
        target = ("not_in_document",)
        return _Checked(name, sequence, task_key, *found, _Answer(name, verdict, target, False))
    if verdict == "confirm":
        if len(choices) != 1:  # rule 3
            raise fail("confirm needs a task with exactly one choice")
        decision = choices[0]
        verdict = "choose"
    if verdict == "choose":
        one = len(choices) == 1
        answer = _Answer(name, verdict, ("choose", decision), one, decision)
        return _Checked(name, sequence, task_key, *found, answer)

    candidate = record["candidate"]
    if not isinstance(candidate, Mapping):
        raise fail(f"a {verdict} answer needs a candidate")
    cid = candidate.get("id")
    if not isinstance(cid, str) or not cid.strip():
        raise fail("the candidate id is not a string")
    if cid in ids:  # #410: the correction call to admit would be invalid
        raise fail("the candidate id is the id of a candidate of the packet")
    proposer = candidate.get("proposer")
    if not isinstance(proposer, str) or not proposer.startswith("person:"):
        raise fail("the candidate proposer does not start with person:")
    field = schema.fields[slot.field]
    if candidate.get("field") != slot.field or _key(candidate.get("key"), field) != slot.key:
        raise fail("the candidate is for another field or key than the slot")
    if field.keys is None and candidate.get("key") is not None:
        raise fail("the candidate has a key, and the field has no keys")
    try:
        memo = (task_key, jcs(candidate))
    except (TypeError, ValueError, RecursionError) as exc:
        raise fail(f"the candidate has no canonical JSON form: {exc}") from exc
    return _Checked(name, sequence, task_key, *found, None, verdict, candidate, tuple(kept), memo,
                    label=blind)  # fmt: skip


def _label(
    name: str,
    sequence: object,
    task_key: str,
    slot: Slot,
    task: dict[str, Any],
    verdict: str,
    field_keys: object,
    schema: Schema,
    fail: Callable[[str], AnswerError],
) -> _Checked:
    """Check an answer to a calibrate task (§11). A field task takes confirm, wrong or unsure.
    A key task takes unsure, or confirm with field_keys: different keys of the field."""
    allowed = {"confirm", "unsure"}
    if task["template"] == TEMPLATES["field"]:
        allowed.add("wrong")
    if verdict not in allowed:
        raise fail(f"a calibrate task takes only {', '.join(sorted(allowed))}")
    if task["template"] == TEMPLATES["key"] and verdict == "confirm":
        keys = schema.fields[slot.field].keys or ()
        if (
            not isinstance(field_keys, list)
            or not all(isinstance(k, str) and k in keys for k in field_keys)
            or len(set(field_keys)) != len(field_keys)
        ):
            raise fail("field_keys must be a list of different keys of the field")
    elif field_keys is not None:
        raise fail(f"a {verdict} answer has no field_keys")
    answer = _Answer(name, verdict, None, False)
    return _Checked(name, sequence, task_key, slot, task, answer, verdict, label=True)


def _read(
    c: _Checked,
    schema: Schema,
    packet: Any,
    decisions: Sequence[Mapping[str, Any]],
    run: Correct,
    cache: dict[tuple[str, str], _Correction],
    hide: Collection[int] = (),
) -> _Answer:
    """Run ``admit`` for a checked correction (§6.2), and read its decision. ``hide`` is as for
    ``_correct``."""
    slot, task, verdict, kept = c.slot, c.task, c.verdict, c.kept
    assert c.candidate is not None

    def fail(message: str) -> AnswerError:
        return AnswerError(c.name, c.sequence, message)

    field = schema.fields[slot.field]
    if c.memo not in cache:
        cache[c.memo] = _correct(slot, c.candidate, packet, decisions, run, fail, hide)
    correction = cache[c.memo]
    found = correction.decision
    if found["outcome"] != "rejected" and (
        found.get("field") != slot.field or _key(found.get("key"), field) != slot.key
    ):
        raise fail("the gate gives the candidate another field or key than the slot")
    counts = correction.counts and (
        found["outcome"] == "admitted" or set(found["codes"]) - set(INFO) <= set(kept)
    )
    target: tuple[Any, ...] | None = None
    keeps = False
    if counts:
        target = (verdict, *_target(task, found, slot))
        admitted = [decisions[i] for i in slot.decisions if decisions[i]["outcome"] == "admitted"]
        # rule 7: a blind correct with the admitted value keeps it, as a confirm does
        keeps = (
            task["mode"] == "audit" and verdict == "correct" and len(admitted) == 1
            and target[1:] == _target(task, admitted[0], slot)
        )  # fmt: skip
    return _Answer(c.name, verdict, target, keeps, None, correction)


def _target(task: Mapping[str, Any], d: Mapping[str, Any], slot: Slot) -> tuple[Any, ...]:
    """What a decision gives for the slot (rule 4): the value, the unit and the key of a
    number, the reference, the span and the option of a closed set, or the reference and the
    span of other text. One span can give two options (#696), so the option is in the target."""
    if task["item"] == "number":
        return (d["value"], d.get("unit"), slot.key)
    span = d.get("evidence") or {}
    where = (d.get("ref"), span.get("start"), span.get("end"))
    return (*where, d.get("value")) if task["item"] == "closed_set" else where


def _correct(
    slot: Slot,
    candidate: Mapping[str, Any],
    packet: Any,
    decisions: Sequence[Mapping[str, Any]],
    run: Correct,
    fail: Callable[[str], AnswerError],
    hide: Collection[int] = (),
) -> _Correction:
    """Run ``admit`` for a correction (§6.2): the candidates of the packet without those of the
    slot and with the person's candidate, and the judgments without those of the removed
    candidates. ``hide`` holds the receipt indexes of more decisions whose candidates the call
    leaves out: the review API gives the other blind tasks of the packet (SPEC §4.20), and a
    label task of the blind audit gives each decision. The resolution gives none."""
    removed = {decisions[i]["candidate_sha256"] for i in (*slot.decisions, *hide)}
    kept, gone = [], set()
    for c in packet.candidates:
        if digest("candidate", c) in removed:
            if isinstance(c, Mapping) and type(c.get("id")) in (str, int):
                gone.add(c["id"])
        else:
            kept.append(c)
    judgments = packet.judgments
    if judgments is not None:
        judgments = [
            j for j in judgments
            if not (isinstance(j, Mapping) and type(j.get("candidate_id")) in (str, int)
                    and j["candidate_id"] in gone)
        ]  # fmt: skip
    try:
        receipt, rkey = run([*kept, dict(candidate)], judgments)
    except PacketError as exc:
        raise fail(f"the correction call to admit is invalid: {exc}") from exc
    mine = [d for d in receipt["decisions"] if d["candidate_id"] == candidate["id"]]
    if len(mine) != 1:
        raise fail("the correction receipt has no one decision for the candidate")
    d = mine[0]
    return _Correction(rkey, d, d["outcome"] != "rejected")


def _admit_only(packet: Any) -> Correct:
    from ..admit import admit

    def run(candidates: list[Any], judgments: list[Any] | None) -> tuple[dict[str, Any], str]:
        receipt = admit(
            packet.text,
            packet.schema,
            candidates,
            packet.policy,
            packet.receipt["document"]["id"],
            judgments,
            references=packet.references,
            document_source=packet.document_source,
            packs=packet.packs,
            doubt=packet.doubt,
            pin=packet.pin,
            places=packet.places,
            completeness=packet.completeness,
            outline=packet.outline,
        ).to_dict()
        return receipt, _store_key("receipt@1", receipt)

    return run


# The store


@dataclass(frozen=True)
class Resolved:
    """The result of ``write_resolution``. ``problems`` is not empty when the receipt of the
    packet does not match its inputs: then ``key`` and ``resolution`` are None, and the store
    has no new object."""

    key: str | None
    resolution: dict[str, Any] | None
    problems: tuple[str, ...] = ()


def write_resolution(
    store: Any,
    packet_key: str,
    policy: Mapping[str, Any] | None = None,
    reviewers: Sequence[str] = (),
) -> Resolved:
    """Get the packet ``packet_key`` and the answer log of each reviewer in ``reviewers`` from
    ``store``, decide the packet again, and resolve it. Check each answer before the first
    correction runs. Only after the resolution succeeds, keep each correction as a packet in the
    store, and write the review policy, each task that the resolution names and the
    ``resolution@1`` object. An answer that breaks its task writes nothing. Without
    ``policy``, the default policy of ``review tasks`` applies.
    A log with no record adds nothing."""
    from ..store import reviewer_key
    from ..store.packets import admit_packet

    checked = check_policy(DEFAULT_POLICY if policy is None else policy)
    for name in reviewers:
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                "a reviewer name must be a string with a character that is not a space"
            )
        reviewer_key(name)  # a name that is not NFC raises before a write
    packet, schema, layout, problems = checked_packet(store, packet_key)
    if problems or schema is None:
        return Resolved(None, None, problems)
    logs = {
        name: store.read(("answers", packet_key, reviewer_key(name))) for name in set(reviewers)
    }

    pure = _admit_only(packet)
    corrections: list[tuple[list[Any], list[Any] | None, str]] = []

    def run(candidates: list[Any], judgments: list[Any] | None) -> tuple[dict[str, Any], str]:
        receipt, rkey = pure(candidates, judgments)
        corrections.append((candidates, judgments, rkey))
        return receipt, rkey

    resolution, tasks = resolve(
        packet_key, packet, schema, checked, logs, layout=layout, correct=run,
        model_texts=stored_model_texts(store, packet_key),
    )  # fmt: skip
    for candidates, judgments, rkey in corrections:  # only after the resolution succeeds
        _, receipt = admit_packet(
            store,
            packet.text,
            packet.schema,
            candidates,
            packet.policy,
            packet.receipt["document"]["id"],
            judgments,
            references=packet.references,
            document_source=packet.document_source,
            packs=packet.packs,
            reading=packet.reading,
            doubt=packet.doubt,
            pin=packet.pin,
            places=packet.places,
            completeness=packet.completeness,
            outline=packet.outline,
        )
        if _store_key("receipt@1", receipt.to_dict()) != rkey:
            raise PacketError("a correction gave another receipt in the store")
    for task in tasks.values():
        store.put("task@1", jcs(task).encode("utf-8"))
    store.put("review-policy@1", jcs(checked).encode("utf-8"))
    k = store.put("resolution@1", jcs(resolution).encode("utf-8"))
    return Resolved(k, resolution)


def lines(resolution: Mapping[str, Any]) -> list[str]:
    """One line for each slot: the final value, or the reason that there is none. A line can
    quote a value or a key from the document, so each control character shows as an escape."""
    seen: dict[tuple[str, str | None], int] = {}
    for s in resolution["slots"]:
        seen[s["field"], s["key"]] = seen.get((s["field"], s["key"]), 0) + 1
    out = []
    for s in resolution["slots"]:
        name = s["field"] if s["key"] is None else f"{s['field']} [{s['key']}]"
        if seen[s["field"], s["key"]] > 1:
            name += " #" + ",".join(str(i) for i in s["decisions"])
        if s.get("statements") is not None:
            verdicts = [v["verdict"] for v in s["statements"]]
            out.append(
                f"{name}: {verdicts.count('supported')} of {len(verdicts)} statements "
                f"supported, {verdicts.count('unsupported')} unsupported ({s['status']})"
            )
        elif s["value"] is None:
            out.append(f"{name}: no value ({s['status']}: {_REASONS[s['status']]})")
        else:
            unit = "" if s["unit"] is None else f" {s['unit']}"
            out.append(f"{name}: {s['value']}{unit} ({s['status']})")
    return [escape(line) for line in out]
