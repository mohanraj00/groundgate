"""A PR starts one macOS job, and a push to main starts all of them (#974)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

CI = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"
pytestmark = pytest.mark.skipif(not CI.is_file(), reason="needs the repository")


def _macos_jobs() -> dict[str, str]:
    """The text of each job that runs on macOS, by its name."""
    jobs = CI.read_text().split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([\w-]+):\n", jobs, flags=re.M)
    return {
        name: text for name, text in zip(parts[1::2], parts[2::2], strict=True) if "macos" in text
    }


def test_a_pr_starts_one_macos_job_and_main_starts_five() -> None:
    jobs = _macos_jobs()
    assert set(jobs) == {"test-macos", "package-macos"}
    matrix = re.search(
        r"python: \$\{\{ fromJSON\(github\.event_name == 'pull_request' && '(.+?)' \|\| '(.+?)'\)",
        jobs["test-macos"],
    )
    assert matrix is not None
    on_a_pr, on_main = json.loads(matrix[1]), json.loads(matrix[2])
    assert on_a_pr == ["3.10"]
    assert on_main == ["3.10", "3.11", "3.12", "3.13"]
    assert "&& github.event_name != 'pull_request'\n" in jobs["package-macos"]


def test_the_required_check_needs_no_macos_job() -> None:
    needs = re.search(r"^  ci-ok:\n    needs: \[(.+)\]", CI.read_text(), flags=re.M)
    assert needs is not None
    assert not set(_macos_jobs()) & set(needs[1].split(", "))
