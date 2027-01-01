"""The change pairs of the reader bench (#883)."""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

READERS = Path(__file__).parents[1] / "bench" / "readers"
sys.path.insert(0, str(READERS))
import change_pairs  # noqa: E402

ROWS = list(change_pairs.pairs(change_pairs.load()))


def test_the_set_has_thirty_pairs_of_each_kind() -> None:
    kinds = Counter(pair.kind for pair in ROWS)
    assert kinds == {"recapture": 30, "recapture: scan": 10, "amendment": 31, "move": 30}
    assert len({pair.id for pair in ROWS}) == 101


def printed(lines: list[str], fact: list[str]) -> bool:
    """True if the lines print the value of the fact at its label, or in its row and column."""
    label, key, at = fact
    value = at[at.index("[") + 1 : at.index("]")]
    if key is None:
        words = at.replace("[", "").replace("]", "")
        return any(re.match(re.escape(words) + r"\b", line) for line in lines)
    table = [[c.strip() for c in x.strip("| ").split("|")] for x in lines if x.startswith("|")]
    return any(row[0] == label and row[table[0].index(key)] == value for row in table)


def test_each_hand_written_result_agrees_with_the_texts() -> None:
    """The new edition does not print a fact exactly when the fact is in ``lost``. This test reads
    no PDF, and it runs no part of groundgate."""
    docs = change_pairs.load()["documents"]
    for pair in ROWS:
        old = docs[pair.document]["lines"]
        assert (pair.lines == old) == pair.kind.startswith("recapture")
        if pair.kind == "move":
            assert sorted(pair.lines) == sorted(old)
        facts = docs[pair.document]["facts"]
        assert all(printed(old, fact) for fact in facts.values())
        gone = [name for name, fact in facts.items() if not printed(pair.lines, fact)]
        assert gone == pair.lost, pair.id


def test_each_outcome_has_one_count() -> None:
    pair = change_pairs.Pair("p", "amendment", "fees", "old", [], ["a", "b", "c"])
    report = {"a": ["lost", None], "b": ["moved", None], "c": ["changed_decision", None],
              "d": ["same", None], "e": ["lost", None],
              "f": ["not_checked", "capture"]}  # fmt: skip
    counts, other = change_pairs.count(pair, {"facts": dict.fromkeys("abcdefg"), "report": report})
    assert counts == {
        "pairs": 1, "facts": 7, "admitted": 6, "changed": 3, "changed_right": 1,
        "missed_change": 1, "changed_other": 1, "unchanged": 3, "unchanged_right": 1,
        "false_lost": 1, "unchanged_other": 1,
    }  # fmt: skip
    assert [row["fact"] for row in other] == ["b", "c", "e", "f"]
    assert json.dumps(other)


def test_the_published_counts_are_of_this_set() -> None:
    found = json.loads((READERS / "results.json").read_text(encoding="utf-8"))["change_pairs"]
    assert found["set_sha256"] == change_pairs.set_digest()
    for result in found["readers"].values():
        assert {k: c["pairs"] for k, c in result["kinds"].items()} == Counter(p.kind for p in ROWS)


def test_the_pdf_reader_on_one_pair_of_each_kind() -> None:
    """The published row of these pairs: no false lost quote and no missed change."""
    want = {"recapture-fees-size": {"same", "moved"}, "amendment-fees-2": {"same", "lost"},
            "move-fees-1": {"same", "moved"}}  # fmt: skip
    for pair in ROWS:
        if pair.id in want:
            found = change_pairs.check("pdf", pair)
            counts, other = change_pairs.count(pair, found)
            assert counts["admitted"] == 9 and other == []
            assert {outcome for outcome, _ in found["report"].values()} <= want.pop(pair.id)
    assert want == {}
