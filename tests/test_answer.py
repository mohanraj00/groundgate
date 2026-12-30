"""The number report of a cited answer (SPEC §4.21, #941)."""

import json
import re
from itertools import pairwise
from pathlib import Path

import pytest

from groundgate.answer import check_numbers
from groundgate.text import BASE_VOCABULARY, vocabulary

ROOT = Path(__file__).resolve().parent.parent
VECTORS = sorted((ROOT / "conformance" / "answers").glob("*.json"))


@pytest.mark.parametrize("path", VECTORS, ids=lambda p: p.stem)
def test_vector(path: Path) -> None:
    v = json.loads(path.read_text(encoding="utf-8"))
    if v["expected"].get("error"):
        with pytest.raises((ValueError, TypeError)):
            check_numbers(**v["input"])
        return
    assert check_numbers(**v["input"]) == v["expected"]


def supported(answer: str, passage: str) -> bool:
    report = check_numbers(answer, [{"id": "P1", "text": passage}], language="en")
    assert report["numbers"]
    return bool(report["status"] == "supported")


ANOTHER_NUMBER = """No more than 5 books|5-7 books|5% of books|5,5 books|1.5 books|5e3 books
5 books or more|five hundred books
one hundred and five books|twenty-five books|5 1/2 books|5 and a half books
5\u00bd books|5 \u00bd books|5 / 7|5 million books|5 dozen books|5k books|5 bn books|-5 books
minus 5 books|(5) books|5th book|section 5.1|5:30|5 pm|5 p.m. today|5 o'clock|May 5|Jan. 5|5 May
May 5, 2025|2025-05-05|Rs. 5|5 USD|US$5|HK$5|HK$ 5|\u00a55|5 \u00a5|5 days|two-fifths|5\u00d77
5\u00b2|5 point 2|1 005 books|5 000 books|A5|A-5|#5|5 mg/kg|5 per cent|\u0665 books|\u2464 books
$5|5+|2*5|5**2|between 5 and 7 books|about 5 books|5. Books|2 thousand and 5|2 thousand 5|5 -7
between 5"""


@pytest.mark.parametrize("passage", re.split(r"[|\n]", ANOTHER_NUMBER))
def test_another_number_does_not_support_5(passage: str) -> None:
    assert not supported("You can borrow 5 books.", passage)


@pytest.mark.parametrize(
    ("answer", "passage"),
    [
        ("up to 5 books", "no more than 5 books"),
        ("five days", "a 5-day loan"),
        ("$1.2 million", "It is $1,200,000."),
        ("$1.2M", "It is $1.2 million."),
        ("5 per cent", "It is 5%."),
        ("5 dollars", "It is $5."),
        ("5\u20137", "5\u20137 books"),
        ("a dozen", "It has a dozen books."),
        ("- 5 books", "You get 5 books."),
        ("5, books", "5,\nbooks"),
        ("5 books", "Books: 5\n- 3 cards"),
        ("5 books", "It has a hundred and. 5 books are new."),
    ],
)
def test_the_same_number_in_another_form(answer: str, passage: str) -> None:
    assert supported(answer, passage)


@pytest.mark.parametrize("answer", ["between 5", "3 to 5 to 7"])
def test_a_range_with_no_one_other_end_is_a_form(answer: str) -> None:
    report = check_numbers(answer, [], language="en")
    five = next(x for x in report["numbers"] if x["value"] == "5")
    assert (five["kind"], five["other"], five["code"]) == ("form", None, "number_unclear")


def test_the_limits() -> None:
    def check(answer: str, *texts: str) -> None:
        passages = [{"id": f"P{n}", "text": t} for n, t in enumerate(texts)]
        check_numbers(answer, passages, language="en")

    check("a" * 65_536, *["b"] * 128)
    check("\u00e9" * 32_768, "b" * 1_048_576)
    for answer, *texts in (
        ["a" * 65_537],
        ["\u00e9" * 32_769],
        ["a", *["b"] * 129],
        ["a", "b" * 1_048_577],
        ["a", "\u00e9" * 524_289],
        ["a", "b" * 1_048_575, "cc"],
        ["a", "5 books " * 10_001],
        ["a", " "],
        ["\ud800"],
        ["a", "\ud800"],
    ):
        with pytest.raises(ValueError):
            check(answer, *texts)


@pytest.mark.parametrize(
    "passages",
    [None, "P1", {}, ["P1"], [{"id": "P1"}], [{"id": 1, "text": "a"}], [{"id": "P1", "text": 5}],
     [{"id": "P1", "text": "a", "cited": True}], [{"id": "", "text": "a"}],
     [{"id": "P" * 129, "text": "a"}], [{"id": "P1\n", "text": "a"}]],
)  # fmt: skip
def test_invalid_passages(passages: object) -> None:
    with pytest.raises(ValueError):
        check_numbers("5", passages, language="en")  # type: ignore[arg-type]


def test_it_reads_the_base_vocabulary_and_leaves_the_context() -> None:
    before = vocabulary()
    check_numbers("5", [], language="en")
    assert before is vocabulary() is BASE_VOCABULARY


def test_each_number_character_is_in_one_entry() -> None:
    """Nothing is dropped with no sign: each number of the answer is in ``numbers``, in
    ``markers`` or in ``not_checked``, and no two entries of ``numbers`` overlap."""
    answer = (
        "1. **Pay** $5, 2 1/2 days (P1), or 3-4 weeks.\n2) On 1 July 2025 at 6 p.m. use A4.\n"
        "CAD $7 for one hundred and 5 books, 10 mg/kg, HK$ 9, \u0665, 1e5 and x\u00b2."
    )
    report = check_numbers(answer, [{"id": "P1", "text": "a"}], language="en")
    data = answer.encode()
    spans = [(x["start"], x["end"]) for x in report["numbers"]]
    assert all(a[1] <= b[0] for a, b in pairwise(spans))
    rest = bytearray(data)
    for x in [*report["numbers"], *report["markers"], *report["not_checked"]]:
        rest[x["start"] : x["end"]] = b" " * (x["end"] - x["start"])
    assert not any(ch.isnumeric() for ch in rest.decode())
