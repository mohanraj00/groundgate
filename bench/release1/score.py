"""Score the held-out answers: the error bound by document cluster, the miss rate and the
review share, beside the targets in the README."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from ..regulatory.extract import unit_code
from ..regulatory.score import Answer, normal
from ..requested.metrics import upper95

Json = dict[str, Any]
# The owner set these targets on 2026-11-27 (#748), before the run. They apply to the total.
TARGETS = {"miss_rate": 0.40, "right_value_review_share": 0.35}


def right(kind: str, label: Json, answer: Answer) -> bool:
    if label["status"] != "value" or answer.value is None:
        return False
    try:
        same = normal(kind, answer.value) == normal(kind, label["value"])
    except (ArithmeticError, AttributeError, TypeError, ValueError):
        return False
    return same and (kind != "number" or answer.unit == unit_code(label["unit"]))


def rate(k: int, n: int) -> float | None:
    return None if not n else round(k / n, 4)


@dataclass
class Counts:
    slots: int = 0
    with_value: int = 0
    admitted_right: int = 0
    escapes: int = 0
    reviews: int = 0
    reviews_right: int = 0
    missed: int = 0
    invalid: int = 0
    docs: dict[str, list[int]] = field(default_factory=lambda: defaultdict(lambda: [0, 0]))

    def add(self, doc: str, answer: Answer, present: bool, good: bool) -> None:
        admitted = answer.outcome == "admitted"
        review = answer.outcome == "needs_verification"
        self.slots += 1
        self.with_value += present
        self.admitted_right += admitted and good
        self.escapes += admitted and not good
        self.reviews += review
        self.reviews_right += review and good
        self.missed += present and not (admitted and good)
        self.invalid += answer.invalid
        cluster = self.docs[doc]
        cluster[0] += admitted
        cluster[1] += admitted and not good

    def bounds(self) -> Json:
        """The bounds of bench/requested/metrics.py: the value bound with a design effect of
        the largest admitted cluster, the document bound, and their maximum."""
        n, e = self.admitted_right + self.escapes, self.escapes
        effect = max(1, max((a for a, _ in self.docs.values()), default=0))
        trials = n // effect
        errors = min(trials, math.ceil(e / effect))
        value = upper95(errors, trials)
        admit_docs = sum(a > 0 for a, _ in self.docs.values())
        wrong_docs = sum(w > 0 for _, w in self.docs.values())
        document = upper95(wrong_docs, admit_docs)
        return {
            "design_effect": effect,
            "effective_trials": trials,
            "effective_errors": errors,
            "value_upper95": value,
            "document_trials": admit_docs,
            "document_errors": wrong_docs,
            "document_upper95": document,
            "combined_upper95": None if value is None or document is None else max(value, document),
        }

    def result(self) -> Json:
        admitted = self.admitted_right + self.escapes
        return {
            "slots": self.slots,
            "with_value": self.with_value,
            "admitted": admitted,
            "admitted_right": self.admitted_right,
            "escapes": self.escapes,
            "reviews": self.reviews,
            "reviews_right": self.reviews_right,
            "missed": self.missed,
            "invalid": self.invalid,
            "documents": len(self.docs),
            "admitted_error_rate": rate(self.escapes, admitted),
            "miss_rate": rate(self.missed, self.with_value),
            "right_value_review_share": rate(self.reviews_right, self.with_value),
            "bounds": self.bounds(),
        }


def score(slots: list[Json], labels: dict[str, Json], answers: dict[str, Answer]) -> Json:
    if labels.keys() != answers.keys() or labels.keys() != {s["slot"] for s in slots}:
        raise ValueError("slots, labels and admission outcomes differ")
    total = Counts()
    groups: dict[str, dict[str, Counts]] = {"doc_kinds": {}, "fields": {}, "kinds": {}}
    for slot in slots:
        key, kind = slot["slot"], slot["kind"]
        label, answer = labels[key], answers[key]
        present = label["status"] == "value"
        good = right(kind, label, answer)
        for name, group in (
            ("doc_kinds", slot["doc_kind"]),
            ("fields", slot["field"]),
            ("kinds", kind),
        ):
            groups[name].setdefault(group, Counts()).add(slot["id"], answer, present, good)
        total.add(slot["id"], answer, present, good)
    result = total.result()
    return {
        "total": result,
        "targets": {
            name: {
                "target": limit,
                "value": result[name],
                "met": result[name] is not None and result[name] <= limit,
            }
            for name, limit in TARGETS.items()
        },
    } | {name: {k: v.result() for k, v in sorted(g.items())} for name, g in groups.items()}


def percent(value: float | None) -> str:
    return "-" if value is None else format(value, ".2%")


def markdown(results: Json) -> str:
    run = results["run"]
    lines = [
        "# Release set held-out results",
        "",
        f"The run covers {len(run['documents'])} held-out members of three kinds, with one "
        f"model call for each member. The release candidate commit is {run['rc_commit']}, "
        f"and the run ran on {run['run_commit']}.",
        "",
        "The miss rate counts labels with a value that got no admitted right value. The review "
        "share is the right values that went to review, divided by all labels with a value. "
        "The bound is the one-sided 95% upper bound on the admitted error rate by document "
        "cluster: the maximum of the value bound with the design effect of the largest "
        "admitted cluster and the document bound.",
        "",
        "## Targets",
        "",
        "| Measure | Result | Target | Met |",
        "|---|---:|---:|---|",
    ]
    for name, row in results["targets"].items():
        label = "Miss rate" if name == "miss_rate" else "Share of right values sent to review"
        lines.append(
            f"| {label} | {percent(row['value'])} | at most {row['target']:.0%} | "
            f"{'yes' if row['met'] else 'no'} |"
        )
    lines += [
        "",
        "## Each group",
        "",
        "| Group | Slots | With value | Admitted right | Escapes | Reviews | Right in review | "
        "Invalid | Error rate | Bound | Miss rate | Review share |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    rows = [("Total", results["total"])]
    for title, name in (("Kind", "doc_kinds"), ("Field", "fields"), ("Value kind", "kinds")):
        rows.extend((f"{title}: {k}", row) for k, row in results[name].items())
    for name, row in rows:
        lines.append(
            f"| {name} | {row['slots']} | {row['with_value']} | {row['admitted_right']} | "
            f"{row['escapes']} | {row['reviews']} | {row['reviews_right']} | {row['invalid']} | "
            f"{percent(row['admitted_error_rate'])} | "
            f"{percent(row['bounds']['combined_upper95'])} | {percent(row['miss_rate'])} | "
            f"{percent(row['right_value_review_share'])} |"
        )
    lines += [
        "",
        "The PDF reader gives no heading, so the packet has no outline, and the gate rejects "
        "each passage candidate (`PASSAGE_NOT_AT_HEADING`, SPEC 4.17).",
    ]
    return "\n".join(lines) + "\n"
