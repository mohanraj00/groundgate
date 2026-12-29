"""The outer time and memory bound on each read (read/bound.py, #791).

The limit tests start the real child process. Each one runs the real ``_main`` of the child,
with its real rlimits, and replaces only the work of ``serve`` with a loop, a sleep or an
allocation. The parent then applies its real watchdog and its real mapping to a refusal.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import site
import subprocess
import sys
import time
import venv
from pathlib import Path

import pytest

from groundgate.cli import main
from groundgate.read import ReadError, ReadLimitError, _read_here, _site_folders, bound, read
from groundgate.read.document import _read_document_here, read_document
from groundgate.store import key

child = pytest.mark.child
linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="RLIMIT_AS is Linux only")
watched = pytest.mark.skipif(
    sys.platform != "darwin" and not sys.platform.startswith("linux"),
    reason="the parent reads the memory of the child on macOS and Linux only",
)

HTML = b"<html><body><h1>Rates</h1><p>The rate is 5 percent.</p></body></html>"
XML = b"<doc><title>Rates</title><p>The rate is 5 percent.</p></doc>"


def _pdf() -> bytes:
    pytest.importorskip("pdfminer")
    from pdfgen import make_pdf

    return make_pdf([[(72, 700, "Hello there")], [(72, 700, "Second page")]])


def _work(monkeypatch: pytest.MonkeyPatch, body: str) -> None:
    """Run the real child ``_main``, with ``serve`` replaced by ``body``."""
    script = (
        "import os, sys, time\n"
        "from groundgate.read import bound\n"
        "def serve(line, source):\n"
        + "".join(f"    {line}\n" for line in body.splitlines())
        + "    return 0, b''\n"
        "bound.serve = serve\n"
        "sys.exit(bound._main())\n"
    )
    monkeypatch.setattr(bound, "_argv", lambda: [sys.executable, "-I", "-c", script])


def _refusal(path: str = "x.pdf", data: bytes = b"%PDF-1.4") -> ReadLimitError:
    start = time.monotonic()
    with pytest.raises(ReadLimitError) as caught:
        read(path, data=data)
    assert time.monotonic() - start < 30
    return caught.value


@child
def test_a_read_above_the_cpu_limit_is_a_time_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("resource")
    monkeypatch.setattr(bound, "CPU_SECONDS", 1)
    _work(monkeypatch, "while True:\n    pass")
    e = _refusal()
    assert (e.limit, e.receipt["measure"], e.receipt["value"]) == ("time", "RLIMIT_CPU", 1)
    assert "more than 1 seconds of time (RLIMIT_CPU)" in str(e)


@child
def test_a_read_above_the_wall_limit_is_a_time_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bound, "WALL_SECONDS", 1.0)
    _work(monkeypatch, "time.sleep(60)")
    e = _refusal()
    assert (e.limit, e.receipt["measure"]) == ("time", "wall timeout")


@child
@watched
def test_the_parent_kills_a_child_that_holds_the_gil_while_it_allocates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Each repeat of a bytes object is one C call: the child holds the GIL while it allocates
    # and writes 2 GiB. The parent reads the memory of the child and kills it at 128 MiB.
    monkeypatch.setattr(bound, "MAX_MEMORY", 128 * 2**20)
    _work(monkeypatch, "keep = []\nwhile True:\n    keep.append(b'\\x01' * 2**31)")
    e = _refusal()
    assert (e.limit, e.receipt["measure"]) == ("memory", bound.WATCHDOG)
    assert e.receipt["value"] == 128 * 2**20
    assert "more than 128 MiB of memory (parent RSS watchdog)" in str(e)


@child
@linux
def test_a_read_above_the_address_limit_is_a_memory_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bound, "MAX_ADDRESS", 2**30)
    monkeypatch.setattr(bound, "MAX_MEMORY", 64 * 2**30)  # the watchdog does not act first
    _work(monkeypatch, "b'\\x01' * 2**31")
    e = _refusal()
    assert (e.limit, e.receipt["measure"], e.receipt["value"]) == ("memory", "RLIMIT_AS", 2**30)


@child
def test_a_result_above_the_response_limit_is_a_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bound, "MAX_RESPONSE", 64)
    e = _refusal("x.html", HTML)
    assert (e.limit, e.receipt["measure"], e.receipt["value"]) == ("response", "response limit", 64)


@child
def test_a_child_that_stops_with_a_signal_gives_a_read_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _work(monkeypatch, "import signal\nos.kill(os.getpid(), signal.SIGSEGV)")
    with pytest.raises(ReadError, match="stopped with signal SIGSEGV") as caught:
        read("x.pdf", data=b"%PDF-1.4")
    assert not isinstance(caught.value, ReadLimitError)


@child
def test_the_child_keeps_a_lower_hard_limit_of_its_parent() -> None:
    pytest.importorskip("resource")
    lower = "resource.setrlimit(resource.RLIMIT_CPU, (60, 60))\n"
    if sys.platform.startswith("linux"):
        lower += "resource.setrlimit(resource.RLIMIT_AS, (6 * 2**30, 6 * 2**30))\n"
    script = (
        "import resource\n" + lower + "from groundgate.read import read\n"
        "print(read('x.html', data=b'<p>Hello</p>').text)\n"
    )
    done = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    assert "Hello" in done.stdout.decode()


@child
def test_the_child_finds_a_package_outside_the_default_sys_path() -> None:
    # A stand-in for ``pip install --user``: the base Python has no groundgate in its
    # sys.path, and ``-I`` turns off the user site. The caller finds the package from a folder
    # that the child cannot see by default. The child of read/bound.py and of read/crop.py
    # gets that folder from the caller.
    base = getattr(sys, "_base_executable", sys.executable)
    if subprocess.run([base, "-I", "-c", "import groundgate"], capture_output=True).returncode == 0:
        pytest.skip("the base Python already finds groundgate")
    root = str(Path(bound.__file__).absolute().parents[2])
    script = (
        f"import sys\nsys.path.insert(0, {root!r})\n"
        "from groundgate.read import crop, read\n"
        "print(read('x.html', data=b'<p>Hello</p>').text)\n"
        "try:\n"
        "    crop.run(b'%PDF-1.4', 1, [0, 0, 10, 10])\n"
        "except crop.CropError as e:\n"
        "    print(e)\n"
    )
    done = subprocess.run([base, "-I", "-c", script], capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    out = done.stdout.decode()
    assert "Hello" in out
    assert "No module named 'groundgate'" not in out


@child
@pytest.mark.parametrize("flags", [["-B"], ["-I", "-S", "-B"]])
def test_the_child_runs_no_pth_file_and_writes_no_bytecode(
    tmp_path: Path, flags: list[str]
) -> None:
    # The site folder has a .pth file that writes a line to a log when Python starts, and a copy
    # of groundgate with no bytecode. The caller writes the lines of one start of Python.
    venv.create(tmp_path / "env", symlinks=os.name != "nt")
    python = next(p for d in ("bin", "Scripts") for p in (tmp_path / "env" / d).glob("python*"))
    folder = next((tmp_path / "env").rglob("site-packages"))
    log = tmp_path / "log"
    (folder / "log.pth").write_text(f"import sys; open({str(log)!r}, 'a').write('start\\n')\n")
    package = Path(bound.__file__).absolute().parents[1]
    shutil.copytree(package, folder / "groundgate", ignore=shutil.ignore_patterns("__pycache__"))
    script = (
        f"import sys\nif sys.flags.no_site:\n    sys.path.append({str(folder)!r})\n"
        "from groundgate.read.document import read_document\n"
        f"print(read_document('x.html', data={HTML!r})[0].text)\n"
    )
    subprocess.run([python, *flags, "-c", "pass"], check=True, timeout=60)
    start = log.read_text() if log.exists() else ""
    assert bool(start) == ("-S" not in flags)
    done = subprocess.run([python, *flags, "-c", script], capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    assert "The rate is 5 percent." in done.stdout.decode()
    assert (log.read_text() if log.exists() else "") == start * 2
    assert not list(folder.rglob("__pycache__"))


def test_the_child_gets_the_site_folders_of_the_caller(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def folder(name: str) -> str:
        return str(tmp_path / name / "site-packages")

    monkeypatch.setattr(site, "getsitepackages", lambda: [str(tmp_path / "known")])
    monkeypatch.setattr(site, "getusersitepackages", lambda: folder("user"))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([folder("variable"), ""]))
    names = [folder(n) for n in ("overlay", "user", "variable")]
    monkeypatch.setattr(sys, "path", ["", str(tmp_path), *names, str(tmp_path / "known")])
    assert _site_folders() == [folder("overlay"), str(tmp_path / "known")]


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat = Path(f"/proc/{pid}/stat")
    with contextlib.suppress(OSError):
        return stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"  # a zombie is not alive
    return True


@child
@pytest.mark.skipif(os.name != "posix", reason="a process group is POSIX only")
@pytest.mark.parametrize("end", ["time.sleep(60)", "os.kill(os.getpid(), 9)"])
def test_a_stop_kills_the_processes_that_the_child_started(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, end: str
) -> None:
    # A stand-in for tesseract: the child starts a process, then the parent stops the child
    # (wall timeout), or the child stops with a signal. No process of the child stays.
    monkeypatch.setattr(bound, "WALL_SECONDS", 1.0)
    file = tmp_path / "pid"
    _work(
        monkeypatch,
        "import subprocess\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"open({str(file)!r}, 'w').write(str(p.pid))\n" + end,
    )
    with pytest.raises(ReadError):
        read("x.pdf", data=b"%PDF-1.4")
    pid = int(file.read_text())
    deadline = time.monotonic() + 10
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(pid)


@child
def test_the_child_gives_the_same_reading_as_this_process(tmp_path: Path) -> None:
    from test_read_office import docx

    files = {"x.html": HTML, "x.xml": XML, "x.docx": docx("<w:p><w:r><w:t>Rates</w:t></w:r></w:p>")}
    if _has_pdfminer():
        files["x.pdf"] = _pdf()
    for name, data in files.items():
        path = Path(name)
        assert read(path, data=data) == _read_here(path, None, data=data, ocr=False)
        got, model = read_document(path, data=data)
        want, here = _read_document_here(path, None, ocr=False, data=data)
        assert got == want and model.to_json() == here.to_json()
    if "x.pdf" in files:
        file = tmp_path / "x.pdf"
        file.write_bytes(files["x.pdf"])
        assert read(file, [2]) == _read_here(file, [2], data=None, ocr=False)


@child
def test_a_library_that_prints_does_not_change_the_result(monkeypatch: pytest.MonkeyPatch) -> None:
    body = "print('from python', flush=True)\nos.write(1, b'from a library')\nreturn 0, b'{}'"
    _work(monkeypatch, body)
    request = json.dumps({"limits": bound._limits(bound.MAX_ADDRESS)}).encode() + b"\n"
    done = bound._exchange(request, b"")
    assert (done.code, done.out) == (0, b"{}")
    assert b"from python" in done.err and b"from a library" in done.err


@child
def test_a_read_error_in_the_child_keeps_its_message() -> None:
    with pytest.raises(ReadError, match=r"x\.xml: not well-formed XML") as caught:
        read("x.xml", data=b"<doc>")
    assert not isinstance(caught.value, ReadLimitError)


def _has_pdfminer() -> bool:
    try:
        import pdfminer  # noqa: F401
    except ImportError:  # pragma: no cover - the extra is in the dev set
        return False
    return True


def _stopped(limit: str, measure: str, value: float, unit: str) -> bound._Result:
    return bound._Result(-9, b"", b"", bound._Stop(limit, measure, value, unit))


def test_the_receipt_names_the_source_the_reader_and_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stop = _stopped("memory", bound.WATCHDOG, bound.MAX_MEMORY, "bytes")
    monkeypatch.setattr(bound, "_exchange", lambda request, source: stop)
    receipts = []
    for _ in range(2):
        with pytest.raises(ReadLimitError) as caught:
            read_document("x.html", [1], data=HTML)
        receipts.append(caught.value.receipt)
    assert receipts[0] == receipts[1]  # one file on one machine gives one receipt
    assert receipts[0] == {
        "format": "read-refusal@1",
        "source": key("source@1", HTML),
        "source_format": "html",
        "reader": receipts[0]["reader"],
        "options": {"pages": [1], "ocr": False, "document": True},
        "limit": "memory",
        "value": 4 * 2**30,
        "unit": "bytes",
        "measure": "parent RSS watchdog",
        "platform": sys.platform,
    }
    assert receipts[0]["reader"]["name"] == "groundgate.read"


def test_the_cli_writes_the_refusal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    stop = _stopped("time", "wall timeout", bound.WALL_SECONDS, "seconds")
    monkeypatch.setattr(bound, "_exchange", lambda request, source: stop)
    source = tmp_path / "x.html"
    source.write_bytes(HTML)
    out = tmp_path / "refusal.json"
    assert main(["read", str(source), "--refusal", str(out)]) == 2
    receipt = json.loads(out.read_text(encoding="utf-8"))
    assert (receipt["limit"], receipt["measure"]) == ("time", "wall timeout")
    assert receipt["value"] == 1800
    assert "more than 1800 seconds of time (wall timeout)" in capsys.readouterr().err


def test_a_text_file_does_not_use_a_child(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(request: bytes, source: bytes) -> bound._Result:
        raise AssertionError("a text file started a child")

    monkeypatch.setattr(bound, "_exchange", fail)
    assert read("x.txt", data=b"plain text").text == "plain text"
    assert read_document("x.md", data=b"# A\n\nB")[0].text == "# A\n\nB"


def _result(**members: object) -> dict[str, object]:
    complete = {"status": "complete", "missing": []}
    base = {"text": "a", "layout": None, "warnings": [], "ocr": None, "completeness": complete}
    return {**base, "document": None, **members}


@pytest.mark.parametrize(
    "result",
    [
        b"not json",
        b"[]",
        b'{"text": 1}',
        json.dumps(_result(warnings=[1])).encode(),
        json.dumps(_result(completeness={"status": "bad", "missing": []})).encode(),
        json.dumps(_result(document={})).encode(),
    ],
)
def test_a_malformed_result_of_the_child_is_a_read_error(
    monkeypatch: pytest.MonkeyPatch, result: bytes
) -> None:
    monkeypatch.setattr(bound, "_exchange", lambda request, source: bound._Result(0, result, b""))
    with pytest.raises(ReadError, match="malformed result"):
        read("x.html", data=HTML)


def test_a_pdf_layout_must_match_its_text(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _pdf()
    _, out = bound.serve(
        json.dumps({"name": "x.pdf", "pages": None, "ocr": False, "document": False}).encode(),
        data,
    )
    obj = json.loads(out)
    obj["text"] += " more"
    forged = json.dumps(obj).encode()
    monkeypatch.setattr(bound, "_exchange", lambda request, source: bound._Result(0, forged, b""))
    with pytest.raises(ReadError, match="malformed result"):
        read("x.pdf", data=data)


def test_an_unknown_error_of_the_child_is_a_read_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: object, **kwargs: object) -> None:
        raise RecursionError("deep")

    monkeypatch.setattr("groundgate.read.html_text", boom)
    with pytest.raises(ReadError, match=r"x\.html: the reader failed \(RecursionError: deep\)"):
        read("x.html", data=HTML)


@watched
def test_the_parent_reads_the_memory_of_a_process() -> None:
    used = bound.memory_of(os.getpid())
    assert used is not None and used > 2**20
