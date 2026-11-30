# groundgate.read.read()

Release: 1.0.0 (spec 1.0).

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

## Limits

Each reader counts the parts of a document that it knows, for example the decoded bytes and the
pages of a PDF (`read/pdf_limits.py`) or the zip members of a DOCX file. These counts do not
cover each path inside a parser library. So `read` reads a PDF, HTML, XML, DOCX or XLSX file in
a child process (`python -I`, `read/bound.py`) with these outer limits:

| Limit | Value | How |
|---|---|---|
| CPU time | 900 s | `RLIMIT_CPU` in the child. |
| Wall time | 1800 s | The parent kills the child. |
| Memory | 4 GiB | The parent reads the memory of the child every 50 ms and kills it above the limit. |
| Address space, Linux | 8 GiB | `RLIMIT_AS` in the child, as a backstop. |
| Result | 512 MiB | The parent stops the read of the result. |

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
| Open elements inside a hidden HTML element | 65,536 | `x.html: HTML with more than 65536 open elements in a hidden element is not read` |
| XML depth | 512 elements | `x.xml: XML deeper than 512 elements is not read` |
| XML DOCTYPE | none | `x.xml: XML with a DOCTYPE is not read` |

An XML file with a DOCTYPE is refused, so the reader never declares or loads an entity. The
XML of a DOCX or XLSX file has the same depth limit and the same DOCTYPE refusal. Other HTML
elements have no count: the nodes stop at a depth of 256, and the text continues.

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
- `ReadError`: with `ocr=True`, `page N has no text layer, and OCR needs tesseract: ...` and
  the other tesseract faults.
- `ImportError`: `PDF support needs pdfminer.six: pip install 'groundgate[pdf]'`.
- `FileNotFoundError` and the other `OSError` types, when `path` cannot be opened.

## See also

- [Guide: Documents](../guide.md#documents)
- [Read documents, and DOCX and XLSX files](../howto/documents.md)
- [Read scanned PDFs](../howto/scanned-pdfs.md)
- [read_document()](read-document.md) gives the same text with its nodes.
