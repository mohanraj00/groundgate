"""The limits of one PDF read (#749). A PDF is untrusted input, and a small file can ask for much
work: a stream filter can expand a few bytes to many, two pages or two forms can use one large
stream, and one page can hold many text boxes that pdfminer groups pair by pair.

``bounded`` counts this work while pdfminer reads, and stops the read with ``Over`` at a limit:

- MAX_DECODED: the bytes that the stream filters give. Each filter of a stream counts, so a
  stream with two filters counts its middle result too. A filter stops before its output goes
  above the limit, so the memory stays near the limit.
- MAX_CONTENT: the bytes of the content streams that the interpreter runs. A stream counts each
  time that it runs, and each run adds CONTENT_RUN, so many small forms count too.
- MAX_PREDICTOR_ROW and MAX_PREDICTED: the row of a PNG or TIFF predictor, and the bytes that
  the predictors take in the read. pdfminer keeps a list of ints for each byte that a predictor
  gives, and it makes a list as long as the row before it reads the data.
- MAX_FAX_COLUMNS and MAX_FAX_PIXELS: the width of a CCITTFaxDecode stream, and the pixels
  that these streams give in the read. pdfminer decodes a fax row pixel by pixel in Python,
  so each row also counts FAX_ROW pixels for its fixed work.
- MAX_PAGE_OBJECTS and MAX_CHARS: the characters, paths and images of one page, and the
  characters of the read.
- MAX_PATH_SEGMENTS: the path segments of one page. pdfminer keeps each segment of a path
  until a paint operator, and one painted path keeps all its points, so a path counts each
  segment before pdfminer keeps it. A rectangle counts 5.
- MAX_TEXT_BOXES and MAX_LAYOUT_WORK: the text boxes that layout groups in one page or form,
  and the sum of the squares of these counts in the read, because the grouping work grows with
  the square.

The limits are counts, not times, so the same file always gives the same text or the same
error. ``bounded`` changes pdfminer functions in their modules while the read holds the lock of
``pdf._stable_ids``, as that function does.
"""

from __future__ import annotations

import contextlib
import io
import re
import zlib
from collections.abc import Iterator, Sequence
from typing import Any

MAX_FILE = 512 * 2**20  # the bytes of a PDF file
MAX_PAGES = 10_000  # the pages of one read
MAX_DECODED = 2**30  # the bytes that the stream filters give in one read
MAX_CONTENT = 2**29  # the content stream bytes that one read runs
CONTENT_RUN = 2**12  # the cost of one run of content streams, in bytes
MAX_PAGE_OBJECTS = 2**19  # the characters, paths and images of one page
MAX_CHARS = 2**24  # the characters of one read
MAX_PREDICTOR_ROW = 2**18  # the columns and the bytes of one predictor row
MAX_PREDICTED = 2**26  # the bytes that the predictors of one read take
MAX_FAX_COLUMNS = 2**16  # the width of a CCITTFaxDecode stream, in pixels
MAX_FAX_PIXELS = 2**24  # the pixels of the CCITTFaxDecode streams of one read
FAX_ROW = 16  # the cost of one fax row, in pixels
MAX_PATH_SEGMENTS = 2**19  # the path segments of one page
MAX_TEXT_BOXES = 4_000  # the text boxes that layout groups in one page or form
MAX_LAYOUT_WORK = 2**25  # the sum of the squares of the text box counts in one read


class Over(Exception):
    """A read went above a limit of this module."""


class Budget:
    """The work of one read so far."""

    def __init__(self) -> None:
        self.decoded = 0
        self.content = 0
        self.chars = 0
        self.page_objects = 0
        self.layout = 0
        self.fax = 0
        self.predicted = 0
        self.segments = 0

    def left(self) -> int:
        return MAX_DECODED - self.decoded

    def decode(self, n: int) -> None:
        self.decoded += n
        if self.decoded > MAX_DECODED:
            raise Over(f"the streams of the PDF expand to more than {MAX_DECODED} bytes")

    def predict(self, n: int) -> None:
        self.predicted += n
        if self.predicted > MAX_PREDICTED:
            raise Over(f"the predictor streams of the PDF have more than {MAX_PREDICTED} bytes")

    def fax_row(self, width: int) -> None:
        self.fax += width + FAX_ROW
        if self.fax > MAX_FAX_PIXELS:
            raise Over(
                f"the CCITTFaxDecode streams of the PDF have more than {MAX_FAX_PIXELS} pixels"
            )

    def run(self, n: int) -> None:
        self.content += CONTENT_RUN + n
        if self.content > MAX_CONTENT:
            raise Over(
                f"the PDF runs more than {MAX_CONTENT} bytes of content streams; read fewer pages"
            )

    def page(self) -> None:
        self.page_objects = 0
        self.segments = 0

    def segment(self, n: int) -> None:
        self.segments += n
        if self.segments > MAX_PATH_SEGMENTS:
            raise Over(f"a page has more than {MAX_PATH_SEGMENTS} path segments")

    def page_object(self, char: bool) -> None:
        self.page_objects += 1
        if self.page_objects > MAX_PAGE_OBJECTS:
            raise Over(f"a page has more than {MAX_PAGE_OBJECTS} characters, paths and images")
        if char:
            self.chars += 1
            if self.chars > MAX_CHARS:
                raise Over(f"the PDF has more than {MAX_CHARS} characters")

    def boxes(self, n: int) -> None:
        if n > MAX_TEXT_BOXES:
            raise Over(f"a page or a form has more than {MAX_TEXT_BOXES} text boxes")
        self.layout += n * n
        if self.layout > MAX_LAYOUT_WORK:
            raise Over("the text boxes of the PDF need more layout work than the limit")


class _Zlib:
    """The ``zlib`` that pdfminer's stream decoder sees: ``decompress`` stops at the budget. It
    raises ``zlib.error`` where ``zlib.decompress`` does, also for a truncated stream."""

    error = zlib.error

    def __init__(self, budget: Budget) -> None:
        self.budget = budget

    def decompress(self, data: bytes) -> bytes:
        d = zlib.decompressobj()
        out = d.decompress(data, self.budget.left() + 1)
        self.budget.decode(len(out))
        if not d.eof:
            raise zlib.error("Error -5 while decompressing data: incomplete or truncated stream")
        return out

    def __getattr__(self, name: str) -> Any:
        return getattr(zlib, name)


def _corrupted(budget: Budget) -> Any:
    def decompress_corrupted(data: bytes) -> bytes:
        """pdfminer's ``decompress_corrupted``: the bytes of a stream with a bad checksum, one
        input byte at a time. This one adds each part to one buffer, so the work is linear and
        the memory is near the output size, and it counts each part."""
        d = zlib.decompressobj()
        out = bytearray()
        i = 0
        try:
            while i < len(data):
                part = d.decompress(data[i : i + 1])
                budget.decode(len(part))
                out += part
                i += 1
        except zlib.error:
            if i < len(data) - 3:
                raise
        return bytes(out)

    return decompress_corrupted


def _lzw(budget: Budget) -> Any:
    from pdfminer.lzw import LZWDecoder

    def lzwdecode(data: bytes) -> bytes:
        out = bytearray()
        for part in LZWDecoder(io.BytesIO(data)).run():
            budget.decode(len(part))
            out += part
        return bytes(out)

    return lzwdecode


def _rldecode(budget: Budget) -> Any:
    def rldecode(data: bytes) -> bytes:
        """The RunLength filter (PDF 1.7, 7.4.5), with each run counted before it is made.
        pdfminer's ``rldecode`` keeps one Python int for each output byte. A run that the data
        cuts short gives the bytes that are there. The runs go into one buffer, because a list
        of 1-byte runs uses about 40 times the output size."""
        out = bytearray()
        i = 0
        while i < len(data) and data[i] != 128:
            n = data[i]
            if n < 128:
                budget.decode(n + 1)
                out += data[i + 1 : i + n + 2]
                i += n + 2
            else:
                budget.decode(257 - n)
                out += data[i + 1 : i + 2] * (257 - n)
                i += 2
        return bytes(out)

    return rldecode


A85_CHUNK = 2**16
_SPACE = b" \t\n\r\f\v"  # \s of a bytes pattern
_A85_IGNORED = b" \t\n\r\v"  # the default ignorechars of a85decode


_LEAD = re.compile(rb"\s*")


def _trail(data: bytes, lo: int, hi: int) -> int:
    """The end of ``data[lo:hi]`` without its trailing white space."""
    while hi > lo:
        start = max(lo, hi - 4096)
        n = len(data[start:hi].rstrip(_SPACE))
        if n:
            return start + n
        hi = start
    return lo


def _a85_bounds(data: bytes) -> tuple[int, int]:
    """The part of ``data`` that pdfminer's ``start_re`` and ``end_re`` keep: a leading ``<~``
    or ``~`` and a trailing ``~>`` or ``~`` go, with the white space around them. The two
    patterns backtrack, so their time grows with the square of a run of white space."""
    begin = 0
    j = _LEAD.match(data).end()  # type: ignore[union-attr]
    if data[j : j + 1] == b"<":
        j = _LEAD.match(data, j + 1).end()  # type: ignore[union-attr]
    if data[j : j + 1] == b"~":
        begin = _LEAD.match(data, j + 1).end()  # type: ignore[union-attr]
    stop = len(data)
    k = _trail(data, begin, stop)
    if k > begin and data[k - 1] == ord(">"):
        m = _trail(data, begin, k - 1)
        if m > begin and data[m - 1] == ord("~"):
            return begin, _trail(data, begin, m - 1)
    if k > begin and data[k - 1] == ord("~"):
        stop = _trail(data, begin, k - 1)
    return begin, stop


def _ascii85(budget: Budget) -> Any:
    from base64 import a85decode

    def ascii85decode(data: bytes) -> bytes:
        """pdfminer's ``ascii85decode``, counted. A ``z`` gives 4 bytes and 5 other characters
        give at most 4, so the output is at most ``len(data) + 3 * (number of z)`` bytes.
        ``a85decode`` keeps a list of 4-byte parts, so this decodes about A85_CHUNK characters
        at a time. Each part starts and stops at the start of a 5-character group."""
        if len(data) + 3 * data.count(b"z") > budget.left():
            raise Over(f"the streams of the PDF expand to more than {MAX_DECODED} bytes")
        i, stop = _a85_bounds(data)
        out = bytearray()
        while i < stop:
            end = min(i + A85_CHUNK, stop)
            skip = data.count(b"z", i, end) + sum(data.count(c, i, end) for c in _A85_IGNORED)
            group = (end - i - skip) % 5
            while group and end < stop:
                if data[end] != 122 and data[end] not in _A85_IGNORED:  # 122 is "z"
                    group = (group + 1) % 5
                end += 1
            part = a85decode(data[i:end])
            budget.decode(len(part))
            out += part
            i = end
        return bytes(out)

    return ascii85decode


HEX_CHUNK = 2**16


def _asciihex(budget: Budget) -> Any:
    import binascii

    def asciihexdecode(data: bytes) -> bytes:
        """pdfminer's ``asciihexdecode``, counted. pdfminer removes the white space with a
        pattern, and that uses much memory, so this decodes about HEX_CHUNK characters at a time.
        The output and the errors are the same: an odd count of digits is an error, but before
        ``>`` it gets a ``0``."""
        stop = data.find(b">")
        end = len(data) if stop == -1 else stop
        digits = end - sum(data.count(c, 0, end) for c in _SPACE)
        if digits % 2 and stop == -1:
            raise binascii.Error("Odd-length string")
        out = bytearray()
        carry = b""
        for i in range(0, end, HEX_CHUNK):
            part = carry + data[i : min(i + HEX_CHUNK, end)].translate(None, _SPACE)
            carry = part[len(part) - len(part) % 2 :]
            chunk = binascii.unhexlify(part[: len(part) - len(carry)])
            budget.decode(len(chunk))
            out += chunk
        if carry:
            out += binascii.unhexlify(carry + b"0")
            budget.decode(1)
        return bytes(out)

    return asciihexdecode


def _predictor(budget: Budget, original: Any) -> Any:
    def check(colors: int, columns: int, bits: int, data: bytes) -> None:
        if columns > MAX_PREDICTOR_ROW or colors * columns * bits // 8 > MAX_PREDICTOR_ROW:
            raise Over(f"a predictor row has more than {MAX_PREDICTOR_ROW} bytes or columns")
        budget.predict(len(data) + max(columns, 0))

    if original.__name__ == "apply_png_predictor":

        def apply_png_predictor(
            pred: int, colors: int, columns: int, bits: int, data: bytes
        ) -> bytes:
            """pdfminer's PNG predictor, counted. The row and the data count first."""
            check(colors, columns, bits, data)
            out: bytes = original(pred, colors, columns, bits, data)
            budget.decode(len(out))
            return out

        return apply_png_predictor

    def apply_tiff_predictor(colors: int, columns: int, bits: int, data: bytes) -> bytes:
        """pdfminer's TIFF predictor, counted. The row and the data count first."""
        check(colors, columns, bits, data)
        out: bytes = original(colors, columns, bits, data)
        budget.decode(len(out))
        return out

    return apply_tiff_predictor


def _ccitt(budget: Budget) -> Any:
    from pdfminer.ccitt import CCITTFaxDecoder
    from pdfminer.pdfexceptions import PDFValueError

    class Counted(CCITTFaxDecoder):
        """pdfminer's decoder, with each row counted. The decoder makes a list as wide as the
        image for each row, so a row counts its width. The rows go into one buffer, because the
        decoder adds each row to one bytes object, and that work grows with the square."""

        def __init__(self, width: int, bytealign: bool, reversed: bool) -> None:
            self.rows = bytearray()
            super().__init__(width, bytealign=bytealign, reversed=reversed)

        def output_line(self, y: int, bits: Sequence[int]) -> None:
            budget.decode(self.width)
            budget.fax_row(self.width)
            super().output_line(y, bits)
            self.rows += self._buf
            self._buf = b""

        def close(self) -> bytes:
            return bytes(self.rows)

    def ccittfaxdecode(data: bytes, params: dict[str, object]) -> bytes:
        """pdfminer's ``ccittfaxdecode`` (only K = -1), counted. The width must be a number from
        1 to MAX_FAX_COLUMNS."""
        k = params.get("K")
        if k != -1:
            raise PDFValueError(k)
        cols = params.get("Columns")
        if not isinstance(cols, int) or not 0 < cols <= MAX_FAX_COLUMNS:
            raise PDFValueError(f"a CCITTFaxDecode stream has Columns {cols!r}")
        parser = Counted(cols, bool(params.get("EncodedByteAlign")), bool(params.get("BlackIs1")))
        parser.feedbytes(data)
        return parser.close()

    return ccittfaxdecode


@contextlib.contextmanager
def bounded(budget: Budget) -> Iterator[None]:
    """pdfminer counts its work in ``budget`` while the block runs."""
    from pdfminer import converter, layout, pdfinterp, pdftypes, utils

    def run(original: Any) -> Any:
        def render_contents(self: Any, resources: Any, streams: Any, ctm: Any = None) -> None:
            size = 0
            for s in pdftypes.list_value(streams):
                try:
                    stream = pdftypes.resolve1(s)
                    if isinstance(stream, pdftypes.PDFStream):
                        size += len(stream.get_data())
                except Over:
                    raise
                except Exception:
                    continue
            budget.run(size)
            if ctm is None:
                return original(self, resources, streams)  # type: ignore[no-any-return]
            return original(self, resources, streams, ctm)  # type: ignore[no-any-return]

        return render_contents

    def counted_object(original: Any, char: bool) -> Any:
        def method(self: Any, *args: Any, **kwargs: Any) -> Any:
            budget.page_object(char)
            return original(self, *args, **kwargs)

        return method

    def path_ops(i: Any) -> list[tuple[Any, str, Any]]:
        """The path operators, each with the arguments of the original: the interpreter gives
        a method as many operands as its code takes."""
        m, l_, c, v, y, h, re_ = i.do_m, i.do_l, i.do_c, i.do_v, i.do_y, i.do_h, i.do_re

        def do_m(self: Any, x1: Any, y1: Any) -> None:
            budget.segment(1)
            m(self, x1, y1)

        def do_l(self: Any, x1: Any, y1: Any) -> None:
            budget.segment(1)
            l_(self, x1, y1)

        def do_c(self: Any, x1: Any, y1: Any, x2: Any, y2: Any, x3: Any, y3: Any) -> None:
            budget.segment(1)
            c(self, x1, y1, x2, y2, x3, y3)

        def do_v(self: Any, x2: Any, y2: Any, x3: Any, y3: Any) -> None:
            budget.segment(1)
            v(self, x2, y2, x3, y3)

        def do_y(self: Any, x1: Any, y1: Any, x3: Any, y3: Any) -> None:
            budget.segment(1)
            y(self, x1, y1, x3, y3)

        def do_h(self: Any) -> None:
            budget.segment(1)
            h(self)

        def do_re(self: Any, x1: Any, y1: Any, w: Any, h1: Any) -> None:
            budget.segment(5)
            re_(self, x1, y1, w, h1)

        ops = (do_m, do_l, do_c, do_v, do_y, do_h, do_re)
        return [(i, f.__name__, f) for f in ops]

    def grouped(original: Any) -> Any:
        def group_textboxes(self: Any, laparams: Any, boxes: Sequence[Any]) -> Any:
            budget.boxes(len(boxes))
            return original(self, laparams, boxes)

        return group_textboxes

    analyzer = converter.PDFLayoutAnalyzer
    container = layout.LTLayoutContainer
    interpreter = pdfinterp.PDFPageInterpreter
    patches: list[tuple[Any, str, Any]] = [
        (pdftypes, "zlib", _Zlib(budget)),
        (pdftypes, "decompress_corrupted", _corrupted(budget)),
        (pdftypes, "lzwdecode", _lzw(budget)),
        (pdftypes, "rldecode", _rldecode(budget)),
        (pdftypes, "ascii85decode", _ascii85(budget)),
        (pdftypes, "asciihexdecode", _asciihex(budget)),
        (pdftypes, "apply_png_predictor", _predictor(budget, utils.apply_png_predictor)),
        (pdftypes, "ccittfaxdecode", _ccitt(budget)),
        (interpreter, "render_contents", run(interpreter.render_contents)),
        (analyzer, "render_char", counted_object(analyzer.render_char, True)),
        (analyzer, "paint_path", counted_object(analyzer.paint_path, False)),
        (analyzer, "render_image", counted_object(analyzer.render_image, False)),
        (container, "group_textboxes", grouped(container.group_textboxes)),
        *path_ops(interpreter),
    ]
    # An older pdfminer.six has no TIFF predictor, so there is nothing to count.
    tiff = getattr(utils, "apply_tiff_predictor", None)
    if tiff is not None and "apply_tiff_predictor" in vars(pdftypes):
        patches.append((pdftypes, "apply_tiff_predictor", _predictor(budget, tiff)))
    saved = [(owner, name, owner.__dict__[name]) for owner, name, _ in patches]
    try:
        for owner, name, value in patches:
            setattr(owner, name, value)
        yield
    finally:
        for owner, name, value in saved:
            setattr(owner, name, value)
