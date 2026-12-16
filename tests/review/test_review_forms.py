"""The forms of a review task with two or more choices (#916, docs/design/review.md §8)."""

from __future__ import annotations

import hashlib
import hmac
from pathlib import Path
from typing import Any

import pytest

from groundgate.cli import main
from groundgate.review.serve import FORM_LABEL, FORMS, Review, choice_context
from groundgate.review.tasks import write_tasks
from groundgate.store import FolderStore
from groundgate.store.packets import admit_packet, put_reading

TEXT = (
    "Statement of lending\n"
    "\tLoans\tReturns\n"
    "Operating\t\t\n"
    "North Gate\t8,833\t70,220\n"
    "Fees were 75 in 2025.\n"
)
SCHEMA = {"fields": {"loans": {"type": "number"}, "fees": {"type": "number", "unit": "USD"}}}
POLICY = {
    "format": "review-policy@1",
    "audit": {"rate": "0", "seed": "s"},
    "agree": 1,
    "leads": [],
    "rejected": True,
}
ROOT = Path(__file__).resolve().parents[2]


def at(s: str) -> dict[str, Any]:
    i = TEXT.index(s)
    return {"start": i, "end": i + len(s), "text": s}


# Two loans values that conflict give a task with two choices. One fees value gives a task with
# one choice.
CANDIDATES = [
    {"id": "a", "field": "loans", "value": "8833", "evidence": at("8,833")},
    {"id": "b", "field": "loans", "value": "70220", "evidence": at("70,220")},
    {"id": "f", "field": "fees", "value": "75", "unit": "USD", "evidence": at("75")},
]


def store_with_tasks(root: Path) -> tuple[FolderStore, dict[str, str]]:
    store = FolderStore(root)
    k, _ = admit_packet(store, TEXT, SCHEMA, CANDIDATES, None, None, None)
    tasks = {t["slot"]["field"]: tk for tk, t in write_tasks(store, k, POLICY).tasks}
    return store, tasks


def test_choice_context_reads_the_row_the_column_and_the_group() -> None:
    assert choice_context(TEXT, TEXT.index("8,833")) == {
        "row": "North Gate", "column": "Loans", "group": "Operating",
    }  # fmt: skip
    assert choice_context(TEXT, TEXT.index("70,220"))["column"] == "Returns"


def test_choice_context_without_a_group_row_reads_the_line_above_the_table() -> None:
    text = "Table 4\n\tRate\nSouth\t0.7\n"
    assert choice_context(text, text.index("0.7")) == {
        "row": "South", "column": "Rate", "group": "Table 4",
    }  # fmt: skip


def test_a_value_in_prose_has_no_context() -> None:
    assert choice_context(TEXT, TEXT.index("75")) == {"row": None, "column": None, "group": None}


def test_the_form_context_gives_each_choice_its_place(tmp_path: Path) -> None:
    store, tasks = store_with_tasks(tmp_path / "store")
    with store:
        view = Review(store, "ana", form="context").view(tasks["loans"])
        assert view["form"] == "context"
        assert [c["context"]["column"] for c in view["choices"]] == ["Loans", "Returns"]
        assert Review(store, "ana").view(tasks["loans"])["form"] == "today"
        assert "context" not in Review(store, "ana").view(tasks["loans"])["choices"][0]


def test_a_task_with_one_choice_keeps_the_form_today(tmp_path: Path) -> None:
    store, tasks = store_with_tasks(tmp_path / "store")
    with store:
        for form in FORMS:
            assert Review(store, "ana", form=form).view(tasks["fees"])["form"] == "today"


def test_the_form_mixed_comes_from_a_keyed_hash_of_the_task_key(tmp_path: Path) -> None:
    store, tasks = store_with_tasks(tmp_path / "store")
    tk, key = tasks["loans"], b"k" * 16
    digest = hmac.new(key, FORM_LABEL + tk.encode("ascii"), hashlib.sha256).digest()
    with store:
        mixed = Review(store, "ana", form="mixed", form_key=key)
        assert mixed.view(tk)["form"] == FORMS[int.from_bytes(digest[:8], "big") % 3]
        # with no key, each Review has a new secret key: the proposals do not give the form
        one, two = (Review(store, "ana", form="mixed") for _ in range(2))
        assert one._form_key != two._form_key and len(one._form_key) == 32
        with pytest.raises(ValueError, match="16 bytes"):
            Review(store, "ana", form="mixed", form_key=b"short")


def test_the_form_place_marks_no_value_in_the_frame_of_an_html_source(tmp_path: Path) -> None:
    page = tmp_path / "lease.html"
    page.write_text("<p>Rent 2,450</p><p>Deposit 4,900</p>", "utf-8")
    store = FolderStore(tmp_path / "store")
    with store:
        reading, doc = put_reading(store, page)
        schema = {"fields": {"rent": {"type": "integer", "unit": "USD"}}}
        cands = []
        for n, text in enumerate(("2,450", "4,900")):
            i = doc.text.index(text)
            cands.append({"id": f"c{n}", "field": "rent", "value": text.replace(",", ""),
                          "unit": "USD", "evidence": {"start": i, "end": i + 5}})  # fmt: skip
        k, _ = admit_packet(store, doc.text, schema, cands, None, "lease", reading=reading)
        (tk,) = [t for t, _ in write_tasks(store, k, POLICY).tasks]
        for form, note in (("place", "The original page has no mark in this form."),
                           ("today", "The box in the original page marks the value.")):  # fmt: skip
            review = Review(store, "ana", form=form)
            view = review.view(tk)
            assert view["form"] == form and view["view"]["note"] == note
            html = review.frame(view["view"]["frame"].removeprefix("/frame/"))
            assert html is not None and ("<mark" in html) == (form == "today")


def test_an_unknown_form_is_refused(tmp_path: Path, capsys: Any) -> None:
    store, _ = store_with_tasks(tmp_path / "store")
    with store, pytest.raises(ValueError, match="the form must be one of"):
        Review(store, "ana", form="other")
    with pytest.raises(SystemExit):
        main(["review", "serve", "--store", str(tmp_path), "--reviewer", "ana",
              "--form", "other"])  # fmt: skip
    assert "--form" in capsys.readouterr().err


def test_the_page_shows_no_choice_of_the_form_place_before_a_selection() -> None:
    """The form place hides the choices and the marks, and refuses a choice key, until a
    selection on the page."""
    page = (ROOT / "src" / "groundgate" / "review" / "review.js").read_text("utf-8")
    assert 'st.hidden = task.form === "place";' in page
    assert "if (st.hidden && /^([1-9]|y|s|r)$/.test(k))" in page
    assert 'document.addEventListener("selectionchange"' in page
    css = (ROOT / "src" / "groundgate" / "review" / "review.css").read_text("utf-8")
    assert ".hide-marks mark" in css and ".hide-marks .page .box" in css
    assert ".hide-marks .crops { display: none; }" in css  # the OCR crop of each place
