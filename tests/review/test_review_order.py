"""The order of the queue of the review page (#915, docs/design/review.md §8)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from groundgate.cli import main
from groundgate.review import serve
from groundgate.review.serve import ORDERS, Review
from groundgate.review.tasks import write_tasks
from groundgate.store import FolderStore
from groundgate.store.packets import admit_packet

ROOT = Path(__file__).resolve().parents[2]
TEXT = (
    "Fees were 75 in 2025.\n"
    "Net income was 310 thousand in 2025.\n"
    "Cost was $40 in 2025, not euro.\n"
    "Revenue was 4,200 thousand in 2025.\n"
)
SCHEMA = {
    "fields": {
        "fees": {"type": "number", "unit": "USD"},
        "net_income": {"type": "number"},
        "cost": {"type": "number", "unit": "USD"},
        "revenue": {"type": "number"},
    }
}
EVERY = {
    "format": "review-policy@1",
    "audit": {"rate": "1", "seed": "s"},
    "agree": 1,
    "leads": [],
    "rejected": True,
}


def at(s: str) -> dict[str, Any]:
    i = TEXT.index(s)
    return {"start": i, "end": i + len(s), "text": s}


# In page order: fees with no unit item (PART_MISSING), an admitted net income (an audit task),
# a cost with a unit item that fails (UNIT_CITATION_INVALID) and two revenue values that conflict.
CANDIDATES = [
    {"id": "f1", "field": "fees", "value": "75", "unit": "USD", "evidence": at("75")},
    {"id": "n1", "field": "net_income", "value": "310000", "evidence": at("310 thousand")},
    {"id": "k1", "field": "cost", "value": "40", "unit": "USD",
     "evidence": [at("40"), {"role": "unit", "text": "euro"}]},
    {"id": "c1", "field": "revenue", "value": "4200000", "evidence": at("4,200 thousand")},
    {"id": "c2", "field": "revenue", "value": "4200", "evidence": at("4,200 thousand")},
]  # fmt: skip


def store_with_tasks(root: Path) -> tuple[FolderStore, dict[str, str]]:
    store = FolderStore(root)
    k, _ = admit_packet(store, TEXT, SCHEMA, CANDIDATES, None, None, None)
    tasks = {t["slot"]["field"]: tk for tk, t in write_tasks(store, k, EVERY).tasks}
    return store, tasks


def fields(review: Review, tasks: dict[str, str], name: Any = None) -> list[str]:
    by_key = {tk: f for f, tk in tasks.items()}
    if name is not None:
        by_key = {name(tk): f for tk, f in by_key.items()}
    return [by_key[t["task"]] for t in review.queue(name)["tasks"]]


def test_the_order_conflicts_puts_the_conflicts_first_and_keeps_the_blind_task(
    tmp_path: Path,
) -> None:
    store, tasks = store_with_tasks(tmp_path / "store")
    with store:
        page = Review(store, "ana", order="page")
        conflicts = Review(store, "ana")
        assert page.docs[next(iter(page.docs))].by_key[tasks["net_income"]][1]["mode"] == "audit"
        assert fields(page, tasks) == ["fees", "net_income", "cost", "revenue"]
        # the conflict, the failed unit citation, the rest; the audit task keeps its place
        assert fields(conflicts, tasks) == ["revenue", "net_income", "cost", "fees"]


def test_each_task_appears_one_time_in_each_order(tmp_path: Path) -> None:
    store, tasks = store_with_tasks(tmp_path / "store")
    with store:
        for order in ORDERS:
            listed = [t["task"] for t in Review(store, "ana", order=order).queue()["tasks"]]
            assert sorted(listed) == sorted(tasks.values())


def test_a_blind_task_has_the_same_place_in_each_order(tmp_path: Path) -> None:
    """The order of the named queue of the page reads the task IDs. A blind task keeps its place
    of the page order with each key of the IDs, so the order tells nothing about it."""
    store, tasks = store_with_tasks(tmp_path / "store")
    with store:
        page = Review(store, "ana", order="page")
        conflicts = Review(store, "ana", order="conflicts")
        for n in range(8):
            key = bytes([n + 1]) * 32

            def name(store_key: str, key: bytes = key) -> str:
                return serve.task_id(key, store_key)

            a, b = fields(page, tasks, name), fields(conflicts, tasks, name)
            assert a.index("net_income") == b.index("net_income")
            assert sorted(a) == sorted(b)


def test_an_unknown_order_is_refused(tmp_path: Path) -> None:
    store, _ = store_with_tasks(tmp_path / "store")
    with store, pytest.raises(ValueError, match="the order must be one of"):
        Review(store, "ana", order="random")


def test_review_serve_refuses_an_unknown_order(tmp_path: Path, capsys: Any) -> None:
    with pytest.raises(SystemExit):
        main(["review", "serve", "--store", str(tmp_path), "--reviewer", "ana",
              "--order", "random"])  # fmt: skip
    assert "--order" in capsys.readouterr().err


def _score() -> Any:
    """bench/review_order/score.py, by its path: bench/score.py has the same module name."""
    import importlib.util

    path = ROOT / "bench" / "review_order" / "score.py"
    spec = importlib.util.spec_from_file_location("review_order_score", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_results_file_is_the_output_of_its_script() -> None:
    score = _score()
    saved = (ROOT / "bench" / "review_order" / "results.json").read_text(encoding="utf-8")
    assert saved == score.encoded(score.results(ROOT / "bench"))


def test_the_table_of_the_docs_comes_from_the_results_file() -> None:
    import json

    score = _score()
    saved = json.loads((ROOT / "bench" / "review_order" / "results.json").read_text("utf-8"))
    doc = (ROOT / "docs" / "design" / "review.md").read_text(encoding="utf-8")
    found = re.search(r"  \| Tasks \| Count \|.*?\n(?:  \|.*\n)+", doc)
    assert found is not None
    assert "".join(line[2:] + "\n" for line in found.group(0).splitlines()) == score.table_of(saved)
