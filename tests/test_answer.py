"""The number report of a cited answer (SPEC §4.21, #941)."""

import contextlib
import json
import random
import re
import unicodedata
from itertools import pairwise
from pathlib import Path
from typing import Any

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
between 5|5 - 7|5 million(6)"""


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
        ("5%-7%", "It is 5% to 7%."),
        ("$2 million - $3 million", "It is $2 million to $3 million."),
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
    check("\u00e9" * 32_768, "b" * 262_144)
    for answer, *texts in (
        ["a" * 65_537],
        ["\u00e9" * 32_769],
        ["a", *["b"] * 129],
        ["a", "b" * 262_145],
        ["a", "\u00e9" * 131_073],
        ["a", "b" * 262_143, "cc"],
        ["a", "5 books " * 10_001],
        ["5 x " * 10_001],
        ["5 x " * 5_001, "5 x " * 5_000],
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


def assert_each_number_in_one_entry(answer: str, report: dict[str, Any]) -> None:
    """Nothing is dropped with no sign: each number of the answer is in ``numbers``, in
    ``markers`` or in ``not_checked``, and no two entries of ``numbers`` overlap."""
    spans = [(x["start"], x["end"]) for x in report["numbers"]]
    assert all(a[1] <= b[0] for a, b in pairwise(spans)), answer
    rest = bytearray(answer.encode())
    for x in [*report["numbers"], *report["markers"], *report["not_checked"]]:
        rest[x["start"] : x["end"]] = b" " * (x["end"] - x["start"])
    assert not any(ch.isnumeric() for ch in rest.decode()), answer


PARTS = """5 7 -3 1/2 \u00bd two half hundred million $ USD CAD % mg mg/kg mg/m\u00b2 per kg and to
- \u2013 between about ( ) (5) 6-7 2025-07-01 July May. 1, 2025 \u00a7 A4 * ** _ 1. (P1) (P1,P2) one
a point \u00a5 5% $5 \u20ac6 k bn \u0665 , . ; \u2022 at least or more no 000 \u00a3000 \u00a3m 'x'
3rd p.m. o'clock dozen twice days day""".split()  # noqa: SIM905


@pytest.mark.parametrize("seed", range(4))
def test_a_mixed_text_drops_no_number(seed: int) -> None:
    pick = random.Random(seed)
    for _ in range(500):
        answer = "".join(
            pick.choice(PARTS) + pick.choice([" ", " ", " ", "\n", "\t", "", "  "])
            for _ in range(pick.randrange(1, 14))
        )
        if answer.strip():
            passages = [{"id": "P1", "text": answer}, {"id": "P2", "text": "a"}]
            report = check_numbers(answer, passages, language="en")
            assert_each_number_in_one_entry(answer, report)


@pytest.mark.parametrize("piece", ["5 ", "5, ", "5-7 ", "up to 5 ", "5 to 7 ", "between 5 and 7 "])
def test_a_dense_text_reads_only_the_numbers_beside_each_number(
    piece: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A window of 500 characters can hold 250 numbers, and each one was read for each number."""
    from groundgate import text as text_module

    read, tokens = 0, text_module.tokens

    def counted(*args: Any, **kwargs: Any) -> Any:
        nonlocal read
        found = tokens(*args, **kwargs)
        read += len(found)
        return found

    monkeypatch.setattr(text_module, "tokens", counted)
    numbers = check_numbers(piece * 1000, [], language="en")["numbers"]
    assert len(numbers) >= 1000
    assert 0 < read <= 4 * len(numbers)


def test_the_read_stops_at_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    from groundgate.answer import MAX_EXPRESSIONS, _Reader

    calls, one = 0, _Reader._read

    def counted(self: Any, i: int, j: int) -> Any:
        nonlocal calls
        calls += 1
        return one(self, i, j)

    monkeypatch.setattr(_Reader, "_read", counted)
    with pytest.raises(ValueError, match="more than 10000 numbers"):
        check_numbers("a", [{"id": "P1", "text": "5 " * 100_000}], language="en")
    assert calls == MAX_EXPRESSIONS + 1


@pytest.mark.parametrize(
    "piece",
    ["a ", "5-7 ", "two ", "*5* ", "\n", "\t\n", "5\n", "May 5, 2024 ", "a. ", "1. a\n",
     "(in millions)\n\t\n", "$m\t\n", "*", "x"],
)  # fmt: skip
def test_a_text_of_many_words_needs_little_memory(piece: str) -> None:
    """One object for each word took about 600 bytes, so a text of 1 MB took 330 MB."""
    import tracemalloc

    text = "5 " + piece * (100_000 // len(piece))
    check_numbers("5", [{"id": "P1", "text": "5 " + piece}], language="en")  # the tables that stay
    tracemalloc.start()
    try:
        with contextlib.suppress(ValueError):  # more than 10,000 numbers
            check_numbers("5", [{"id": "P1", "text": text}], language="en")
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 100 * len(text)


def test_a_row_that_many_headings_reach_needs_little_memory() -> None:
    import tracemalloc

    text = "5\n" + "$m " * 40_000 + "\n\t5\n"
    tracemalloc.start()
    try:
        report = check_numbers("5", [{"id": "P1", "text": text}], language="en")
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert report["numbers"][0]["match"] == {"id": "P1", "start": 0, "end": 1}
    assert peak < 40 * len(text)


def test_the_search_for_dates_stops_at_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    from groundgate import answer

    read = 0
    dates = answer._dates

    def counted(*args: Any) -> Any:
        nonlocal read
        for found in dates(*args):
            read += 1
            yield found

    monkeypatch.setattr(answer, "_dates", counted)
    with pytest.raises(ValueError, match="more than 10000 numbers"):
        check_numbers("5", [{"id": "P1", "text": "May 5, 2024 " * 20_000}], language="en")
    assert read < 10_100


def test_words_far_from_a_number_cost_no_work() -> None:
    """500,000 words with no number took 11 seconds. Four words before and after a number stay."""
    from groundgate.answer import _runs

    assert not list(_runs("a " * 100_000))
    text = "a b c d e f 5 g h i j k l half m n"
    assert " ".join(r.word for r in _runs(text)) == "c d e f 5 g h i j k l half m n"
    assert " ".join(r.word for r in _runs("a b c d e " + text)) == "c d e f 5 g h i j k l half m n"


@pytest.mark.parametrize(
    "extra", ["\u03b1", "\u00e9", "\u0332", "\u200b", "\u00ad", "\u00b2", "\u0663"]
)
def test_a_changed_unit_or_scale_supports_no_other_number(extra: str) -> None:
    """One more code point in a listed word, or beside it. The number does not lose the word."""
    voc = BASE_VOCABULARY
    after = [s for _, suffixes in voc.units.values() for s in suffixes if s[0] != "-"]
    after += [n for names, _ in voc.CURRENCY_NAMES.values() for n in names]
    after += [*voc.CURRENCY_NAMES, *voc._SCALE_EXP, "per cent", "dozen", "k", "bn", "half", "pm"]
    before = [p for prefixes, _ in voc.units.values() for p in prefixes] + list(voc.CURRENCY_NAMES)
    texts = [f"5 {w}{extra}" for w in after] + [f"{w}{extra} 5" for w in before]
    texts += [f"{extra}{w} 5" for w in before if unicodedata.category(extra)[0] != "M"]
    if unicodedata.category(extra)[0] == "M" or unicodedata.category(extra) == "Cf":
        texts += [f"5 {w[0]}{extra}{w[1:]}" for w in after if len(w) > 1]
    for text in texts:
        passage = {"id": "P1", "text": unicodedata.normalize("NFC", f"The value is {text} here.")}
        for answer in ("It is 5.", *(f"It is 5 {w}." for w in after if w in text)):
            report = check_numbers(answer, [passage], language="en")
            assert report["status"] == "refused", (answer, text)


def test_no_form_of_a_unit_or_a_scale_supports_the_bare_number() -> None:
    """Each unit form, currency name and scale word, in three cases. A form that the reader does not
    know as a unit would leave a bare number, and a wrong answer would then have support."""
    voc = BASE_VOCABULARY
    before = [p for prefixes, _ in voc.units.values() for p in prefixes] + list(voc.CURRENCY_NAMES)
    after = [s for _, suffixes in voc.units.values() for s in suffixes] + list(voc.CURRENCY_NAMES)
    after += [n for names, _ in voc.CURRENCY_NAMES.values() for n in names]
    after += [w + s for w in voc._SCALE_EXP for s in ("", "s")]
    after += ["per cent", "dollar", "euro", "hundred", "dozen", "k", "m", "bn"]
    texts = [f"{w}{gap}5" for w in before for gap in ("", " ")]
    texts += [f"5{gap}{w}" for w in after for gap in ("", " ")]
    for text in texts:
        for form in (text, text.upper(), text.lower(), text.title()):
            passage = {"id": "P1", "text": f"The value is {form} here."}
            assert check_numbers("It is 5.", [passage], language="en")["status"] == "refused", form


@pytest.mark.parametrize("dash", [" to ", " - ", " \u2013 ", "-", "\u2013"])
@pytest.mark.parametrize("mark", [" pm", " p.m.", "pm", "p.m.", " A.M.", " o'clock"])
@pytest.mark.parametrize("hour", ["6", "6:30"])
def test_one_end_of_a_time_range_has_no_support(hour: str, mark: str, dash: str) -> None:
    """A dropped end gave support with "p.m.", because its dot looked like the end of a sentence."""
    first, last = hour + mark, "8" + mark
    passage = [{"id": "P1", "text": f"Open {first}{dash}{last} each day."}]
    for answer in (first, last, hour):
        report = check_numbers(f"It opens at {answer} each day.", passage, language="en")
        assert report["status"] == "refused", answer
    same = check_numbers(f"It is open {first}{dash}{last} each day.", passage, language="en")
    assert same["status"] == "supported"


@pytest.mark.parametrize(
    "text", ["6 p.m. We close at 8 p.m.", "6 p.m.\n\n- 8 p.m.", "6 p.m., 8 p.m."]
)
def test_two_times_that_are_no_range(text: str) -> None:
    report = check_numbers("It is 6 p.m. now.", [{"id": "P1", "text": text}], language="en")
    assert report["status"] == "supported"
