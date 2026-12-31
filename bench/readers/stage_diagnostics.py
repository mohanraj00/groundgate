"""Bounded, content-free diagnostics of the reader bench stages (#980)."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import resource
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from typing import Any, TypeVar

import goldset
import reader_bench
import reader_metrics as metrics

import groundgate as gg

Json = dict[str, Any]
T = TypeVar("T")
CASES = Path(__file__).with_name("stage_diagnostics_cases.json")
STAGES = ("read", "extraction", "admission", "verification", "review")
# No caller-defined message, error, value, source region or receipt goes in an event.
REASONS = {
    "ok",
    "missing_input",
    "not_reached",
    "partial_read",
    "uncertain_read",
    "read_refused",
    "time_limit",
    "memory_limit",
    "response_limit",
    "stage_failed",
    "verification_failed",
    "review_required",
    "rejected_value",
}
TERMINAL = {"ok", "partial", "review", "refused", "stopped", "failed", "missing"}
QUALITY_KEYS = (
    "gold",
    "right_read",
    "silent_wrong_read",
    "uncertain_read",
    "missing_read",
    "right_admitted",
    "wrong_admitted",
    "right_missed",
    "proposed",
    "rejected",
    "review",
    "verified",
)
PASSING = ("complete", "completed_with_stops", "observed_stops")
VERSION = re.compile(r"[A-Za-z0-9._+-]{1,120}( at [0-9a-f]{40})?")
EXPECTED_TERMINALS = {
    "valid": "complete",
    "wrong_mapping": "complete",
    "missing_page": "complete",
    "slow": "stopped",
}


@dataclass(frozen=True)
class Event:
    stage: str
    reason: str
    terminal: str
    duration_s: float | None
    duration_bucket: str


def event(stage: str, reason: str, terminal: str, seconds: float | None = None) -> Event:
    if stage not in STAGES or reason not in REASONS or terminal not in TERMINAL:
        raise ValueError("unknown diagnostic code")
    if seconds is not None and not 0 <= seconds < float("inf"):
        raise ValueError("invalid diagnostic duration")
    bucket = "not_measured"
    if seconds is not None:
        bucket = next(
            (
                name
                for upper, name in (
                    (0.001, "lt_1ms"),
                    (0.01, "1_to_10ms"),
                    (0.1, "10_to_100ms"),
                    (1, "100ms_to_1s"),
                    (10, "1_to_10s"),
                    (60, "10_to_60s"),
                )
                if seconds < upper
            ),
            "gte_60s",
        )
    return Event(stage, reason, terminal, seconds, bucket)


class Observer:
    """An optional observer sees only a frozen event. Its failure cannot become a gate outcome."""

    def __init__(self, callback: Callable[[Event], None] | None = None) -> None:
        self.callback = callback
        self.events: dict[str, Event] = {}
        self.failures = 0

    def emit(self, found: Event) -> None:
        found = event(found.stage, found.reason, found.terminal, found.duration_s)
        self.events[found.stage] = found
        if self.callback is not None:
            try:
                self.callback(found)
            except Exception:
                self.failures += 1

    def call(
        self, stage: str, work: Callable[[], T], classify: Callable[[T], tuple[str, str]]
    ) -> T:
        started = time.perf_counter()
        try:
            result = work()
            elapsed = time.perf_counter() - started
            reason, terminal = classify(result)
            found = event(stage, reason, terminal, elapsed)
        except Exception:
            self.emit(event(stage, "stage_failed", "failed", time.perf_counter() - started))
            raise
        self.emit(found)
        return result

    def record(self) -> list[Json]:
        return [
            asdict(self.events.get(stage, event(stage, "not_reached", "missing")))
            for stage in STAGES
        ]


def classify_read(raw: Json) -> tuple[str, str]:
    if "refused" in raw:
        limit = raw.get("limit")
        if limit in ("time", "memory", "response"):
            return f"{limit}_limit", "stopped"
        return "read_refused", "refused"
    if (raw.get("completeness") or {}).get("status") != "complete":
        return "partial_read", "partial"
    if raw.get("doubt"):
        return "uncertain_read", "review"
    return "ok", "ok"


def _ok(_: Any) -> tuple[str, str]:
    return "ok", "ok"


def _admission(receipt: gg.Receipt) -> tuple[str, str]:
    if any(d.outcome == "needs_verification" for d in receipt.decisions):
        return "review_required", "review"
    if any(d.outcome == "rejected" for d in receipt.decisions):
        return "rejected_value", "partial"
    return "ok", "ok"


def _verify(result: gg.Verification) -> tuple[str, str]:
    return ("ok", "ok") if result.ok else ("verification_failed", "failed")


def _review(receipt: gg.Receipt) -> int:
    # This is review routing, not the duration of a person's review.
    return sum(d.outcome == "needs_verification" for d in receipt.decisions)


def classify_case(doc: Json, read: Callable[[], Json], observer: Observer) -> Json:
    """Measure the reading, the place proposals, admission, verification and review routing."""
    count = Counter(
        {
            "gold": len(doc["values"]),
            "right_read": 0,
            "silent_wrong_read": 0,
            "uncertain_read": 0,
            "missing_read": 0,
            "right_admitted": 0,
            "wrong_admitted": 0,
            "right_missed": len(doc["values"]),
            "proposed": 0,
            "rejected": 0,
            "review": 0,
            "verified": 0,
        }
    )
    peak = None
    raw = observer.call("read", read, classify_read)
    measured_peak = raw.get("peak_bytes")
    peak = measured_peak if type(measured_peak) is int and measured_peak >= 0 else None
    identity = raw.get("reader")
    version = None
    if (
        isinstance(identity, dict)
        and identity.get("name")
        in (
            "groundgate.read",
            "groundgate.read+tesseract",
            "groundgate.adapters.docling",
            "groundgate.adapters.docling+tesseract",
        )
        and isinstance(identity.get("version"), str)
        and re.fullmatch(r"[A-Za-z0-9._+-]{1,120}", identity["version"])
    ):
        version = {"name": identity["name"], "version": identity["version"]}
    reading = metrics.Reading(raw)
    if reading.refused is None:
        reading_counts = metrics.reading_metrics(doc, reading)["counts"]
        count.update(
            {
                "right_read": reading_counts.get("R1_reach", [0, 0])[0],
                "silent_wrong_read": reading_counts.get("R2_silent_error", [0, 0])[0],
                "uncertain_read": reading_counts.get("doubted", [0, 0])[0],
                "missing_read": reading_counts.get("missing", [0, 0])[0],
            }
        )
        schema, candidates, right = observer.call(
            "extraction",
            lambda: metrics.candidates("place", doc, reading),
            _ok,
        )
        count["proposed"] = len(candidates)
        inputs = {"doubt": raw["doubt"], "completeness": raw["completeness"]}
        receipt = observer.call(
            "admission", lambda: gg.admit(raw["text"], schema, candidates, **inputs), _admission
        )
        for d in receipt.decisions:
            if d.outcome == "admitted":
                expected = right.get((d.field, d.key))
                good = expected is not None and metrics._equal(d.value, expected, True)
                count["right_admitted" if good else "wrong_admitted"] += 1
            elif d.outcome == "rejected":
                count["rejected"] += 1
        count["right_missed"] -= count["right_admitted"]
        check = observer.call(
            "verification",
            lambda: gg.verify(receipt.to_dict(), raw["text"], schema, candidates, **inputs),
            _verify,
        )
        count["verified"] = int(check.ok)
        count["review"] = observer.call(
            "review",
            lambda: _review(receipt),
            lambda n: ("review_required", "review") if n else _ok(n),
        )
    else:
        count["missing_read"] = count["gold"]
    return {
        "quality": dict(count),
        "peak_read_bytes": peak,
        "reader_version": version,
        "stages": observer.record(),
        "observer_failures": observer.failures,
    }


def summary(cases: list[Json]) -> Json:
    stage_rows = {}
    quality: Counter[str] = Counter()
    for case in cases:
        quality.update(case.get("quality", {}))
    for stage in STAGES:
        events = [e for c in cases for e in c["stages"] if e["stage"] == stage]
        durations = [e["duration_s"] for e in events if e["duration_s"] is not None]
        stage_rows[stage] = {
            "planned": len(events),
            "measured": len(durations),
            "terminal_counts": dict(Counter(e["terminal"] for e in events)),
            "reason_counts": dict(Counter(e["reason"] for e in events)),
            "p50_s": metrics.percentile(durations, 0.5),
            "p95_s": metrics.percentile(durations, 0.95),
        }
    peaks = [c["peak_read_bytes"] for c in cases if c.get("peak_read_bytes") is not None]
    return {
        "quality": dict(quality),
        "stages": stage_rows,
        "peak_read_bytes": max(peaks, default=None),
    }


def _write(path: Path, record: Json) -> None:
    temporary = path.with_suffix(".pending.json")
    temporary.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    temporary.replace(path)


def run(path: Path, reader: str, callback: Callable[[Event], None] | None = None) -> Json:
    """Use the frozen gold from #875, key every input before reading any, then checkpoint."""
    if path.exists():
        raise FileExistsError("choose a new diagnostics run path")
    manifest_raw = CASES.read_bytes()
    manifest = json.loads(manifest_raw)
    planned = [
        {
            "case": case["id"],
            "input_sha256": None,
            "reader_version": None,
            "quality": {"gold": case["values"], "right_missed": case["values"]},
            "stages": Observer().record(),
            "status": "missing",
        }
        for case in manifest["cases"]
    ]
    found = {
        "format": "reader-stage-results@1",
        "manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
        "reader": reader,
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "groundgate": gg.__version__,
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=CASES.parent, text=True
        ).strip(),
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "packages": reader_bench._packages(),
        },
        "status": "incomplete",
        "cases": planned,
    }
    _write(path, found)
    packets = []
    for case, row in zip(manifest["cases"], planned, strict=True):
        try:
            gold = goldset.load(case["set"])
            if goldset.digest(gold) != case["gold_sha256"]:
                raise ValueError("diagnostic gold pin changed")
            doc = next(d for d in gold["documents"] if d["id"] == case["document"])
            if len(doc["values"]) != case["values"]:
                raise ValueError("diagnostic gold denominator changed")
            data = goldset.source(doc)
        except (Exception, SystemExit):
            observer = Observer(callback)
            observer.emit(event("read", "missing_input", "missing"))
            row.update(stages=observer.record(), observer_failures=observer.failures)
            _write(path, found)
            continue
        row["input_sha256"] = hashlib.sha256(data).hexdigest()
        packets.append((case, doc, data, row))
    _write(path, found)  # all available input keys are fixed before any reader starts
    for case, doc, data, row in packets:
        observer = Observer(callback)
        old_timeout = reader_bench.TIMEOUT
        row["status"] = "started"
        _write(path, found)
        try:
            if case["id"] == "slow":
                # A declared short budget on the actual reader process, not a natural speed claim.
                reader_bench.TIMEOUT = 0.001
            row.update(classify_case(doc, partial(reader_bench.read, reader, doc, data), observer))
        except Exception:
            if not any(e.terminal == "failed" for e in observer.events.values()):
                stage = next((stage for stage in STAGES if stage not in observer.events), "review")
                observer.emit(event(stage, "stage_failed", "failed"))
            row.update(
                stages=observer.record(), observer_failures=observer.failures, status="failed"
            )
        else:
            read_result = observer.events["read"].terminal
            if read_result in ("stopped", "refused"):
                row["status"] = read_result
            elif any(e.terminal in ("missing", "failed") for e in observer.events.values()) or len(
                observer.events
            ) != len(STAGES):
                row["status"] = "failed"
            else:
                row["status"] = "complete"
        finally:
            reader_bench.TIMEOUT = old_timeout
        found["summary"] = summary(planned)
        _write(path, found)
    found["summary"] = summary(planned)
    found["status"] = (
        "completed_with_stops"
        if all(row["status"] == EXPECTED_TERMINALS[row["case"]] for row in planned)
        else "failed_or_incomplete"
    )
    found["peak_process_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )
    _write(path, found)
    return found


def _validated_summary(record: Json) -> Json:
    """Rebuild the comparison from bounded fields rather than trusting a supplied summary."""
    manifest_raw = CASES.read_bytes()
    expected = json.loads(manifest_raw)["cases"]
    if record["manifest_sha256"] != hashlib.sha256(manifest_raw).hexdigest():
        raise ValueError("diagnostic manifest differs")
    safe = []
    for case, row in zip(expected, record["cases"], strict=True):
        if row["case"] != case["id"] or row["status"] != EXPECTED_TERMINALS[case["id"]]:
            raise ValueError("diagnostic case is incomplete")
        if not isinstance(row["input_sha256"], str) or not re.fullmatch(
            r"[0-9a-f]{64}", row["input_sha256"]
        ):
            raise ValueError("diagnostic input pin is missing")
        quality = {key: row["quality"][key] for key in QUALITY_KEYS}
        if quality["gold"] != case["values"] or any(
            type(n) is not int or not 0 <= n <= quality["gold"] for n in quality.values()
        ):
            raise ValueError("invalid quality counts")
        if quality["right_admitted"] + quality["right_missed"] != quality["gold"]:
            raise ValueError("invalid gold accounting")
        events = [
            event(e["stage"], e["reason"], e["terminal"], e["duration_s"]) for e in row["stages"]
        ]
        if tuple(e.stage for e in events) != STAGES:
            raise ValueError("diagnostic stages differ")
        if case["id"] == "slow":
            if (
                events[0].terminal != "stopped"
                or events[0].duration_s is None
                or any(e.terminal != "missing" or e.duration_s is not None for e in events[1:])
            ):
                raise ValueError("stopped work is unaccounted for")
        elif any(
            e.terminal in ("missing", "failed", "refused", "stopped") or e.duration_s is None
            for e in events
        ):
            raise ValueError("diagnostic stage is incomplete")
        peak = row.get("peak_read_bytes")
        if peak is not None and (type(peak) is not int or peak < 0):
            raise ValueError("invalid peak memory")
        safe.append(
            {"quality": quality, "stages": [asdict(e) for e in events], "peak_read_bytes": peak}
        )
    result = summary(safe)
    peak = record["peak_process_bytes"]
    if type(peak) is not int or peak < 0:
        raise ValueError("invalid peak memory")
    result["peak_process_bytes"] = peak
    return result


def _host(record: Json, changed: str | None) -> Json:
    """The host of a run, without the version of the package that the comparison is about."""
    host = dict(record["host"])
    if changed is not None:
        host["packages"] = {k: v for k, v in host["packages"].items() if k != changed}
    return host


def compare(base: Json | None, candidate: Json | None, changed: str | None = None) -> Json:
    """A missing or unlike observation cannot become a passing scheduled comparison. ``changed``
    names the one package whose version can be different, and the result then has both versions."""
    if base is None or candidate is None:
        return {"status": "missing"}
    try:
        if any(r["status"] not in ("complete", "completed_with_stops") for r in (base, candidate)):
            return {"status": "failed_or_incomplete"}
        keys = ("manifest_sha256", "reader", "groundgate", "commit", "code_sha256")
        if (
            any(base[k] != candidate[k] for k in keys)
            or _host(base, changed) != _host(candidate, changed)
            or [(r["case"], r["input_sha256"], r["reader_version"]) for r in base["cases"]]
            != [(r["case"], r["input_sha256"], r["reader_version"]) for r in candidate["cases"]]
        ):
            return {"status": "incompatible"}
        found = {
            "status": "observed_stops"
            if "completed_with_stops" in (base["status"], candidate["status"])
            else "complete",
            "baseline": _validated_summary(base),
            "candidate": _validated_summary(candidate),
        }
        if changed is not None:
            versions = [r["host"]["packages"].get(changed) for r in (base, candidate)]
            if not all(isinstance(v, str) and VERSION.fullmatch(v) for v in versions):
                return {"status": "incompatible"}
            found["package"] = {"name": changed, "baseline": versions[0], "candidate": versions[1]}
        # A sum can hide a change of one case that another case has in the other direction.
        found["changed_cases"] = [
            old["case"]
            for old, new in zip(base["cases"], candidate["cases"], strict=True)
            if any(old["quality"][k] != new["quality"][k] for k in QUALITY_KEYS)
        ]
        if found["changed_cases"]:
            found["status"] = "quality_changed"
        return found
    except (AttributeError, KeyError, TypeError, ValueError):
        return {"status": "failed_or_incomplete"}


def _failed_observer(_: Event) -> None:
    raise RuntimeError("FORBIDDEN_SYNTHETIC_OBSERVER_MARKER")


def load_record(path: Path) -> Json | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {"status": "failed_or_incomplete"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    execute = modes.add_parser("run")
    execute.add_argument("out", type=Path)
    execute.add_argument("--reader", choices=list(reader_bench.READERS), default="pdf")
    execute.add_argument("--fail-observer", action="store_true")
    comparison = modes.add_parser("compare")
    comparison.add_argument("baseline", type=Path)
    comparison.add_argument("candidate", type=Path)
    comparison.add_argument("--changed-package", help="the one package with another version")
    args = parser.parse_args()
    if args.mode == "run":
        found = run(args.out, args.reader, _failed_observer if args.fail_observer else None)
    else:
        found = compare(
            load_record(args.baseline), load_record(args.candidate), args.changed_package
        )
    print(json.dumps(found, indent=1))
    raise SystemExit(found["status"] not in PASSING)


if __name__ == "__main__":
    main()
