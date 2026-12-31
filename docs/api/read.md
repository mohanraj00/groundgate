# groundgate.read.read()

Release: 1.6.0 (spec 1.0).

`read` turns a file into the NFC text that the extractor and `admit` both read. For a PDF, it
also gives the page and the box of each word.

## Call

```text
read(path, pages=None, *, data=None, ocr=False) -> Extracted
```

| Argument | Default | What it does |
|---|---|---|
| `path` | | The file. Its suffix selects the format: `.pdf`, `.xml`, `.html`, `.htm`, `.xhtml`, `.docx`, `.xlsx`, `.txt`, `.text`, `.md` or `.markdown`. |
| `pages` | `None` | The PDF pages to read, from 1. Other formats ignore it. |
| `data` | `None` | The bytes of the file. Then `read` does not open `path`, but the suffix still selects the format. |
| `ocr` | `False` | OCR for a PDF page with no text layer and an image. Other formats ignore it. |

A PDF needs `groundgate[pdf]`. OCR needs `groundgate[ocr]` and the `tesseract` program. DOCX,
XLSX, HTML, XML and text need no extra.

## Example

```python
from groundgate.read import read

doc = read("docs/quickstart/doc.txt")
print(doc.text, end="")
print(doc.layout, doc.warnings, doc.ocr)
print(doc.completeness)
```

```text
The IRA contribution limit is $7,000. The deduction phases out above $79,000.
None () None
{'status': 'complete', 'missing': []}
```

## Result

An `Extracted` with these members:

- `text`: the NFC text. Windows line ends become `\n`.
- `layout`: a `Layout` with the pages and the word boxes, for a PDF only. Otherwise `None`.
- `warnings`: a tuple of strings, for example `doc.txt: no text was extracted`.
- `ocr`: the tesseract version when OCR read a page, otherwise `None`.
- `completeness`: `status` (`complete`, `partial` or `no_text`) and the `missing` pages.

## Headings of a PDF

`read` gives text and word boxes, and no heading. The headings of a PDF come from
[`read_document`](read-document.md) as `heading` nodes, and `groundgate.passage.document_outline`
turns them into the outline of a packet (SPEC §4.17). The sources:

| Source | Gives headings |
|---|---|
| The document outline (the bookmarks) | Yes, from 1.1.0 (#805). |
| The tagged structure (heading tags) | No. |
| A layout rule (font size, bold lines) | No. |

A bookmark gives a heading only when one to three consecutive lines of a prose block on the page
of its destination are equal to its title, after NFC, the ligatures of the reader and whitespace
collapse. If the destination gives a place on the page, the highest match that does not end more
than 12 points above that place wins. If it gives no place, or the page has a rotation of 90 or
270 degrees, the title must match one run of lines on the page. A line is in at most one heading, and a bookmark below level 6 gives no
heading. A bookmark with no match, or with a destination that the reader cannot find, gives no
heading and no error. An outline with more than 16,384 entries gives no headings, and a page
whose matching looks at more than 1,048,576 runs gives no headings. A chain of more than 32
indirect references, as two objects that name each other, gives no object. The rule is in
`read/pdf_outline.py`.

A heading is information only: the text, the word boxes and the digest of the text do not
change. A PDF with no bookmarks gives no headings, as before.

## Header cells of a PDF table

`read_document` gives each `cell` node a `header` member. A PDF reader cell gets it only from the
tagged structure of the PDF, the `TH` and `TD` elements that the author wrote (#827). The reader
never infers it from the layout.

| Cell | `header` |
|---|---|
| Each character of each word is in a `TH` element | `true` |
| Each character of each word is in a `TD` element | `false` |
| Characters of `TH` and of `TD`, or a character with no `MCID`, in an `Artifact` at any level, in a form XObject or on a page with no `StructParents` | `null` |
| A PDF with no tags, or a cell with no text | `null` |

The page `StructParents` and the `ParentTree` give the element of each `MCID`. The nearest `TH`
or `TD` at or above that element counts, after the `RoleMap`, and a `Table` element or the root
ends the search. The walk keeps a list, not the call stack, and stops at a depth of 256 and at
1,048,576 resolved objects and at 8,388,608 `ParentTree` array members read. It follows at most
32 indirect references for one object. A malformed tree, a cycle, a reference chain that does not end or a limit gives `null`
for each cell of the document, never an error and never a part of the marks. The rule is in `read/pdf_tags.py`.

The mark is information only: the text, the word boxes and the digest of the text do not
change. The `document@1` object of a tagged PDF with a table changes, because its cells now have
marks, so its digest changes too. With the marks, the structure reader can read a PDF table by
its row labels and column headers, and the runner sends the header rows of a table that it splits.

## Limits

Each reader counts the parts of a document that it knows, for example the decoded bytes and the
pages of a PDF (`read/pdf_limits.py`) or the zip members of a DOCX file. These counts do not
cover each path inside a parser library. So `read` reads a PDF, HTML, XML, DOCX or XLSX file in
a child process (`python -I -S -B`, `read/bound.py`) with these outer limits:

| Limit | Value | How |
|---|---|---|
| CPU time | 900 s | `RLIMIT_CPU` in the child. |
| Wall time | 1800 s | The parent kills the child. |
| Memory | 4 GiB | The parent reads the memory of the child every 50 ms and kills it above the limit. |
| Address space, Linux | 8 GiB | `RLIMIT_AS` in the child, as a backstop. |
| Result | 512 MiB | The parent stops the read of the result. |

The child runs no `.pth` file and writes no bytecode file. It gets the site folders from
`sys.path` of the caller, but not the user site and not the folders of `PYTHONPATH`. If the
caller runs with `-S`, it must put the folder of the optional readers in `sys.path` itself. An
installer that does not compile, such as `uv`, leaves no bytecode for the PDF libraries, and then
each child compiles them again. To prevent this, install with `uv pip install --compile-bytecode`
or `uv sync --compile-bytecode`.

The slowest real read in a sample of 97 long reports took 411 s, and the largest used 1.13 GB.

The DOCX and XLSX reader (`read/office.py`) has these counts, in addition to the zip limits in
[Read documents](../howto/documents.md). Each one gives a `ReadError`:

| Limit | Value | Refusal |
|---|---|---|
| Zip members | 10,000 | `x.docx: the zip file has more than 10000 members`, before the reader parses the zip directory |
| DOCX `basedOn` chain | 64 styles | `x.docx: word/styles.xml: a basedOn chain of more than 64 styles is not read` |
| XLSX cells with text | 1,048,576 in the file | `x.xlsx: xl/worksheets/sheet1.xml: the file has more than 1048576 cells with text` |
| XLSX place of a cell or a row without a reference | column 16,384, row 1,048,576 | `x.xlsx: xl/worksheets/sheet1.xml: a cell is after column 16384 of the sheet` |

A blank cell, a cell in a hidden row and a second cell at the same place do not count. A cell
without a reference goes after the cell before it, so a long row of such cells can pass the
last column. The same is true for a row without a number. A cell or a row with a reference that
is not in the sheet is not refused: it goes to the next place, as if it had no reference.

The memory check works like this on each platform:

- macOS: macOS does not apply `RLIMIT_AS` to a process. The parent reads the larger of the
  resident size and the physical footprint of the child (`proc_pid_rusage`).
- Linux: the parent reads `VmRSS` of `/proc/<pid>/status`. `RLIMIT_AS` also stops the child at
  8 GiB of address space.
- Other platforms: there is no memory check and no CPU limit. Only the wall time and the result
  limits apply.
- Windows: the child has no process group. A stop does not kill a `tesseract` program that the
  child started, and that program loses its own timeout of 120 s.

The memory check is a sample. One large allocation can go above 4 GiB between two samples,
before the parent kills the child. The counts of each reader stay as the first layer for the
known large allocations. The check reads the child only, not a `tesseract` program that the
child starts for OCR. The child runs in its own process group, so each stop also kills that
`tesseract` program. A text file is read in the process of the caller.

If the caller already has a lower hard limit for CPU time or address space, the child keeps
that lower limit. An unprivileged process cannot raise a hard limit.

A read near a limit can give a reading on one machine and a refusal on a slower machine. The
counts do not depend on the machine, and they give the specific reason for most bad files.

The HTML and XML readers (`read/markup.py`) have these counts:

| Limit | Value | Refusal |
|---|---|---|
| Open elements of an HTML page | 65,536 | `x.html: HTML with more than 65536 open elements is not read` |
| Open elements inside a hidden HTML element | 65,536 | `x.html: HTML with more than 65536 open elements in a hidden element is not read` |
| Open elements of an HTML page, only with the option `signs` of `read_document` | 65,536 | `x.html: HTML with more than 65536 open elements is not read with the option signs` |
| Signs of an HTML page, only with the option `signs` of `read_document` | 65,536 | `x.html: HTML with more than 65536 signs is not read with the option signs` |
| XML depth | 512 elements | `x.xml: XML deeper than 512 elements is not read` |
| XML DOCTYPE | none | `x.xml: XML with a DOCTYPE is not read` |

An XML file with a DOCTYPE is refused, so the reader never declares or loads an entity. The
XML of a DOCX or XLSX file has the same depth limit and the same DOCTYPE refusal. Other HTML
elements have no count: the nodes stop at a depth of 256, and the text continues.

Some browsers do not know the HTML element `search` yet. The reader reads a page with a `search`
one time for each kind of browser. If the two texts are not the same, two persons can see different
numbers, so the reader refuses the page (#993): `x.html: HTML with a search element that browsers
read in different ways is not read`. This occurs only if end tags near the `search` are wrong or
absent.

The HTML reader has its own tokenizer, by the rules of the HTML standard. So a page gives the same
text on each patch version of Python (#999). Up to release 1.5.0 the reader used `html.parser`, and
some pages gave two texts on two versions ([the versions](../stability.md#upgrade-from-150)).

## Errors

- `ReadLimitError` (a `ReadError`): the read went above an outer limit, for example
  `x.pdf: the read used more than 4 GiB of memory (parent RSS watchdog); see docs/api/read.md`.
  `limit` is `time`, `memory` or `response`. `receipt` is a `read-refusal@1` object:

  ```json
  {"format": "read-refusal@1", "source": "sha256:...", "source_format": "pdf",
   "reader": {"name": "groundgate.read", "version": "..."},
   "options": {"pages": null, "ocr": false, "document": false},
   "limit": "memory", "value": 4294967296, "unit": "bytes",
   "measure": "parent RSS watchdog", "platform": "darwin"}
  ```

  `value` is the limit, not the measured use, so one file on one machine gives the same
  receipt each time. `measure` is `RLIMIT_CPU`, `wall timeout`, `parent RSS watchdog`,
  `RLIMIT_AS` or `response limit`.
- `ReadError`: `the reader process stopped with signal N`, if the child stops for another
  reason, and `the reader process gave a malformed result (...)`.
- `ReadError` (a `ValueError`): `x.csv: unsupported file type .csv`, `x.txt is not UTF-8`,
  `page.xml: not well-formed XML (...)`, `x.pdf: not a readable PDF (...)`, the HTML and XML
  counts above, and the size and zip limits of a DOCX or XLSX file.
- `ReadError`: with `ocr=True`, `page N: OCR needs tesseract: ...` and
  the other tesseract faults.
- `ImportError`: `PDF support needs pdfminer.six: pip install 'groundgate[pdf]'`.
- `FileNotFoundError` and the other `OSError` types, when `path` cannot be opened.

## See also

- [Guide: Documents](../guide.md#documents)
- [Read documents, and DOCX and XLSX files](../howto/documents.md)
- [Read scanned PDFs](../howto/scanned-pdfs.md)
- [read_document()](read-document.md) gives the same text with its nodes.
