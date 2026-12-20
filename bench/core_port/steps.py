"""Measure the CPU time of each groundgate step, by document size (#503).

The script reads each PDF of one split of a requested set, replays the recorded runner calls and
renders the report. It makes no model call: a missing call or a changed prompt stops the script.

    PYTHONPATH=bench uv run python bench/core_port/steps.py SOURCES CONFIG CALLS --json OUT
    PYTHONPATH=bench uv run python bench/core_port/steps.py SOURCES CONFIG CALLS --profile OUT

CALLS is the folder of the split in the call cache (``<binding>/runner/development``). With
``--profile`` the script runs the same work under cProfile and writes the top functions of each
step. The profiler slows small functions more than large ones, so the profile gives an order and
``--json`` gives the times.
"""

from __future__ import annotations

import argparse
import cProfile
import json
import os
import platform
import pstats
import resource
import time
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from requested.run_set import (
    FrozenSet,
    _json,
    _prompts,
    _read,
    _settings,
    _terms,
    digest,
    source_code_digest,
)

import groundgate as gg
import groundgate.extract.runner as runner_module
from groundgate.canonical import SPEC_VERSION
from groundgate.extract import RunPolicy, extract
from groundgate.read.document import Document, read_document
from groundgate.report import render

try:
    from groundgate.read.document import _read_document_here as read_here
except ImportError:  # before 1.0.0 the reader had no child process

    def read_here(path: Path, pages: None, *, ocr: bool, data: bytes) -> Any:  # type: ignore[misc]
        return read_document(path, pages, ocr=ocr, data=data)


Json = dict[str, Any]
STEPS = ("read", "structure", "admit", "search", "verify", "report")
TOP = 12


class Clock:
    """CPU time of the outermost step. A step inside another step belongs to the outer one."""

    def __init__(self, profile: bool) -> None:
        self.cpu: dict[str, float] = defaultdict(float)
        self.count: dict[str, int] = defaultdict(int)
        self.inside = False
        self.profiles = {s: cProfile.Profile() for s in STEPS} if profile else {}

    def wrap(self, step: str, function: Callable[..., Any]) -> Callable[..., Any]:
        def timed(*args: Any, **kwargs: Any) -> Any:
            if self.inside:
                return function(*args, **kwargs)
            self.inside = True
            profile = self.profiles.get(step)
            start = time.process_time()
            if profile:
                profile.enable()
            try:
                return function(*args, **kwargs)
            finally:
                if profile:
                    profile.disable()
                self.cpu[step] += time.process_time() - start
                self.count[step] += 1
                self.inside = False

        return timed


class Recorded:
    """The recorded replies of one document, in order."""

    def __init__(self, folder: Path, loose: bool) -> None:
        self.folder = folder
        self.loose = loose
        self.count = self.changed = 0

    def __call__(self, prompt: str) -> str:
        self.count += 1
        path = self.folder / f"{self.count:04}.json"
        if not path.is_file():
            raise SystemExit(f"no recorded call {path.name}; this script makes no model call")
        entry = _json(_read(path))
        if entry.get("prompt_sha256") != digest(prompt.encode()):
            self.changed += 1
            if self.loose:
                return cast(str, entry["reply"])
            raise SystemExit(f"the prompt differs from its record: {self.folder.parent.name}")
        if entry.get("status") != "ok":
            raise RuntimeError(entry.get("status"))
        return cast(str, entry["reply"])


def live(folder: Path) -> Json:
    """The live wall time and model time, from the modification times of the cache files."""
    calls = sorted(p for p in (folder / "calls").glob("*.json") if ".pending." not in p.name)
    pending = [p.with_name(p.name.replace(".json", ".pending.json")) for p in calls]
    model = sum(p.stat().st_mtime - q.stat().st_mtime for p, q in zip(calls, pending, strict=True))
    wall = (folder / "result.json").stat().st_mtime - pending[0].stat().st_mtime
    return {"calls": len(calls), "wall_s": wall, "model_s": model}


def _decisions(receipt: Json) -> Json:
    """The decisions by candidate id. The order in a receipt depends on the spec version, because
    the sort key is a digest whose prefix holds it."""
    members = "outcome", "codes", "missing", "value", "unit", "evidence", "parts"
    return {d["candidate_id"]: {m: d.get(m) for m in members} for d in receipt["decisions"]}


def children() -> float:
    use = resource.getrusage(resource.RUSAGE_CHILDREN)
    return use.ru_utime + use.ru_stime


def tops(profile: cProfile.Profile) -> Json:
    stats = cast(Any, pstats.Stats(profile))
    total = stats.total_tt
    rows = [
        {
            "function": f"{Path(name).name}:{line}:{function}" if line else function,
            "calls": calls,
            "own_share": own / total,
            "cumulative_share": cumulative / total,
        }
        for (name, line, function), (_, calls, own, cumulative, _) in stats.stats.items()
    ]
    return {
        "profiled_s": total,
        "own": sorted(rows, key=lambda r: -r["own_share"])[:TOP],
        "cumulative": sorted(rows, key=lambda r: -r["cumulative_share"])[: 2 * TOP],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("sources", type=Path, help="the folder of the PDFs and the reader texts")
    ap.add_argument("config", type=Path, help="the run configuration")
    ap.add_argument("calls", type=Path, help="the split folder of the call cache")
    ap.add_argument("--set", type=Path, default=Path("bench/requested4"))
    ap.add_argument("--split", default="development")
    ap.add_argument(
        "--documents",
        type=Path,
        help="the document@1 files of the run. They are written here, or read with --loose",
    )
    ap.add_argument(
        "--loose",
        action="store_true",
        help="give the recorded replies in order to a later version, whose prompts differ",
    )
    ap.add_argument(
        "--skip-read", action="store_true", help="do not read the PDFs (only with --loose)"
    )
    ap.add_argument("--only", help="only the documents whose id starts with this text")
    ap.add_argument("--json", type=Path, help="measure, and write the times here")
    ap.add_argument("--profile", type=Path, help="profile, and write the top functions here")
    a = ap.parse_args()
    if (a.json is None) == (a.profile is None):
        ap.error("give --json or --profile")
    if a.skip_read and not a.loose:
        ap.error("--skip-read needs --loose")

    raw = _read(a.set / "manifest.json")
    manifest = _json(raw)
    config = _json(_read(a.config))
    settings = _settings(config["run_policy"])
    policy = gg.Policy.from_dict(config["policy"]).to_dict()
    terms = {}
    if "terms_sha256" in config:
        path = next(
            p for p in a.set.glob("terms*.json") if digest(_read(p)) == config["terms_sha256"]
        )
        terms = _terms(_read(path), manifest)
    frozen = cast(FrozenSet, SimpleNamespace(manifest=manifest, settings=settings, terms=terms))

    clock = Clock(a.profile is not None)
    runner_module.admit = clock.wrap("admit", runner_module.admit)  # type: ignore[assignment]
    engine = cast(Any, runner_module._Engine)
    engine.search = clock.wrap("search", engine.search)
    engine.structure = clock.wrap("structure", engine.structure)
    timed_read = clock.wrap("read", read_here)
    verify = clock.wrap("verify", gg.verify)
    report = clock.wrap("report", render)

    rows = []
    load = [os.getloadavg()[0]]
    started = time.perf_counter()
    for doc in sorted(manifest["documents"], key=lambda d: d["id"]):
        ident = doc["id"]
        if doc["split"] != a.split or (a.only and not ident.startswith(a.only)):
            continue
        pdf = a.sources / f"{ident}.pdf"
        data = _read(pdf)
        if digest(data) != doc["source_sha256"]:
            raise SystemExit("source digest differs: " + ident)
        before = dict(clock.cpu)
        read_bytes, bounded_wall, bounded_cpu = None, None, None
        if not a.skip_read:
            start_wall, start_cpu = time.perf_counter(), children()
            bounded = None if a.profile else read_document(pdf, data=data)[1]
            bounded_wall, bounded_cpu = time.perf_counter() - start_wall, children() - start_cpu
            extracted, document = timed_read(pdf, None, ocr=False, data=data)
            if bounded and document.to_dict() != bounded.to_dict():
                raise SystemExit("the two reads differ: " + ident)
            read_bytes = len(document.text.encode())
        layout = None
        if a.loose:
            saved = json.loads(_read(a.documents / f"{ident}.json", 1 << 30))
            frozen_text = _read(a.sources / f"{ident}.txt").decode("utf-8")
            document = Document.from_dict(saved, frozen_text)
            # The exact replay read this document from the same PDF bytes, so it may give tables.
            document._verified_reading = document._reading_identity()
        else:
            layout = extracted.layout
            if a.documents:
                a.documents.mkdir(parents=True, exist_ok=True)
                (a.documents / f"{ident}.json").write_text(json.dumps(document.to_dict()))
        text = document.text
        if digest(text.encode()) != doc["text_sha256"]:
            raise SystemExit("reader text digest differs: " + ident)
        schema = FrozenSet.schema(frozen, doc)
        client = Recorded(a.calls / ident / "calls", a.loose)
        counted = dict(clock.count)
        start_run = time.process_time()
        result = extract(
            document,
            schema,
            client=client,
            model_id=config["model_id"],
            policy=policy,
            run_policy=RunPolicy(**settings),
            document_id=ident,
            document_source=doc["source"],
        )
        run_cpu = time.process_time() - start_run
        receipt = result.receipt.to_dict()
        check = verify(
            receipt, text, schema, result.candidates, policy, document_source=doc["source"]
        )
        if not check.ok:
            raise SystemExit(f"the receipt does not verify: {ident} {check.problems[:3]}")
        html = report(
            receipt,
            text,
            result.candidates,
            schema=schema,
            policy=policy,
            layout=layout,
            document_source=doc["source"],
        )
        recorded = _json(_read(a.calls / ident / "result.json"))
        if not a.loose and _prompts(recorded) != _prompts({"record": result.record}):
            raise SystemExit("the replay calls differ from the record: " + ident)
        same = _decisions(recorded["receipt"]) == _decisions(receipt)
        before_after = {s: clock.cpu[s] - before.get(s, 0.0) for s in STEPS}
        rows.append(
            {
                "id": ident,
                "kind": doc["kind"],
                "pdf_bytes": len(data),
                "text_bytes": len(text.encode()),
                "candidates": len(result.candidates),
                "admit_calls": clock.count["admit"] - counted.get("admit", 0),
                "model_calls": client.count,
                "changed_prompts": client.changed,
                "same_decisions": same,
                "receipt_sha256": receipt["receipt_sha256"],
                "read_text_bytes": read_bytes,
                "report_bytes": len(html.encode()),
                "bounded_read_wall_s": bounded_wall,
                "bounded_read_cpu_s": bounded_cpu,
                "runner_cpu_s": run_cpu,
                "steps_cpu_s": before_after,
                "live": live(a.calls / ident),
            }
        )
        print(ident, len(text), {k: round(v, 2) for k, v in before_after.items()}, flush=True)

    load.append(os.getloadavg()[0])
    head = {
        "load_before_and_after": load,
        "elapsed_s": time.perf_counter() - started,
        "processors": os.cpu_count(),
        "groundgate": gg.__version__,
        "spec": SPEC_VERSION,
        "code_sha256": source_code_digest(),
        "python": platform.python_version(),
        "unicode": unicodedata.unidata_version,
        "machine": platform.machine(),
        "set": a.set.name,
        "split": a.split,
        "configuration_sha256": digest(_read(a.config)),
        "recorded_source_commit": config["source_commit"],
    }
    if a.profile:
        body = head | {"steps": {s: tops(p) for s, p in clock.profiles.items() if p.getstats()}}
        a.profile.write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    else:
        body = head | {"documents": rows}
        a.json.write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
