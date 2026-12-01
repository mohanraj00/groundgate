"""Write tiny text PDFs for tests, so no binary fixtures live in the repo."""

from __future__ import annotations

Line = tuple[float, float, str] | tuple[float, float, str, float]  # x, y, text[, size]
# A bookmark: its level from 1, its title, the 0-based page and the top (None: /Fit). A
# page past the last page names an object that is not a page.
Mark = tuple[int, str, int, float | None]
# The tag of a line: None (no marked content), "Artifact", a structure type such as "TH", or
# "TH/Span" (a Span element in a TH element). Each element is in one Table element.
Tag = str | None


def _string(text: str) -> bytes:
    raw = text.encode("cp1252")  # WinAnsiEncoding, close enough for tests
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def make_pdf(
    pages: list[list[Line]],
    size: float = 12,
    *,
    page_size: tuple[float, float] = (612, 792),
    crop_box: tuple[float, float, float, float] | None = None,
    rotation: int = 0,
    drawings: list[bytes] | None = None,
    outline: list[Mark] | None = None,
    named: bool = False,
    tags: list[list[Tag]] | None = None,
    roles: dict[str, str] | None = None,
    cycle: bool = False,
) -> bytes:
    """Draw in displayed page coordinates, including when the page has a rotation.

    ``drawings`` holds raw content-stream operators for each page, such as rules of a table.
    ``outline`` gives bookmarks in outline order. With ``named``, each bookmark has a GoTo
    action to a named destination in the name tree, else an explicit destination.
    ``tags`` gives a tag for each line of each page and makes a tagged PDF: a structure tree,
    a ``RoleMap`` from ``roles`` and a ``ParentTree``. With ``cycle``, the outer element of each
    "X/Y" tag has the inner element as its parent, so the parent chain has a cycle.
    """
    width, height = page_size
    media = (height, width) if rotation in (90, 270) else (width, height)
    transforms = {
        0: b"",
        90: b"0 1 -1 0 %g 0 cm\n" % height,
        180: b"-1 0 0 -1 %g %g cm\n" % (width, height),
        270: b"0 -1 1 0 0 %g cm\n" % width,
    }
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",  # pages, filled in below
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    kids = []
    for page, lines in enumerate(pages):
        marked = tags[page] if tags else [None] * len(lines)
        stream = (drawings[page] if drawings else b"") + b"".join(
            _marked(
                b"BT /F1 %g Tf %g %g Td " % (line[3] if len(line) > 3 else size, line[0], line[1])
                + _string(line[2])
                + b" Tj ET",
                tag,
                sum(1 for t in marked[:k] if t not in (None, "Artifact")),
            )
            + b"\n"
            for k, (line, tag) in enumerate(zip(lines, marked, strict=True))
        )
        stream = transforms[rotation] + stream
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream")
        content = len(objects)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %g %g] " % media
            + (b"/CropBox [%g %g %g %g] " % crop_box if crop_box else b"")
            + (b"/Rotate %d " % rotation if rotation else b"")
            + (b"/StructParents %d " % page if tags else b"")
            + b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % content
        )
        kids.append(len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids),
        len(kids),
    )
    if outline:
        objects[0] = _outline(objects, outline, kids, named)
    if tags:
        objects[0] = objects[0][:-2] + _structure(objects, tags, roles or {}, cycle) + b">>"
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


def make_scan(
    images: list[tuple[int, int, bytes] | None], dpi: float = 300, kids: list[int] | None = None
) -> bytes:
    """A PDF of scanned pages: each page draws one gray image (width, height, 8-bit pixels, one
    byte for each pixel) and has no text layer. ``None`` gives a blank page with no image.
    ``kids`` gives the page tree: the 0-based pages in the ``/Kids`` array, and a page can be
    there two times. The default is each page one time."""
    import zlib

    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    pages = []
    for image in images:
        resources, stream = b"", b""
        if image is not None:
            w, h, pixels = image
            data = zlib.compress(pixels)
            objects.append(
                b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
                b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n"
                % (w, h, len(data))
                + data
                + b"\nendstream"
            )
            resources = b"/Resources << /XObject << /Im1 %d 0 R >> >> " % len(objects)
            stream = b"q %g 0 0 %g 0 0 cm /Im1 Do Q\n" % (w * 72 / dpi, h * 72 / dpi)
            size = (w * 72 / dpi, h * 72 / dpi)
        else:
            size = (612, 792)
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream")
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %g %g] " % size
            + resources
            + b"/Contents %d 0 R >>" % len(objects)
        )
        pages.append(len(objects))
    tree = [pages[k] for k in kids] if kids is not None else pages
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in tree),
        len(tree),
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


def _title(text: str) -> bytes:
    """A PDF text string in UTF-16BE with a byte order mark."""
    return b"<FEFF" + text.encode("utf-16-be").hex().upper().encode() + b">"


def _outline(objects: list[bytes], marks: list[Mark], kids: list[int], named: bool) -> bytes:
    """Append the outline objects of ``marks`` and give the catalog that names them."""
    root = len(objects) + 1
    numbers = [root + 1 + k for k in range(len(marks))]
    parent: list[int] = []
    stack: list[int] = []  # the open entries, by index
    for k, (level, *_) in enumerate(marks):
        del stack[level - 1 :]
        parent.append(stack[-1] if stack else -1)
        stack.append(k)
    children: dict[int, list[int]] = {}
    for k, p in enumerate(parent):
        children.setdefault(p, []).append(k)

    def dest(page: int, top: float | None) -> bytes:
        tail = b"/Fit" if top is None else b"/XYZ 0 %g 0" % top
        target = kids[page] if page < len(kids) else 3  # past the last page: the font object
        return b"[%d 0 R %s]" % (target, tail)

    def links(k: int) -> bytes:
        out = b""
        mine = children.get(k, [])
        if mine:
            out += b"/First %d 0 R /Last %d 0 R /Count %d " % (
                numbers[mine[0]],
                numbers[mine[-1]],
                len(mine),
            )
        return out

    objects.append(b"<< /Type /Outlines " + links(-1) + b">>")
    for k, (_, title, page, top) in enumerate(marks):
        sibs = children[parent[k]]
        at = sibs.index(k)
        body = (
            b"<< /Title "
            + _title(title)
            + b" /Parent %d 0 R " % (root if parent[k] < 0 else numbers[parent[k]])
        )
        if at:
            body += b"/Prev %d 0 R " % numbers[sibs[at - 1]]
        if at + 1 < len(sibs):
            body += b"/Next %d 0 R " % numbers[sibs[at + 1]]
        body += links(k)
        if named:
            body += b"/A << /S /GoTo /D (d%04d) >> >>" % k
        else:
            body += b"/Dest " + dest(page, top) + b" >>"
        objects.append(body)
    catalog = b"<< /Type /Catalog /Pages 2 0 R /Outlines %d 0 R " % root
    if named:
        pairs = b" ".join(b"(d%04d) " % k + dest(m[2], m[3]) for k, m in enumerate(marks))
        catalog += b"/Names << /Dests << /Names [" + pairs + b"] >> >> "
    return catalog + b">>"


def _marked(text: bytes, tag: Tag, mcid: int) -> bytes:
    if tag is None:
        return text
    if tag == "Artifact":
        return b"/Artifact BMC " + text + b" EMC"
    return b"/%s << /MCID %d >> BDC " % (tag.split("/")[-1].encode(), mcid) + text + b" EMC"


def _structure(
    objects: list[bytes], tags: list[list[Tag]], roles: dict[str, str], cycle: bool
) -> bytes:
    """Append the structure tree of ``tags`` and give the catalog entries that name it."""
    root = len(objects) + 1
    table = root + 1
    objects += [b"", b""]  # the root and the table, filled in below
    parents = []
    for page in tags:
        refs = []
        for tag in page:
            if tag in (None, "Artifact"):
                continue
            outer, _, inner = tag.rpartition("/")
            if outer:
                first, second = len(objects) + 1, len(objects) + 2
                up = second if cycle else table
                objects.append(b"<< /S /%s /P %d 0 R >>" % (outer.encode(), up))
                objects.append(b"<< /S /%s /P %d 0 R >>" % (inner.encode(), first))
                refs.append(second)
            else:
                objects.append(b"<< /S /%s /P %d 0 R >>" % (inner.encode(), table))
                refs.append(len(objects))
        parents.append(b"[%s]" % b" ".join(b"%d 0 R" % r for r in refs))
    nums = b" ".join(b"%d %s" % (k, arr) for k, arr in enumerate(parents))
    role_map = b" ".join(b"/%s /%s" % (k.encode(), v.encode()) for k, v in roles.items())
    objects[root - 1] = (
        b"<< /Type /StructTreeRoot /K %d 0 R /RoleMap << %s >> /ParentTree << /Nums [%s] >> >>"
        % (table, role_map, nums)
    )
    objects[table - 1] = b"<< /S /Table /P %d 0 R >>" % root
    return b"/MarkInfo << /Marked true >> /StructTreeRoot %d 0 R " % root
