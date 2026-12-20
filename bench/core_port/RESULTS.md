# Results of the measure for a port of the core (#503)

`summary.py` writes this file from `results.json`. [README.md](README.md) explains it.

## CPU time of 1.4.0 divided by the time of the corrected trial

Three pairs of runs in turns, without the reader: median (lowest to highest).

| Text size | gate steps | admit, ms per call | the same, corrected | admit | verify | report |
|---|---:|---:|---:|---:|---:|---:|
| under 64 KB | 1.42 (1.13 to 1.88) | 29 (24 to 34) | 20 (17 to 20) | 1.50 (1.19 to 1.98) | 1.43 (1.10 to 1.84) | 1.50 (1.17 to 1.97) |
| 64 to 256 KB | 2.01 (1.87 to 2.19) | 149 (131 to 168) | 67 (62 to 67) | 2.24 (2.12 to 2.50) | 2.17 (1.78 to 2.20) | 2.63 (2.17 to 2.65) |
| 256 KB to 1 MB | 1.99 (1.81 to 2.36) | 578 (494 to 649) | 266 (260 to 279) | 2.07 (1.90 to 2.44) | 1.75 (1.52 to 2.23) | 1.93 (1.61 to 2.44) |
| over 1 MB | 2.18 (2.04 to 2.19) | 805 (791 to 898) | 382 (351 to 402) | 2.23 (2.10 to 2.26) | 1.75 (1.70 to 1.81) | 1.73 (1.72 to 1.96) |
| all | 1.99 (1.82 to 2.22) | 275 (235 to 289) | 125 (122 to 132) | 2.09 (1.93 to 2.31) | 1.74 (1.50 to 2.04) | 1.91 (1.59 to 2.20) |

## groundgate 0.13.0 (spec 0.12), CPU seconds

| Text size | Documents | MB | read | structure | admit | search | verify | report | gate steps | model | gate / live wall | admit ms per call |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| under 64 KB | 23 | 0.57 | 15.89 | 0.03 | 3.47 | 0.57 | 0.67 | 0.75 | 5.50 | 2050 | 0.26% | 22.7 |
| 64 to 256 KB | 3 | 0.58 | 8.27 | 0.02 | 3.44 | 0.59 | 0.39 | 0.50 | 4.95 | 294 | 1.60% | 118.7 |
| 256 KB to 1 MB | 5 | 3.18 | 75.71 | 0.16 | 40.82 | 1.08 | 2.68 | 3.13 | 47.87 | 1399 | 3.23% | 480.3 |
| over 1 MB | 1 | 1.10 | 27.80 | 0.04 | 19.23 | 0.00 | 1.11 | 1.27 | 21.65 | 295 | 6.66% | 801.3 |
| all | 32 | 5.43 | 127.66 | 0.25 | 66.97 | 2.24 | 4.86 | 5.65 | 79.97 | 4039 | 1.90% | 230.1 |

Same decisions as the recorded run: 32 of 32 documents. Gate steps of each pass: 68.20 and 73.26 and 91.04 s. Load before and after each pass: 7.7 and 6.2; 4.8 and 7.4; 11.7 and 8.7.

## groundgate 1.4.0 (spec 1.0), CPU seconds

| Text size | Documents | MB | read | structure | admit | search | verify | report | gate steps | model | gate / live wall | admit ms per call |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| under 64 KB | 23 | 0.57 | 18.01 | 0.03 | 3.25 | 0.46 | 0.63 | 0.71 | 5.09 | 2050 | 0.24% | 21.2 |
| 64 to 256 KB | 3 | 0.58 | 8.28 | 0.03 | 3.51 | 0.58 | 0.41 | 0.46 | 4.99 | 294 | 1.61% | 121.2 |
| 256 KB to 1 MB | 5 | 3.18 | 75.93 | 0.16 | 39.56 | 0.92 | 2.66 | 3.13 | 46.44 | 1399 | 3.13% | 465.5 |
| over 1 MB | 1 | 1.10 | 19.02 | 0.02 | 16.57 | 0.00 | 1.08 | 1.30 | 18.98 | 295 | 5.83% | 690.4 |
| all | 32 | 5.43 | 121.24 | 0.24 | 62.90 | 1.96 | 4.79 | 5.60 | 75.49 | 4039 | 1.79% | 216.1 |

Same decisions as the recorded run: 32 of 32 documents. Gate steps of each pass: 76.66 and 71.66 and 76.06 s. Load before and after each pass: 6.2 and 4.8; 7.4 and 8.6; 8.7 and 5.6.

## groundgate 1.4.0-corrected (spec 1.0), CPU seconds

| Text size | Documents | MB | read | structure | admit | search | verify | report | gate steps | model | gate / live wall | admit ms per call |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| under 64 KB | 23 | 0.57 | not run | 0.03 | 2.19 | 0.46 | 0.46 | 0.47 | 3.61 | 2050 | 0.17% | 14.3 |
| 64 to 256 KB | 3 | 0.58 | not run | 0.02 | 1.07 | 0.38 | 0.13 | 0.15 | 1.75 | 294 | 0.56% | 36.8 |
| 256 KB to 1 MB | 5 | 3.18 | not run | 0.12 | 16.20 | 0.75 | 1.35 | 1.44 | 19.87 | 1399 | 1.34% | 190.6 |
| over 1 MB | 1 | 1.10 | not run | 0.02 | 5.47 | 0.00 | 0.40 | 0.45 | 6.33 | 295 | 1.95% | 227.9 |
| all | 32 | 5.43 | not run | 0.19 | 24.93 | 1.59 | 2.34 | 2.51 | 31.56 | 4039 | 0.75% | 85.7 |

Same decisions as the recorded run: 32 of 32 documents. Gate steps of each pass: 30.56 and 42.64 and 27.65 s. Load before and after each pass: 4.8 and 4.8; 8.6 and 7.3; 5.6 and 5.1.

## Top functions of each step in 1.4.0, share of the profiled time

### read

| Function | Calls | Own time | With the functions it calls |
|---|---:|---:|---:|
| `pdfinterp.py:1352:process_page` | 1802 | 0.0% | 86.6% |
| `pdf_limits.py:382:render_contents` | 3357 | 0.0% | 65.5% |
| `pdfinterp.py:1367:render_contents` | 3357 | 0.0% | 65.4% |
| `pdfinterp.py:1387:execute` | 3357 | 4.0% | 64.6% |
| `psparser.py:573:nextobject` | 13304036 | 5.4% | 45.0% |
| `psparser.py:482:nexttoken` | 22588268 | 6.6% | 30.8% |
| `converter.py:81:end_page` | 1802 | 0.0% | 21.0% |
| `layout.py:907:analyze` | 4330 | 0.0% | 20.7% |
| `layout.py:814:group_textboxes` | 2308 | 3.1% | 10.8% |
| `psparser.py:256:_parse_main` | 22694573 | 4.9% | 7.6% |

### structure

| Function | Calls | Own time | With the functions it calls |
|---|---:|---:|---:|
| `structure.py:274:_table` | 1788 | 24.2% | 89.4% |
| `structure.py:99:__init__` | 1788 | 8.3% | 15.1% |
| `structure.py:41:_name` | 77652 | 6.8% | 12.8% |
| `structure.py:393:_lines` | 32 | 4.3% | 8.5% |
| `<built-in method builtins.sorted>` | 16124 | 3.7% | 6.6% |
| `<built-in method builtins.any>` | 46268 | 3.7% | 6.5% |
| `structure.py:146:__init__` | 20345 | 2.3% | 6.3% |
| `<method 'get' of 'dict' objects>` | 425673 | 5.3% | 5.3% |
| `structure.py:206:_least_columns` | 3576 | 0.6% | 4.3% |
| `structure.py:84:_place` | 514375 | 4.1% | 4.1% |

### admit

| Function | Calls | Own time | With the functions it calls |
|---|---:|---:|---:|
| `admit.py:2184:_admit` | 291 | 0.0% | 74.4% |
| `canonical.py:104:__init__` | 582 | 28.8% | 48.1% |
| `<method 'join' of 'str' objects>` | 1167102 | 4.0% | 29.2% |
| `admit.py:805:_check` | 1787 | 0.0% | 21.6% |
| `admit.py:980:_checked` | 1768 | 0.0% | 21.5% |
| `canonical.py:94:digest` | 2951 | 0.0% | 15.3% |
| `canonical.py:67:jcs` | 150736 | 0.1% | 15.2% |
| `canonical.py:90:<genexpr>` | 149985 | 0.0% | 15.2% |
| `canonical.py:53:_string` | 182089 | 9.4% | 15.0% |
| `admit.py:2576:__init__` | 291 | 0.0% | 12.7% |
| `admit.py:2579:<genexpr>` | 582 | 0.0% | 12.7% |
| `text.py:700:key_mentions` | 1269 | 10.2% | 10.4% |
| `<method 'append' of 'list' objects>` | 275812540 | 9.4% | 9.4% |
| `<method 'encode' of 'str' objects>` | 180832009 | 8.3% | 8.3% |

### search

| Function | Calls | Own time | With the functions it calls |
|---|---:|---:|---:|
| `runner.py:900:_matches` | 16523 | 78.0% | 80.0% |
| `<method 'join' of 'str' objects>` | 51434 | 0.7% | 16.8% |
| `canonical.py:67:jcs` | 34399 | 1.0% | 16.6% |
| `canonical.py:90:<genexpr>` | 32138 | 0.5% | 16.5% |
| `canonical.py:53:_string` | 40141 | 8.6% | 13.6% |
| `canonical.py:84:<genexpr>` | 9025 | 0.1% | 12.9% |
| `runner.py:1221:event` | 40 | 0.0% | 8.9% |
| `runner.py:642:_hash` | 40 | 0.0% | 8.9% |
| `runner.py:1283:prompt` | 40 | 0.0% | 8.3% |
| `<method 'append' of 'list' objects>` | 1103661 | 3.0% | 3.0% |
| `<built-in method builtins.ord>` | 1024166 | 1.9% | 1.9% |

### verify

| Function | Calls | Own time | With the functions it calls |
|---|---:|---:|---:|
| `admit.py:2184:_admit` | 32 | 0.0% | 78.4% |
| `canonical.py:104:__init__` | 64 | 24.1% | 40.3% |
| `admit.py:805:_check` | 231 | 0.0% | 29.7% |
| `admit.py:980:_checked` | 226 | 0.0% | 29.6% |
| `<method 'join' of 'str' objects>` | 159269 | 3.8% | 29.2% |
| `canonical.py:94:digest` | 391 | 0.0% | 15.7% |
| `canonical.py:67:jcs` | 27204 | 0.2% | 15.6% |
| `canonical.py:90:<genexpr>` | 27051 | 0.1% | 15.6% |
| `admit.py:1627:_roles` | 217 | 0.0% | 15.2% |
| `canonical.py:53:_string` | 32555 | 9.5% | 15.1% |
| `text.py:700:key_mentions` | 194 | 12.9% | 13.3% |
| `<method 'append' of 'list' objects>` | 16675590 | 8.4% | 8.4% |
| `<method 'encode' of 'str' objects>` | 10771424 | 7.0% | 7.0% |

### report

| Function | Calls | Own time | With the functions it calls |
|---|---:|---:|---:|
| `admit.py:2718:verify` | 32 | 0.0% | 80.8% |
| `admit.py:2038:admit` | 32 | 0.8% | 80.2% |
| `admit.py:2184:_admit` | 32 | 0.0% | 62.0% |
| `canonical.py:104:__init__` | 96 | 31.3% | 52.3% |
| `<method 'join' of 'str' objects>` | 172470 | 3.0% | 23.6% |
| `admit.py:805:_check` | 231 | 0.0% | 22.3% |
| `admit.py:980:_checked` | 226 | 0.0% | 22.2% |
| `canonical.py:94:digest` | 622 | 0.0% | 13.4% |
| `canonical.py:67:jcs` | 33500 | 0.3% | 13.3% |
| `canonical.py:90:<genexpr>` | 33578 | 0.1% | 13.2% |
| `canonical.py:53:_string` | 40452 | 7.9% | 12.6% |
| `text.py:700:key_mentions` | 194 | 10.4% | 10.8% |
| `<method 'append' of 'list' objects>` | 22110007 | 9.5% | 9.5% |
| `<method 'encode' of 'str' objects>` | 16151019 | 9.1% | 9.1% |

## The prototype, milliseconds for each call on a synthetic text of 0.86 MB

| Implementation | Key mentions | Document digest | Offset table |
|---|---:|---:|---:|
| Python 1.4.0 | 236.8 | 70.1 | 104.7 |
| Python, reordered pattern | 91.7 |  |  |
| Python, corrected | 230.7 | 8.1 | 7.7 |
| Go, native | 19.4 | 1.4 | 2.9 |
| Go, js/wasm | 69.3 | 7.5 | 8.2 |

| Build of the prototype | Bytes | gzip | brotli |
|---|---:|---:|---:|
| native | 2748770 |  |  |
| js.wasm | 4842507 | 1322979 | 985290 |
| wasip1.wasm | 4812743 | 1319089 | 982148 |
| empty.wasm | 1861266 | 546940 | 423882 |

## Start time and size

| Measure | Value |
|---|---:|
| Python process with no import, ms | 28 |
| The same with `import groundgate`, ms | 166 |
| The same with the first `admit`, ms | 170 |
| Prototype in js/wasm, from bytes to ready, ms | 25 |
| Python core and packs, bytes | 391711 |
| The same in a zip file, bytes | 114405 |
| Core files | 15 |
| Core lines, all and code only | 8418 and 6645 |
| JSON files of the suite, core and all | 596 and 917 |

Comparison with Python: 236469 cases, 0 differences.
