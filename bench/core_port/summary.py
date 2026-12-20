"""Build results.json and RESULTS.md of #503 from the raw runs.

    uv run python bench/core_port/summary.py RUNS

RUNS is the folder of the raw runs (local work storage, not in the repository). Each time in the
output is the median of the passes of one version. Each version has the same number of passes.
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path
from typing import Any

Json = dict[str, Any]
HERE = Path(__file__).parent
STEPS = ("read", "structure", "admit", "search", "verify", "report")
GROUPS = (
    ("under 64 KB", 0, 1 << 16),
    ("64 to 256 KB", 1 << 16, 1 << 18),
    ("256 KB to 1 MB", 1 << 18, 1 << 20),
    ("over 1 MB", 1 << 20, 1 << 40),
    ("all", 0, 1 << 40),
)
VERSIONS = ("0.13.0", "1.4.0", "1.4.0-corrected")
# The outer functions of a step hold all of its time, so the tables leave them out.
OUTER = {"read": 4, "structure": 2, "admit": 1, "search": 1, "verify": 2, "report": 1}
CORE_SUITE = ("vectors", "invalid", "profiles", "pins", "places", "receipts")
FILES = {"1.4.0-corrected": "corrected"}


def load(path: Path) -> Json:
    return dict(json.loads(path.read_text(encoding="utf-8")))


def version(runs: Path, name: str) -> Json:
    passes = [load(p) for p in sorted(runs.glob(f"steps-?-{FILES.get(name, name)}.json"))]
    if len({p["code_sha256"] for p in passes}) != 1:
        raise SystemExit("the passes have different code: " + name)
    if len({tuple(d["receipt_sha256"] for d in p["documents"]) for p in passes}) != 1:
        raise SystemExit("the passes have different receipts: " + name)
    docs = []
    for pair in zip(*(p["documents"] for p in passes), strict=True):
        first = pair[0]
        times = {s: statistics.median(d["steps_cpu_s"][s] for d in pair) for s in STEPS}
        if first["read_text_bytes"] is None:
            times["read"] = None
        docs.append(
            {k: first[k] for k in ("id", "kind", "text_bytes", "candidates", "admit_calls")}
            | {k: first[k] for k in ("model_calls", "changed_prompts", "same_decisions")}
            | {"receipt_sha256": first["receipt_sha256"], "live": first["live"], "cpu_s": times}
            | {"runner_cpu_s": statistics.median(d["runner_cpu_s"] for d in pair)}
        )
    head = {k: passes[0][k] for k in ("groundgate", "spec", "python", "unicode", "code_sha256")}
    return head | {
        "load": [p["load_before_and_after"] for p in passes],
        "core_cpu_s_of_each_pass": [
            sum(d["steps_cpu_s"][s] for d in p["documents"] for s in STEPS if s != "read")
            for p in passes
        ],
        "recorded_source_commit": passes[0]["recorded_source_commit"],
        "same_decisions": sum(d["same_decisions"] for d in docs),
        "groups": {
            n: group(docs, lo, hi)
            for n, lo, hi in GROUPS
            if any(lo <= d["text_bytes"] < hi for d in docs)
        },
        "documents": docs,
    }


def group(docs: list[Json], lo: int, hi: int, key: str = "cpu_s") -> Json:
    rows = [d for d in docs if lo <= d["text_bytes"] < hi]
    cpu: Json = {
        s: None if any(d[key][s] is None for d in rows) else sum(d[key][s] for d in rows)
        for s in STEPS
    }
    core = sum(cpu[s] for s in STEPS if s != "read")
    model = sum(d["live"]["model_s"] for d in rows)
    wall = sum(d["live"]["wall_s"] for d in rows)
    steps = core + (cpu["read"] or 0.0)
    calls = sum(d["admit_calls"] for d in rows)
    return {
        "documents": len(rows),
        "text_bytes": sum(d["text_bytes"] for d in rows),
        "admit_calls": calls,
        "cpu_s": cpu,
        "core_cpu_s": core,
        "admit_ms_per_call": 1000 * cpu["admit"] / calls,
        "live_wall_s": wall,
        "model_s": model,
        "core_share_of_live_wall": core / wall,
        # The definition of the two CORE_TIME files.
        "admit_search_verify_share_of_live_wall": (cpu["admit"] + cpu["search"] + cpu["verify"])
        / wall,
        "runner_outside_the_steps_cpu_s": sum(d["runner_cpu_s"] for d in rows)
        - cpu["structure"]
        - cpu["admit"]
        - cpu["search"],
        "share_of_steps_and_model": {
            "read": None if cpu["read"] is None else cpu["read"] / (steps + model),
            "core": core / (steps + model),
            "model": model / (steps + model),
        },
    }


def gain(runs: Path) -> Json:
    """The time of 1.4.0 divided by the time of the corrected trial, in pairs of runs in turns.

    Both runs of a pair leave the reader out, so only the corrections differ.
    """
    pairs = [
        (load(p), load(p.with_name(p.name.replace("1.4.0", "corrected"))))
        for p in sorted(runs.glob("pair-?-1.4.0.json"))
    ]
    out: Json = {"load": [[x["load_before_and_after"] for x in pair] for pair in pairs]}
    out["groups"] = {}
    for name, lo, hi in GROUPS:
        each = []
        for old, new in pairs:
            a, b = (group(x["documents"], lo, hi, "steps_cpu_s") for x in (old, new))
            if [d["receipt_sha256"] for d in old["documents"]] != [
                d["receipt_sha256"] for d in new["documents"]
            ]:
                raise SystemExit("a correction changed a receipt")
            each.append(
                {"gate": a["core_cpu_s"] / b["core_cpu_s"]}
                | {"admit_ms": a["admit_ms_per_call"], "corrected_ms": b["admit_ms_per_call"]}
                | {s: a["cpu_s"][s] / b["cpu_s"][s] for s in ("admit", "verify", "report")}
            )
        out["groups"][name] = {
            s: {"median": statistics.median(values), "min": min(values), "max": max(values)}
            for s in each[0]
            for values in [[e[s] for e in each]]
        }
    return out


def tables(r: Json) -> str:
    out = [
        "# Results of the measure for a port of the core (#503)",
        "",
        "`summary.py` writes this file from `results.json`. [README.md](README.md) explains it.",
        "",
    ]
    out += [
        "## CPU time of 1.4.0 divided by the time of the corrected trial",
        "",
        "Three pairs of runs in turns, without the reader: median (lowest to highest).",
        "",
        "| Text size | gate steps | admit, ms per call | the same, corrected "
        "| admit | verify | report |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for n, steps in r["gain_of_the_corrections"]["groups"].items():
        cells = [
            f"{x['median']:.{d}f} ({x['min']:.{d}f} to {x['max']:.{d}f})"
            for k, x in steps.items()
            for d in [0 if k.endswith("_ms") else 2]
        ]
        out.append(f"| {n} | " + " | ".join(cells) + " |")
    out.append("")
    for name in VERSIONS:
        v = r["versions"][name]
        out += [
            f"## groundgate {name} (spec {v['spec']}), CPU seconds",
            "",
            "| Text size | Documents | MB | read | structure | admit | search | verify | report "
            "| gate steps | model | gate / live wall | admit ms per call |",
            "|---|" + "---:|" * 12,
        ]
        for n, g in v["groups"].items():
            c = {s: "not run" if g["cpu_s"][s] is None else f"{g['cpu_s'][s]:.2f}" for s in STEPS}
            out.append(
                f"| {n} | {g['documents']} | {g['text_bytes'] / 1e6:.2f} | "
                + " | ".join(c[s] for s in STEPS)
                + f" | {g['core_cpu_s']:.2f} | {g['model_s']:.0f} "
                + f"| {100 * g['core_share_of_live_wall']:.2f}% | {g['admit_ms_per_call']:.1f} |"
            )
        loads = "; ".join(f"{a:.1f} and {b:.1f}" for a, b in v["load"])
        passes = " and ".join(f"{t:.2f}" for t in v["core_cpu_s_of_each_pass"])
        out += [
            "",
            f"Same decisions as the recorded run: {v['same_decisions']} "
            f"of {len(v['documents'])} documents. "
            f"Gate steps of each pass: {passes} s. Load before and after each pass: {loads}.",
            "",
        ]
    out += ["## Top functions of each step in 1.4.0, share of the profiled time", ""]
    for step, t in r["profile"]["steps"].items():
        out += [
            f"### {step}",
            "",
            "| Function | Calls | Own time | With the functions it calls |",
            "|---|---:|---:|---:|",
        ]
        out += [
            f"| `{f['function']}` | {f['calls']} | {100 * f['own_share']:.1f}% "
            f"| {100 * f['cumulative_share']:.1f}% |"
            for f in t
        ]
        out.append("")
    out += [
        "## The prototype, milliseconds for each call on a synthetic text of 0.86 MB",
        "",
        "| Implementation | Key mentions | Document digest | Offset table |",
        "|---|---:|---:|---:|",
    ]
    out += [
        f"| {n} | "
        + " | ".join(f"{m[k]:.1f}" if k in m else "" for k in ("mentions", "digest", "offsets"))
        + " |"
        for n, m in r["prototype"]["median_ms"].items()
    ]
    p = r["prototype"]
    out += [
        "",
        "| Build of the prototype | Bytes | gzip | brotli |",
        "|---|---:|---:|---:|",
    ]
    out += [
        f"| {n} | {s['raw']} | {s.get('gzip_9', '')} | {s.get('brotli', '')} |"
        for n, s in p["sizes"].items()
    ]
    start = r["start"]["median_s"]
    wasm = p["wasm_start_ms"]
    out += [
        "",
        "## Start time and size",
        "",
        "| Measure | Value |",
        "|---|---:|",
        f"| Python process with no import, ms | {1000 * start['python']:.0f} |",
        f"| The same with `import groundgate`, ms | {1000 * start['import']:.0f} |",
        f"| The same with the first `admit`, ms | {1000 * start['import_and_first_admit']:.0f} |",
        f"| Prototype in js/wasm, from bytes to ready, ms | {wasm['ready_ms']:.0f} |",
        f"| Python core and packs, bytes | {r['start']['bytes']} |",
        f"| The same in a zip file, bytes | {r['start']['zip_bytes']} |",
        f"| Core files | {r['start']['core_files']} |",
        f"| Core lines, all and code only | {r['start']['core_lines']} "
        f"and {r['start']['core_code_lines']} |",
        f"| JSON files of the suite, core and all | {r['start']['suite_core']} "
        f"and {sum(r['start']['conformance_json'].values())} |",
        "",
        f"Comparison with Python: {p['compare']['cases']} cases, "
        f"{p['compare']['differences']} differences.",
        "",
    ]
    return "\n".join(out)


def own_functions(profile: Json) -> Json:
    return {
        s: sorted(
            {f["function"]: f for f in t["own"][:5] + t["cumulative"][:12]}.values(),
            key=lambda f: -f["cumulative_share"],
        )[OUTER[s] :]
        for s, t in profile["steps"].items()
    }


def main() -> None:
    runs = Path(sys.argv[1])
    profile, proto = load(runs / "profile-1.4.0.json"), load(runs / "prototype-bench.json")
    python, corrected = (load(runs / f"python-steps-{n}.json") for n in ("proto", "fix"))
    sizes = load(runs / "sizes.json")
    start = load(runs / "start.json")
    del start["raw_s"]
    start["suite_core"] = sum(start["conformance_json"][d] for d in CORE_SUITE)
    rename = {"key_mentions": "mentions", "digest": "digest", "offsets": "offsets"}
    go = {
        label: {v: proto[k]["median_ms"][m] for m, v in rename.items()}
        for label, k in (("Go, native", "native"), ("Go, js/wasm", "js_wasm"))
    }
    versions = {n: version(runs, n) for n in VERSIONS}
    before, after = (
        [d["receipt_sha256"] for d in versions[n]["documents"]]
        for n in ("1.4.0", "1.4.0-corrected")
    )
    if before != after:
        raise SystemExit("a correction changed a receipt")
    result = {
        "issue": 503,
        "set": "requested4",
        "split": "development",
        "gain_of_the_corrections": gain(runs),
        "versions": versions,
        "profile": {
            "groundgate": profile["groundgate"],
            "load": profile["load_before_and_after"],
            "steps": own_functions(profile),
        },
        "start": start,
        "prototype": {
            "host": proto["host"],
            "load": [proto["load_before"][0], proto["load_after"][0]],
            "median_ms": {
                "Python 1.4.0": python["median"],
                "Python, reordered pattern": {
                    "mentions": proto["python_improved"]["median_ms"]["key_mentions"]
                },
                "Python, corrected": corrected["median"],
                **go,
            },
            "wasm_start_ms": proto["startup"]["median"],
            "sizes": {k: v for k, v in sizes.items() if isinstance(v, dict)},
            "compare": load(runs / "compare.json"),
        },
        "unicode": load(runs / "unicode.json"),
    }
    (HERE / "results.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    (HERE / "RESULTS.md").write_text(tables(result), encoding="utf-8")


if __name__ == "__main__":
    main()
