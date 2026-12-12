"""Two challengers of the reader bench, as a spike: GLM-OCR (#888) and PaddleOCR-VL-1.8 (#892).

Both are models with 0.9B parameters that read one region of a page image. This module renders each
page, finds the regions with PP-DocLayoutV3, and gives each region to the model. It then uses the
mapping of the Docling adapter. So each word has the box of its region, and each word is in doubt,
because no text layer proves it.

This is not an adapter of groundgate. It needs ``transformers``, ``torch`` and ``torchvision``, and
it runs on the processor. Each model has a pinned revision.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

DPI = 200
MAX_TOKENS = 4096
MAX_PIXELS = 1280 * 28 * 28
LAYOUT = ("PaddlePaddle/PP-DocLayoutV3_safetensors", "e4f489dc536556fc1be02b973ba06756e0d4a2ac")
SKIP = {"image", "chart", "seal"}
HEADINGS = {"doc_title": "title", "paragraph_title": "section_header"}


@dataclass(frozen=True)
class Model:
    name: str
    revision: str
    text: str  # the prompt for a region of text
    table: str  # the prompt for a table


MODELS = {
    "glm-ocr": Model(
        "zai-org/GLM-OCR", "2e85a62840ccac27daa451df36c736c4636b8628",
        "Text Recognition:", "Table Recognition:",
    ),
    "paddleocr-vl": Model(
        "PaddlePaddle/PaddleOCR-VL-1.8", "104b2c073daf3dd0fa96d2f1eca46c5002f0e6f5",
        "OCR:", "Table Recognition:",
    ),
}  # fmt: skip


class _Html(HTMLParser):
    """The cells of the first table of an HTML text, as (text, rows, columns, header)."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[list[Any]]] = []
        self._open: list[Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            given = dict(attrs)
            span = [int(v) if (v := given.get(k) or "1").isdigit() else 1
                    for k in ("rowspan", "colspan")]  # fmt: skip
            self._open = ["", *span, tag == "th"]
            if not self.rows:
                self.rows.append([])
            self.rows[-1].append(self._open)
        elif tag == "br" and self._open is not None:
            self._open[0] += " "

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th"):
            self._open = None

    def handle_data(self, data: str) -> None:
        if self._open is not None:
            self._open[0] += data


def _otsl(text: str) -> list[list[list[Any]]]:
    """The cells of a table in OTSL: a token starts each place of the grid."""
    grid = []
    for line in text.split("<nl>"):
        found = re.findall(r"<(fcel|ecel|lcel|ucel|xcel|ched|rhed)>([^<]*)", line)
        if found:
            grid.append(found)
    rows: list[list[list[Any]]] = []
    for r, line in enumerate(grid):
        rows.append([])
        for c, (mark, words) in enumerate(line):
            if mark in ("lcel", "ucel", "xcel"):
                continue
            wide = high = 1
            while c + wide < len(line) and line[c + wide][0] == "lcel":
                wide += 1
            while (
                r + high < len(grid)
                and c < len(grid[r + high])
                and (grid[r + high][c][0] == "ucel")
            ):
                high += 1
            rows[-1].append([words, high, wide, mark in ("ched", "rhed")])
    return rows


def table(text: str) -> dict[str, Any] | None:
    """The table data of a ``DoclingDocument`` from the answer of a model, or None."""
    if "<fcel>" in text or "<ecel>" in text:
        rows = _otsl(text)
    else:
        parser = _Html()
        parser.feed(text)
        rows = parser.rows
    cells, taken = [], set()
    for r, line in enumerate(rows):
        c = 0
        for words, high, wide, head in line:
            while (r, c) in taken:
                c += 1
            high = min(high, len(rows) - r)
            places = {(y, x) for y in range(r, r + high) for x in range(c, c + wide)}
            if places & taken:
                return None
            taken |= places
            cells.append({"text": " ".join(words.split()), "column_header": head,
                          "start_row_offset_idx": r, "end_row_offset_idx": r + high,
                          "start_col_offset_idx": c, "end_col_offset_idx": c + wide})  # fmt: skip
            c += wide
    if not cells:
        return None
    columns = max(c["end_col_offset_idx"] for c in cells)
    return {"num_rows": len(rows), "num_cols": columns, "table_cells": cells}


class Challenger:
    """The layout model and one reading model, in the memory of this process."""

    def __init__(self, name: str) -> None:
        import torch
        from transformers import (
            AutoImageProcessor,
            AutoModelForImageTextToText,
            AutoModelForObjectDetection,
            AutoProcessor,
        )

        self.spec = MODELS[name]
        self.torch = torch
        where, pin = LAYOUT
        self.finder = AutoModelForObjectDetection.from_pretrained(where, revision=pin).eval()
        self.images = AutoImageProcessor.from_pretrained(where, revision=pin)
        dtype = getattr(torch, os.environ.get("CHALLENGER_DTYPE", "float32"))
        pin = self.spec.revision
        self.model = AutoModelForImageTextToText.from_pretrained(
            self.spec.name, revision=pin, dtype=dtype
        ).eval()
        self.processor = AutoProcessor.from_pretrained(self.spec.name, revision=pin)

    def regions(self, image: Any) -> list[tuple[str, list[float]]]:
        """The label and the box of each region, in the reading order of the layout model."""
        with self.torch.inference_mode():
            found = self.finder(**self.images(images=image, return_tensors="pt"))
        [result] = self.images.post_process_object_detection(found, target_sizes=[image.size[::-1]])
        labels = self.finder.config.id2label
        return [
            (labels[label.item()], [float(v) for v in box.tolist()])
            for label, box in zip(result["labels"], result["boxes"], strict=True)
        ]

    def ask(self, image: Any, prompt: str) -> str:
        content = [{"type": "image", "image": image}, {"type": "text", "text": prompt}]
        least = self.processor.image_processor.size["shortest_edge"]
        inputs = self.processor.apply_chat_template(
            [{"role": "user", "content": content}],
            add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt",
            processor_kwargs={"images_kwargs": {
                "size": {"shortest_edge": least, "longest_edge": MAX_PIXELS}}},
        )  # fmt: skip
        inputs.pop("token_type_ids", None)
        with self.torch.inference_mode():
            out = self.model.generate(**inputs, max_new_tokens=MAX_TOKENS, do_sample=False)
        tokens = out[0, inputs["input_ids"].shape[-1] :]
        text = self.processor.decode(tokens, skip_special_tokens=False)
        return re.sub(r"<\|[^|>]*\|>|</s>", "", text).strip()


def read(name: str, path: Path, pages: list[int] | None) -> tuple[Any, Any]:
    """The ``Extracted`` and the ``Document`` of one PDF."""
    import pypdfium2 as pdfium
    import transformers

    from groundgate.adapters.docling import _drawn, convert
    from groundgate.read.document import FORMAT, Document
    from groundgate.store import key

    data = path.read_bytes()
    reader = _loaded(name)
    pdf = pdfium.PdfDocument(data)
    wanted = pages or list(range(1, len(pdf) + 1))
    made: dict[str, Any] = {"pages": {}, "body": {"children": []}, "texts": [], "tables": []}
    for number in wanted:
        page = pdf[number - 1]
        width, height = page.get_size()
        made["pages"][str(number)] = {"page_no": number, "size": {"width": width, "height": height}}
        image = page.render(scale=DPI / 72).to_pil().convert("RGB")
        for label, (x0, top, x1, bottom) in reader.regions(image):
            if label in SKIP:
                continue
            crop = image.crop((int(x0), int(top), int(x1) + 1, int(bottom) + 1))
            box = {k: v * 72 / DPI for k, v in zip("ltrb", (x0, top, x1, bottom), strict=True)}
            prov = [{"page_no": number, "bbox": {**box, "coord_origin": "TOPLEFT"}}]
            answer = reader.ask(crop, reader.spec.table if label == "table" else reader.spec.text)
            grid = table(answer) if label == "table" else None
            if grid is not None:
                made["body"]["children"].append({"$ref": f"#/tables/{len(made['tables'])}"})
                made["tables"].append({"label": "table", "prov": prov, "data": grid})
            elif answer:
                made["body"]["children"].append({"$ref": f"#/texts/{len(made['texts'])}"})
                made["texts"].append(
                    {"label": HEADINGS.get(label, "text"), "prov": prov, "text": answer,
                     "orig": answer}
                )  # fmt: skip
    pdf.close()
    extracted, nodes, doubt = convert(made, {}, _drawn(data, wanted), ocr=True)
    version = f"{reader.spec.revision[:12]}+layout.{LAYOUT[1][:12]}+{transformers.__version__}"
    obj = {
        "format": FORMAT, "source": key("source@1", data), "nodes": nodes, "doubt": doubt,
        "text": key("text@1", extracted.text.encode("utf-8")), "options": {"pages": pages},
        "reader": {"name": f"spike.{name}", "version": version},
    }  # fmt: skip
    return extracted, Document.from_dict(obj, extracted.text)


_READERS: dict[str, Challenger] = {}


def _loaded(name: str) -> Challenger:
    if name not in _READERS:
        _READERS[name] = Challenger(name)
    return _READERS[name]
