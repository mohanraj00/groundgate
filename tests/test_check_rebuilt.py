"""The CI check that a rebuild leaves no change (tools/check_rebuilt.py, #973)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "check_rebuilt.py"
pytestmark = pytest.mark.skipif(not TOOL.is_file(), reason="needs the repository")


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    vectors = tmp_path / "conformance" / "vectors"
    vectors.mkdir(parents=True)
    (vectors / "01.json").write_text("{}\n")
    (vectors / "02.json").write_text("{}\n")
    (tmp_path / "other.txt").write_text("a\n")
    settings = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    hooks = ["-c", f"core.hooksPath={tmp_path / 'none'}"]
    for command in (["init", "-q"], ["add", "-A"], [*settings, *hooks, "commit", "-q", "-m", "a"]):
        subprocess.run(["git", *command], cwd=tmp_path, check=True, timeout=60)
    return tmp_path


def _check(repository: Path, *paths: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(TOOL), *paths]
    return subprocess.run(
        command, cwd=repository, capture_output=True, text=True, timeout=60, check=False
    )


def test_a_rebuild_with_no_change_passes(repository: Path) -> None:
    (repository / "other.txt").write_text("b\n")  # not a path of the check
    done = _check(repository, "conformance")
    assert (done.returncode, done.stdout) == (0, "")


@pytest.mark.parametrize(
    "kind", ["changed", "removed", "new", "new in a folder", "ignored", "staged"]
)
def test_each_kind_of_change_fails(repository: Path, kind: str) -> None:
    vectors = repository / "conformance" / "vectors"
    file = vectors / "01.json"
    if kind == "ignored":
        (repository / ".git" / "info" / "exclude").write_text("*.json\n")
    if kind == "removed":
        file.unlink()
    elif kind.startswith("new") or kind == "ignored":
        file = vectors / ("deep/03.json" if "folder" in kind else "03.json")
        file.parent.mkdir(exist_ok=True)
        file.write_text("{}\n")
    else:
        file.write_text('{"a": 1}\n')
    if kind == "staged":
        subprocess.run(["git", "add", "-A"], cwd=repository, check=True, timeout=60)
    done = _check(repository, "conformance")
    assert done.returncode == 1
    assert file.relative_to(repository).as_posix() in done.stdout


def test_a_path_that_is_not_there_does_not_pass(repository: Path) -> None:
    assert _check(repository, "conformanse").returncode == 2
    assert _check(repository).returncode == 2


def test_ci_uses_the_check_after_each_rebuild() -> None:
    steps = (ROOT / ".github" / "workflows" / "ci.yml").read_text().splitlines()
    rebuilds = [line for line in steps if "build.py" in line]
    assert len(rebuilds) == 2
    assert all("&& uv run python tools/check_rebuilt.py " in line for line in rebuilds)
