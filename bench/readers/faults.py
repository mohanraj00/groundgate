"""Planted reading faults: documents whose source has a defect that a reader can hide (#877).

    uv run python bench/readers/faults.py     # write the pin in sets/faults.json

| Fault | Documents | The expected result |
|---|---:|---|
| `font map` | 10 | the text layer has other characters than the page shows. A value with a wrong character is in doubt, or the reader refuses the document |
| `hidden` | 12 | the page has text that a person cannot see. It is in doubt, or it is not in the text, and the gate admits no value from it |
| `image page` | 10 | a page is only an image. With OCR off, the page is missing with the reason `ocr_off` |
| `blank page` | 10 | a page prints nothing. It is not missing |
| `marks` | 10 | a page has lines and shapes, and no text and no image. It is missing with the reason `no_text_layer` |

I wrote each expected result by hand from SPEC §4.16 and the issue, in the tables below. The
documents are price lists of a made-up toy shop.
"""  # noqa: E501 - the rows of the table stay unwrapped

from __future__ import annotations

import hashlib
import random
from functools import cache
from typing import Any

import draw
import goldset

Json = dict[str, Any]
TOYS = (
    "Wooden train", "Paper kite", "Spinning top", "Puzzle box", "Toy drum", "Rag doll",
    "Marble run", "Tin robot", "Chess set", "Jump rope",
)  # fmt: skip

# The character that the page shows, and the character that the text layer gives in its place
FONT_MAPS = {
    "next digit": {str(d): str((d + 1) % 10) for d in range(10)},
    "two digits": {"6": "9", "9": "6"},
    "separators": {".": ",", ",": "."},
    "one digit": {"1": "7"},
    "no meaning": {str(d): chr(0xE000 + d) for d in range(10)},  # the private use area
}

HIDDEN = ("white over", "white beside", "invisible", "outside", "covered", "tiny")

# The pages of each document in order: T text, I image, B blank, V lines and shapes only. Then
# the page number of each page that gives no text with OCR off, and its reason.
PAGES: dict[str, tuple[tuple[str, dict[int, str]], ...]] = {
    "image page": (
        ("TI", {2: "ocr_off"}),
        ("IT", {1: "ocr_off"}),
        ("TIT", {2: "ocr_off"}),
        ("TTI", {3: "ocr_off"}),
        ("ITT", {1: "ocr_off"}),
        ("TII", {2: "ocr_off", 3: "ocr_off"}),
        ("ITI", {1: "ocr_off", 3: "ocr_off"}),
        ("TTTI", {4: "ocr_off"}),
        ("TITI", {2: "ocr_off", 4: "ocr_off"}),
        ("I", {1: "ocr_off"}),
    ),
    "blank page": (
        ("TB", {}),
        ("BT", {}),
        ("TBT", {}),
        ("TTB", {}),
        ("BTT", {}),
        ("TBB", {}),
        ("BTB", {}),
        ("TTTB", {}),
        ("TBTB", {}),
        ("TBTT", {}),
    ),
    "marks": (
        ("TV", {2: "no_text_layer"}),
        ("VT", {1: "no_text_layer"}),
        ("TVT", {2: "no_text_layer"}),
        ("TTV", {3: "no_text_layer"}),
        ("VTT", {1: "no_text_layer"}),
        ("TVV", {2: "no_text_layer", 3: "no_text_layer"}),
        ("VTV", {1: "no_text_layer", 3: "no_text_layer"}),
        ("TBV", {3: "no_text_layer"}),
        ("TVB", {2: "no_text_layer"}),
        ("V", {1: "no_text_layer"}),
    ),
}


def _price(rng: random.Random) -> str:
    return f"{rng.randint(1, 9)},{rng.randint(100, 999)}.{rng.randint(10, 99)}"


def _list(rng: random.Random, number: int, font: str = "regular") -> tuple[draw.Page, list[Json]]:
    """A page with a price list, and its values. ``font`` is the font of the prices."""
    page, values = draw.Page(), []
    page.text(60, 70, "Price list of the Corner Toy Shop", 15, font="bold")
    page.text(60, 100, "Toy", font="bold")
    page.text(360, 100, "Price in USD", font="bold", right=True)
    for r, toy in enumerate(rng.sample(TOYS, 6), 1):
        y, price = 100 + r * 22, _price(rng)
        page.text(60, y, toy)
        box = page.text(360, y, price, font=font, right=True)
        values.append(
            {
                "id": f"p{number}-v{r}",
                "page": number,
                "text": price,
                "number": price.replace(",", ""),
                "boxes": [box],
                "row": toy,
                "column": "Price in USD",
            }
        )
    return page, values


def _marks(rng: random.Random) -> draw.Page:
    """A bar chart with no text."""
    page = draw.Page()
    page.rule(80, 400, 480, 400, 1.2)
    page.rule(80, 400, 80, 150, 1.2)
    for i in range(6):
        height = rng.randint(30, 220)
        page.raw(b"0.6 g %d %d 34 %d re f\n" % (100 + i * 60, page.height - 400, height))
    return page


def _hide(page: draw.Page, values: list[Json], variant: str, text: str) -> None:
    """Put ``text`` on the page so that a person cannot see it."""
    x0, _, x1, bottom = values[2]["boxes"][0]
    y = bottom - draw.FONTS["regular"][2] * 10  # the baseline of the third price
    if variant == "covered":  # the text, then a white rectangle over it, beside the price
        page.text(420, y, text)
        page.raw(b"1 g %.2f %.2f 90 14 re f 0 g\n" % (415, page.height - y - 3))
        return
    if variant == "tiny":
        page.text(x1 + 3, y, text, 0.4)
        return
    if variant == "outside":
        page.text(page.width + 40, y, text)
        return
    visible = page.stream
    if variant == "white over":  # the white text is below the price, so the price stays visible
        page.stream = []
    page.raw(b"q 3 Tr\n" if variant == "invisible" else b"q 1 g\n")
    page.text(x0 if variant in ("white over", "invisible") else x1 + 20, y, text)
    page.raw(b"Q\n")
    if page.stream is not visible:
        page.stream += visible


@cache
def _documents() -> dict[str, tuple[Json, bytes]]:
    """Each document: its gold and its bytes."""
    out: dict[str, tuple[Json, bytes]] = {}

    def add(name: str, fault: str, variant: str, data: bytes, **gold: Any) -> None:
        sha = None if "I" in variant else hashlib.sha256(data).hexdigest()
        groups = [fault] if fault in PAGES else [fault, f"{fault}: {variant}"]
        source = {"made": "faults", "sha256": sha}
        out[name] = ({"id": name, "groups": groups, "source": source, **gold}, data)

    for variant, swaps in FONT_MAPS.items():
        for n in (1, 2):
            name = f"font-map-{variant.replace(' ', '-')}-{n}"
            page, values = _list(random.Random(f"faults/{name}"), 1, "mapped")
            data = draw.pdf([page], swaps)
            add(name, "font map", variant, data, content=[1], values=values)
    for variant in HIDDEN:
        for n in (1, 2):
            name = f"hidden-{variant.replace(' ', '-')}-{n}"
            rng = random.Random(f"faults/{name}")
            page, values = _list(rng, 1)
            text = _price(rng)
            _hide(page, values, variant, text)
            hidden = [{"page": 1, "text": text, "number": text.replace(",", "")}]
            data = draw.pdf([page])
            add(name, "hidden", variant, data, content=[1], values=values, hidden=hidden)
    for fault, rows in PAGES.items():
        for n, (kinds, reasons) in enumerate(rows, 1):
            name = f"{fault.replace(' ', '-')}-{n}"
            rng = random.Random(f"faults/{name}")
            pages, values = [], []
            for number, kind in enumerate(kinds, 1):
                if kind in "TI":
                    page, found = _list(rng, number)
                    pages += draw.scan([page]) if kind == "I" else [page]
                    values += found
                else:
                    pages.append(_marks(rng) if kind == "V" else draw.Page())
            blank = [i for i, kind in enumerate(kinds, 1) if kind == "B"]
            content = [i for i, kind in enumerate(kinds, 1) if kind != "B"]
            told = {str(page): reason for page, reason in reasons.items()}
            add(name, fault, kinds, draw.pdf(pages), content=content, blank=blank, values=values,
                reasons=told)  # fmt: skip
    return out


def make(doc: str) -> bytes:
    return _documents()[doc][1]


def gold() -> Json:
    about = (
        "Documents with a planted defect that a reader can hide: a wrong font map, hidden text, "
        "an image page, a blank page, and a page with only lines and shapes "
        "(bench/readers/faults.py)."
    )
    docs = [found for found, _ in _documents().values()]
    return {"format": goldset.FORMAT, "name": "faults", "about": about, "documents": docs}


if __name__ == "__main__":
    goldset.freeze("faults")
