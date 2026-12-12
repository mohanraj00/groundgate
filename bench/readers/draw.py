"""Draw small synthetic PDF pages, and give the box of each text that a page prints.

The fonts are standard fonts of PDF, so the width of each glyph is fixed by their font metrics. A
box is in PDF points from the top-left of the page, as the places of a reading are (SPEC §4.15):
it goes from the ascent to the descent of the font. The same calls give the same bytes: a file
has no date and no random ID.

``scan`` renders each page and gives a PDF with only images, so the page has no text layer.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from typing import Any

# name: (the standard font, its ascent and its descent in ems)
FONTS = {
    "regular": ("Helvetica", 0.718, 0.207),
    "bold": ("Helvetica-Bold", 0.718, 0.207),
    "serif": ("Times-Roman", 0.683, 0.217),
    "serif-bold": ("Times-Bold", 0.683, 0.217),
    "mono": ("Courier", 0.627, 0.194),
}
Box = list[float]


def width(text: str, size: float, font: str = "regular") -> float:
    from pdfminer.fontmetrics import FONT_METRICS

    _, widths = FONT_METRICS[FONTS[font][0]]
    return float(sum(widths[c] for c in text)) * size / 1000


def _string(text: str) -> bytes:
    raw = text.encode("cp1252")
    for old, new in ((b"\\", b"\\\\"), (b"(", b"\\("), (b")", b"\\)")):
        raw = raw.replace(old, new)
    return b"(" + raw + b")"


@dataclass
class Image:
    """A gray image of a page: ``pixels`` has one byte for each pixel, row by row."""

    width: int
    height: int
    pixels: bytes


@dataclass
class Page:
    """One page as a person sees it. ``y`` is the baseline, in points from the top of the page.
    ``turned`` stores the page on its side with the page entry ``/Rotate 90``."""

    width: float = 612
    height: float = 792
    stream: list[bytes] = field(default_factory=list)
    image: Image | None = None
    turned: bool = False

    def text(
        self,
        x: float,
        y: float,
        text: str,
        size: float = 10,
        *,
        font: str = "regular",
        right: bool = False,
    ) -> Box:
        """Print ``text`` with its left edge at ``x``, or its right edge when ``right`` is set.
        Give its box."""
        wide = width(text, size, font)
        left = x - wide if right else x
        name = b"/F%d" % (list(FONTS).index(font) + 1)
        _, ascent, descent = FONTS[font]
        self.stream.append(
            b"BT %s %g Tf %.2f %.2f Td " % (name, size, left, self.height - y)
            + _string(text)
            + b" Tj ET\n"
        )
        return [
            round(left, 2),
            round(y - ascent * size, 2),
            round(left + wide, 2),
            round(y + descent * size, 2),
        ]

    def rule(self, x0: float, y0: float, x1: float, y1: float, weight: float = 0.7) -> None:
        """Draw a line."""
        self.stream.append(
            b"%g w %.2f %.2f m %.2f %.2f l S\n"
            % (weight, x0, self.height - y0, x1, self.height - y1)
        )

    def frame(self, x0: float, y0: float, x1: float, y1: float, weight: float = 0.7) -> None:
        """Draw the four sides of a rectangle."""
        for a, b, c, d in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
            self.rule(a, b, c, d, weight)

    def raw(self, operators: bytes) -> None:
        """Add content stream operators as they are."""
        self.stream.append(operators)


def pdf(pages: list[Page]) -> bytes:
    """The pages as a PDF file."""
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    for base, _, _ in FONTS.values():
        objects.append(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>"
            % base.encode()
        )
    fonts = b" ".join(b"/F%d %d 0 R" % (i + 1, i + 3) for i in range(len(FONTS)))
    kids = []
    for page in pages:
        stream, images = b"".join(page.stream), b""
        if page.image is not None:
            data = zlib.compress(page.image.pixels, 6)
            objects.append(
                b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
                b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n"
                % (page.image.width, page.image.height, len(data))
                + data
                + b"\nendstream"
            )
            images = b"/XObject << /Im1 %d 0 R >> " % len(objects)
            stream = b"q %g 0 0 %g 0 0 cm /Im1 Do Q\n" % (page.width, page.height) + stream
        size, rotate = (page.width, page.height), b""
        if page.turned:
            size, rotate = (page.height, page.width), b"/Rotate 90 "
            stream = b"q 0 1 -1 0 %g 0 cm\n" % page.height + stream + b"Q\n"
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream")
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %g %g] %s/Resources << /Font << %s >> "
            b"%s>> /Contents %d 0 R >>" % (*size, rotate, fonts, images, len(objects))
        )
        kids.append(len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids),
        len(kids),
    )
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def render(data: bytes, dpi: int) -> list[Image]:
    """Each page of the PDF ``data`` as a gray image."""
    import pypdfium2

    document: Any = pypdfium2.PdfDocument(data)
    try:
        images = []
        for index in range(len(document)):
            bitmap = document[index].render(scale=dpi / 72, grayscale=True)
            buffer, stride = bytes(bitmap.buffer), bitmap.stride
            rows = [buffer[y * stride : y * stride + bitmap.width] for y in range(bitmap.height)]
            images.append(Image(bitmap.width, bitmap.height, b"".join(rows)))
        return images
    finally:
        document.close()


def scan(pages: list[Page], dpi: int = 300) -> list[Page]:
    """The same pages as images, with no text layer."""
    images = render(pdf(pages), dpi)
    return [Page(p.width, p.height, image=image) for p, image in zip(pages, images, strict=True)]
