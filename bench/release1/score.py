"""Score the held-out answers: the error bound by document cluster, the miss rate and the
review share, beside the targets in the README. A later measure of the set gives a bound for
the miss rate and the review share too, by the same method."""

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


def cluster_bound(clusters: list[tuple[int, int]]) -> Json:
    """The bounds of bench/requested/metrics.py for (trials, events) of each document: the
    value bound with a design effect of the largest cluster, the document bound, and their
    maximum."""
    n, e = sum(t for t, _ in clusters), sum(k for _, k in clusters)
    effect = max(1, max((t for t, _ in clusters), default=0))
    trials = n // effect
    errors = min(trials, math.ceil(e / effect))
    value = upper95(errors, trials)
    docs = sum(t > 0 for t, _ in clusters)
    hits = sum(k > 0 for _, k in clusters)
    document = upper95(hits, docs)
    return {
        "design_effect": effect,
        "effective_trials": trials,
        "effective_errors": errors,
        "value_upper95": value,
        "document_trials": docs,
        "document_errors": hits,
        "document_upper95": document,
        "combined_upper95": None if value is None or document is None else max(value, document),
    }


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
    # For each document: the labels with a value, the misses and the right values in review.
    values: dict[str, list[int]] = field(default_factory=lambda: defaultdict(lambda: [0, 0, 0]))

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
        row = self.values[doc]
        row[0] += present
        row[1] += present and not (admitted and good)
        row[2] += review and good

    def bounds(self) -> Json:
        """The bound of the admitted error rate: one cluster of admitted values for each
        document."""
        return cluster_bound([(a, w) for a, w in self.docs.values()])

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
            "miss_bounds": cluster_bound([(v, m) for v, m, _ in self.values.values()]),
            "review_bounds": cluster_bound([(v, r) for v, _, r in self.values.values()]),
        }


def score(
    slots: list[Json], labels: dict[str, Json], answers: dict[str, Answer], targets: bool = True
) -> Json:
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
    groups_out = {name: {k: v.result() for k, v in sorted(g.items())} for name, g in groups.items()}
    if not targets:
        return {"total": result} | groups_out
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
    } | groups_out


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


GROUPS = (("Kind", "doc_kinds"), ("Field", "fields"), ("Value kind", "kinds"))
MEASURES = (
    ("Miss rate", "miss_rate", "miss_bounds"),
    ("Share of right values sent to review", "right_value_review_share", "review_bounds"),
    ("Admitted error rate", "admitted_error_rate", "bounds"),
)


def rows(results: Json) -> list[tuple[str, Json]]:
    out = [("Total", results["total"])]
    for title, name in GROUPS:
        out.extend((f"{title}: {k}", row) for k, row in results[name].items())
    return out


def rates(results: Json) -> Json:
    """The three rates of each group of a result, for the column of an earlier run."""
    return {name: {key: row.get(key) for _, key, _ in MEASURES} for name, row in rows(results)}


def measure_markdown(results: Json) -> str:
    run, replay, live = results["run"], results["replay"], results["live"]
    baseline = results["baseline"]["rates"]
    skipped = replay["not_replayed"]
    lines = [
        "# Release set measure on the 1.1.0 release candidate",
        "",
        f"The run covers {len(run['documents'])} held-out members of three kinds, with one "
        f"model call for each member. The release candidate commit is {run['rc_commit']}, "
        f"and the run ran on {run['run_commit']}. The run uses the frozen profile of the "
        "1.0.0 run. No rule, pack or profile was tuned on this set.",
        "",
        "The set is not held out any more. The 1.0.0 run published its numbers, and two "
        "1.1.0 changes name this set as their reason. Thus these numbers are a measure of a "
        "known set, not a held-out claim.",
        "",
        "The 1.0.0 column is the published held-out run. The replay column gives the cached "
        "replies of that run to the code of the release candidate, with no model call, so it "
        "shows the effect of the code change since the run commit of that run alone. The "
        "1.1.0 column has a new model call for each member.",
        "",
        "Each bound is the one-sided 95% upper bound by document cluster: the maximum of the "
        "value bound with the design effect of the largest cluster and the document bound. "
        "The miss rate and the review share divide by the labels with a value.",
        "",
        "Members that the replay cannot use: "
        + (", ".join(f"{m['id']} ({m['reason']})" for m in skipped) if skipped else "none")
        + ".",
    ]
    replay_rows, live_rows = dict(rows(replay)), dict(rows(live))
    for title, key, bound in MEASURES:
        lines += [
            "",
            f"## {title}",
            "",
            "| Group | 1.0.0 | Replay | Replay bound | 1.1.0 | 1.1.0 bound |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for name, row in live_rows.items():
            old = baseline.get(name, {}).get(key)
            again = replay_rows.get(name)
            lines.append(
                f"| {name} | {percent(old)} | "
                f"{percent(again[key] if again else None)} | "
                f"{percent(again[bound]['combined_upper95'] if again else None)} | "
                f"{percent(row[key])} | {percent(row[bound]['combined_upper95'])} |"
            )
    return "\n".join(lines) + "\n"
