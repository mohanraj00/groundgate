# Long statement fixtures (#884)

The generators give a 540-row dense statement and a 603-row statement with three rows per page.
The extra split row makes the latter 202 pages, across the 200-page OCR cap. Each is a text-layer
PDF and a scan at 144 dpi. `long_statements.py` creates each source from independently defined
integer amounts, repeated heads and page subtotals. The cell gold includes blank cells and
printed row and column labels; the ordinary reader metrics score numeric values with those keys.

The first CI reader job prints a proposed gold digest without reading the documents. Once the
pin is written in `sets/`, the generator must keep that digest. The CI reader job exercises the
same largest source with a bounded fake OCR program and a lowered test page cap, and the largest
text-layer source with the outer response limit. These tests observe the existing limit paths;
the complete real reader run records any refusal at its actual configured limits.

The full reader bench on the pinned set belongs on CI CPU runners. An observed limit or timeout
is recorded beside the gold denominator; no reader policy or threshold changes from the run.

## Measured run

The run of 30 December 2026 has the counts of `pdf`, `ocr` and `audit`. It uses the 1.5.0 reader
(`474bc81830e321141f2b8aeca0c1171ad2ee7236`) and the frozen fixture commit
`9433468becd81d03145063766abef44f75d7fa6e`. The CPU host is Linux x86-64 with Python
3.12.3 and Tesseract 5.3.4. [RESULTS.md](RESULTS.md) has the R1, R2, R4 and R8 counts.
[results.json](results.json) has the four source hashes, the full gold digest and all 12
attempt receipts. The first setup failed and the first measurement stopped after scoring two
documents. The continuation reused those two scores and read only the ten unstarted
documents. [Run receipt](https://github.com/mohanraj00/groundgate/issues/884#issuecomment-8232681385).

Each of these readers has four attempted documents and 7,778 gold values. OCR refuses the 202-page
scan at page 201. Audit refuses the 202-page text-layer PDF at the same limit. These refusals
remain in the counts.

## Docling

A separate run of 31 December 2026 has the counts of `docling-ocr`, with the 1.6.0 reader and commit
`cfe948b89805f51a6822bb6eec83a33397fcb04b` of this branch. The host is Linux x86-64 with 8 CPUs, and
the source files are the same bytes.

- The two dense documents have 28 pages each. Docling puts each of the 3,352 values in its cell with
  its keys, at 6.3 seconds for each page. The values of the scan go to review, because the text came
  from OCR.
- The two 202-page documents stop at the limit of 900 CPU seconds, after about 200 seconds of clock
  time. Docling uses about 4 CPUs at a time on this host, so the CPU limit comes before the limit
  of 1,800 seconds of clock time. The bench keeps the limits, and the 4,426 values of these documents
  stay in the counts as missing.
