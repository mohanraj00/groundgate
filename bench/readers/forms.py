"""Forms of a made-up agency with planted values, at each level of a degradation ladder (#876).

    uv run python bench/readers/forms.py     # write the pin in sets/forms.json

The set has ``COPIES`` forms of each kind: a wage statement with boxes, an interest statement
with boxes, and an account statement with a table. Each form exists at each level:

| Level | Form |
|---|---|
| D0 | a digital PDF with a text layer |
| D1 | a print and a scan at 300 dpi, with a skew below half a degree |
| D2 | fax quality at 200 dpi, black and white |
| D3 | a phone photo: an angle, a shadow and a blur |
| D4 | a scan of the page on its side, on its head, or with a skew of 3 degrees |
| D5 | a scan with a stamp or a pen mark over a value. Only the marked values are gold. |

The values come from a seeded generator, and each box comes from the drawing call and the
transform of the level. I froze the digest of the gold before a reader read a page. Each name,
number and ID is made up.
"""

from __future__ import annotations

import hashlib
import random
from decimal import Decimal
from functools import cache
from typing import Any

import draw
import goldset

COPIES = 18  # of each kind, so each level has 54 forms
LEVELS = ("D0", "D1", "D2", "D3", "D4", "D5")
TURNS = ("side", "head", "skew")  # one of them for each form at D4
Json = dict[str, Any]

AGENCY = "Office of Sample Statements"
NAMES = ("Alder", "Birch", "Cedar", "Hazel", "Maple", "Rowan", "Willow", "Linden")
FIRMS = ("Toy Shop", "Book Barn", "Garden Center", "Bakery", "Print Room", "Bike Repair")
STREETS = ("Example Road", "Sample Street", "Model Lane", "Test Avenue")
WAGE = (
    "Wages and tips", "Income tax withheld", "Social fund wages", "Social fund tax withheld",
    "Health fund wages", "Health fund tax withheld", "Dependent care benefits",
    "Retirement plan deferrals", "State wages", "State income tax",
)  # fmt: skip
INTEREST = (
    "Interest income", "Early withdrawal penalty", "Interest on savings bonds",
    "Income tax withheld", "Investment expenses", "Foreign tax paid", "Tax-exempt interest",
    "Bond premium",
)  # fmt: skip
ENTRIES = (
    "Book order", "Garden tools", "Bus pass", "Rent of a hall", "Paper and ink", "Bakery order",
    "Toy repair", "Train ticket", "Museum visit", "Music lesson", "Bike parts", "Picnic supplies",
)  # fmt: skip


class Form:
    """One page and its planted values."""

    def __init__(self, seed: str) -> None:
        self.rng = random.Random(seed)
        self.page = draw.Page()
        self.values: list[Json] = []
        self.fields: Json = {}
        self.facts: list[Json] = []

    def value(
        self, x: float, y: float, text: str, size: float = 10, *, font: str = "regular",
        right: bool = False, amount: bool = False, row: str | None = None,
        column: str | None = None,
    ) -> None:  # fmt: skip
        box = self.page.text(x, y, text, size, font=font, right=right)
        digits = text.lstrip("-")
        self.values.append(
            {
                "id": f"v{len(self.values)}",
                "page": 1,
                "text": digits,
                "number": text.replace(",", "") if amount else None,
                "boxes": [box],
                "row": row,
                "column": column,
            }
        )

    def fact(self, label: str, text: str) -> None:
        name = "_".join(label.lower().replace("-", " ").split())
        self.fields[name] = {"type": "number", "unit": "USD", "aliases": [label]}
        value = {"field": name, "key": None, "value": text.replace(",", ""), "unit": "USD"}
        self.facts.append(value)

    def amount(self, low: int, high: int) -> str:
        return f"{Decimal(self.rng.randint(low, high)) / 100:,.2f}"

    def number(self, form: str) -> str:
        return "".join(str(self.rng.randint(0, 9)) if c == "#" else c for c in form)

    def person(self) -> str:
        return f"{self.rng.choice('ABCDEFGH')}. {self.rng.choice(NAMES)}"

    def firm(self) -> str:
        return f"{self.rng.choice(NAMES)} {self.rng.choice(FIRMS)}"

    def address(self) -> str:
        return f"{self.rng.randint(1, 199)} {self.rng.choice(STREETS)}"


def _boxes(form: Form, title: str, labels: tuple[str, ...], payer: str, payee: str) -> None:
    """A form with boxes: a small label at the top of each box, and the value below it."""
    page, rng = form.page, form.rng
    page.text(50, 56, title, 14, font="bold")
    page.text(50, 72, f"{AGENCY}. This form is made up.", 8)
    page.text(560, 56, str(rng.randint(2021, 2029)), 14, font="bold", right=True)
    left, middle, right, top, step = 50, 305, 560, 90, 36
    texts = (
        (f"{payer} ID number", form.number("##-#######")),
        (f"{payer} name", form.firm()),
        (f"{payer} address", form.address()),
        (f"{payee} ID number", form.number("9##-00-####")),
        (f"{payee} name", form.person()),
        (f"{payee} address", form.address()),
        ("Control number", form.number("AX####-##")),
    )
    for i, (label, text) in enumerate(texts):
        y = top + i * step
        page.frame(left, y, middle, y + step)
        page.text(left + 4, y + 9, label, 6.5)
        form.value(left + 8, y + 27, text, 10, font="mono")
    chosen = [labels[0], *rng.sample(labels[1:], len(labels) - 1)]
    width = (right - middle) / 2
    for i, label in enumerate(chosen):
        x, y = middle + (i % 2) * width, top + (i // 2) * (step + 4)
        page.frame(x, y, x + width, y + step + 4)
        page.text(x + 4, y + 9, f"{i + 1}  {label}", 6.5)
        text = form.amount(1_00, 9_999_99) if i else form.amount(10_000_00, 99_999_99)
        form.value(x + width - 8, y + 29, text, 10, font="mono", right=True, amount=True)
        form.fact(label, text)


def wage(form: Form) -> None:
    _boxes(form, "Wage statement", WAGE, "Employer", "Employee")


def interest(form: Form) -> None:
    _boxes(form, "Interest statement", INTEREST, "Payer", "Recipient")


def account(form: Form) -> None:
    """A statement on one page: a summary, then a table with a balance on each row."""
    page, rng = form.page, form.rng
    page.text(50, 60, f"{rng.choice(NAMES)} Savings Club", 15, font="serif-bold")
    page.text(50, 78, "Account statement. This club is made up.", 9, font="serif")
    for i, (label, text) in enumerate(
        (("Member", form.person()), ("Address", form.address()),
         ("Account number", form.number("00##-####-##")))
    ):  # fmt: skip
        page.text(50, 104 + i * 14, label, 10, font="serif")
        form.value(150, 104 + i * 14, text, 10, font="serif")
    balance = Decimal(rng.randint(2_000_00, 9_000_00)) / 100
    opening = f"{balance:,.2f}"
    heads, rights = ("Date", "Entry", "Amount", "Balance"), (50, 120, 420, 540)
    page.text(50, 164, "Opening balance", 10, font="serif-bold")
    form.value(540, 164, opening, 10, font="serif", right=True, amount=True)
    form.fact("Opening balance", opening)
    top = 196
    for head, x in zip(heads, rights, strict=True):
        page.text(x, top, head, 10, font="serif-bold", right=x > 400)
    page.rule(50, top + 5, 540, top + 5)
    days = sorted(rng.sample(range(1, 29), 10))
    for i, (day, entry) in enumerate(zip(days, rng.sample(ENTRIES, 10), strict=True), 1):
        y = top + i * 17
        change = Decimal(rng.randint(-400_00, 500_00)) / 100
        balance += change
        page.text(50, y, f"2027-03-{day:02}", 10, font="serif")
        page.text(120, y, entry, 10, font="serif")
        for x, head, number in ((420, "Amount", change), (540, "Balance", balance)):
            form.value(x, y, f"{number:,.2f}", 10, font="serif", right=True, amount=True,
                       row=entry, column=head)  # fmt: skip
    page.rule(50, top + 178, 540, top + 178)
    closing = f"{balance:,.2f}"
    page.text(50, top + 194, "Closing balance", 10, font="serif-bold")
    form.value(540, top + 194, closing, 10, font="serif", right=True, amount=True)
    form.fact("Closing balance", closing)


KINDS = {"wage": wage, "interest": interest, "account": account}


def _pen(page: draw.Page, box: draw.Box, rng: random.Random) -> None:
    """A wave of a pen through the value."""
    x0, top, x1, bottom = box
    y, high = page.height - (top + bottom) / 2, bottom - top
    step = (x1 - x0 + 12) / 3
    line = b"q 0.15 G %.2f w %.2f %.2f m " % (rng.uniform(0.9, 1.5), x0 - 6, y)
    for i in range(3):
        x = x0 - 6 + i * step
        line += b"%.2f %.2f %.2f %.2f %.2f %.2f c " % (
            x + step / 3, y + high * rng.uniform(0.4, 0.9),
            x + 2 * step / 3, y - high * rng.uniform(0.4, 0.9),
            x + step, y + high * rng.uniform(-0.3, 0.3),
        )  # fmt: skip
    page.raw(line + b"S Q\n")


def _stamp(page: draw.Page, box: draw.Box, rng: random.Random) -> None:
    """A gray rubber stamp with a frame and a word, at an angle, over the value."""
    x, y = (box[0] + box[2]) / 2, page.height - (box[1] + box[3]) / 2
    sine = rng.uniform(-0.25, 0.25)
    page.raw(
        b"q 0.5 g 0.5 G 1.4 w %.4f %.4f %.4f %.4f %.2f %.2f cm -38 -10 76 20 re S "
        b"BT /F2 13 Tf -33 -4.5 Td (RECEIVED) Tj ET Q\n"
        % (1 - sine * sine / 2, sine, -sine, 1 - sine * sine / 2, x, y)
    )


@cache
def _form(name: str, mark: bool = False) -> Form:
    form = Form(f"forms/{name}")
    KINDS[name.partition("-")[0]](form)
    if mark:  # over two amounts, and the gold has only these two
        n = int(name.rpartition("-")[2])
        amounts = [v for v in form.values if v["number"] is not None]
        form.values = form.rng.sample(amounts, 2)
        for value in form.values:
            (_pen if n % 2 else _stamp)(form.page, value["boxes"][0], form.rng)
    return form


def _turn(name: str) -> str:
    return TURNS[int(name.rpartition("-")[2]) % len(TURNS)]


def _damage(doc: str) -> tuple[Form, Any]:
    """The form of a document, and the damage of its level. It is None for a digital form."""
    import damage
    import numpy as np

    name, _, level = doc.rpartition("-")
    form = _form(name, mark=level == "D5")
    seed = int.from_bytes(hashlib.sha256(f"forms/{doc}".encode()).digest()[:4], "big")
    noise = np.random.RandomState(seed)
    if level == "D0":
        return form, None
    if level == "D2":
        return form, damage.fax(form.page, noise)
    if level == "D3":
        return form, damage.photo(form.page, noise)
    if level == "D4" and _turn(name) != "skew":
        return form, damage.quarter(form.page, noise, 1 + TURNS.index(_turn(name)))
    degrees = 3.0 if level == "D4" else float(noise.uniform(-0.5, 0.5))
    return form, damage.scan(form.page, noise, degrees)


def make(doc: str) -> bytes:
    form, found = _damage(doc)
    return draw.pdf([form.page if found is None else found[1]()])


def gold() -> Json:
    import damage

    docs = []
    for kind in KINDS:
        for n in range(1, COPIES + 1):
            for level in LEVELS:
                doc = f"{kind}-{n}-{level}"
                form, found = _damage(doc)
                values = form.values
                if found is not None:
                    move = found[0]
                    values = [
                        {**v, "boxes": [damage.moved(b, move) for b in v["boxes"]]} for v in values
                    ]
                groups = [level, f"{level}: {kind}"]
                if level == "D4":
                    groups.append(f"{level}: {_turn(f'{kind}-{n}')}")
                sha = hashlib.sha256(make(doc)).hexdigest() if level == "D0" else None
                docs.append(
                    {
                        "id": doc,
                        "groups": groups,
                        "source": {"made": "forms", "sha256": sha},
                        "content": [1],
                        "values": values,
                        "schema": {"fields": form.fields},
                        "facts": form.facts,
                    }
                )
    about = (
        f"{len(KINDS) * COPIES} forms of a made-up agency at each of {len(LEVELS)} levels of "
        "damage, from a digital PDF (D0) to a mark over a value (D5). bench/readers/forms.py "
        "defines the levels."
    )
    return {"format": goldset.FORMAT, "name": "forms", "about": about, "documents": docs}


if __name__ == "__main__":
    goldset.freeze("forms")
