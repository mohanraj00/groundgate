"""The signs of an HTML page: struck, repaired and hidden places (read/signs.py, #962)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import groundgate as gg
from groundgate.cli import main
from groundgate.model import PacketError
from groundgate.read import ReadError, read
from groundgate.read.document import Document, DocumentError, _read_document_here, read_document
from groundgate.read.markup import html_nodes, html_text
from groundgate.read.signs import Sign
from groundgate.store import FolderStore
from groundgate.store.packets import admit_packet, put_reading

DESK = (
    "<h1>Desk fees</h1><table><tr><th>Item</th><th>Fee</th></tr>"
    "<tr><td>Lost card</td><td><del>$10</del> $12</td></tr></table>"
)


def _signs(html: str, reason: str | None = None) -> list[tuple[str, str]]:
    """The reason and the text of each sign, or the text of each sign with ``reason``."""
    _, model = _read_document_here(Path("x.html"), None, ocr=False, signs=True, data=html.encode())
    data = model.text.encode()
    assert model.signs is not None
    out = [(s["reason"], data[s["start"] : s["end"]].decode()) for s in model.signs]
    return out if reason is None else [s for s in out if s[0] == reason]


def _struck(html: str) -> list[str]:
    return [text for _, text in _signs(html, "struck")]


def _table(row: str) -> str:
    return f"<table><tr><th>A</th><th>B</th></tr>{row}</table><p>after</p>"


@pytest.mark.parametrize(
    ("html", "want"),
    [
        ("<p>Fee <del>$10</del> $12</p>", ["$10"]),
        ("<p>Fee <s>$10</s> $12</p>", ["$10"]),
        ("<p>Fee <strike>$10</strike> $12</p>", ["$10"]),
        ("<p>Fee <DEL> $10 </DEL> $12</p>", ["$10"]),
        ('<p>Fee <span style="text-decoration: line-through">$10</span> $12</p>', ["$10"]),
        ('<p>Fee <b style="TEXT-DECORATION-LINE:underline line-through">$10</b> 12', ["$10"]),
        ('<p>Fee <b style="text-decoration:underline">$10</b></p>', []),
        ('<p>Fee <b style="text-decoration:none;x:line-through">$10</b></p>', []),
        ('<p>Fee <b style="--text-decoration:line-through">$10</b></p>', []),
        ('<p>Fee <b style="x-text-decoration-line:line-through">$10</b></p>', []),
        ('<p>Fee <b style="color:red;text-decoration:line-through">$10</b></p>', ["$10"]),
        ('<p>Fee <b style="color:red; text-decoration:line-through">$10</b></p>', ["$10"]),
        # The "/" does not end an element of HTML.
        ("<p>Fee <del/>$10</p>", ["$10"]),
        ("<p>Fee <del/>$10</del> $12</p>", ["$10"]),
        ('<p>Fee <b style="text-decoration:line-through"/>$10</b> $12</p>', ["$10"]),
        ('<p><b style="text-decoration:line-through">a<b/>b</b>c</b>d</p>', ["abc"]),
        ("<p><del>a <s>b</s> c</del> d</p>", ["a b c"]),
        ("<p><del>a <s>b</del> c</s> d</p>", ["a b c"]),
        ("<p><del>a <del>b</del> c</del> d</p>", ["a b c"]),
        ('<p><span style="text-decoration:line-through">a <span>b</span> c</span> d', ["a b c"]),
        ("<p>a</del> b</p>", []),
        ("<p><del></del>a</p>", []),
        ('<p style="text-decoration:line-through">old<p>new</p>', ["old"]),
        ("<p>a <del>b</p><p>c</p>", ["b\n\nc"]),
        ("<del><p>a</p><p>b</p></del><p>c</p>", ["a\n\nb"]),
        ("<p><del><br style='text-decoration:line-through'>a</del> b</p>", ["a"]),
        # A browser ignores an end tag, or a start tag, because of an element that is open.
        ("<del><button></del></button>$10</del> $12", ["$10"]),
        ("<del><div></del></div>$10</del> $12", ["$10"]),
        ("<form><p style='text-decoration:line-through'><form>$10</p></form>$12", ["$10\n\n$12"]),
        ("<p style='text-decoration:line-through'><button><div>$10</button></p>$12", ["$10"]),
        ("<li style='text-decoration:line-through'><ul></li></ul>$10</li>$12", ["$10"]),
        ("<h1 style='text-decoration:line-through'><h2>a</h1>$10</h1>$12", ["a\n\n$10"]),
        ("<ul><li style='text-decoration:line-through'>$10<li>$12</ul>", ["$10"]),
        ("<form style='text-decoration:line-through'><p>$10</form>$12", ["$10$12"]),
        ("<form style='text-decoration:line-through'>$10</form>$12", ["$10"]),
        # SVG and MathML can strike a text with an attribute.
        ('<svg><text text-decoration="line-through">$10</text></svg> $12', ["$10"]),
        ('<svg><g text-decoration=" Line-Through "><text>$10</text></g></svg> $12', ["$10"]),
        ('<svg><text text-decoration="line-\\74hrough">$10</text></svg> $12', ["$10"]),
        ('<svg text-decoration="line-through"><text>$10</text></svg> $12', ["$10"]),
        (
            '<table><tr><td><svg><text text-decoration="line-through">$10</text></svg></td></tr>'
            "</table>",
            ["$10"],
        ),
        # A ``use`` can show a text of the page again, in a struck place.
        (
            '<svg><defs><text id="p">$10</text></defs><g text-decoration="line-through">'
            '<use href="#p"></use></g></svg>',
            ["$10"],
        ),
        (
            '<p>a</p><svg><use text-decoration="line-through"/><text id="p">$10</text></svg>',
            ["a\n\n$10"],
        ),
        (
            '<p>a</p><del><svg><use href="#p"/></svg></del><svg><text id="p">$10</text></svg>',
            ["a\n\n$10"],
        ),
        ('<svg><text id="p">$10</text><use href="#p"/></svg><del>$5</del>', ["$5"]),
        ('<p>$12</p><del><svg><use href="#icon"/></svg>$10</del>', ["$10"]),
        # A browser ignores such an attribute on an HTML element.
        ('<p text-decoration="line-through">$12</p>', []),
        ('<svg><text>a</text></svg><p text-decoration="line-through">$12</p>', []),
        # In an ``svg`` or a ``math``, the "/" ends an element, also a struck one (#988).
        ('<svg><g text-decoration="line-through"/><text>$12</text></svg><p>$14</p>', []),
        ('<svg text-decoration="line-through"/><p>$12</p>', []),
        ('<math><menclose notation="horizontalstrike"/><mn>10</mn></math> 12', []),
        ('<math style="text-decoration:line-through"/>12', []),
        (
            '<svg><g text-decoration="line-through"><path d="M0"/><text>$12</text></g></svg> $14',
            ["$12"],
        ),
        ("<svg><foreignObject><del/>$12</foreignObject></svg>", ["$12"]),
        ("<del/>$12", ["$12"]),
        ('<svg><foreignObject><p text-decoration="line-through">$12</p></foreignObject></svg>', []),
        ('<menclose notation="updiagonalstrike">$12</menclose>', []),
        ('<p>$12<set attributeName="text-decoration" to="line-through"></set></p>', []),
        ('<svg><text text-decoration="underline">$10</text></svg> $12', []),
        ('<math><menclose notation="horizontalstrike"><mn>10</mn></menclose></math> 12', ["10"]),
        ('<math><menclose notation="box"><mn>10</mn></menclose></math> 12', []),
        (
            '<svg><text>$10<set attributeName="text-decoration" to="line-through"/></text></svg>',
            ["$10"],
        ),
        ('<svg><text>$10<set attributeName="fill" to="red"/></text></svg>', []),
        # A browser opens the element again, or moves it out of the table.
        ("<p><s>a</p><p>$10</p>", ["a\n\n$10"]),
        ("<table><s><tr><td>a</td></tr></table>$10</s>$12", ["a\n\n$10"]),
        ("a<body style='text-decoration:line-through'>$10", ["a$10"]),
        ("<svg><title>Icon</title></svg><del>$10</del> $12", ["$10"]),
        ("<svg><template><del></template></svg>$10", ["$10"]),
        ("<del>$10 <svg/></del> $12", ["$10"]),
        ("<p>x <ins>new</ins></p>", []),
        ("<script>'<del>'</script><p>a</p>", []),
        ("<noscript><del></noscript><p>a</p>", []),
        ("<p>e<del>\u0301x</del> y</p>", ["\u00e9x y"]),
    ],
)
def test_struck_text(html: str, want: list[str]) -> None:
    assert _struck(html) == want


@pytest.mark.parametrize(
    ("row", "want"),
    [
        ("<tr><td><del>1</td><td>2</td></tr>", ["1"]),
        ("<tr><td><s>1<td>2</tr>", ["1"]),
        ('<tr style="text-decoration:line-through"><td>1</td><td>2</td></tr>', ["1\t2"]),
        ('<tr style="text-decoration:line-through"><td>1</td><td>2<tr><td>3<td>4', ["1\t2"]),
        ('<tr><td style="text-decoration:line-through">1</td><td>2</td></tr>', ["1"]),
        ('<tbody style="text-decoration:line-through"><tr><td>1<tr><td>2</tbody>', ["1\n2"]),
        ("<tr><td><del>1<table><tr><td>2</td></tr></table>3</del></td><td>4</td></tr>",
         ["1\n\n2\n\n3"]),
        ("<tr><td><table><tr><td><del>1</td></tr></table>2</td><td>3</td></tr>", ["1"]),
        ("<tr><td><del>1</th></del> 2</td></tr>", ["1"]),
    ],
)  # fmt: skip
def test_a_struck_place_ends_with_its_cell(row: str, want: list[str]) -> None:
    assert _struck(_table(row)) == want


def test_a_struck_table_and_a_table_with_no_end_tag() -> None:
    assert _struck("<del><table><tr><td>1</td></tr></table></del><p>b</p>") == ["1"]
    table = '<table style="text-decoration:line-through"><tr><td>1</td></tr></table><p>b</p>'
    assert _struck(table) == ["1"]
    assert _struck("<del><table><tr><td>1<p>b</p>") == ["1\n\nb"]


def test_a_cell_with_no_end_tag() -> None:
    assert _signs(_table("<tr><td>1<td>2</td></tr>"), "no_end_tag") == [("no_end_tag", "1")]
    assert _signs(_table("<tr><td>1<td>2"), "no_end_tag") == [
        ("no_end_tag", "1"),
        ("no_end_tag", "2"),
    ]
    assert _signs(_table("<tr><td>1</th><td>2</td></tr>"), "no_end_tag") == [("no_end_tag", "1")]
    assert _signs(_table("<tr><td/><td>2</td></tr>")) == []


def test_a_struck_cell_with_a_slash_stays_open_to_the_next_cell() -> None:
    cell = '<td style="text-decoration:line-through"/>'
    assert _struck(_table(f"<tr>{cell}1<td>2</td></tr>")) == ["1"]


@pytest.mark.parametrize(
    ("style", "struck"),
    [
        (r"text-decoration:line\-through", True),
        (r"text-decoration:l\69ne-through", True),
        (r"text-decoration:\6c ine-through", True),
        (r"text-decoration:\00006cine-through", True),
        (r"t\65xt-decoration:line-through", True),
        (r"x:\;;text-decoration:line\-through", True),
        ("text-decoration/* a */:line-through", True),
        ("text-decoration:/* ; */line-through", True),
        ("content:'/*';text-decoration:line-through", True),
        ("background:url(/*);text-decoration:line-through", True),
        ("/* a */text-decoration:line-through", True),
        ("-webkit-text-decoration:line-through", True),
        ("text-decoration:var(--old)", True),
        (r"text-decoration:line-through\41", False),
        (r"\-text-decoration:line-through", False),
        (r"text-decoration:\110000 \0 \d800 none", False),
        ("text-decoration-color:red;x:line-through", False),
        ("text-decoration:underline rgb(1, 2, 3)", False),
        ("color:red/* old */", False),
    ],
)
def test_a_style_with_an_escape_or_a_comment(style: str, struck: bool) -> None:
    assert _struck(f'<p>Fee <b style="{style}">$10</b></p>') == (["$10"] if struck else [])


def test_the_search_of_a_long_style_is_linear() -> None:
    # The search was quadratic: 115 KB of this style took more than 7 seconds.
    style = "text-decoration:x " * 60_000
    assert _struck(f'<p>Fee <b style="{style}">$10</b></p>') == []
    assert _struck(f'<p>Fee <b style="{style}line-through">$10</b></p>') == ["$10"]
    for piece in ("/*", "\\", "\\41 ", "text-decoration:/*"):
        assert _struck(f'<p>Fee <b style="{piece * 60_000}">$10</b></p>') == []


def test_a_hidden_element_gives_its_place() -> None:
    html = '<p>Fee $5<span style="display:none"> <del>and $2</del></span> each day</p>'
    _, model = _read_document_here(Path("x.html"), None, ocr=False, signs=True, data=html.encode())
    assert model.text == "Fee $5 each day"
    assert model.signs == [{"start": 6, "end": 6, "reason": "hidden"}]
    assert model.doubt == []
    assert _signs("<p hidden>a<p>b</p></p><p>c</p>") == [("hidden", "")]


@pytest.mark.parametrize("end", [">", "/>"])
def test_a_hidden_image_gives_its_place_in_each_form(end: str) -> None:
    assert _signs(f"<p>A<img hidden{end}B</p>") == [("hidden", "")]
    assert _signs(f"<p>A<img hidden alt='x' title='y'{end}B</p>") == [("hidden", "")]
    assert _signs(f"<p>A<span hidden>x<img hidden{end}</span>B</p>") == [("hidden", "")]
    assert _signs(f"<p>A<br hidden{end}B</p>") == []


def test_a_hidden_self_closing_element_gives_its_place() -> None:
    assert _signs("<p>A<span hidden/>B</p>") == [("hidden", "")]
    assert _signs("<table><tr><td>1</td><td hidden/><td>2</td></tr></table>") == [("hidden", "")]


def test_an_image_and_an_attribute_give_their_text_in_source_order() -> None:
    html = (
        '<p>Lost card: <img src="fee.png" alt="$12"> or <img src="b.png"> <img alt=""/></p>'
        '<table summary="Fees of  the desk" title="Table 1"><tr><td title=" ">a</td></tr></table>'
        '<p>e<abbr title="Re\u0301sume\u0301">R</abbr><img alt="x" style="display:none"></p>'
    )
    _, model = _read_document_here(Path("x.html"), None, ocr=False, signs=True, data=html.encode())
    assert model.signs is not None
    assert [(s["reason"], s.get("text", "-")) for s in model.signs] == [
        ("image", "$12"),
        ("image", None),
        ("image", ""),
        ("attribute_text", "Table 1"),
        ("attribute_text", "Fees of the desk"),
        ("attribute_text", "R\u00e9sum\u00e9"),
        ("hidden", "-"),
    ]
    assert model.signs[0]["start"] == model.signs[0]["end"] == len("Lost card: ")
    plain, _ = read_document("x.html", data=html.encode())
    assert plain.text == model.text


def test_signs_at_one_place_keep_the_order_of_the_page() -> None:
    assert _signs('<table><tr><td><img alt="b"><del>1</del><td>2</td></table>') == [
        ("no_end_tag", "1"),
        ("image", ""),
        ("struck", "1"),
    ]


def test_a_page_with_no_such_fact_gives_an_empty_list() -> None:
    assert _signs("<h1>Fees</h1><table><tr><td>1</td></tr></table>") == []


def test_the_child_gives_the_signs_and_the_text_does_not_change() -> None:
    plain, before = read_document("x.html", data=DESK.encode())
    got, model = read_document("x.html", signs=True, data=DESK.encode())
    assert got == plain == read("x.html", data=DESK.encode())
    assert (before.signs, "signs" in before.to_dict()) == (None, False)
    assert before.options == {"pages": None} and model.options == {"pages": None, "signs": True}
    assert model.nodes == before.nodes
    start = model.text.encode().index(b"$10")
    assert model.signs == [{"start": start, "end": start + 3, "reason": "struck"}]
    assert model.doubt == [{"start": start, "end": start + 3, "confidence": 0}]
    again = Document.from_dict(model.to_dict(), model.text, source=("x.html", DESK.encode()))
    assert again.to_json() == model.to_json() and again._tables_verified()


def test_another_format_ignores_the_option() -> None:
    for name, data in (("x.xml", b"<doc><p>a <del>b</del></p></doc>"), ("x.txt", b"a")):
        _, model = read_document(name, signs=True, data=data)
        assert model.signs is None and model.options == {"pages": None}


def test_the_gate_sends_a_struck_amount_to_review() -> None:
    _, model = read_document("x.html", signs=True, data=DESK.encode())
    schema = {"fields": {"fee": {"type": "integer", "unit": "USD", "multiple": True}}}
    cands = [
        {"field": "fee", "value": n, "unit": "USD", "evidence": {"text": f"${n}"}} for n in (10, 12)
    ]
    decisions = gg.admit(model.text, schema, cands, doubt=model.doubt).decisions
    assert {d.value: (d.outcome, d.codes) for d in decisions} == {
        "10": ("needs_verification", ("READ_DOUBT",)),
        "12": ("admitted", ()),
    }


def test_the_store_takes_the_struck_places_from_the_reading(tmp_path: Path) -> None:
    file = tmp_path / "x.html"
    file.write_text(DESK, encoding="utf-8")
    schema = {"fields": {"fee": {"type": "integer", "unit": "USD"}}}
    cands = [{"field": "fee", "value": 10, "unit": "USD", "evidence": {"text": "$10"}}]
    with FolderStore(tmp_path / "store") as store:
        with pytest.raises(ValueError, match="document=True"):
            put_reading(store, file, signs=True)
        reading, doc = put_reading(store, file, signs=True, document=True)
        _, receipt = admit_packet(store, doc.text, schema, cands, reading=reading)
        assert [list(d.codes) for d in receipt.decisions] == [["READ_DOUBT"]]
        with pytest.raises(PacketError, match="each doubt span"):
            admit_packet(store, doc.text, schema, cands, reading=reading, doubt=[])


@pytest.mark.parametrize(
    "change",
    [
        {"signs": None},
        {"signs": [{"start": 0, "end": 1}]},
        {"signs": [{"start": 0, "end": 1, "reason": "other"}]},
        {"signs": [{"start": 0, "end": 0, "reason": "image"}]},
        {"signs": [{"start": 0, "end": 0, "reason": "image", "text": 1}]},
        {"signs": [{"start": 0, "end": 0, "reason": "attribute_text", "text": None}]},
        {"signs": [{"start": 0, "end": 0, "reason": "hidden", "text": "a"}]},
        {"signs": [{"start": 0, "end": 0, "reason": ["hidden"]}]},
        {"signs": [{"start": 2, "end": 1, "reason": "hidden"}]},
        {"signs": [{"start": 0, "end": 9999, "reason": "hidden"}]},
        {"signs": []},
        {"doubt": []},
        {"options": {"pages": None}},
        {"options": {"pages": None, "signs": 1}},
        {"options": {"pages": None, "signs": True, "ocr": False, "audit": True}},
    ],
)
def test_a_wrong_object_is_refused(change: dict[str, object]) -> None:
    _, model = _read_document_here(Path("x.html"), None, ocr=False, signs=True, data=DESK.encode())
    with pytest.raises(DocumentError):
        Document.from_dict({**model.to_dict(), **change}, model.text)
    plain = {k: v for k, v in model.to_dict().items() if k != "signs"}
    with pytest.raises(DocumentError):
        Document.from_dict(plain, model.text)


def test_the_cli_writes_the_signs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file, out = tmp_path / "x.html", tmp_path / "doc.json"
    file.write_text(DESK, encoding="utf-8")
    assert main(["read", str(file), "--signs"]) == 2
    assert "--signs needs --document" in capsys.readouterr().err
    assert main(["read", str(file), "--signs", "--document", str(out)]) == 0
    assert [s["reason"] for s in json.loads(out.read_text())["signs"]] == ["struck"]


@pytest.mark.parametrize(
    "page",
    [
        "<!--><del>-->$10</del> $12",
        "<!---><del>-->$10</del> $12",
        "<!-- --!><del>-->$10</del> $12",
        "<![CDATA[><del>]]>$10</del> $12",
        "<del></ del>$10</del> $12",
        "<del></del\x00>$10</del> $12",
        "<del></\u017f>$10</del> $12",
        '<p a=="><del>">$10</del> $12',
        "<del><!-- -- ></del> -->$10</del> $12",
        "<svg><style><del></style></svg>$10</del> $12",
        "<script><!-- <script></script><del>--></script>$10</del> $12",
    ],
)
def test_a_tag_that_the_parser_cuts_differently_hides_no_struck_text(page: str) -> None:
    if "$10" in html_text(page):  # an older parser takes some of these pages as a comment
        assert any("$10" in place for place in _struck(page))


@pytest.mark.parametrize(
    "page",
    [
        "<!DOCTYPE html><!-- a --><p>a</p><del>$10</del> $12",
        "<!----><p>a</p><del>$10</del> $12",
        "<?xml version='1.0'?><p title='a>b' class=x data-y>a</p><del>$10</del> $12",
        "<script>if (a<b) x('</p><!--');</script><p>a</p><del>$10</del> $12",
        "<svg><path d='M0'/></svg><style>p>a{}</style><p>a</p><del>$10</del> $12",
        "<noscript><img src=x></noscript><P>a</P><DEL>$10</DEL> $12",
        "<p>a</p><del>$10</del> $12 <p a='",
    ],
)
def test_normal_markup_puts_only_the_struck_text_in_doubt(page: str) -> None:
    assert _struck(page) == ["$10"]


def test_each_place_that_a_browser_strikes_has_a_sign() -> None:
    """Pages with wrong nesting, each with the marks (``@0@``) that a browser shows as struck. A
    place can be too long, but it cannot be absent. ``~`` is the inline style."""
    cases = json.loads((Path(__file__).parent / "fixtures" / "struck-tree.json").read_text())
    assert len(cases) > 250
    for page, struck in cases:
        html = page.replace("~>", " style='text-decoration:line-through'>")
        html = html.replace("~/>", " style='text-decoration:line-through'/>")
        found = " ".join(_struck("<!doctype html><body>" + html))
        text = html_text(html)
        missed = [n for n in struck if f"@{n}@" in text and f"@{n}@" not in found]
        assert not missed, (page, missed)


@pytest.mark.parametrize(
    "piece", ["<del>", "<table>", "<td>", "<table><tr><td><del>", "<p>", "<span hidden></span>",
              "<del>a</del> ", "</del>", "<img alt=a>", "<s><p>", "e<del>\u0301</del>",
              "<!-->", "<!--", "<p a='x' ", "<del><p a=\"", "<script><!--", "<svg><style><",
              "<svg><g/>", "<math><msup><mi>"]
)  # fmt: skip
def test_the_work_is_linear(piece: str) -> None:
    from time import process_time

    def cost(n: int) -> float:
        start = process_time()
        _signs(piece * n)
        return process_time() - start

    cost(100)
    small, large = cost(2_000), cost(16_000)
    assert large < 40 * max(small, 0.005)  # quadratic work takes 64 times


def test_the_number_of_the_signs_has_a_limit(tmp_path: Path) -> None:
    """300,000 images took 33 seconds and 278 MB in the process that called the reader."""
    from groundgate.read.signs import MAX_SIGNS

    file = tmp_path / "page.html"
    file.write_text("<p>10</p>" + "<img>" * MAX_SIGNS, encoding="utf-8")
    _, doc = read_document(file, signs=True)
    assert doc.signs is not None and len(doc.signs) == MAX_SIGNS
    obj = doc.to_dict()
    obj["signs"].append(obj["signs"][-1])
    with pytest.raises(DocumentError, match="more than 65536 signs"):
        Document.from_dict(obj, "10")
    file.write_text("<p>10</p>" + "<img>" * (MAX_SIGNS + 1), encoding="utf-8")
    with pytest.raises(ReadError, match="more than 65536 signs"):
        read_document(file, signs=True)
    assert read(file).text == "10"


@pytest.mark.parametrize(
    "piece",
    ["<div>", "<table><td>", "<x{}>", "<b><x{} style='text-decoration:line-through'></b>",
     "<table><tr><td><b>"],
)  # fmt: skip
def test_the_open_elements_have_a_limit(piece: str) -> None:
    """A page of 5 MB with 1,000,000 open elements took 198 MB, and it had no sign to count."""
    from groundgate.read.signs import MAX_OPEN

    page = "<p>10</p>" + "".join(piece.format(n) for n in range(MAX_OPEN + 1))
    with pytest.raises(ReadError, match="more than 65536 open elements"):
        html_nodes(page, [])


def test_closed_elements_do_not_count_for_the_limit() -> None:
    page = "<table><tr>" + "<td><p><b>a</b></p></td>" * 40_000 + "</table><del>$10</del>"
    signs: list[Sign] = []
    text, *_ = html_nodes(page, signs)
    assert [text[s.start : s.end] for s in signs] == ["$10"]
