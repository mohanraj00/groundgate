"""Test set-up for all of tests/.

``read`` and ``read_document`` run a parser in a child process (``read/bound.py``). Many tests
patch a parser or a limit in this process, and a child process does not see the patch. So each
test runs the work of the child here, with the same JSON request and result. A test with the
mark ``child`` starts the real child process.
"""

from __future__ import annotations

import pytest

from groundgate.read import bound


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "child: start the real child process of read/bound.py")


def _here(request: bytes, source: bytes) -> bound._Result:
    code, out = bound.serve(request, source)
    return bound._Result(code, out, b"")


@pytest.fixture(autouse=True)
def _read_here(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("child") is None:
        monkeypatch.setattr(bound, "_exchange", _here)
