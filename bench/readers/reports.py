"""The held-out set: tables in made-up reports of a library desk, in 14 layouts.

    uv run python bench/readers/reports.py     # write the pin in sets/reports.json

I wrote this generator and froze the digest of its gold before a reader read a page of it. No
rule of a reader comes from this set. A rule that comes from one of its failures needs a new
set for its measure.

| Layout | What it has |
|---|---|
| `ruled` | a line around each cell |
| `open` | no lines, only columns with right-aligned numbers |
| `heads` | lines above and below the headings and at the end of the table |
| `spans` | a heading over two columns, and a second level of headings |
| `sections` | rows under section titles |
| `wrapped` | row labels on two lines |
| `signs` | negative numbers in brackets or with a minus |
| `gaps` | cells with no text |
| `small` | 7 columns in 7 point type |
| `pair` | two tables side by side |
| `notes` | a raised footnote mark after some numbers |
| `leaders` | a list with dots between the label and the number, and no headings |
| `turned` | a landscape page, stored on its side with ``/Rotate 90`` |
| `long` | a table that continues on a second page, with its headings again |

Each layout has ``COPIES`` documents with other names and numbers. Each document has a digital
form with a text layer, and a ``-scan`` form: the same pages as images at ``DPI``. The names and
the numbers come from a seeded generator, and the gold comes from the drawing calls.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from typing import Any

import draw
import goldset

COPIES = 2
DPI = 200
Json = dict[str, Any]

PLACES = (
    "Harbor", "Mill Road", "Old Town", "North Gate", "Riverside", "Castle Hill", "West End",
    "Market Square", "Lakeside", "Orchard", "Station", "Green Lane", "Bridge Street", "Elm Park",
)  # fmt: skip
COLUMNS = (
    "Loans", "Returns", "Visits", "New members", "Holds", "Renewals", "Events", "Late items",
    "Room bookings", "Questions",
)  # fmt: skip
SUBJECTS = ("History", "Travel", "Music", "Cooking", "Maps", "Poetry", "Science", "Gardening")
MARKS = "123"


@dataclass
class Sheet:
    """The pages of one document, and the gold values that the pages print."""

    rng: random.Random
    font: str = "regular"
    bold: str = "bold"
    size: float = 10
    pages: list[draw.Page] = field(default_factory=lambda: [draw.Page()])
    values: list[Json] = field(default_factory=list)

    @property
    def page(self) -> draw.Page:
        return self.pages[-1]

    def title(self, text: str, y: float = 70) -> None:
        self.page.text(60, y, text, 15, font=self.bold)

    def line(self, y: float, text: str) -> None:
        self.page.text(60, y, text, self.size, font=self.font)

    def label(self, x: float, y: float, text: str, *, bold: bool = False) -> None:
        self.page.text(x, y, text, self.size, font=self.bold if bold else self.font)

    def head(self, right: float, y: float, text: str) -> None:
        self.page.text(right, y, text, self.size, font=self.bold, right=True)

    def value(
        self,
        right: float,
        y: float,
        text: str,
        row: str | None = None,
        column: str | list[str] | None = None,
        number: str | None = None,
    ) -> None:
        """Print a number that ends at ``right``, and add it to the gold."""
        box = self.page.text(right, y, text, self.size, font=self.font, right=True)
        # the gold is the digits; ``number`` has the sign that a bracket or a minus gives
        digits = text.strip("()-")
        self.values.append(
            {
                "id": f"v{len(self.values)}",
                "page": len(self.pages),
                "text": digits,
                "number": number or digits.replace(",", ""),
                "boxes": [box],
                "row": row,
                "column": column,
            }
        )

    def amount(self, low: int = 100, high: int = 99999) -> str:
        return f"{self.rng.randint(low, high):,}"

    def rows(self, n: int) -> list[str]:
        return self.rng.sample(PLACES, n)

    def columns(self, n: int) -> list[str]:
        return self.rng.sample(COLUMNS, n)


def _open_table(
    s: Sheet, top: float, rows: list[str], heads: list[str], *, left: float = 60,
    first: float = 250, step: float = 90, height: float = 20,
) -> float:  # fmt: skip
    """A table with no lines. Give the baseline after its last row."""
    for c, head in enumerate(heads):
        s.head(first + c * step, top, head)
    for r, row in enumerate(rows, 1):
        y = top + r * height
        s.label(left, y, row)
        for c, head in enumerate(heads):
            s.value(first + c * step, y, s.amount(), row, head)
    return top + (len(rows) + 1) * height


def ruled(s: Sheet) -> None:
    rows, heads, top = s.rows(6), s.columns(3), 130
    s.title("Library desk report by branch")
    _open_table(s, top, rows, heads, left=66, first=264, step=100, height=24)
    xs = (60, 170, 270, 370, 470)
    for i in range(len(rows) + 2):
        s.page.rule(xs[0], top - 16 + i * 24, xs[-1], top - 16 + i * 24)
    for x in xs:
        s.page.rule(x, top - 16, x, top - 16 + (len(rows) + 1) * 24)


def open_(s: Sheet) -> None:
    s.title("Branch activity in the spring term")
    end = _open_table(s, 120, s.rows(8), s.columns(3))
    visits = s.amount(1000, 9999)
    text = "The main desk answered "
    s.line(end + 30, f"{text}{visits} questions in the same term.")
    left = 60 + draw.width(text, s.size, s.font)
    digital = draw.Page().text(left, end + 30, visits, s.size, font=s.font)
    s.values.append(
        {
            "id": f"v{len(s.values)}", "page": 1, "text": visits,
            "number": visits.replace(",", ""), "boxes": [digital], "row": None, "column": None,
        }
    )  # fmt: skip


def heads(s: Sheet) -> None:
    s.font, s.bold = "serif", "serif-bold"
    s.title("Reading room use")
    end = _open_table(s, 120, s.rows(7), s.columns(4), first=230, step=88, height=18)
    for y in (106, 126, end - 12):
        s.page.rule(60, y, 500, y)


def spans(s: Sheet) -> None:
    rows, pair = s.rows(6), s.columns(2)
    s.title("Two terms side by side")
    rights = (250, 330, 420, 500)
    for right, group in ((330, "Spring term"), (500, "Autumn term")):
        wide = draw.width(group, s.size, s.bold)
        s.label(right - 70 - wide / 2, 118, group, bold=True)
        s.page.rule(right - 140, 123, right, 123)
    for c, right in enumerate(rights):
        s.head(right, 136, pair[c % 2])
    for r, row in enumerate(rows, 1):
        y = 136 + r * 20
        s.label(60, y, row)
        for c, right in enumerate(rights):
            group = ("Spring term", "Autumn term")[c // 2]
            s.value(right, y, s.amount(), row, [group, pair[c % 2]])


def sections(s: Sheet) -> None:
    heads_, rows = s.columns(3), s.rows(8)
    s.title("Loans by district and branch")
    y = 120.0
    for c, head in enumerate(heads_):
        s.head(270 + c * 95, y, head)
    for part, name in enumerate(("North district", "South district")):
        y += 20
        s.label(60, y, name, bold=True)
        for row in rows[part * 4 : part * 4 + 4]:
            y += 18
            s.label(74, y, row)
            for c, head in enumerate(heads_):
                s.value(270 + c * 95, y, s.amount(), row, head)


def wrapped(s: Sheet) -> None:
    heads_ = s.columns(3)
    s.title("Collections and their use")
    y = 120.0
    for c, head in enumerate(heads_):
        s.head(290 + c * 90, y, head)
    for subject in s.rng.sample(SUBJECTS, 6):
        lines = (f"{subject} books and", "magazines for adults")
        y += 24
        s.label(60, y, lines[0])
        s.label(60, y + 12, lines[1])
        for c, head in enumerate(heads_):
            s.value(290 + c * 90, y + 12, s.amount(), " ".join(lines), head)
        y += 12


def signs(s: Sheet) -> None:
    rows, heads_ = s.rows(8), s.columns(3)
    s.title("Change against the year before")
    for c, head in enumerate(heads_):
        s.head(250 + c * 95, 120, head)
    for r, row in enumerate(rows, 1):
        y = 120 + r * 20
        s.label(60, y, row)
        for c, head in enumerate(heads_):
            text = s.amount(100, 9999)
            plain = text.replace(",", "")
            form = s.rng.choice(("{}", "({})", "-{}"))
            value = plain if form == "{}" else f"-{plain}"
            s.value(250 + c * 95, y, form.format(text), row, head, value)


def gaps(s: Sheet) -> None:
    rows, heads_ = s.rows(8), s.columns(4)
    s.title("Events and bookings")
    for c, head in enumerate(heads_):
        s.head(230 + c * 88, 120, head)
    for r, row in enumerate(rows, 1):
        y = 120 + r * 20
        s.label(60, y, row)
        empty = s.rng.sample(range(4), 2) if r % 2 else []
        for c, head in enumerate(heads_):
            if c not in empty:
                s.value(230 + c * 88, y, s.amount(1, 999), row, head)


def small(s: Sheet) -> None:
    s.size = 7
    s.title("Full table of the year")
    _open_table(s, 110, s.rows(14), s.columns(7), first=170, step=62, height=11)


def pair(s: Sheet) -> None:
    s.size = 9
    s.title("Two desks in one month")
    rows = s.rows(14)
    for left, part in ((50, rows[:7]), (320, rows[7:])):
        _open_table(s, 120, part, s.columns(2), left=left, first=left + 150, step=80, height=17)


def notes(s: Sheet) -> None:
    rows, heads_ = s.rows(7), s.columns(3)
    s.title("Use of the mobile library")
    for c, head in enumerate(heads_):
        s.head(250 + c * 95, 120, head)
    for r, row in enumerate(rows, 1):
        y = 120 + r * 20
        s.label(60, y, row)
        for c, head in enumerate(heads_):
            right = 250 + c * 95
            s.value(right, y, s.amount(), row, head)
            if s.rng.random() < 0.4:
                s.page.text(right + 0.5, y - 4, s.rng.choice(MARKS), 6, font=s.font)
    for i, mark in enumerate(MARKS):
        y = 300 + i * 14
        s.page.text(60, y - 3, mark, 6, font=s.font)
        s.line(y, f"   {('Closed for repairs.', 'An estimate.', 'From a hand count.')[i]}")


def leaders(s: Sheet) -> None:
    s.title("Items on the shelves")
    for r, subject in enumerate(SUBJECTS):
        y = 120 + r * 18
        row, text = f"{subject} books", s.amount()
        s.label(60, y, row)
        left = 60 + draw.width(row, s.size, s.font) + 4
        room = 400 - draw.width(text, s.size, s.font) - 4 - left
        dot = draw.width(" .", s.size, s.font)
        s.page.text(left, y, " ." * int(room / dot), s.size, font=s.font)
        s.value(400, y, text, row)


def turned(s: Sheet) -> None:
    s.pages[0] = draw.Page(width=792, height=612, turned=True)
    s.title("Year table on a landscape page")
    _open_table(s, 120, s.rows(9), s.columns(6), first=230, step=95)


def long(s: Sheet) -> None:
    heads_ = s.columns(3)
    names = [f"{place} {kind}" for place in s.rows(14) for kind in ("desk", "hall", "room")]
    s.title("All desks, halls and rooms")
    _open_table(s, 110, names[:32], heads_, first=270, height=20)
    s.pages.append(draw.Page())
    _open_table(s, 70, names[32:], heads_, first=270, height=20)


LAYOUTS: dict[str, Callable[[Sheet], None]] = {
    "ruled": ruled, "open": open_, "heads": heads, "spans": spans, "sections": sections,
    "wrapped": wrapped, "signs": signs, "gaps": gaps, "small": small, "pair": pair,
    "notes": notes, "leaders": leaders, "turned": turned, "long": long,
}  # fmt: skip


@cache
def _sheet(name: str) -> Sheet:
    sheet = Sheet(random.Random(f"reports/{name}"))
    LAYOUTS[name.rpartition("-")[0]](sheet)
    return sheet


def make(doc: str) -> bytes:
    name = doc.removesuffix("-scan")
    pages = _sheet(name).pages
    return draw.pdf(pages if name == doc else draw.scan(pages, DPI))


def _questions(values: list[Json]) -> Json:
    """The schema and the facts for the extractor ``structure``: one field for each row."""
    rows = {v["row"]: v for v in values if isinstance(v["column"], str)}
    heads_ = list(dict.fromkeys(v["column"] for v in values if isinstance(v["column"], str)))
    if not rows:
        return {}
    names = {row: f"row_{i}" for i, row in enumerate(rows)}
    fields = {
        names[row]: {"type": "number", "aliases": [row], "keys": heads_} for row in rows
    }  # fmt: skip
    facts = [
        {"field": names[v["row"]], "key": v["column"], "value": v["number"], "unit": None}
        for v in values
        if isinstance(v["column"], str)
    ]
    return {"schema": {"fields": fields}, "facts": facts}


def gold() -> Json:
    docs = []
    for layout in LAYOUTS:
        for n in range(1, COPIES + 1):
            name = f"{layout}-{n}"
            sheet = _sheet(name)
            common = {
                "values": sheet.values,
                "content": list(range(1, len(sheet.pages) + 1)),
                **_questions(sheet.values),
            }
            for form in ("digital", "scan"):
                doc = name if form == "digital" else f"{name}-scan"
                sha = hashlib.sha256(make(doc)).hexdigest() if form == "digital" else None
                source = {"made": "reports", "sha256": sha}
                docs.append(
                    {"id": doc, "groups": [form, f"{form}: {layout}"], "source": source, **common}
                )
    about = (
        f"The held-out set: {len(LAYOUTS)} table layouts of made-up library reports, each as a "
        f"digital PDF and as a scan at {DPI} dpi (bench/readers/reports.py)."
    )
    return {"format": goldset.FORMAT, "name": "reports", "about": about, "documents": docs}


if __name__ == "__main__":
    goldset.freeze("reports")
