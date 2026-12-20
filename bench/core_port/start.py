"""Measure the start time and the size of the Python core (#503).

    uv run python bench/core_port/start.py OUT

Each time is the median wall time of 15 new processes. The size is the compressed size of the
modules that one ``admit`` call imports from the package, with the packs. It also counts the code
lines of the core and the files of the conformance suite.
"""

from __future__ import annotations

import ast
import io
import json
import os
import platform
import statistics
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROUNDS = 15
ADMIT = """import groundgate as gg
gg.admit("Dose 5 mg daily.", {"fields": {"dose": {"type": "number", "unit": "mg"}}},
    [{"field": "dose", "value": "5", "unit": "mg",
      "evidence": {"start": 5, "end": 9, "text": "5 mg"}}])
"""
STEPS = {"python": "pass", "import": "import groundgate", "import_and_first_admit": ADMIT}
MODULES = (
    ADMIT
    + """
import json, sys
print(json.dumps({n: m.__file__ for n, m in sys.modules.items()
    if getattr(m, "__file__", None)}))
"""
)

CORE = "admit canonical codes completeness fold model pack passage pin places profile records"
CORE += " releases rows text"


def code_lines(path: Path) -> int:
    """The lines that are not blank, a comment or a docstring."""
    source = path.read_text(encoding="utf-8")
    lines = {
        n
        for n, line in enumerate(source.split("\n"), 1)
        if line.strip() and not line.lstrip().startswith("#")
    }
    for node in ast.walk(ast.parse(source)):
        kinds = ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
        if isinstance(node, kinds) and ast.get_docstring(node, clean=False) is not None:
            doc = node.body[0]
            lines -= set(range(doc.lineno, (doc.end_lineno or doc.lineno) + 1))
    return len(lines)


def run(code: str) -> str:
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    return done.stdout


def main() -> None:
    load = [os.getloadavg()[0]]
    times: dict[str, list[float]] = {name: [] for name in STEPS}
    for _ in range(ROUNDS):
        for name, code in STEPS.items():
            start = time.perf_counter()
            run(code)
            times[name].append(time.perf_counter() - start)
    load.append(os.getloadavg()[0])
    modules = json.loads(run(MODULES))
    own = {n: Path(f) for n, f in modules.items() if n.split(".")[0] == "groundgate"}
    root = own["groundgate"].parent
    files = sorted({*own.values(), *(p for p in (root / "packs").rglob("*.json"))})
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            archive.write(path, str(path.relative_to(root)))
    core = [root / f"{n}.py" for n in CORE.split()]
    suite = Path(__file__).parents[2] / "conformance"
    body = {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "load_before_and_after": load,
        "median_s": {n: statistics.median(t) for n, t in times.items()},
        "raw_s": times,
        "modules": sorted(own),
        "files": len(files),
        "bytes": sum(p.stat().st_size for p in files),
        "zip_bytes": len(packed.getvalue()),
        "core_files": len(core),
        "core_lines": sum(len(p.read_text(encoding="utf-8").splitlines()) for p in core),
        "core_code_lines": sum(code_lines(p) for p in core),
        "conformance_json": {
            d.name: len(list(d.rglob("*.json"))) for d in sorted(suite.iterdir()) if d.is_dir()
        },
        "other_modules": len(modules) - len(own),
    }
    Path(sys.argv[1]).write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
