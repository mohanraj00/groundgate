"""Fail if a rebuild changed, removed or added a file (#973).

``git diff --exit-code`` does not see a new file that Git does not track or ignores
(docs/STANDARD.md, Conformance).

    python tools/check_rebuilt.py conformance examples
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def changes(paths: list[str], root: Path) -> str:
    """One line of ``git status`` for each changed, removed or new file below ``paths``."""
    command = ["git", "status", "--porcelain", "--untracked-files=all", "--ignored"]
    done = subprocess.run(
        [*command, "--", *paths], cwd=root, capture_output=True, text=True, timeout=60, check=True
    )
    return done.stdout


def main(paths: list[str], root: Path) -> int:
    missing = [path for path in paths if not (root / path).exists()]
    if not paths or missing:  # Git gives no line for such a path, so the check would pass
        print(f"give the paths of a rebuild; not found: {missing}", file=sys.stderr)
        return 2
    found = changes(paths, root)
    if not found:
        return 0
    print("The rebuild changed these files. Commit them:", found, sep="\n", end="", flush=True)
    subprocess.run(["git", "--no-pager", "diff", "HEAD", "--", *paths], cwd=root, check=False)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Path.cwd()))
