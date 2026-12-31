"""The monthly release watch of the bench readers (bench/readers/watch.py, #887). No network."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

READERS = Path(__file__).resolve().parents[1] / "bench" / "readers"
sys.path[:0] = [str(READERS)]  # not a package

import watch  # noqa: E402  (bench/readers/watch.py)

PDF = {"name": "pdf", "pypi": "pdf", "pin": "5.14.0", "licence": "MIT"}
OCR = {"name": "ocr", "github": "o/ocr", "pin": "5.5.2", "licence": "Apache-2.0"}


def index(version: str = "5.15.2", when: str = "2026-11-09T15:32:35Z", **info: Any) -> Any:
    answers = {
        "https://pypi.org/pypi/pdf/json": {
            "info": {"version": version, "license": "MIT", **info},
            "urls": [{"upload_time_iso_8601": when}],
        },
        "https://api.github.com/repos/o/ocr/releases/latest": {
            "tag_name": "v5.5.2", "published_at": "2025-12-26T00:00:00Z",
        },
        "https://api.github.com/repos/o/ocr/license?ref=v5.5.2": {  # at the tag of the release
            "license": {"spdx_id": "Apache-2.0"},
        },
    }  # fmt: skip
    return answers.__getitem__


def rows(get: Any) -> list[dict[str, Any]]:
    readers = [PDF, OCR]
    return watch.compare(readers, [watch.newest(r, get) for r in readers])


def test_only_a_newer_release_is_listed() -> None:
    (row,) = rows(index())
    assert row == {"name": "pdf", "pin": "5.14.0", "version": "5.15.2", "date": "2026-11-09",
                   "licence": "MIT", "old_licence": "MIT"}  # fmt: skip
    text = watch.body([row])
    assert "| pdf | 5.14.0 | 5.15.2 | 2026-11-09 | MIT |" in text
    assert "changed" not in text


@pytest.mark.parametrize("version", ["5.14.0", "5.14", "5.9.9", "4.99"])
def test_an_equal_or_older_release_is_not_listed(version: str) -> None:
    assert rows(index(version)) == []


@pytest.mark.parametrize("version", ["5.14.1", "5.100", "6"])
def test_the_numbers_are_compared_as_numbers(version: str) -> None:
    assert len(rows(index(version))) == 1


def test_a_changed_licence_is_told() -> None:
    text = watch.body(rows(index(license_expression="AGPL-3.0-only")))
    assert "**The licence text of pdf changed**, from `MIT` to `AGPL-3.0-only`" in text


def test_the_text_of_an_index_cannot_write_markdown() -> None:
    (row,) = rows(index(license="\n[x](http://y) @someone | `a` <b>\nline two"))
    assert row["licence"] == "x(http//y) someone  a b"
    assert rows(index(license="z" * 500))[0]["licence"] == "z" * 80
    assert rows(index(license=None))[0]["licence"] == "unknown"


@pytest.mark.parametrize(
    ("version", "when"),
    [("latest", "2026-11-09"), ("5.15 @someone", "2026-11-09"), ("5.15.2\n", "2026-11-09"),
     ("5.15.2", "soon"), ("9" * 80, "2026-11-09")],
)  # fmt: skip
def test_a_strange_release_stops_the_run(version: str, when: str) -> None:
    with pytest.raises(watch.WatchError, match="pdf: the newest release"):
        rows(index(version, when))


def test_the_list_names_the_readers_of_the_bench_with_their_pins() -> None:
    results = json.loads((READERS / "results.json").read_text(encoding="utf-8"))
    versions = {name: {version} for name, version in results["host"]["packages"].items()}
    for found in results["sets"].values():
        for reader in found["readers"].values():
            packages = reader.get("run", {}).get("host", {}).get("packages", {})
            for name, version in packages.items():
                # 2.16.0+cpu is a build of the release 2.16.0
                versions.setdefault(name, set()).add(version.partition("+")[0])
            for used in reader["versions"]:
                _, mark, version = used["version"].partition("+tesseract.")
                if mark:
                    versions.setdefault("tesseract", set()).add(version)
    # A set read on another host can use an older version than the watch pin.
    # Compare to the newest recorded release, independent of the order of the sets.
    pins = {r["name"]: r["pin"] for r in watch.load()}
    assert pins.keys() == versions.keys()
    for name, pin in pins.items():
        assert pin in versions[name]
        assert watch.order(pin) == max(map(watch.order, versions[name]))


@pytest.mark.parametrize(
    ("change", "message"),
    [({"format": "x@1"}, "format"), ({"readers": [{**PDF, "github": "a/b"}]}, "one of"),
     ({"readers": [{"name": "pdf", "pypi": "pdf", "pin": "1"}]}, "needs name"),
     ({"readers": [{**PDF, "pypi": "../x?y"}]}, "not a package")],
)  # fmt: skip
def test_a_wrong_list_stops_the_run(tmp_path: Path, change: Any, message: str) -> None:
    path = tmp_path / "tracked.json"
    path.write_text(json.dumps({"format": watch.FORMAT, "readers": [PDF], **change}))
    with pytest.raises(watch.WatchError, match=message):
        watch.load(path)


def test_the_issue_of_the_month_is_updated_or_opened() -> None:
    title = "New releases of the bench readers, 2026-12"
    calls: list[tuple[list[str], str]] = []

    def gh(listed: list[dict[str, Any]]) -> Any:
        def call(args: list[str], text: str) -> str:
            calls.append((args, text))
            return json.dumps(listed) if args[1] == "list" else "https://example.test/7\n"

        return call

    other = {"number": 3, "title": "New releases of the bench readers, 2026-11"}
    assert watch.write_issue("2026-12", "text", gh([other])) == "https://example.test/7"
    assert calls[0][0][calls[0][0].index("--app") + 1] == "github-actions"
    assert calls[1][0][:4] == ["issue", "create", "--title", title] and calls[1][1] == "text"
    calls.clear()
    assert watch.write_issue("2026-12", "new", gh([other, {"number": 5, "title": title}]))
    assert calls[1] == (["issue", "edit", "5", "--body-file", "-"], "new")
    assert len(calls) == 2


def test_no_new_release_opens_no_issue(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def never(*args: Any) -> str:
        raise AssertionError("no issue")

    monkeypatch.setattr(watch, "load", lambda: [PDF])
    monkeypatch.setattr(watch, "newest", lambda r: {"version": r["pin"], "date": "", "licence": ""})
    monkeypatch.setattr(watch, "write_issue", never)
    assert watch.main(["--month", "2026-12", "--open"]) == 0
    assert capsys.readouterr().out == ""
    with pytest.raises(SystemExit):
        watch.main(["--open"])
