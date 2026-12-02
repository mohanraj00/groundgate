"""Run the release set: one recorded model reply for each member.

The steps are ``calibrate`` (the 15 calibration members), ``freeze`` (the operating point from
the calibration labels, offline), ``heldout`` (the 75 held-out members, one run) and
``report`` (RESULTS.md again from results.json, offline). Each reply goes to the cache, so each
step after the calls runs again offline.

``measure`` measures the frozen set again on a later release candidate, into its own folder and
cache. It also replays the cached replies of the held-out run on the new code, with no call.
``replay`` prints that replay only.
"""

from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import tempfile
import uuid
from collections import defaultdict
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import ClassVar

from groundgate.calibrate.measure import Gold, GoldDoc, measure
from groundgate.model import PacketError, normal_date
from groundgate.profile import profile_digest

from ..judges.codex import judge
from ..regulatory.extract import unit_code
from ..regulatory.run import SHA, Codex, atomic_text, parse_reply
from ..regulatory.score import Answer
from ..requested.run_set import (
    CachedTransportError,
    _Calls,
    _external,
    _json,
    _publish,
    _read,
    _same_or_publish,
    digest,
    encoded,
    source_code_digest,
)
from . import extract, score

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
ROOT = BENCH.parent
Json = extract.Json
Client = Callable[[str], str]
MAX_PROMPT = 1_000_000
MAX_INPUT = 32 << 20
SPLITS = {"calibration": 15, "heldout": 75}
KINDS = ("minerals", "opinions", "reports")
# The run may write only these files of the set.
OUTPUTS = {"manifest.json", "heldout-run.json", "results.json", "RESULTS.md"}
# A measure writes only these files of its folder.
MEASURE_OUTPUTS = ("heldout-run.json", "results.json", "RESULTS.md")


def code_digest() -> str:
    return digest(encoded({
        "core_and_cache": source_code_digest(),
        "transport": digest(_read(Path(judge.__file__))),
        "regulatory": {
            name: digest(_read(BENCH / "regulatory" / name))
            for name in ("run.py", "extract.py", "score.py", "slots.py")
        },
        "metrics": digest(_read(BENCH / "requested" / "metrics.py")),
        "release1": {
            name: digest(_read(HERE / name)) for name in ("run.py", "extract.py", "score.py")
        },
    }))  # fmt: skip


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True, timeout=60
    ).stdout


def commit_record(rc_commit: str, outputs: set[str] | None = None) -> Json:
    """The commit of the run, the release candidate and the src/ change between them.

    The checkout can change only the output files of the run, as paths from the repository.
    """
    if outputs is None:
        outputs = {f"bench/release1/{name}" for name in OUTPUTS}
    status = git("status", "--porcelain", "--untracked-files=all")
    changed = sorted(line[3:] for line in status.splitlines())
    if any(p not in outputs for p in changed):
        raise ValueError("the checkout has local changes")
    rc = git("rev-parse", "--verify", f"{rc_commit}^{{commit}}").strip()
    head = git("rev-parse", "HEAD").strip()
    if git("merge-base", rc, head).strip() != rc:
        raise ValueError("the release candidate is not an ancestor of the run commit")
    return {
        "rc_commit": rc,
        "run_commit": head,
        "src_diff_stat": git("diff", "--stat", rc, head, "--", "src/").strip(),
    }


@dataclass
class Part:
    id: str
    text: str
    slots: list[Json]
    prompt: str


class Benchmark:
    settings: ClassVar = {"max_calls": 1, "max_prompt_chars": MAX_PROMPT}

    def __init__(self, directory: Path, sources: Path, cache: Path) -> None:
        self.directory = directory
        self.sources = _external(sources, ROOT)
        self.cache = _external(cache, ROOT)
        self.manifest_raw = _read(directory / "manifest.json")
        self.slots_raw = _read(directory / "slots.json")
        self.manifest = _json(self.manifest_raw)
        self.requests = _json(self.slots_raw)
        self.code = code_digest()
        body, seal = self.manifest, self.manifest.get("labels", {})
        if (
            body.get("format") != "release1-sources/1"
            or not body.get("selection_complete")
            or seal.get("file") != "labels.json"
            or normal_date(seal.get("sealed")) is None
            or not SHA.fullmatch(seal.get("sha256", ""))
        ):
            raise ValueError("the set needs a sealed label file and a complete selection")
        if (
            body["slots"]["sha256"] != digest(self.slots_raw)
            or self.requests.get("format") != "release1-slots/1"
        ):
            raise ValueError("the slot file differs from its pin")
        self.members = {d["id"]: d for d in body["documents"]}
        self.slots: dict[str, list[Json]] = defaultdict(list)
        schema = self.requests["schema"]
        ids = set()
        for s in self.requests["slots"]:
            d = self.members.get(s["id"], {})
            if (
                s["slot"] in ids
                or s["split"] != d.get("split")
                or s["doc_kind"] != d.get("kind")
                or schema.get(s["field"], {}).get("type") != s["kind"]
            ):
                raise ValueError("a slot differs from the frozen split or schema")
            self.slots[s["id"]].append(s)
            ids.add(s["slot"])
        if (
            len(self.members) != len(body["documents"])
            or self.members.keys() != self.slots.keys()
            or len(ids) != body["slots"]["count"]
            or any(
                d["split"] not in SPLITS
                or d["kind"] not in KINDS
                or d["selection_status"] != "frozen_member"
                for d in self.members.values()
            )
            or any(
                sum(d["split"] == split for d in self.members.values()) != count
                or sum(s["split"] == split for s in self.requests["slots"]) != body["slots"][split]
                for split, count in SPLITS.items()
            )
        ):
            raise ValueError("the members or slots differ from the frozen split")
        self.unfrozen = digest(encoded({k: v for k, v in body.items() if k != "freeze"}))

    def check_inputs(self) -> None:
        if (
            self.manifest_raw != _read(self.directory / "manifest.json")
            or self.slots_raw != _read(self.directory / "slots.json")
            or self.code != code_digest()
        ):
            raise ValueError("the run inputs changed")

    def prepare(self, split: str) -> list[Part]:
        parts = []
        for name, d in self.members.items():
            if d["split"] != split:
                continue
            folder = self.sources / d["kind"]
            raw = _read(folder / f"{name}.pdf", MAX_INPUT)
            text = _read(folder / f"{name}.txt", MAX_INPUT)
            if len(raw) != d["source_bytes"] or digest(raw) != d["source_sha256"]:
                raise ValueError(f"{name}: PDF differs from its pin")
            if digest(text) != d["text_sha256"]:
                raise ValueError(f"{name}: reader text differs from its pin")
            body = text.decode("utf-8")
            slots = self.slots[name]
            prompt = extract.prompt(d, slots, self.requests["schema"], body)
            if len(prompt) > MAX_PROMPT:
                raise ValueError(f"{name}: prompt exceeds the character limit")
            parts.append(Part(name, body, slots, prompt))
        return parts

    def record(self, split: str, parts: list[Part], transport: Json, profile: Json) -> Json:
        return {
            "format": "release1-run/1",
            "split": split,
            "code_sha256": self.code,
            "set_sha256": self.unfrozen,
            "slots_sha256": digest(self.slots_raw),
            "labels_sha256": self.manifest["labels"]["sha256"],
            "profile_sha256": profile_digest(profile),
            "transport": transport,
            "documents": [{"id": p.id, "prompt_sha256": digest(p.prompt.encode())} for p in parts],
        }

    def collect(
        self, split: str, parts: list[Part], record: Json, client: Client | None
    ) -> dict[str, Json]:
        root = self.cache / split
        _same_or_publish(root / "run.json", record, replay_only=client is None)
        binding = digest(encoded(record))
        replies = {}
        for p in parts:
            calls = _Calls(self, root / p.id, binding, client)  # type: ignore[arg-type]
            reply = calls(p.prompt)
            calls.finish()
            replies[p.id] = parse_reply(reply, p.slots)
        self.check_inputs()
        return replies

    def labels(self, slots: list[Json]) -> dict[str, Json]:
        """The sealed labels of these slots. The other rows are not read into the result."""
        seal = self.manifest["labels"]
        raw = _read(self.directory / seal["file"], MAX_INPUT)
        if digest(raw) != seal["sha256"]:
            raise ValueError("the label file differs from its seal")
        body = _json(raw)
        if body.get("format") != "regulatory-labels/1":
            raise ValueError("unknown label format")
        wanted = {s["slot"]: s for s in slots}
        labels: dict[str, Json] = {}
        for row in body["labels"]:
            slot = wanted.get(row["slot"])
            if slot is None:
                continue
            if (
                row["slot"] in labels
                or any(row[k] != slot[k] for k in ("id", "field", "split"))
                or row["status"] not in ("value", "absent")
                or (row["status"] == "absent") != (row["value"] is None)
            ):
                raise ValueError(f"{row['slot']}: label differs from the sealed slots")
            labels[row["slot"]] = row
        if labels.keys() != wanted.keys():
            raise ValueError("sealed labels are missing")
        return labels

    def admit(self, parts: list[Part], replies: dict[str, Json], profile: Json) -> list[Json]:
        return [extract.admit(p.text, p.id, p.slots, replies[p.id], profile) for p in parts]

    def frozen(self, same_code: bool = True) -> Json:
        """The freeze of the set. A later measure runs other code, so it does not compare the
        code digest. The profile and the set must stay."""
        freeze = self.manifest.get("freeze")
        if not isinstance(freeze, dict) or freeze.get("format") != "release1-freeze/1":
            raise ValueError("the held-out freeze is missing")
        if same_code and freeze.get("code_sha256") != self.code:
            raise ValueError("the code digest differs from the freeze")
        profile = freeze.get("profile")
        if not isinstance(profile, dict) or profile_digest(profile) != freeze.get("profile_sha256"):
            raise ValueError("the profile digest differs from the freeze")
        if freeze.get("set_sha256") != self.unfrozen:
            raise ValueError("the set digest differs from the freeze")
        return freeze

    def calibrate(self, transport: Json, client: Client) -> None:
        if "freeze" in self.manifest:
            raise ValueError("the set is already frozen")
        parts = self.prepare("calibration")
        profile = extract.base_profile(self.requests["schema"])
        self.collect("calibration", parts, self.record("calibration", parts, transport, profile),
                     client)  # fmt: skip

    def freeze(self, date: str) -> None:
        if "freeze" in self.manifest:
            raise ValueError("the set is already frozen")
        parts = self.prepare("calibration")
        profile = extract.base_profile(self.requests["schema"])
        saved = _json(_read(self.cache / "calibration" / "run.json"))
        record = self.record("calibration", parts, saved["transport"], profile)
        replies = self.collect("calibration", parts, record, None)
        admitted = self.admit(parts, replies, profile)
        slots = [s for p in parts for s in p.slots]
        labels = self.labels(slots)
        gold = calibration_gold(parts, admitted, labels)
        split = {p.id: "test" for p in parts}
        split_sha = digest(b"groundgate-split/1:" + encoded({
            "groundgate_split": 1, "documents": split,
        }))  # fmt: skip
        report, draft = measure(profile, gold, split, split_sha, Decimal("0.05"), date)
        answers = {k: v for a in admitted for k, v in a["answers"].items()}
        local = self.cache / "calibration" / "measure.json"
        _same_or_publish(local, {"measure": report, "score": score.score(slots, labels, answers)})
        body = self.manifest | {"freeze": {
            "format": "release1-freeze/1",
            "date": date,
            "set_sha256": self.unfrozen,
            "code_sha256": self.code,
            "profile_sha256": profile_digest(draft),
            "profile": draft,
            "transport": record["transport"],
            "calibration_run_sha256": digest(encoded(record)),
            "calibration_measure_sha256": digest(_read(local)),
        }}  # fmt: skip
        self.check_inputs()
        atomic_text(
            self.directory / "manifest.json",
            json.dumps(body, indent=1, ensure_ascii=False) + "\n",
            replace=True,
        )

    def check_heldout(self) -> Json:
        freeze = self.frozen()
        path = self.directory / "results.json"
        if path.exists() or path.is_symlink():
            raise ValueError("the held-out result already exists")
        return freeze

    def heldout(self, transport: Json, client: Client, commits: Json) -> None:
        freeze = self.check_heldout()
        if transport != freeze["transport"]:
            raise ValueError("the transport differs from the freeze")
        profile = freeze["profile"]
        parts = self.prepare("heldout")
        record = self.record("heldout", parts, transport, profile) | commits
        self.check_inputs()
        # A cache has one identity. A second cache cannot start another held-out run.
        identity = self.cache / "heldout" / "identity.json"
        with suppress(FileExistsError):
            _publish(identity, {"id": uuid.uuid4().hex})
        run = record | {"cache_id": _json(_read(identity))["id"]}
        _same_or_publish(self.directory / "heldout-run.json", run)
        replies = self.collect("heldout", parts, run, client)
        admitted = self.admit(parts, replies, profile)
        answers = {k: v for a in admitted for k, v in a["answers"].items()}
        slots = [s for p in parts for s in p.slots]
        results = {"format": "release1-results/1", "run": run} | score.score(
            slots, self.labels(slots), answers
        )
        self.check_inputs()
        _publish(self.directory / "results.json", results)
        render(self.directory)

    def replay(
        self, parts: list[Part], profile: Json, baseline: Path, cache: Path
    ) -> tuple[dict[str, Answer], list[Json]]:
        """Admit the cached held-out replies of the baseline run with this code, with no call.

        A member replays only if its prompt is the prompt of the baseline run. The second
        value lists the members that do not replay.
        """
        record = _json(_read(baseline / "heldout-run.json"))
        if record.get("format") != "release1-run/1" or record.get("split") != "heldout":
            raise ValueError("the baseline run record is not a held-out run")
        if record.get("profile_sha256") != profile_digest(profile):
            raise ValueError("the baseline run used another profile")
        root = _external(cache, ROOT) / "heldout"
        _same_or_publish(root / "run.json", record, replay_only=True)
        binding = digest(encoded(record))
        prompts = {d["id"]: d["prompt_sha256"] for d in record["documents"]}
        answers: dict[str, Answer] = {}
        skipped = []
        for p in parts:
            if prompts.get(p.id) != digest(p.prompt.encode()):
                skipped.append({"id": p.id, "reason": "prompt_changed"})
                continue
            calls = _Calls(self, root / p.id, binding, None)  # type: ignore[arg-type]
            try:
                reply = calls(p.prompt)
            except CachedTransportError:
                skipped.append({"id": p.id, "reason": "transport_error"})
                continue
            calls.finish()
            outcome = extract.admit(p.text, p.id, p.slots, parse_reply(reply, p.slots), profile)
            answers |= outcome["answers"]
        self.check_inputs()
        return answers, skipped

    def replay_score(self, parts: list[Part], profile: Json, baseline: Path, cache: Path) -> Json:
        answers, skipped = self.replay(parts, profile, baseline, cache)
        gone = {m["id"] for m in skipped}
        slots = [s for p in parts if p.id not in gone for s in p.slots]
        result = score.score(slots, self.labels(slots), answers, targets=False)
        return {"not_replayed": skipped} | result

    def check_measure(self, out: Path) -> None:
        self.frozen(same_code=False)
        path = out / "results.json"
        if path.exists() or path.is_symlink():
            raise ValueError("the measure result already exists")

    def measure_again(
        self, out: Path, transport: Json, client: Client, commits: Json, cache: Path
    ) -> None:
        """Measure the frozen set again with this code: the replay of the baseline replies
        and one new call for each held-out member. The baseline record does not change."""
        self.check_measure(out)
        freeze = self.frozen(same_code=False)
        if any(transport[k] != freeze["transport"][k] for k in ("id", "model", "effort")):
            raise ValueError("the transport differs from the freeze")
        profile = freeze["profile"]
        parts = self.prepare("heldout")
        replayed = self.replay_score(parts, profile, self.directory, cache)
        baseline_raw = _read(self.directory / "results.json", MAX_INPUT)
        baseline = _json(baseline_raw)
        record = self.record("heldout", parts, transport, profile) | commits | {
            "freeze_code_sha256": freeze["code_sha256"],
            "baseline_run_sha256": digest(_read(self.directory / "heldout-run.json")),
        }  # fmt: skip
        self.check_inputs()
        identity = self.cache / "heldout" / "identity.json"
        with suppress(FileExistsError):
            _publish(identity, {"id": uuid.uuid4().hex})
        run = record | {"cache_id": _json(_read(identity))["id"]}
        out.mkdir(exist_ok=True)
        _same_or_publish(out / "heldout-run.json", run)
        replies = self.collect("heldout", parts, run, client)
        admitted = self.admit(parts, replies, profile)
        answers = {k: v for a in admitted for k, v in a["answers"].items()}
        slots = [s for p in parts for s in p.slots]
        results = {
            "format": "release1-measure/1",
            "run": run,
            "baseline": {"results_sha256": digest(baseline_raw), "rates": score.rates(baseline)},
            "replay": replayed,
            "live": score.score(slots, self.labels(slots), answers, targets=False),
        }
        self.check_inputs()
        _publish(out / "results.json", results)
        render(out)


def calibration_gold(parts: list[Part], admitted: list[Json], labels: dict[str, Json]) -> Gold:
    """The package measure takes the number and date labels. The scorer handles the rest."""
    docs, files, gold_labels = {}, {}, {}
    for p, outcome in zip(parts, admitted, strict=True):
        candidates, values = [], {}
        for slot in p.slots:
            key = slot["slot"]
            if key not in outcome["proposals"]:
                continue
            label = labels[key]
            field = slot["field"]
            if slot["kind"] == "number":
                field = extract.number_field(field, unit_code(label["unit"]))
            values[field] = label["value"]
            for c in outcome["proposals"][key]:
                # A proposal in another unit is wrong, even when its magnitude is right.
                values.setdefault(c["field"], None)
                candidates.append(c)
        docs[p.id] = GoldDoc(p.id, p.text, candidates, None, values)
        files[p.id] = {
            "text": digest(p.text.encode()),
            "candidates": digest(encoded(candidates)),
            "judgments": None,
        }
        gold_labels[p.id] = values
    sha = digest(b"groundgate-gold/1:" + encoded({
        "groundgate_gold": 1, "files": files, "labels": gold_labels,
    }))  # fmt: skip
    return Gold(docs, sha)


def render(directory: Path, *, check: bool = False) -> None:
    """Write RESULTS.md from results.json, or refuse a RESULTS.md that differs from it."""
    path = directory / "RESULTS.md"
    results = _json(_read(directory / "results.json"))
    if results.get("format") == "release1-measure/1":
        body = score.measure_markdown(results)
    else:
        body = score.markdown(results)
    if path.exists():
        if _read(path) != body.encode():
            raise ValueError("the existing report differs from results.json")
    elif check:
        raise ValueError("RESULTS.md is missing")
    else:
        atomic_text(path, body)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="step", required=True)
    for name in ("calibrate", "freeze", "heldout", "report", "measure", "replay"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--set", type=Path, default=HERE, help="the set folder")
        if name in ("measure", "replay"):
            cmd.add_argument(
                "--baseline-cache", type=Path, required=True,
                help="the cache of the held-out run of the set",
            )  # fmt: skip
        if name == "measure":
            cmd.add_argument("--out", type=Path, required=True, help="the measure folder")
        if name == "report":
            cmd.add_argument(
                "--check",
                action="store_true",
                help="refuse a missing report; pass when results.json is missing",
            )
            continue
        cmd.add_argument("--sources", type=Path, required=True)
        if name == "replay":
            continue
        cmd.add_argument("--cache", type=Path, required=True)
        if name == "freeze":
            cmd.add_argument("--date", type=normal_date, default=datetime.date.today().isoformat())
        else:
            cmd.add_argument("--model", required=True)
            cmd.add_argument("--effort", required=True, choices=judge.EFFORTS)
        if name in ("heldout", "measure"):
            cmd.add_argument("--rc-commit", required=True, help="the release candidate commit")
    args = parser.parse_args()
    try:
        if args.step == "report":
            if args.check and not (args.set / "results.json").exists():
                print("No results.json yet: nothing to check.")
                return
            render(args.set, check=args.check)
            return
        if args.step == "replay":
            bench = Benchmark(args.set, args.sources, args.baseline_cache)
            profile = bench.frozen(same_code=False)["profile"]
            parts = bench.prepare("heldout")
            result = bench.replay_score(parts, profile, args.set, args.baseline_cache)
            print(json.dumps({"not_replayed": result["not_replayed"]} | {
                key: result["total"][key] for _, key, _ in score.MEASURES
            }, indent=1))  # fmt: skip
            return
        bench = Benchmark(args.set, args.sources, args.cache)
        if args.step == "freeze":
            if args.date is None:
                parser.error("--date must be a real YYYY-MM-DD date")
            bench.freeze(args.date)
            print("Wrote the freeze to manifest.json.")
            return
        commits = {}
        if args.step == "heldout":
            bench.check_heldout()
            commits = commit_record(args.rc_commit)
        elif args.step == "measure":
            bench.check_measure(args.out)
            folder = args.out.resolve().relative_to(ROOT).as_posix()
            commits = commit_record(
                args.rc_commit, {f"{folder}/{name}" for name in MEASURE_OUTPUTS}
            )
        bench.cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="cli-", dir=bench.cache) as directory:
            client = Codex(args.model, args.effort, workdir=directory)
            transport = {
                "id": "codex-cli-exec",
                "model": args.model,
                "effort": args.effort,
                "version": client.version(),
            }
            if args.step == "calibrate":
                bench.calibrate(transport, client.call)
                print("Cached the calibration replies.")
            elif args.step == "measure":
                bench.measure_again(args.out, transport, client.call, commits, args.baseline_cache)
                print("Wrote the measure results.json and RESULTS.md.")
            else:
                bench.heldout(transport, client.call, commits)
                print("Wrote results.json and RESULTS.md.")
    except (ValueError, RuntimeError, OSError, PacketError, judge.JudgeError,
            subprocess.SubprocessError) as exc:  # fmt: skip
        parser.exit(1, f"release1 run: {exc}\n")


if __name__ == "__main__":
    main()
