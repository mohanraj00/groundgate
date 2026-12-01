"""The admitted error rate for each proposer and for agreement on a regulatory set (#511).

The tool also reads a `bench/release1` set, which has no proposer. It makes no model call. It
replays the cached replies of one split with the run record of that split in the cache, and it
keeps the candidates and the receipt of each admission. Each admitted slot goes to one group: the
proposers of the admitted decisions of that slot. One proposer gives `proposer:<id>`, and two or
more give `agreement`. A candidate with no proposer, or with the proposer `model`, is a model reply
of the run tool, so it goes to `unnamed`, as in `bench/requested/proposers.py`. The family scorer
then scores each group alone. So no value counts in two groups. A group has no miss rate, because a
missed value has no proposer.

The calibration split uses the base profile of the calibration run. The held-out split uses the
frozen profile. The digest of the profile must be the digest in the run record.

``--policy NAME=ROLE`` scores a second arm from the same replies (#511): the profile of the run
with the role of one proposer changed, for example ``structure=admit``. The output gives the
digest of that profile, and the total of the arm next to its groups. The arm makes no model
call, because the proposers other than the model need no model.

``--publish`` keeps the groups of the held-out arm in the ``proposers`` member of the
``results.json`` of the set, and writes ``RESULTS.md`` again from the results. The run profile
and the labels must be those of the published result. The arm of the run profile must give the
published total. So the report takes each group number from ``results.json``.

    uv run python -m bench.regulatory.proposers --set bench/regulatory2 --split calibration \\
        --sources SOURCES --cache CACHE --out OUT
"""

from __future__ import annotations

import argparse
import copy
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest import mock

import groundgate
from groundgate.profile import profile_digest

Json = dict[str, Any]
FORMAT = "regulatory-proposers/1"
UNNAMED = "unnamed"
AGREEMENT = "agreement"
MODEL = "model"
# The members of a scorer result that a group keeps.
KEPT = (
    "admitted",
    "admitted_right",
    "escapes",
    "documents",
    "admitted_error_rate",
    "admitted_error_upper_95",
    "bounds",
)
SLICES = ("fields", "kinds", "doc_kinds")
ROLES = ("admit", "corroborate")


def arm_profile(profile: Json, policy: dict[str, str]) -> Json:
    """The profile with the role of each named proposer changed."""
    if not policy:
        return profile
    if any(not name.strip() or name == MODEL for name in policy) or any(
        role not in ROLES for role in policy.values()
    ):
        raise ValueError("a policy names a proposer other than the model and admit or corroborate")
    out = copy.deepcopy(profile)
    out.setdefault("policy", {}).setdefault("proposers", {}).update(policy)
    return out


@contextmanager
def recorded() -> Iterator[list[tuple[list[Json], Any]]]:
    """Keep the candidates and the receipt of each ``groundgate.admit`` call in the block."""
    calls: list[tuple[list[Json], Any]] = []
    real = groundgate.admit

    def admit(*args: Any, **kwargs: Any) -> Any:
        candidates = args[2] if len(args) > 2 else kwargs["candidates"]
        receipt = real(*args, **kwargs)
        calls.append((list(candidates), receipt))
        return receipt

    with mock.patch.object(groundgate, "admit", admit):
        yield calls


def proposer_of(candidate: Json) -> str | None:
    """The proposer of a candidate, or None for a model reply."""
    raw = candidate.get("proposer")
    if raw is None or raw == MODEL:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("a candidate proposer must be a nonblank string or null")
    return raw


def owner(candidate_id: str, slots: set[str]) -> str:
    """The slot of a candidate: its id is the slot, or the slot and a dot."""
    found = [s for s in slots if candidate_id == s or candidate_id.startswith(s + ".")]
    if len(found) != 1:
        raise ValueError(f"{candidate_id}: the candidate has no single slot")
    return found[0]


def group_name(names: set[str | None]) -> str:
    if len(names) > 1:
        return AGREEMENT
    (name,) = names
    return UNNAMED if name is None else "proposer:" + name


def slot_groups(
    slots: list[Json], answers: dict[str, Any], calls: list[tuple[list[Json], Any]]
) -> dict[str, str]:
    """The group of each admitted slot."""
    keys = {s["slot"] for s in slots}
    names: dict[str, set[str | None]] = {}
    for candidates, receipt in calls:
        by_id = {c["id"]: proposer_of(c) for c in candidates}
        for d in receipt.decisions:
            if d.outcome == "admitted":
                names.setdefault(owner(d.candidate_id, keys), set()).add(by_id[d.candidate_id])
    out = {}
    for s in slots:
        key = s["slot"]
        if answers[key].outcome != "admitted":
            continue
        if key not in names:
            raise ValueError(f"{key}: an admitted slot has no admitted decision")
        out[key] = group_name(names[key])
    return out


def _trim(result: Json) -> Json:
    return {k: result[k] for k in KEPT if k in result}


def measure(
    slots: list[Json],
    labels: dict[str, Json],
    answers: dict[str, Any],
    groups: dict[str, str],
    score: Callable[[list[Json], dict[str, Json], dict[str, Any]], Json],
) -> Json:
    """Score each group alone with the family scorer."""
    out: Json = {}
    for group in sorted(set(groups.values())):
        mine = [s for s in slots if groups.get(s["slot"]) == group]
        keys = [s["slot"] for s in mine]
        result = score(mine, {k: labels[k] for k in keys}, {k: answers[k] for k in keys})
        out[group] = {"total": _trim(result["total"])} | {
            name: {k: _trim(v) for k, v in result[name].items()}
            for name in SLICES
            if name in result
        }
    whole = score(slots, labels, answers)["total"]["admitted"]
    if sum(g["total"]["admitted"] for g in out.values()) != whole:
        raise ValueError("the groups do not hold each admitted value once")
    return out


def _json(path: Path) -> Json:
    body = json.loads(path.read_bytes())
    if not isinstance(body, dict):
        raise ValueError(f"{path.name}: not a JSON object")
    return body


def replay(
    directory: Path, sources: Path, cache: Path, split: str, policy: dict[str, str] | None = None
) -> Json:
    """Replay the cached replies of a split and measure each group."""
    policy = policy or {}
    manifest = _json(directory / "manifest.json")
    record = _json(cache / split / "run.json")
    if record.get("split") != split:
        raise ValueError("the run record is not of this split")
    family = _json(directory / "slots.json").get("format")
    calls: list[tuple[list[Json], Any]]
    if family == "regulatory-slots/1":
        from . import extract, run, score

        bench = run.Benchmark(directory, sources, cache)
        source = bench.calibration_source() if split == "calibration" else bench
        if split == "calibration":
            profile = extract.base_profile(bench.requests["schema"])
        else:
            profile = bench.manifest["freeze"]["profile"]
        _check(record, profile)
        profile = arm_profile(profile, policy)
        parts = source.prepare(split)
        replies = bench.collect(split, parts, record, None)
        with recorded() as calls:
            answers, _ = run.admit(parts, replies, profile)
        slots = [s for p in parts for s in p.slots]
        labels = source.labels(slots, calibration=split == "calibration")
        scorer: Callable[..., Json] = score.score
    elif family == "release1-slots/1":
        from ..release1 import extract as extract1
        from ..release1 import run as run1
        from ..release1 import score as score1

        bench1 = run1.Benchmark(directory, sources, cache)
        if split == "calibration":
            profile = extract1.base_profile(bench1.requests["schema"])
        else:
            profile = bench1.manifest["freeze"]["profile"]
        _check(record, profile)
        profile = arm_profile(profile, policy)
        parts1 = bench1.prepare(split)
        replies = bench1.collect(split, parts1, record, None)
        with recorded() as calls:
            admitted = bench1.admit(parts1, replies, profile)
        answers = {k: v for a in admitted for k, v in a["answers"].items()}
        slots = [s for p in parts1 for s in p.slots]
        labels = bench1.labels(slots)
        scorer = score1.score
    else:
        raise ValueError("the set is not a regulatory or release1 set")
    groups = slot_groups(slots, answers, calls)
    return {
        "format": FORMAT,
        "split": split,
        "run_profile_sha256": record["profile_sha256"],
        "arm": {"policy": dict(sorted(policy.items())), "profile_sha256": profile_digest(profile)},
        "total": scorer(slots, labels, answers)["total"],
        "labels_sha256": manifest["labels"]["sha256"],
        "groups": measure(slots, labels, answers, groups, scorer),
    }


def publish(directory: Path, results: Json) -> None:
    """Keep the groups of a held-out arm in the results of the set, and write the report again."""
    from . import run, score

    if results["split"] != "heldout":
        raise ValueError("only a held-out arm goes into the results of the set")
    path = directory / "results.json"
    body = _json(path)
    published = body.get("run", {})
    if published.get("profile_sha256") != results["run_profile_sha256"]:
        raise ValueError("the arm comes from another run profile than the published result")
    if published.get("labels_sha256") != results["labels_sha256"]:
        raise ValueError("the arm uses other labels than the published result")
    if not results["arm"]["policy"] and results["total"] != body.get("total"):
        raise ValueError("the arm of the run profile differs from the published total")
    entry = {
        "policy": results["arm"]["policy"],
        "profile_sha256": results["arm"]["profile_sha256"],
        "total": _trim(results["total"]),
        "groups": results["groups"],
    }
    old = body.get("proposers", {"format": FORMAT, "arms": []})
    arms = [a for a in old["arms"] if a["policy"] != entry["policy"]] + [entry]
    arms.sort(key=lambda a: (len(a["policy"]), json.dumps(a["policy"], sort_keys=True)))
    body["proposers"] = {"format": FORMAT, "arms": arms}
    run.atomic_text(path, run.encoded(body).decode(), replace=True)
    report = score.markdown(body, run.set_config(directory).intro)
    run.atomic_text(directory / "RESULTS.md", report, replace=True)


def _check(record: Json, profile: Json) -> None:
    if profile_digest(profile) != record.get("profile_sha256"):
        raise ValueError("the profile differs from the profile of the run record")


def render(results: Json) -> str:
    """A table of the groups; all numbers come from the results."""

    arm = ", ".join(f"`{k}` {v}" for k, v in results["arm"]["policy"].items())

    def percent(raw: float | None) -> str:
        return "n/a" if raw is None else f"{raw * 100:.2f}%"

    lines = [
        "# Results for each proposer",
        "",
        "Generated by `bench/regulatory/proposers.py`. Split: " + results["split"] + ".",
        "Arm: " + (arm or "the run profile") + ".",
        "",
        "| Group | Slice | Admits | Escapes | Admitted error | Upper bound |",
        "|---|---|---:|---:|---:|---:|",
    ]
    groups = [("all", {"total": results["total"]}), *sorted(results["groups"].items())]
    for group, slices in groups:
        named = [("total", slices["total"])]
        named += [(f"{n}: {k}", r) for n in SLICES for k, r in slices.get(n, {}).items()]
        for label, r in named:
            rate = r.get("admitted_error_rate")
            if rate is None and r["admitted"]:
                rate = r["escapes"] / r["admitted"]
            bound = r.get("admitted_error_upper_95")
            if bound is None and "bounds" in r:
                bound = r["bounds"].get("combined_upper95")
            lines.append(
                f"| {group} | {label} | {r['admitted']} | {r['escapes']} | {percent(rate)} "
                f"| {percent(bound)} |"
            )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--set", type=Path, required=True, help="regulatory or release1 set folder")
    ap.add_argument("--split", choices=("calibration", "heldout"), required=True)
    ap.add_argument("--sources", type=Path, required=True, help="the source folder of the run")
    ap.add_argument("--cache", type=Path, required=True, help="the reply cache of the run")
    ap.add_argument("--out", type=Path, required=True, help="output folder")
    ap.add_argument(
        "--policy",
        action="append",
        default=[],
        metavar="NAME=ROLE",
        help="score an arm with this proposer role, for example structure=admit",
    )
    ap.add_argument(
        "--publish",
        action="store_true",
        help="keep the held-out groups in results.json of the set and write RESULTS.md again",
    )
    args = ap.parse_args(argv)
    policy = {}
    for item in args.policy:
        name, sep, role = item.partition("=")
        if not sep or name in policy:
            ap.error("give each --policy once, as NAME=ROLE")
        policy[name] = role
    directory, out = args.set.resolve(), args.out.resolve()
    if out == directory or directory in out.parents:
        ap.error("the output folder must be outside the set folder")
    try:
        results = replay(
            directory, args.sources.resolve(), args.cache.resolve(), args.split, policy
        )
        if args.publish:
            publish(directory, results)
    except (OSError, ValueError, KeyError) as exc:
        ap.error(f"the replay needs a valid set, cache and run record: {exc}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "proposers.json").write_text(json.dumps(results, indent=1, sort_keys=True) + "\n")
    (out / "PROPOSERS.md").write_text(render(results))


if __name__ == "__main__":
    main()
