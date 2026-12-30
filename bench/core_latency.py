"""Measure one admit and verify at a time on frozen synthetic price lists (#713)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import resource
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from core_time import Clock, call_summary

import groundgate as gg

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "core_latency" / "manifest.json"
Json = dict[str, Any]


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def packet(case: Json, prices: list[int]) -> tuple[str, Json, list[Json], Json]:
    """The source and its expected decisions are defined by the generator, before admission."""
    lines, candidates, fields, expected = [], [], {}, {}
    for i in range(case["pairs"]):
        cents = prices[i % len(prices)] + 10_000 * (i // len(prices))
        value = f"{cents // 100}.{cents % 100:02}"
        quote = f"${value}"
        field = f"price_{i}"
        fields[field] = {"type": "number", "unit": "USD"}
        lines.append(f"Item {i + 1} price: {quote}.\n")
        for tag, proposed, outcome in (
            ("right", value, "admitted"),
            ("wrong", str(cents + 1_000_000), "rejected"),
        ):
            ident = f"{tag}_{i}"
            candidates.append(
                {
                    "id": ident,
                    "field": field,
                    "value": proposed,
                    "unit": "USD",
                    "evidence": [{"text": quote}],
                }
            )
            expected[ident] = outcome
    text = "".join(lines)
    # Padding has no digits and has fixed line breaks. The last part is cut to the exact size.
    filler = "This is a synthetic price list. The remaining text describes the items.\n"
    remaining = case["text_bytes"] - len(text)
    text += (filler * (remaining // len(filler) + 1))[:remaining]
    assert len(text.encode()) == case["text_bytes"]
    return text, {"fields": fields}, candidates, expected


def workload() -> tuple[Json, list[tuple[str, Json, list[Json], Json]]]:
    manifest: Json = json.loads(MANIFEST.read_text())
    source = json.loads((HERE.parent / manifest["source"]).read_text())
    if source["gold_sha256"] != manifest["source_gold_sha256"]:
        raise ValueError("the reader gold pin changed")
    packets = [packet(case, manifest["prices_cents"]) for case in manifest["cases"]]
    if [digest(p) for p in packets] != [case["packet_sha256"] for case in manifest["cases"]]:
        raise ValueError("the frozen synthetic packet changed")
    for case, (_, _, _, expected) in zip(manifest["cases"], packets, strict=True):
        if Counter(expected.values()) != {k: case[k] for k in ("admitted", "rejected")}:
            raise ValueError("the frozen outcome counts changed")
    return manifest, packets


def _save(path: Path, result: Json) -> None:
    temporary = path.with_suffix(".pending.json")
    temporary.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    temporary.replace(path)


def run(out: Path, *, other_load: bool = False, repeats: int | None = None) -> Json:
    manifest, packets = workload()
    n = manifest["repeats"] if repeats is None else repeats
    if not 1 <= n <= manifest["repeats"]:
        raise ValueError("repeats outside the frozen sample count")
    clock = Clock()
    admit, verify = clock.wrap("admit", gg.admit), clock.wrap("verify", gg.verify)
    rows = []
    for case, (_, _, candidates, _) in zip(manifest["cases"], packets, strict=True):
        for repeat in range(n):
            rows.append(
                [
                    {
                        "part": part,
                        "text_bytes": case["text_bytes"],
                        "candidates": len(candidates),
                        "repeat": repeat + 1,
                        "status": "missing",
                    }
                    for part in ("admit", "verify")
                ]
            )
    result = {
        "format": "core-latency-results@1",
        "manifest_sha256": digest(manifest),
        "groundgate": gg.__version__,
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, cwd=HERE
        ).strip(),
        "code_sha256": {
            name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            for name in ("core_latency.py", "core_time.py")
        },
        "host": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "logical_cpus": os.cpu_count(),
            "ci": bool(os.environ.get("GITHUB_ACTIONS")),
        },
        "other_load": other_load,
        "repeats": n,
        "calls": [call for pair in rows for call in pair],
        "summary": [],
        "status": "incomplete",
    }
    if out.exists():
        raise FileExistsError("choose a new path to retain the earlier run")

    def save() -> None:
        result["summary"] = call_summary(result["calls"])
        unit = 1 if sys.platform == "darwin" else 1024
        result["peak_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit
        _save(out, result)

    save()
    for index, (text, schema, candidates, expected) in enumerate(packets):
        for admission, verification in rows[index * n : (index + 1) * n]:
            admission["status"] = "started"
            save()
            try:
                receipt = admit(text, schema, candidates)
            except KeyboardInterrupt:
                admission.update(clock.calls[-1])
                admission["status"] = result["status"] = "aborted"
                save()
                raise
            except Exception:
                admission.update(clock.calls[-1])
                save()
                continue
            admission.update(clock.calls[-1])
            actual = {d.candidate_id: d.outcome for d in receipt.decisions}
            right = {
                c["id"]: (c["field"], c["value"].rstrip("0").rstrip("."), c["unit"])
                for c in candidates
                if expected[c["id"]] == "admitted"
            }
            admitted = {
                d.candidate_id: (d.field, d.value, d.unit)
                for d in receipt.decisions
                if d.outcome == "admitted"
            }
            admission["correct_admitted"] = sum(right.get(k) == v for k, v in admitted.items())
            admission["wrong_admitted"] = len(admitted) - admission["correct_admitted"]
            admission["rejected"] = sum(d.outcome == "rejected" for d in receipt.decisions)
            if actual != expected or len(receipt.decisions) != len(expected) or admitted != right:
                admission["status"] = "wrong_decision"
            verification["status"] = "started"
            save()
            try:
                check = verify(receipt.to_dict(), text, schema, candidates)
            except KeyboardInterrupt:
                verification.update(clock.calls[-1])
                verification["status"] = result["status"] = "aborted"
                save()
                raise
            except Exception:
                verification.update(clock.calls[-1])
                save()
                continue
            verification.update(clock.calls[-1])
            if not check.ok:
                verification["status"] = "verification_failed"
            save()
    result["status"] = "complete" if all(c["status"] == "ok" for c in result["calls"]) else "failed"
    save()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--other-load", action="store_true")
    parser.add_argument("--repeats", type=int, help="bounded development sample")
    args = parser.parse_args()
    found = run(args.out, other_load=args.other_load, repeats=args.repeats)
    print(json.dumps(found["summary"], indent=1))
    raise SystemExit(found["status"] != "complete")


if __name__ == "__main__":
    main()
