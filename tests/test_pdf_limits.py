"""The limits of one PDF read (#749). The tests lower each limit, so the PDFs stay small."""

from __future__ import annotations

import base64
import random
import tracemalloc
import zlib
from collections.abc import Callable
from pathlib import Path

import pytest

pytest.importorskip("pdfminer")

from pdfminer import ascii85, ccitt, lzw, pdfinterp, pdftypes, runlength, utils
from pdfminer.pdfexceptions import PDFValueError

from groundgate.read import ReadError
from groundgate.read import pdf_limits as limits
from groundgate.read.pdf import read_pdf

from pdfgen import make_pdf

pdfinterp_do_l = pdfinterp.PDFPageInterpreter.do_l
FONT = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"


def _pdf(contents: list[int], objects: list[bytes]) -> bytes:
    """A PDF whose pages use the content streams ``contents`` (object numbers). Objects 1 and 2
    are the catalog and the page tree, object 3 is the font, and ``objects`` start at 4."""
    kids = []
    body = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", FONT, *objects]
    for c in contents:
        body.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % c
        )
        kids.append(len(body))
    body[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids),
        len(kids),
    )
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(body, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(body) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(body) + 1, xref)
    return bytes(out)


def _stream(data: bytes, filters: bytes = b"") -> bytes:
    f = b" /Filter " + filters if filters else b""
    return b"<< /Length %d%s >>\nstream\n" % (len(data), f) + data + b"\nendstream"


def _text(n: int) -> bytes:
    """``n`` text boxes in a grid, each far from the others."""
    side = int(n**0.5) + 1
    return b"\n".join(
        b"BT /F1 2 Tf %.2f %.2f Td (a) Tj ET" % ((i % side) * 600 / side, (i // side) * 780 / side)
        for i in range(n)
    )


def test_a_normal_pdf_reads_and_the_patches_are_undone() -> None:
    text, *_ = read_pdf("x.pdf", data=make_pdf([[(72, 700, "Hello there")]]))
    assert "Hello there" in text
    assert pdftypes.zlib is zlib
    assert pdftypes.rldecode is runlength.rldecode


def test_a_flate_stream_that_expands_past_the_limit_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(limits, "MAX_DECODED", 2**20)
    data = _pdf([4], [_stream(zlib.compress(b" " * 2**21), b"/FlateDecode")])
    with pytest.raises(ReadError, match="expand to more than 1048576 bytes"):
        read_pdf("x.pdf", data=data)
    assert pdftypes.zlib is zlib  # undone after an error too


def test_each_filter_of_a_stream_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two Flate filters: the middle result and the last result both count."""
    inner = zlib.compress(b"BT /F1 12 Tf 72 700 Td (Hi) Tj ET\n" + b" " * 600_000)
    data = _pdf([4], [_stream(zlib.compress(inner), b"[/FlateDecode /FlateDecode]")])
    assert "Hi" in read_pdf("x.pdf", data=data)[0]
    monkeypatch.setattr(limits, "MAX_DECODED", 600_000)
    with pytest.raises(ReadError, match="expand to more than"):
        read_pdf("x.pdf", data=data)


def test_a_stream_that_many_pages_run_counts_for_each_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    content = b"BT /F1 12 Tf 72 700 Td (Hi) Tj ET\n" + b" " * 100_000
    data = _pdf([4] * 20, [_stream(zlib.compress(content), b"/FlateDecode")])
    monkeypatch.setattr(limits, "MAX_CONTENT", 10 * len(content))
    with pytest.raises(ReadError, match="content streams; read fewer pages"):
        read_pdf("x.pdf", data=data)
    assert "Hi" in read_pdf("x.pdf", pages=[1, 2], data=data)[0]


def test_a_page_with_too_many_text_boxes_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _pdf([4], [_stream(_text(60))])
    assert read_pdf("x.pdf", data=data)[0].count("a") == 60
    monkeypatch.setattr(limits, "MAX_TEXT_BOXES", 50)
    with pytest.raises(ReadError, match="more than 50 text boxes"):
        read_pdf("x.pdf", data=data)


def test_the_layout_work_of_a_read_has_a_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _pdf([4, 4, 4], [_stream(_text(40))])
    monkeypatch.setattr(limits, "MAX_LAYOUT_WORK", 2 * 40 * 40)
    with pytest.raises(ReadError, match="layout work"):
        read_pdf("x.pdf", data=data)
    assert read_pdf("x.pdf", pages=[1, 2], data=data)[0].count("a") == 80


def test_a_page_with_too_many_characters_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    data = make_pdf([[(72, 700, "x" * 200)]])
    monkeypatch.setattr(limits, "MAX_PAGE_OBJECTS", 100)
    with pytest.raises(ReadError, match="more than 100 characters, paths and images"):
        read_pdf("x.pdf", data=data)
    monkeypatch.setattr(limits, "MAX_PAGE_OBJECTS", 1000)
    monkeypatch.setattr(limits, "MAX_CHARS", 300)
    two = make_pdf([[(72, 700, "x" * 200)], [(72, 700, "x" * 200)]])
    with pytest.raises(ReadError, match="more than 300 characters"):
        read_pdf("x.pdf", data=two)


@pytest.mark.parametrize(
    ("ops", "segments"),
    [
        (b"0 0 m\n" + b".1 .1 l\n" * 300, 301),
        (b"0 0 m\n" + b".1 .1 l\n" * 300 + b"S", 301),
        (b"0 0 5 5 re\n" * 60 + b"f", 300),
    ],
    ids=["unpainted", "painted", "rectangles"],
)
def test_a_page_has_a_path_segment_limit(
    monkeypatch: pytest.MonkeyPatch, ops: bytes, segments: int
) -> None:
    monkeypatch.setattr(limits, "MAX_PATH_SEGMENTS", segments)
    assert read_pdf("x.pdf", data=_pdf([4], [_stream(ops)]))[1]  # at the limit: it reads
    monkeypatch.setattr(limits, "MAX_PATH_SEGMENTS", segments - 1)
    with pytest.raises(ReadError, match="path segments"):
        read_pdf("x.pdf", data=_pdf([4], [_stream(ops)]))
    assert pdfinterp.PDFPageInterpreter.do_l is pdfinterp_do_l


def test_a_read_has_a_page_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    data = make_pdf([[(72, 700, f"page {i}")] for i in range(3)])
    monkeypatch.setattr(limits, "MAX_PAGES", 2)
    with pytest.raises(ReadError, match="at most 2 pages"):
        read_pdf("x.pdf", data=data)
    assert "page 2" in read_pdf("x.pdf", pages=[3], data=data)[0]


def test_a_pdf_file_has_a_size_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    data = make_pdf([[(72, 700, "Hello")]])
    monkeypatch.setattr(limits, "MAX_FILE", len(data) - 1)
    with pytest.raises(ReadError, match="more than"):
        read_pdf("x.pdf", data=data)
    path = tmp_path / "x.pdf"
    path.write_bytes(data)
    with pytest.raises(ReadError, match="more than"):
        read_pdf(path)


def test_the_counted_zlib_acts_as_zlib() -> None:
    z = limits._Zlib(limits.Budget())
    data = zlib.compress(b"abc" * 1000)
    assert z.decompress(data + b"trailing") == zlib.decompress(data + b"trailing")
    with pytest.raises(zlib.error) as counted:
        z.decompress(data[:-6])
    with pytest.raises(zlib.error) as real:
        zlib.decompress(data[:-6])
    assert str(counted.value) == str(real.value)
    with pytest.raises(zlib.error):
        z.decompress(b"not zlib")


def test_the_counted_filters_give_the_bytes_of_pdfminer() -> None:
    budget = limits.Budget()
    bad_checksum = zlib.compress(b"hello world " * 50)[:-4] + b"\0\0\0\0"
    original = pdftypes.decompress_corrupted(bad_checksum)
    assert limits._corrupted(budget)(bad_checksum) == original
    assert original.startswith(b"hello world")
    rle = bytes([2]) + b"abc" + bytes([254, 0x41]) + bytes([0]) + b"z" + bytes([128]) + b"ignored"
    assert limits._rldecode(budget)(rle) == runlength.rldecode(rle) == b"abcAAAz"
    a85 = b"<~" + base64.a85encode(b"Man is distinguished" + bytes(8)) + b"~>"
    assert b"z" in a85
    assert limits._ascii85(budget)(a85) == ascii85.ascii85decode(a85)
    hexdata = b"48 65 6c 6c 6F 2>"
    assert limits._asciihex(budget)(hexdata) == b"Hello "
    code = bytes([0x80, 0x0B, 0x60, 0x50, 0x22, 0x0C, 0x0C, 0x85, 0x01])
    assert limits._lzw(budget)(code) == lzw.lzwdecode(code) == b"-----A---B"
    params = {"K": -1, "Columns": 16}
    fax = b"\xff\xf0"  # twelve rows that copy the white row above
    assert limits._ccitt(budget)(fax, params) == ccitt.ccittfaxdecode(fax, params)
    assert budget.decoded > 0


def test_the_counted_filters_use_memory_near_the_output_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(limits, "A85_CHUNK", 2**10)
    data = random.Random(749).randbytes(2**18)
    bad_checksum = zlib.compress(data, 0)[:-4] + b"\0\0\0\0"
    one_byte_runs = b"".join(bytes([0, b]) for b in data[: 2**17])
    cases = [
        (limits._corrupted, bad_checksum, data),
        (limits._rldecode, one_byte_runs, data[: 2**17]),
        (limits._ascii85, b"<~" + base64.a85encode(data, wrapcol=76) + b"~>", data),
        (limits._asciihex, b" ".join(b"%02x" % b for b in data) + b">", data),
    ]
    for make, stream, expected in cases:
        decode = make(limits.Budget())
        tracemalloc.start()
        try:
            out = decode(stream)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert out == expected
        assert peak < 4 * len(expected)


def test_the_counted_ascii85_acts_as_pdfminer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(limits, "A85_CHUNK", 7)
    rng = random.Random(749)

    def result(decode: Callable[[bytes], bytes], data: bytes) -> object:
        try:
            return decode(data)
        except ValueError as e:
            return str(e)

    for _ in range(3000):
        raw = bytes(rng.choice([0, 0, rng.randrange(256)]) for _ in range(rng.randrange(30)))
        enc = bytearray(base64.a85encode(raw))
        for _ in range(rng.randrange(6)):
            enc.insert(rng.randrange(len(enc) + 1), rng.choice(b" \n\t\r\x0b\x0cz!u~<>"))
        head = bytes(rng.choice(b" \n<~") for _ in range(rng.randrange(4)))
        tail = bytes(rng.choice(b" \n>~") for _ in range(rng.randrange(4)))
        data = head + bytes(enc) + tail
        assert result(limits._ascii85(limits.Budget()), data) == result(
            ascii85.ascii85decode, data
        ), data
    # pdfminer's patterns for the start and the end take minutes for this.
    spaces = b" " * 2**20
    assert limits._ascii85(limits.Budget())(spaces + b"<~z~>" + spaces) == bytes(4)


def test_the_counted_asciihex_acts_as_pdfminer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(limits, "HEX_CHUNK", 5)
    rng = random.Random(749)

    def result(decode: Callable[[bytes], bytes], data: bytes) -> object:
        try:
            return decode(data)
        except ValueError as e:
            return str(e)

    for _ in range(3000):
        data = bytes(rng.choice(b"0123456789abcdefABCDEF \n\t\r\x0b\x0c>g") for _ in range(30))
        data = data[: rng.randrange(31)]
        assert result(limits._asciihex(limits.Budget()), data) == result(
            ascii85.asciihexdecode, data
        ), data


def test_a_predictor_row_has_a_limit_before_pdfminer_makes_it() -> None:
    parms = b"/FlateDecode /DecodeParms << /Predictor 12 /Columns 1000000000 >>"
    data = _pdf([4], [_stream(zlib.compress(b""), parms)])
    with pytest.raises(ReadError, match="a predictor row has more than"):
        read_pdf("x.pdf", data=data)
    assert pdftypes.apply_png_predictor is utils.apply_png_predictor


def test_a_pdfminer_with_no_tiff_predictor_still_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(utils, "apply_tiff_predictor")
    monkeypatch.delattr(pdftypes, "apply_tiff_predictor")
    text, *_ = read_pdf("x.pdf", data=make_pdf([[(72, 700, "Hello there")]]))
    assert "Hello there" in text
    assert not hasattr(pdftypes, "apply_tiff_predictor")
    assert pdftypes.apply_png_predictor is utils.apply_png_predictor


def test_the_counted_predictors_give_the_bytes_of_pdfminer_and_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rng = random.Random(749)
    png = b"".join(bytes([f]) + rng.randbytes(12) for f in (0, 1, 2, 3, 4) * 4)
    tiff = rng.randbytes(12 * 20)
    budget = limits.Budget()
    count_png = limits._predictor(budget, utils.apply_png_predictor)
    count_tiff = limits._predictor(budget, utils.apply_tiff_predictor)
    assert count_png(12, 3, 4, 8, png) == utils.apply_png_predictor(12, 3, 4, 8, png)
    assert count_tiff(3, 4, 8, tiff) == utils.apply_tiff_predictor(3, 4, 8, tiff)
    assert budget.predicted == len(png) + len(tiff) + 8
    monkeypatch.setattr(limits, "MAX_PREDICTED", 100)
    with pytest.raises(limits.Over, match="predictor streams"):
        limits._predictor(limits.Budget(), utils.apply_tiff_predictor)(3, 4, 8, tiff)


def test_a_fax_stream_has_a_width_limit_and_counts_each_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decode = limits._ccitt(limits.Budget())
    for cols in (0, None, limits.MAX_FAX_COLUMNS + 1):
        with pytest.raises(PDFValueError):
            decode(b"\xff", {"K": -1, "Columns": cols})
    monkeypatch.setattr(limits, "MAX_DECODED", 1000)
    with pytest.raises(limits.Over):
        limits._ccitt(limits.Budget())(b"\xff" * 20, {"K": -1, "Columns": 64})
    monkeypatch.setattr(limits, "MAX_FAX_PIXELS", 1000)
    budget = limits.Budget()
    with pytest.raises(limits.Over, match="pixels"):
        limits._ccitt(budget)(b"\xff" * 20, {"K": -1, "Columns": 1})
    assert budget.decoded < 100


def test_a_run_length_stream_counts_each_run_before_it_is_made(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(limits, "MAX_DECODED", 1000)
    budget = limits.Budget()
    with pytest.raises(limits.Over):
        limits._rldecode(budget)(bytes([129, 0x41]) * 10)
    assert budget.decoded <= 1000 + 128
