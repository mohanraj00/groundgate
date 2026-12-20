"""Canonical JSON (RFC 8785), digests, and UTF-8 byte offsets (SPEC §2.2, §6)."""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from bisect import bisect_right
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

SPEC_VERSION = "1.0"
SAFE_INT = 2**53 - 1
MAX_DEPTH = 500  # the nesting depth of an input: the input itself is depth 1 (SPEC §6, #955)
MAX_NESTING = MAX_DEPTH + 12  # a digest and a stored object hold an input some levels lower
_SURROGATE = re.compile(r"[\ud800-\udfff]")
_NOT_ASCII = re.compile(r"[^\x00-\x7f]")


def is_nfc(text: str) -> bool:
    return unicodedata.is_normalized("NFC", text)


def _number(x: float) -> str:
    """ECMAScript Number.prototype.toString for a finite float."""
    if not math.isfinite(x):
        raise ValueError("NaN and infinities are not permitted in canonical JSON")
    if x == 0:
        return "0"
    if x < 0:
        return "-" + _number(-x)
    _, digits, exp = Decimal(repr(x)).as_tuple()
    assert isinstance(exp, int)
    ds = "".join(map(str, digits)).rstrip("0")
    exp += len(digits) - len(ds)
    k = len(ds)
    n = exp + k
    if k <= n <= 21:
        return ds + "0" * (n - k)
    if 0 < n <= 21:
        return ds[:n] + "." + ds[n:]
    if -6 < n <= 0:
        return "0." + "0" * -n + ds
    e = n - 1
    mantissa = ds if k == 1 else ds[0] + "." + ds[1:]
    return f"{mantissa}e{'+' if e >= 0 else '-'}{abs(e)}"


def _string(s: str) -> str:
    # json escapes the quote, the backslash and the control characters, but not a lone surrogate.
    quoted = json.dumps(s, ensure_ascii=False)
    if quoted.isascii():
        return quoted
    return _SURROGATE.sub(lambda m: f"\\u{ord(m[0]):04x}", quoted)


def _scalar(obj: Any) -> str:
    if obj is None:
        return "null"
    if obj is True:
        return "true"
    if obj is False:
        return "false"
    if isinstance(obj, int):
        if abs(obj) > SAFE_INT:
            raise ValueError(f"integer {obj} is outside the exactly representable range")
        return str(obj)
    if isinstance(obj, float):
        return _number(obj)
    raise TypeError(f"{type(obj).__name__} is not JSON-serialisable")


def _members(obj: dict[Any, Any]) -> Iterator[tuple[str, Any]]:
    for k in obj:
        if not isinstance(k, str):
            raise TypeError("object keys must be strings")
    comma = ""
    for k in sorted(obj, key=lambda k: k.encode("utf-16-be", "surrogatepass")):
        yield comma + _string(k) + ":", obj[k]
        comma = ","


def _items(obj: list[Any] | tuple[Any, ...]) -> Iterator[tuple[str, Any]]:
    comma = ""
    for v in obj:
        yield comma, v
        comma = ","


def jcs(obj: Any) -> str:
    """Serialise ``obj`` as RFC 8785 canonical JSON. A loop, not recursion, so the result does not
    depend on the stack of the caller (#955). ValueError for more than ``MAX_NESTING`` levels."""
    out: list[str] = []
    # each open list or object: its other members, with the text before each, and its end
    stack: list[tuple[Iterator[tuple[str, Any]], str]] = [(iter((("", obj),)), "")]
    while stack:
        rest, end = stack[-1]
        if len(stack) > MAX_NESTING + 1:
            raise ValueError(f"nested deeper than {MAX_NESTING}, so no canonical JSON")
        for before, value in rest:
            out.append(before)
            if isinstance(value, str):
                out.append(_string(value))
            elif isinstance(value, dict):
                out.append("{")
                stack.append((_members(value), "}"))
                break
            elif isinstance(value, (list, tuple)):
                out.append("[")
                stack.append((_items(value), "]"))
                break
            else:
                out.append(_scalar(value))
        else:
            out.append(end)
            stack.pop()
    return "".join(out)


def digest(kind: str, obj: Any) -> str:
    """Domain-separated SHA-256 of ``obj``'s canonical JSON (SPEC §6)."""
    prefix = f"groundgate/{SPEC_VERSION}:{kind}\0".encode("ascii")
    payload = jcs(obj).encode("utf-8", "surrogatepass")
    return "sha256:" + hashlib.sha256(prefix + payload).hexdigest()


class Offsets:
    """Converts between UTF-8 byte offsets and code-point offsets in one text."""

    def __init__(self, text: str) -> None:
        self.text = text
        # The two offsets grow together except at a multibyte character, so one entry for the
        # start of the text and one for the end of each multibyte character are enough.
        self._chars = [0]
        self._bytes = [0]
        extra = 0
        if not text.isascii():
            for match in _NOT_ASCII.finditer(text):
                extra += len(match[0].encode("utf-8", "surrogatepass")) - 1
                self._chars.append(match.end())
                self._bytes.append(match.end() + extra)

    @property
    def byte_length(self) -> int:
        return len(self.text) + self._bytes[-1] - self._chars[-1]

    def to_bytes(self, char_offset: int) -> int:
        at = range(len(self.text) + 1)[char_offset]  # a negative offset counts from the end
        i = bisect_right(self._chars, at) - 1
        return at + self._bytes[i] - self._chars[i]

    def to_char(self, byte_offset: int) -> int | None:
        """Code-point offset for a byte offset, or None if it is not on a character boundary."""
        if not 0 <= byte_offset <= self.byte_length:
            return None
        i = bisect_right(self._bytes, byte_offset) - 1
        at = byte_offset + self._chars[i] - self._bytes[i]
        if i + 1 < len(self._chars) and at >= self._chars[i + 1]:
            return None  # inside the next multibyte character
        return at
