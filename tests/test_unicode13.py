"""The policy member ``unicode`` and its table (SPEC §2.4, #953)."""

from __future__ import annotations

import hashlib
import re
import time
import unicodedata
from typing import Any

import pytest

import groundgate as gg
from groundgate.unicode13 import first_unsettled, settled, unsettled_in

NEW = "\U00011f02"  # a letter of Unicode 15.0
SCHEMA = {"fields": {"n": {"type": "integer"}}}
POLICY = {"unicode": "13.0"}
CANDIDATE = {"id": "a", "field": "n", "value": 7, "evidence": {"text": "7"}}
SETTLED = [ch for ch in map(chr, range(0x110000)) if settled(ch)]
# over each settled character, the same on Python 3.10 to 3.14 (Unicode 13.0 to 16.0)
PROPERTIES = "014c6ffb9d084341a7dd524dd110b86f689e495a48e1bada3572a8d84cfbc71c"


def _cases(ch: str) -> list[int]:
    """The settled characters of each case of ``ch``, and ``ch`` itself. A later version gives
    U+019B and U+0264 an uppercase letter that the gate refuses in each text."""
    forms = ch + ch.lower() + ch.casefold() + ch.upper() + ch.capitalize()
    return sorted({ord(x) for x in forms if settled(x)})


def test_each_python_reads_a_settled_character_in_the_same_way() -> None:
    """A failure on a new Python: its Unicode version changed an older character. Find the
    character, and decide on it in an issue. Do not change the digest alone."""
    word, digit, space = re.compile(r"\w"), re.compile(r"\d"), re.compile(r"\s")
    sha = hashlib.sha256()
    for ch in SETTLED:
        row = (
            ord(ch), unicodedata.category(ch)[0], unicodedata.category(ch) == "Nd",
            unicodedata.combining(ch), unicodedata.normalize("NFD", ch),
            unicodedata.is_normalized("NFC", ch), unicodedata.decimal(ch, None),
            bool(word.match(ch)), bool(digit.match(ch)), bool(space.match(ch)),
            ch.isspace(), ch.isalnum(), ch.isalpha(), ch.isdigit(), ch.islower(),
            _cases(ch), ch.lower(), ch.casefold(),
            # the lowercase of a sigma reads the characters beside it
            f"A{ch}\u03a3".lower(), f"A\u03a3{ch}A".lower(),
        )  # fmt: skip
        sha.update(repr(row).encode())
    assert sha.hexdigest() == PROPERTIES


def test_the_table_is_unicode_13() -> None:
    """Python 3.10 has Unicode 13.0. A later version assigns more characters, and no fewer."""
    changed = {"\u10fc", "\uab69", "\u1734", "\U0001171e"}
    refused = {ch for ch in map(chr, range(0x110000)) if not settled(ch)}
    assert changed < refused
    unassigned = {ch for ch in map(chr, range(0x110000)) if unicodedata.category(ch) == "Cn"}
    assert unassigned <= refused - changed
    assert not any(ch.isspace() for ch in refused)  # a blank check reads a refused candidate
    if unicodedata.unidata_version == "13.0.0":
        assert unassigned == refused - changed
    assert len(refused) == 830_676


def test_the_search_gives_the_first_character() -> None:
    assert first_unsettled("plain") is None
    assert first_unsettled("café \u0967") is None
    assert first_unsettled(f"é\u10fc{NEW}\u10fc") == 1
    assert unsettled_in({"a": ["b", {NEW: 1}], "c": None}) == NEW
    assert unsettled_in({"a": ["é", 1, True, None, 2.5]}) is None


def test_the_search_reads_a_text_one_time() -> None:
    """830,676 different refused characters: a search for each one takes many minutes."""
    refused = "".join(ch for ch in map(chr, range(0x110000)) if not settled(ch))
    start = time.process_time()
    assert first_unsettled(refused) == 0
    assert first_unsettled("é" + refused[::-1]) == 1
    assert time.process_time() - start < 20  # about 1 second, with room for a slow machine


def test_the_error_gives_the_character_and_its_byte() -> None:
    with pytest.raises(gg.PacketError, match=r"document text has U\+11F02 at byte 3: Unicode 13.0"):
        gg.admit(f"é {NEW}7", SCHEMA, [], POLICY)


PACK = {
    "groundgate_pack": 1, "type": "vocabulary", "id": "own-x-test", "version": "1.0.0",
    "sign": {"loss": ["shortfall", f"loss{NEW}"]},
}  # fmt: skip
PACKED = SCHEMA | {"packs": [{"id": "own-x-test", "version": "1.0.0"}]}


@pytest.mark.parametrize(
    ("name", "extra"),
    [
        ("document source", {"document_source": f"https://a.example/{NEW}"}),
        ("references", {"references": [{"id": NEW, "text": "7"}]}),
        ("references", {"references": [{"id": "r", "text": "7", "source": NEW}]}),
        ("packs", {"schema": PACKED, "packs": [PACK]}),
    ],
)
def test_the_error_names_the_member(name: str, extra: dict[str, Any]) -> None:
    packet: dict[str, Any] = {"schema": SCHEMA, "candidates": [CANDIDATE], **extra}
    with pytest.raises(gg.PacketError, match=rf"^{name}: a string has U\+11F02"):
        gg.admit("7", policy=POLICY, **packet)
    assert gg.admit("7", **packet).decisions[0].outcome == "admitted"


def test_the_packs_of_a_refused_candidate_do_not_read_its_strings() -> None:
    """Unicode 16.0 gives U+0264 the capital U+A7CB, so its fold found the word on Python 3.14
    only."""
    pack = PACK | {"sign": {"loss": ["\u0264oss"]}}
    for cid, codes, packs in (
        ("\u0264oss", (), ("own-x-test",)),
        ("\ua7cboss", ("CANDIDATE_INVALID",), ()),
        (f"\u0264oss {NEW}", ("CANDIDATE_INVALID",), ()),
    ):
        got = gg.admit("7", PACKED, [CANDIDATE | {"id": cid}], POLICY, packs=[pack]).decisions[0]
        assert (got.codes, got.packs) == (codes, packs)
    plain = gg.admit("7", PACKED, [CANDIDATE | {"id": f"\u0264oss {NEW}"}], packs=[pack])
    assert plain.decisions[0].packs == ("own-x-test",)


@pytest.mark.parametrize("form", ["dict", "objects", "profile"])
def test_each_form_of_the_schema_and_the_policy_is_read(form: str) -> None:
    schema = {"fields": {"n": {"type": "integer", "aliases": [NEW]}}}
    args: dict[str, Any] = {"schema": schema, "policy": POLICY}
    if form == "objects":
        args = {"schema": gg.Schema.from_dict(schema), "policy": gg.Policy.from_dict(POLICY)}
    if form == "profile":
        profile = {"groundgate_profile": 1, "id": "t", "version": "1.0.0", **args}
        args = {"schema": None, "policy": None, "profile": profile}
    with pytest.raises(gg.PacketError, match=r"^schema: a string has U\+11F02"):
        gg.admit("7", candidates=[CANDIDATE], **args)


def test_the_members_that_no_rule_reads_are_not_checked() -> None:
    receipt = gg.admit("7", SCHEMA, [CANDIDATE], POLICY, document_id=NEW)
    assert receipt.decisions[0].outcome == "admitted"


def test_a_policy_without_the_member_keeps_its_digest() -> None:
    assert "unicode" not in gg.Policy().to_dict()
    assert gg.Policy.from_dict(POLICY).to_dict()["unicode"] == "13.0"
    plain, checked = (gg.admit("7", SCHEMA, [CANDIDATE], p).to_dict() for p in (None, POLICY))
    assert plain["decisions"] == checked["decisions"]
    assert plain["policy_sha256"] != checked["policy_sha256"]
