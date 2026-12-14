# Read PDF, HTML, DOCX, XLSX and a scanned page

Use case 3 of [docs/use-cases.md](../../docs/use-cases.md). One made-up fee notice in five
formats gives the same value to the gate.

```bash
uv run python examples/mixed-formats/run.py
```

The script writes the HTML, DOCX, XLSX and PDF files into a temporary folder, so this folder
holds no binary file. It reads each file with `groundgate.read.read` and admits the annual fee.
The value of each of the four files is admitted.

OCR needs the `tesseract` program. So for the scanned page, the script uses a recorded OCR
reading: the text and the confidence of each word, as `groundgate read --ocr --document` gives
them. The word `$500` has the confidence 0.41. With the policy
`{"min_read_confidence": 0.9, "extra_checks": ["doubt_beside_value"]}`,
the value gets `READ_DOUBT`, and a person checks it against the scan.

The PDF reader needs `pdfminer.six`. `uv sync` installs it in the checkout. In your own
project, install `groundgate[pdf]`, or `groundgate[ocr]` for OCR.
