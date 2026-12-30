"""The outer time and memory bound on each read of a PDF, markup or office file (#791).

The readers count the parts of a document that they know: bytes, pages, objects and decoded
streams (``read/pdf_limits.py``, ``read/office.py``). These counts do not cover each path inside
a parser library. So ``read`` and ``read_document`` run the parser in a child process
(``python -I -S -B`` runs ``groundgate.read.bound``) with these limits:

- ``CPU_SECONDS`` (900) of CPU time: ``RLIMIT_CPU`` in the child, where the platform has it.
- ``WALL_SECONDS`` (1800) of wall time: the parent kills the child.
- ``MAX_MEMORY`` (4 GiB): the parent reads the memory of the child every ``SAMPLE`` (0.05)
  seconds and kills the child above the limit. On macOS the parent reads the larger of the
  resident size and the physical footprint (``proc_pid_rusage``). On Linux it reads ``VmRSS``
  of ``/proc/<pid>/status``. One large allocation can go above the limit between two samples.
- ``MAX_ADDRESS`` (8 GiB) of address space on Linux: ``RLIMIT_AS`` in the child, a backstop.
- ``MAX_RESPONSE`` (512 MiB): the parent stops the read of the result at the limit.

The child gets one JSON line and the source bytes on stdin. It never opens a path. It writes
one JSON object on stdout. The parent does not use pickle, and it checks each member of the
result, because the child parses untrusted input. A read above a limit raises
``ReadLimitError`` with a ``read-refusal@1`` receipt. A text file does not use a child.
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.util
import json
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import Extracted, ReadError, ReadLimitError, reader

CPU_SECONDS = 900
WALL_SECONDS = 1800.0
MAX_MEMORY = 4 * 2**30
MAX_ADDRESS = 8 * 2**30
DOCLING_ADDRESS = 64 * 2**30  # torch maps far more addresses than it uses
MAX_RESPONSE = 512 * 2**20
SAMPLE = 0.05  # seconds between two reads of the memory of the child
MAX_ERROR = 2**12  # bytes of stderr that the parent keeps
MEMORY_EXIT = 3  # the exit code of a child that gets MemoryError
REFUSAL = "read-refusal@1"
WATCHDOG = "parent RSS watchdog"  # the measure of the memory limit in the receipt


@dataclass(frozen=True)
class _Stop:
    """Why the parent stopped the child."""

    limit: str  # "time", "memory" or "response"
    measure: str
    value: int | float
    unit: str


@dataclass(frozen=True)
class _Result:
    code: int
    out: bytes
    err: bytes
    stop: _Stop | None = None


def _argv() -> list[str]:
    from . import _child_argv

    return _child_argv(__name__)


def _limits(address: int) -> dict[str, Any]:
    return {"cpu_seconds": CPU_SECONDS, "address_bytes": address}


def apply_limits(limits: dict[str, Any]) -> None:
    """Set the rlimits of this process. The child calls it before it reads the source."""
    try:
        import resource
    except ImportError:  # pragma: no cover - a platform with no resource module
        return
    cpu = int(limits["cpu_seconds"])
    _lower(resource, resource.RLIMIT_CPU, cpu, cpu + 5)
    if sys.platform.startswith("linux"):
        address = int(limits["address_bytes"])
        _lower(resource, resource.RLIMIT_AS, address, address)


def _lower(resource: Any, which: int, soft: int, hard: int) -> None:
    """Set a limit, but keep a lower hard limit that this process got from its parent. An
    unprivileged process cannot raise its hard limit."""
    _, inherited = resource.getrlimit(which)
    if inherited != resource.RLIM_INFINITY:
        soft, hard = min(soft, inherited), min(hard, inherited)
    resource.setrlimit(which, (soft, hard))


class _RusageInfoV2(ctypes.Structure):
    _fields_ = [("ri_uuid", ctypes.c_uint8 * 16)] + [
        (name, ctypes.c_uint64)
        for name in (
            "ri_user_time",
            "ri_system_time",
            "ri_pkg_idle_wkups",
            "ri_interrupt_wkups",
            "ri_pageins",
            "ri_wired_size",
            "ri_resident_size",
            "ri_phys_footprint",
            "ri_proc_start_abstime",
            "ri_proc_exit_abstime",
            "ri_child_user_time",
            "ri_child_system_time",
            "ri_child_pkg_idle_wkups",
            "ri_child_interrupt_wkups",
            "ri_child_pageins",
            "ri_child_elapsed_abstime",
            "ri_diskio_bytesread",
            "ri_diskio_byteswritten",
        )
    ]


_libproc: Any = None


def _memory_darwin(pid: int) -> int | None:
    global _libproc
    if _libproc is None:
        name = ctypes.util.find_library("proc") or "/usr/lib/libproc.dylib"
        _libproc = ctypes.CDLL(name, use_errno=True)
        _libproc.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        _libproc.proc_pid_rusage.restype = ctypes.c_int
    info = _RusageInfoV2()
    if _libproc.proc_pid_rusage(pid, 2, ctypes.byref(info)) != 0:  # 2: RUSAGE_INFO_V2
        return None
    return int(max(info.ri_resident_size, info.ri_phys_footprint))


def _memory_linux(pid: int) -> int | None:
    try:
        with open(f"/proc/{pid}/status", "rb") as f:
            for line in f:
                if line.startswith(b"VmRSS:"):
                    return int(line.split()[1]) * 1024  # the value is in kB
    except (OSError, ValueError, IndexError):
        return None
    return None


def memory_of(pid: int) -> int | None:
    """The memory of process ``pid`` in bytes, or None where the platform does not give it."""
    if sys.platform == "darwin":
        return _memory_darwin(pid)
    if sys.platform.startswith("linux"):
        return _memory_linux(pid)
    return None  # pragma: no cover - a platform with no memory read


def _exchange(request: bytes, source: bytes) -> _Result:
    """Run the child with ``request`` and ``source`` on stdin, under the limits."""
    try:
        proc = subprocess.Popen(
            _argv(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=os.name == "posix",  # a process group: tesseract is in it
        )
    except OSError as e:
        raise ReadError(f"the reader process did not start ({e})") from e
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    out: list[bytes] = []
    err = bytearray()
    over: list[bool] = []

    def drain_out() -> None:
        assert proc.stdout is not None
        size = 0
        while block := os.read(proc.stdout.fileno(), 2**16):
            size += len(block)
            if size > MAX_RESPONSE:
                over.append(True)
                _kill(proc)
                return
            out.append(block)

    def drain_err() -> None:
        assert proc.stderr is not None
        while block := os.read(proc.stderr.fileno(), 2**16):
            err.extend(block)
            del err[: max(0, len(err) - MAX_ERROR)]

    def feed() -> None:
        assert proc.stdin is not None
        try:
            proc.stdin.write(request)
            proc.stdin.write(source)
            proc.stdin.close()
        except OSError:  # the child stopped before it read all of the source
            pass

    threads = [threading.Thread(target=f, daemon=True) for f in (drain_out, drain_err, feed)]
    for t in threads:
        t.start()
    stop: _Stop | None = None
    deadline = time.monotonic() + WALL_SECONDS
    try:
        while True:
            try:
                proc.wait(SAMPLE)
                break
            except subprocess.TimeoutExpired:
                pass
            used = memory_of(proc.pid)
            if used is not None and used > MAX_MEMORY:
                stop = _Stop("memory", WATCHDOG, MAX_MEMORY, "bytes")
            elif time.monotonic() > deadline:
                stop = _Stop("time", "wall timeout", WALL_SECONDS, "seconds")
            if stop is not None:
                _kill(proc)
                proc.wait()
                break
    finally:
        if proc.poll() is None:  # an exception in the parent: do not leave the child
            _kill(proc)
            proc.wait()
        _kill_group(proc.pid)  # a tesseract program of a child that stopped
        for t in threads:
            t.join(1.0)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            with contextlib.suppress(OSError):
                stream.close()
    if stop is None and over:
        stop = _Stop("response", "response limit", MAX_RESPONSE, "bytes")
    return _Result(proc.returncode, b"".join(out), bytes(err), stop)


def _kill(proc: subprocess.Popen[bytes]) -> None:
    """Kill the child and each process that it started."""
    _kill_group(proc.pid)
    with contextlib.suppress(OSError):
        proc.kill()


def _kill_group(pid: int) -> None:
    killpg = getattr(os, "killpg", None)
    if killpg is not None:
        with contextlib.suppress(OSError):  # the group has no process now
            killpg(pid, signal.SIGKILL)


def _size(value: int | float, unit: str) -> str:
    if unit == "seconds":
        return f"{value:g} seconds"
    return f"{value / 2**30:g} GiB" if value >= 2**30 else f"{value / 2**20:g} MiB"


_WHAT = {"time": "time", "memory": "memory", "response": "result bytes"}


def _refuse(path: Path, kind: str, source: bytes, options: dict[str, Any], stop: _Stop) -> None:
    from ..store import key

    receipt = {
        "format": REFUSAL,
        "source": key("source@1", source),
        "source_format": kind,
        "reader": reader(),
        "options": options,
        "limit": stop.limit,
        "value": stop.value,
        "unit": stop.unit,
        "measure": stop.measure,
        "platform": sys.platform,
    }
    message = (
        f"{path}: the read used more than {_size(stop.value, stop.unit)} of "
        f"{_WHAT[stop.limit]} ({stop.measure}); see docs/api/read.md"
    )
    raise ReadLimitError(message, stop.limit, receipt)


def _last_line(err: bytes) -> str:
    lines = err.decode("utf-8", "replace").strip().splitlines()
    return lines[-1][:500] if lines else "no error"


def run(
    path: Path,
    kind: str,
    pages: list[int] | None,
    *,
    source: bytes,
    ocr: bool,
    audit: bool = False,
    signs: bool = False,
    document: bool,
    docling: Path | None = None,
) -> tuple[Extracted, Any]:
    """Read ``source`` as ``kind`` in a child process under the limits. Give the ``Extracted``
    and, with ``document=True``, the ``Document``. Raise ``ReadLimitError`` above a limit.
    ``docling`` is the model folder of ``adapters/docling.py``, which then reads the source."""
    options = {"pages": pages, "ocr": ocr, "document": document}
    if audit:  # a refusal of a read with no audit keeps its options
        if docling is not None:
            raise ValueError("the audit reads the PDF reader, not docling")
        options["audit"] = True
    if signs:
        options["signs"] = True
    address = MAX_ADDRESS
    if docling is not None:
        options["docling"] = True
        address = DOCLING_ADDRESS
    request = {"name": str(path), **options, "limits": _limits(address)}
    if docling is not None:  # the folder is not in a refusal: it names a path of this computer
        request["artifacts"] = str(docling)
    line = json.dumps(request).encode("utf-8") + b"\n"
    result = _exchange(line, source)
    if result.stop is not None:
        _refuse(path, kind, source, options, result.stop)
    code = result.code
    xcpu = getattr(signal, "SIGXCPU", None)  # the signal of RLIMIT_CPU; Windows has none
    if xcpu is not None and code == -xcpu:
        _refuse(path, kind, source, options, _Stop("time", "RLIMIT_CPU", CPU_SECONDS, "seconds"))
    if code == MEMORY_EXIT:
        _refuse(path, kind, source, options, _Stop("memory", "RLIMIT_AS", address, "bytes"))
    if code < 0:
        name = signal.Signals(-code).name if -code in signal.valid_signals() else str(-code)
        raise ReadError(f"{path}: the reader process stopped with signal {name}")
    if code == 1:
        _raise_error(path, result.out, result.err)
    if code != 0:
        raise ReadError(f"{path}: the reader process failed ({_last_line(result.err)})")
    extracted, model = _load(
        path, kind, result.out, source, ocr=ocr, document=document, docling=docling is not None
    )
    if signs and (model is None or model.signs is None):
        raise ReadError(f"{path}: the reader process gave no signs")
    return extracted, model


_ERRORS = ("ReadError", "DocumentError", "ImportError")
_MEMBERS = {"text", "layout", "warnings", "ocr", "completeness", "document"}


def _raise_error(path: Path, out: bytes, err: bytes) -> None:
    try:
        obj = json.loads(out)
        name, message = obj["error"], obj["message"]
        if name not in _ERRORS or not isinstance(message, str):
            raise ValueError(name)
    except (ValueError, TypeError, KeyError):
        raise ReadError(f"{path}: the reader process failed ({_last_line(err)})") from None
    if name == "DocumentError":
        from .document import DocumentError

        raise DocumentError(message)
    if name == "ImportError":
        raise ImportError(message)
    raise ReadError(message)


def _load(
    path: Path,
    kind: str,
    out: bytes,
    source: bytes,
    *,
    ocr: bool,
    document: bool,
    docling: bool = False,
) -> tuple[Extracted, Any]:
    """Check the result of the child, and build the ``Extracted`` and the ``Document``."""
    from ..canonical import digest, is_nfc
    from ..completeness import check_completeness
    from ..model import PacketError
    from .layout import Layout

    def bad(why: str) -> ReadError:
        return ReadError(f"{path}: the reader process gave a malformed result ({why})")

    try:
        obj = json.loads(out.decode("utf-8", "surrogatepass"))
    except (UnicodeDecodeError, ValueError) as e:
        raise bad("not JSON") from e
    if not isinstance(obj, dict) or set(obj) != _MEMBERS:
        raise bad("members")
    text, warnings, version = obj["text"], obj["warnings"], obj["ocr"]
    if not isinstance(text, str) or not is_nfc(text):
        raise bad("text")
    if not isinstance(warnings, list) or not all(isinstance(w, str) for w in warnings):
        raise bad("warnings")
    if version is not None and not isinstance(version, str):
        raise bad("ocr")
    try:
        completeness = check_completeness(obj["completeness"], text)
        layout = None
        if obj["layout"] is not None:
            layout = Layout.from_dict(obj["layout"])
    except PacketError as e:
        raise bad(str(e)) from e
    if (layout is None) != (kind != "pdf"):
        raise bad("layout")
    if layout is not None and layout.document_sha256 != digest("document", {"text": text}):
        raise bad("layout digest")
    extracted = Extracted(text, layout, tuple(warnings), version, completeness)
    if not document:
        if obj["document"] is not None:
            raise bad("document")
        return extracted, None
    from ..store import key
    from .document import _OPEN_TABLE_READER, Document, DocumentError

    try:
        model = Document.from_dict(obj["document"], text)
    except DocumentError as e:
        raise bad(str(e)) from e
    if docling:
        from ..adapters.docling import reader as docling_reader

        if "docling" not in model.options or model.source != key("source@1", source):
            raise bad("document source")
        # The child gives the version of docling, because this process does not import it
        of_docling = model.reader["version"].partition("+docling.")[2].partition("+tesseract.")[0]
        if not of_docling or model.reader != docling_reader(of_docling, version):
            raise bad("document reader")
        model._verified_reading = model._reading_identity()
        return extracted, model
    want = reader(version)
    names = (want["name"], _OPEN_TABLE_READER)
    if model.source != key("source@1", source) or model.reader["name"] not in names:
        raise bad("document source")
    if model.reader["version"] != want["version"]:
        raise bad("document reader")
    model._verified_reading = model._reading_identity()
    return extracted, model


def serve(line: bytes, source: bytes) -> tuple[int, bytes]:
    """The work of the child: read ``source`` as the request ``line`` says. Give the exit code
    and the bytes for stdout. The child calls it after ``apply_limits``."""
    from .document import DocumentError

    try:
        request = json.loads(line)
        path = Path(request["name"])
        pages, ocr, document = request["pages"], request["ocr"], request["document"]
        artifacts = request.get("artifacts")
        if artifacts is not None and (not isinstance(artifacts, str) or not document):
            raise ValueError("the request is not valid")
        audit = request.get("audit", False)
        if not isinstance(request["name"], str) or type(ocr) is not bool or type(audit) is not bool:
            raise ValueError("the request is not valid")
        signs = request.get("signs", False)
        if type(signs) is not bool or (signs and (document is not True or artifacts is not None)):
            raise ValueError("the request is not valid")
        if audit and (document is not True or artifacts is not None):  # the doubt of a PDF read
            raise ValueError("the request is not valid")
        if type(document) is not bool or not (pages is None or isinstance(pages, list)):
            raise ValueError("the request is not valid")
    except (KeyError, TypeError, ValueError) as e:
        return 1, json.dumps({"error": "ReadError", "message": f"bad request ({e})"}).encode()
    try:
        model = None
        if artifacts is not None:
            from ..adapters.docling import _read_docling_here

            extracted, model = _read_docling_here(
                path, pages, ocr=ocr, artifacts=Path(artifacts), data=source
            )
        elif document:
            from .document import _read_document_here

            extracted, model = _read_document_here(
                path, pages, ocr=ocr, audit=audit, signs=signs, data=source
            )
        else:
            from . import _read_here

            extracted = _read_here(path, pages, data=source, ocr=ocr)
        result = {
            "text": extracted.text,
            "layout": None if extracted.layout is None else extracted.layout.to_dict(),
            "warnings": list(extracted.warnings),
            "ocr": extracted.ocr,
            "completeness": extracted.completeness,
            "document": None if model is None else model.to_dict(),
        }
        return 0, json.dumps(result, ensure_ascii=False).encode("utf-8", "surrogatepass")
    except MemoryError:
        return MEMORY_EXIT, b""
    except (ReadError, DocumentError, ImportError) as e:
        name = next(n for n, t in _types(DocumentError) if isinstance(e, t))
        return 1, json.dumps({"error": name, "message": str(e)}).encode()
    except Exception as e:  # a parser library fault: the parent gets a ReadError
        message = f"{path}: the reader failed ({type(e).__name__}: {e})"
        return 1, json.dumps({"error": "ReadError", "message": message[:2000]}).encode()


def _types(document_error: type) -> tuple[tuple[str, type], ...]:
    return (
        ("ReadError", ReadError),
        ("DocumentError", document_error),
        ("ImportError", ImportError),
    )


def _main() -> int:
    # A parser library can print. So only this file holds the stream of the result, and each other
    # write to stdout goes to stderr.
    result = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    data = sys.stdin.buffer.read()
    line, _, source = data.partition(b"\n")
    try:
        apply_limits(json.loads(line)["limits"])
    except (KeyError, TypeError, ValueError, OSError) as e:
        sys.stderr.write(f"the limits are not valid ({e})\n")
        return 2
    try:
        code, out = serve(line, source)
    except MemoryError:
        return MEMORY_EXIT
    with result:
        result.write(out)
    return code


if __name__ == "__main__":
    sys.exit(_main())
