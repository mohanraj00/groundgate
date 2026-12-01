"""Score one admission outcome per sealed request."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from groundgate.calibrate.stats import upper_95
from groundgate.model import Outcome
from groundgate.text import normalize_ws

from .extract import unit_code

Json = dict[str, Any]


@dataclass(frozen=True)
class Answer:
    outcome: Outcome = "rejected"
    value: Any = None
    unit: str | None = None
    invalid: bool = False


def normal(kind: str, value: Any) -> Any:
    if kind == "number":
        return Decimal(value)
    if kind == "passage":
        return normalize_ws(value)
    if kind == "record":
        return [
            {k: None if v is None else normalize_ws(v) for k, v in row.items()} for row in value
        ]
    return value


@dataclass
class Counts:
    slots: int = 0
    with_value: int = 0
    admitted_right: int = 0
    escapes: int = 0
    reviews: int = 0
    missed: int = 0
    invalid: int = 0

    def add(self, answer: Answer, present: bool, right: bool) -> None:
        self.slots += 1
        self.with_value += present
        self.admitted_right += right
        self.escapes += answer.outcome == "admitted" and not right
        self.reviews += answer.outcome == "needs_verification"
        self.missed += present and not right
        self.invalid += answer.invalid

    def result(self) -> Json:
        admitted = self.admitted_right + self.escapes
        return asdict(self) | {
            "admitted": admitted,
            "miss_rate": None if not self.with_value else round(self.missed / self.with_value, 4),
            "admitted_error_upper_95": upper_95(self.escapes, admitted),
        }


def score(slots: list[Json], labels: dict[str, Json], answers: dict[str, Answer]) -> Json:
    if labels.keys() != answers.keys() or labels.keys() != {s["slot"] for s in slots}:
        raise ValueError("slots, labels and admission outcomes differ")
    fields, kinds = {}, {}
    total = Counts()
    for slot in slots:
        key, kind = slot["slot"], slot["kind"]
        label, answer = labels[key], answers[key]
        present = label["status"] == "value"
        admitted = answer.outcome == "admitted"
        right = (
            present
            and admitted
            and normal(kind, answer.value) == normal(kind, label["value"])
            and (kind != "number" or answer.unit == unit_code(label["unit"]))
        )
        for bucket in (
            total,
            fields.setdefault(slot["field"], Counts()),
            kinds.setdefault(kind, Counts()),
        ):
            bucket.add(answer, present, right)
    return {
        "total": total.result(),
        "fields": {k: v.result() for k, v in sorted(fields.items())},
        "kinds": {k: v.result() for k, v in sorted(kinds.items())},
    }


def markdown(results: Json, intro: str | None = None) -> str:
    run = results["run"]
    lines = [
        "# Regulatory held-out results",
        "",
        f"The run covers {len(run['documents'])} held-out parts. "
        + (intro or "This family has its own bound for #686. The bound for #548 is separate."),
        "",
        "The miss rate counts labels with a value that got no admitted right value. "
        "The bound is the one-sided 95% upper bound on the admitted error rate.",
        "",
        "| Group | Slots | With value | Admitted right | Escapes | Reviews | Invalid | "
        "Miss rate | Bound |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    rows = [("Total", results["total"])]
    rows.extend((f"Field: {name}", row) for name, row in results["fields"].items())
    rows.extend((f"Kind: {name}", row) for name, row in results["kinds"].items())
    for name, row in rows:
        miss = row["miss_rate"]
        lines.append(
            f"| {name} | {row['slots']} | {row['with_value']} | {row['admitted_right']} | "
            f"{row['escapes']} | {row['reviews']} | {row['invalid']} | "
            f"{'-' if miss is None else format(miss, '.2%')} | "
            f"{row['admitted_error_upper_95']:.2%} |"
        )
    if "proposers" in results:
        lines.extend(proposer_lines(results["proposers"]["arms"]))
    return "\n".join(lines) + "\n"


def proposer_lines(arms: list[Json]) -> list[str]:
    """The groups of each arm, from the ``proposers`` member of the results."""

    def name(arm: Json) -> str:
        policy = arm["policy"]
        return ", ".join(f"`{k}` {v}" for k, v in policy.items()) or "the frozen profile"

    def bound(raw: float | None) -> str:
        return "-" if raw is None else f"{raw:.2%}"

    lines = [
        "",
        "## Groups for each proposer",
        "",
        "`bench/regulatory/proposers.py --publish` replays the cached replies of this run with "
        "each arm. Each admitted value goes to one group: `unnamed` for a model value alone, "
        "`proposer:<id>` for one other proposer alone, and `agreement` for two or more "
        "proposers. An arm names the proposer roles that differ from the frozen profile.",
        "",
        "| Arm | Group | Slice | Admits | Admitted right | Escapes | Bound |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for arm in arms:
        rows = [("all", "total", arm["total"])]
        for group, slices in sorted(arm["groups"].items()):
            rows.append((group, "total", slices["total"]))
            rows.extend(
                (group, f"field: {f}", r) for f, r in sorted(slices.get("fields", {}).items())
            )
        for group, label, r in rows:
            lines.append(
                f"| {name(arm)} | {group} | {label} | {r['admitted']} | {r['admitted_right']} "
                f"| {r['escapes']} | {bound(r.get('admitted_error_upper_95'))} |"
            )
    if len(arms) > 1:
        lines.append("")
        if all(a["groups"] == arms[0]["groups"] for a in arms):
            lines.append("- All arms give the same groups and the same numbers.")
        else:
            lines.append("- The arms give different groups or numbers.")
        for arm in arms:
            lines.append(
                f"- The groups of {name(arm)}: "
                + ", ".join(f"`{g}`" for g in sorted(arm["groups"]))
                + "."
            )
    return lines
