"""The examples in docs/concepts.md, docs/schema.md and docs/howto/ run, and print what the page
shows. Each example of docs/use-cases.md runs from a clean checkout."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

DOCS = Path(__file__).parent.parent / "docs"
CONCEPTS = DOCS / "concepts.md"
NUMBERS = DOCS / "api" / "check-numbers.md"
PAGES = [CONCEPTS, DOCS / "schema.md", NUMBERS, *sorted((DOCS / "howto").glob("*.md"))]
FENCE = re.compile(r"^```(\w*)\n(.*?)^```$", re.M | re.S)


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.stem)
def test_page_examples(page: Path) -> None:
    """Every python block runs in one namespace per page. A text block right after a python block
    is that block's output. Every json block parses."""
    blocks = FENCE.findall(page.read_text(encoding="utf-8"))
    assert any(lang == "python" for lang, _ in blocks), "the page has no python example"
    namespace: dict[str, object] = {"__name__": f"docs_{page.stem}"}
    printed: str | None = None
    for n, (lang, body) in enumerate(blocks):
        if lang == "python":
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(compile(body, f"{page.name} block {n}", "exec"), namespace)
            printed = out.getvalue()
            continue
        if lang == "text" and printed is not None:
            assert printed == body, f"{page.name} block {n}: the output differs"
        if lang == "json":
            json.loads(body)
        printed = None


# The use-case page (#869): nine sections, each with an example that runs from a clean checkout
# with no network and no API key.
ROOT = DOCS.parent
USE_CASES = DOCS / "use-cases.md"
SECTION = re.compile(r"^## (\d+)\. (.+)$", re.M)
PARTS = ("The problem.", "The inputs.", "The steps.", "The output.", "The limits.", "Run it.")
# Copied into the sitecustomize of each example run: a connection to a host that is not this
# machine raises, and so does a name lookup of such a host.
GUARD = """import socket

LOCAL = {"127.0.0.1", "::1", "localhost"}
_connect, _lookup = socket.socket.connect, socket.getaddrinfo


def _host(address):
    return address[0] if isinstance(address, tuple) else address


def connect(self, address):
    if self.family in (socket.AF_INET, socket.AF_INET6) and _host(address) not in LOCAL:
        raise OSError("no network in a use-case example")
    return _connect(self, address)


def getaddrinfo(host, *args, **kwargs):
    if host not in LOCAL and host is not None:
        raise OSError("no network in a use-case example")
    return _lookup(host, *args, **kwargs)


socket.socket.connect = connect
socket.socket.connect_ex = connect
socket.getaddrinfo = getaddrinfo
"""


def _sections(page: Path = USE_CASES) -> list[tuple[int, str, str]]:
    text = page.read_text(encoding="utf-8")
    heads = list(SECTION.finditer(text))
    ends = [m.start() for m in heads[1:]] + [len(text)]
    return [(int(m[1]), m[2], text[m.end() : end]) for m, end in zip(heads, ends, strict=True)]


def _run_it(body: str) -> str:
    return body.split("**Run it.**", 1)[1]


def _commands(body: str) -> str | None:
    blocks = [code for lang, code in FENCE.findall(_run_it(body)) if lang == "bash"]
    assert len(blocks) <= 1, "a section has more than one bash block"
    return blocks[0] if blocks else None


SCRIPTS = [(n, script) for n, _, body in _sections() if (script := _commands(body)) is not None]


def test_use_cases_page_has_nine_sections() -> None:
    sections = _sections()
    assert [n for n, _, _ in sections] == list(range(1, 10))
    for n, _, body in sections:
        for part in PARTS:
            assert body.count(f"**{part}**") == 1, f"section {n} has no part {part!r}"


@pytest.mark.parametrize(
    ("n", "title", "body"), _sections(), ids=[f"case{n}" for n, _, _ in _sections()]
)
def test_each_use_case_links_an_example_that_runs(n: int, title: str, body: str) -> None:
    """Each section runs an example from examples/, or names a how-to page whose python blocks
    test_page_examples runs. Each link of the page goes to a file that exists."""
    run_it = _run_it(body)
    script = _commands(body)
    if script is not None:
        folders = set(re.findall(r"examples/([\w-]+)/", script))
        assert folders, f"section {n} runs no example"
        assert all((ROOT / "examples" / f / "README.md").is_file() for f in folders)
    else:
        pages = [DOCS / link for link in re.findall(r"\]\((howto/[\w-]+\.md)\)", run_it)]
        assert pages, f"section {n} has no example to run"
        assert all(page in PAGES for page in pages)
    for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", body):
        if not link.startswith("http"):
            assert (DOCS / link).exists(), f"section {n}: {link} is not there"


def _guarded(tmp_path: Path) -> dict[str, str]:
    """The environment of an example run: no API key, no token, and no network."""
    guard = tmp_path / "guard"
    guard.mkdir()
    (guard / "sitecustomize.py").write_text(GUARD, encoding="utf-8")
    secret = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|_BASE_URL|PROXY", re.I)
    env = {k: v for k, v in os.environ.items() if not secret.search(k)}
    env |= {"PYTHONPATH": str(guard), "PY": sys.executable,
            "GG": str(Path(sys.executable).with_name("groundgate"))}  # fmt: skip
    return env


def test_the_use_case_run_has_no_network(tmp_path: Path) -> None:
    probe = "import socket; socket.create_connection(('192.0.2.1', 80), timeout=1)"
    done = subprocess.run(
        [sys.executable, "-c", probe], env=_guarded(tmp_path), capture_output=True, text=True
    )
    assert done.returncode != 0 and "no network in a use-case example" in done.stderr


@pytest.mark.parametrize(("n", "script"), SCRIPTS, ids=[f"case{n}" for n, _ in SCRIPTS])
def test_use_case_example_runs_from_a_clean_checkout(tmp_path: Path, n: int, script: str) -> None:
    """Run the commands of the section in a copy of examples/, then check that each file of
    the copy keeps the bytes of the checkout: an example that writes its outputs again must
    write the same bytes."""
    work = tmp_path / "checkout"
    ignore = shutil.ignore_patterns(".kit", "__pycache__", "work", "work-box")
    shutil.copytree(ROOT / "examples", work / "examples", ignore=ignore)
    script = script.replace("uv run python", '"$PY"').replace("uv run groundgate", '"$GG"')
    assert "uv " not in script, f"section {n} runs a uv command that the test cannot map"
    done = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        cwd=work,
        env=_guarded(tmp_path),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    for path in (work / "examples").rglob("*"):
        original = ROOT / path.relative_to(work)
        if path.is_file() and original.is_file():
            assert path.read_bytes() == original.read_bytes(), f"{original} changed"


def test_the_readmes_link_the_use_case_page() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    quickstart = readme.split("## Quickstart", 1)[1].split("\n## ", 1)[0]
    assert "](docs/use-cases.md)" in quickstart
    index = (DOCS / "README.md").read_text(encoding="utf-8")
    assert index.index("](use-cases.md)") < index.index("## How-to guides")


def _anchors(page: Path) -> set[str]:
    """The anchors that GitHub gives to the headings of a page."""
    prose = FENCE.sub("", page.read_text(encoding="utf-8"))
    heads = re.findall(r"^#+ (.+)$", prose, re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in heads}


def test_concepts_page_has_the_diagram_and_seven_sections() -> None:
    """Each section links a how-to page, a use case and a reference (#872). Each link of the
    page goes to a file and a heading that exist."""
    sections = _sections(CONCEPTS)
    assert [n for n, _, _ in sections] == list(range(1, 8))
    (diagram,) = [b for lang, b in FENCE.findall(sections[0][2]) if lang == "mermaid"]
    for step in ("Read", "Propose", "Admit", "Review", "Export", "Verify"):
        assert f"{step}<br/>" in diagram
    for n, _, body in sections:
        for part in ("- How-to: ", "- Use case: [", "- Reference: ["):
            assert body.count(f"\n{part}") == 1, f"section {n} has no line {part!r}"
        assert "](use-cases.md#" in body
    prose = FENCE.sub("", CONCEPTS.read_text(encoding="utf-8"))
    for link, anchor in re.findall(r"\]\(([^)#]+)(?:#([^)]*))?\)", prose):
        target = DOCS / link
        assert target.is_file(), f"{link} is not there"
        assert not anchor or anchor in _anchors(target), f"{link} has no heading #{anchor}"


def test_concepts_page_runs_with_no_network_and_no_key(tmp_path: Path) -> None:
    blocks = FENCE.findall(CONCEPTS.read_text(encoding="utf-8"))
    code = "\n".join(body for lang, body in blocks if lang == "python")
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=_guarded(tmp_path),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stderr[-2000:]


def test_the_entry_pages_link_the_concepts_page() -> None:
    for page, link in (
        (ROOT / "README.md", "](docs/concepts.md)"),
        (DOCS / "README.md", "](concepts.md)"),
        (USE_CASES, "](concepts.md)"),
    ):
        assert link in page.read_text(encoding="utf-8"), f"{page.name} has no link"


def test_context_has_each_term_of_the_concepts_page() -> None:
    context = (ROOT / "CONTEXT.md").read_text(encoding="utf-8")
    for term in ("Receipt", "Profile", "Pack", "Store", "Source pin", "Completeness",
                 "Review task", "Blind audit"):  # fmt: skip
        assert context.count(f"\n**{term}**:\n") == 1, f"CONTEXT.md has no entry {term!r}"


def test_each_release_line_gives_the_package_version() -> None:
    """Each "Release:" line of the README and of each page in docs/ names the installed package
    version and the spec version of the code (#868)."""
    from importlib.metadata import version

    from groundgate.canonical import SPEC_VERSION

    want = f"Release: {version('groundgate')} (spec {SPEC_VERSION})."
    pages = [ROOT / "README.md", *sorted(DOCS.rglob("*.md"))]
    lines = [
        (p, line) for p in pages for line in re.findall(r"^Release:.*$", p.read_text("utf-8"), re.M)
    ]
    assert len(lines) > 50
    stale = [f"{p.relative_to(ROOT)}: {line}" for p, line in lines if line != want]
    assert stale == [], f"the release line must be {want!r}"
