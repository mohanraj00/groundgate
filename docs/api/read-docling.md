# groundgate.adapters.docling.read_docling()

Release: 1.4.0 (spec 1.0).

`read_docling` reads a PDF with [Docling](https://github.com/docling-project/docling), and gives the
same two objects as [read_document()](read-document.md): the text with its places, and the
`document@1` model with the nodes and the doubt. This adapter is experimental.

Use it when the tables of a PDF need a layout model. Docling marks the heading cells of a table
that has no tags, and the own PDF reader does not.

## Call

```text
read_docling(path, pages=None, *, artifacts, ocr=False, data=None) -> tuple[Extracted, Document]
put_docling_reading(store, path, pages=None, *, artifacts, ocr=False) -> tuple[str, Extracted]
convert(document, words, marked=(), drawn=(), *, ocr=False) -> tuple[Extracted, list, list]
```

| Argument | Default | What it does |
|---|---|---|
| `path` | | A PDF file. |
| `pages` | `None` | The pages to read, from 1. |
| `artifacts` | | The folder with the models of Docling. A read never downloads a model. |
| `ocr` | `False` | Docling runs the `tesseract` program, in English, on the parts of a page with no text layer. |
| `data` | `None` | The bytes of the file. Then `read_docling` does not read `path`. |

`put_docling_reading` also writes the reading to a store. `groundgate admit --store --reading` takes
its key. A later check uses the stored reading, and it does not run Docling again.

Install the extra, which brings `torch`, and get the two models one time:

```text
pip install 'groundgate[docling]'
docling-tools models download layout tableformer -o models
```

```text
from groundgate.adapters.docling import read_docling

extracted, document = read_docling("report.pdf", artifacts="models")
receipt = admit(extracted.text, schema, candidates, doubt=document.doubt,
                completeness=extracted.completeness)
```

## Example

`convert` is the mapping without the run. It takes the exported `DoclingDocument` and the words of
each page, so it needs no package:

```python
from groundgate.adapters.docling import PageWord, convert

box = {"l": 50, "t": 20, "r": 200, "b": 30, "coord_origin": "TOPLEFT"}
item = {
    "label": "text",
    "orig": "Late fee 2.50",
    "text": "Late fee 2.50",
    "prov": [{"page_no": 1, "bbox": box, "charspan": [0, 13]}],
}
document = {
    "pages": {"1": {"page_no": 1, "size": {"width": 600, "height": 800}}},
    "body": {"children": [{"$ref": "#/texts/0"}]},
    "texts": [item],
}
page = [
    PageWord("Late", (50, 20, 70, 30)),
    PageWord("fee", (75, 20, 90, 30)),
    PageWord("2.00", (95, 20, 115, 30)),
]
extracted, nodes, doubt = convert(document, {1: page})
print(extracted.text, doubt)
print(extracted.warnings)
```

```text
Late fee 2.50 [{'start': 0, 'end': 4, 'confidence': 0}, {'start': 5, 'end': 8, 'confidence': 0}, {'start': 9, 'end': 13, 'confidence': 0}]
('page 1: docling left out 1 of the words of the page, so this page and the pages beside it are in doubt',)
```

The page has 2.00 and the item has 2.50, so the word 2.50 is in doubt. The word 2.00 is not in the
text, so the other words of the page are in doubt too. `admit` sends a value on them to a person.

## What the adapter maps

| Docling | groundgate |
|---|---|
| A title, a section header | A `heading` node, with level 1 for the title |
| A list item | An `item` node in a `list` node, with its marker in the text |
| Each other text item, also a page header and a page footer | A `paragraph` node |
| A table | `table`, `row` and `cell` nodes. A column header or a row header is a header cell. |
| A picture | No node. The text items in it are paragraphs. |

The adapter writes the text itself, in the reading order of Docling, one page after the other. It
does not use the Markdown export.

**Doubt.** A word has no doubt only when the text layer of the page has the same word at the place
of its item. A word that OCR read has the confidence of the engine. A word that no page word gives
has the confidence 0, for example a word that Docling joined at the end of a line. So the trust in a
word never comes from a model.

The gate also reads the words around a number, such as its sign and its scale word. The models decide
which words are in the text, and in which order. So two more rules give the confidence 0:

- If a visible word of a page is not in the text, each word of this page and of the pages beside it is
  in doubt. A warning gives the number of these words.
- If two words are side by side on the page and not in the text, both words are in doubt. An example is
  a minus sign that Docling puts in another block than its number.

**Completeness.** A page that shows something, and has no text in the result, is in `missing` with
its reason. `drawn` names the pages that show only lines and shapes.

**The reader record.** `reader` names the versions of groundgate, Docling and tesseract.
`options.docling` has the pipeline, the OCR option, and the SHA-256 of each weight file in `artifacts`.

## Limits

- Only the standard pipeline, on the processor and not on a GPU. A visual model (VLM) has no
  adapter.
- A text layer with wrong characters gives wrong words with no doubt, as in the own PDF reader.
- The models decide the order of the blocks. If they put another block between two lines that belong
  together, the gate reads the second line with no first line. The adapter does not find this.
- Text in a color that a person cannot see is in the text. Only the text mode that draws nothing is
  in doubt.
- Each read loads the models again, because it runs in its own process with the time and memory
  [limits of read()](read.md#limits). On Linux, the limit of the address space is 64 GiB, because
  `torch` maps more addresses than it uses.
- With `ocr=True`, Docling itself starts `tesseract`, with a list of arguments and no shell. It has
  no time limit of its own, so the outer limit of the read is the only one.
- The results of the reader bench are in `bench/readers/RESULTS.md`.

## Errors

- `ImportError`: no `groundgate[docling]`.
- `ReadLimitError` (a `ReadError`): the read went above an outer time or memory limit.
- `ReadError`: the file is not a PDF, `artifacts` is not a folder, `ocr=True` and there is no
  `tesseract`, or Docling did not read the file.

## See also

- [read_document()](read-document.md)
- [Read scanned PDFs](../howto/scanned-pdfs.md)
