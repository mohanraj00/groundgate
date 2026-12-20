# A port of the core: what I measured (#503)

#503 asks if the core of groundgate needs a second implementation, in Rust or in Go. The reason
is a gate that runs on a device: in a browser, on iOS, on Android and on a desktop.

My recommendation: **port later, on a named condition. Not now.**

- The need for a device does not by itself need a port. The core is pure Python with no
  dependencies, so it can run where Python runs.
- An app that calls a server or a local service (#889) can use the Python core from any language.
- A port starts when a device that I need cannot run Python, or misses an agreed limit by a factor
  of 2 or more.
- For a browser page the published numbers of Pyodide already miss two of the limits that I propose by
  more than that factor. So "later" holds only while no browser page is needed. If one is needed
  now, a limited native trial is the next step.

The time tables are in [RESULTS.md](RESULTS.md), built from [results.json](results.json). Sizes
and facts that I read from other projects are in [facts.json](facts.json), with their sources.
Estimates are marked as estimates.

## What I ran

`steps.py` replays the recorded model calls of 32 documents from the development split of
`bench/requested4`. It makes no model call. I changed no rule, so nothing here is tuned on a
document. I did not use the held-out split, the v0.1 set or set 2.

The calls were recorded with package 0.13.0 (spec 0.12). I measured three cores:

| Core | How the replay is checked |
|---|---|
| 0.13.0 | Same prompts and same decisions as the recorded run |
| 1.4.0 | 92 of 254 prompts differ, all of them repair prompts: they hold a candidate digest, and the digest prefix holds the spec version. The recorded replies go in by order, on the recorded text. All decisions are the same |
| 1.4.0, corrected | The same replay. Each receipt is the same as the receipt of 1.4.0 |

The times are CPU seconds (`time.process_time`) on one Mac with Python 3.13.12. Each version ran
three times, in turns, and the tables give the median. The Mac was not quiet. Each pass records the
load before and after it. I trust the ratios more than the seconds.

## Where the time goes

groundgate 1.4.0, CPU seconds. "Gate" is structure, `admit`, search, `verify` and `report`:

| Text size | Documents | read | gate | model | gate / live wall | `admit`, ms per call |
|---|---:|---:|---:|---:|---:|---:|
| under 64 KB | 23 | 18.0 | 5.1 | 2050 | 0.24% | 21 |
| 64 to 256 KB | 3 | 8.3 | 5.0 | 294 | 1.61% | 121 |
| 256 KB to 1 MB | 5 | 75.9 | 46.4 | 1399 | 3.13% | 465 |
| over 1 MB | 1 | 19.0 | 19.0 | 295 | 5.83% | 690 |
| all | 32 | 121.2 | 75.5 | 4039 | 1.79% | 216 |

- **In an app, one `admit` call is the cost that a person sees.** The last column is the mean of all calls on a document.
- **In a pipeline the gate is small.** It takes 75.5 CPU seconds next to 4039 s of model time, 1.79% of the live wall time. For 0.13.0 the share is 1.90%. The runner itself takes 6.7 s more, outside these steps.
- **The largest step outside the model is `read`**, 121.2 s. The profile shows PDF parsing in pdfminer. A port of the core does not change it.
- **Inside `admit`, `Offsets` and the digest cost the most**, not the decision rules. [RESULTS.md](RESULTS.md) has the top functions of each step. cProfile makes many small calls look slower than they are, so I read the order and not the exact share.

The model time and the live wall time come from the recorded run, so they are from another day than the CPU times.

## The older numbers

The two CORE_TIME files stay valid for their versions, not for today's core:

| File | Version | Core share of the live wall time | Model share |
|---|---|---:|---:|
| [requested3](../requested3/CORE_TIME.md) | spec 0.10 | 2.133% | 76.37% |
| [requested4](../requested4/CORE_TIME.md) | spec 0.11 | 2.984% | 91.27% |

They use other documents, and they count `admit`, search and `verify` only. By that definition 1.4.0 has
1.65% here. All three measurements
agree on the conclusion: the core is a small part of a pipeline that calls a model.

## Cheap corrections in Python first

A trial changed three files (+67 and -42 lines) and no rule. Each receipt of the 32 documents stayed the same. The trial is not in the repository.

Three pairs of runs in turns, without the PDF reader, give the gain. Median, lowest and highest:

| Text size | Gain of the gate | `admit`, ms per call | Corrected |
|---|---:|---:|---:|
| under 64 KB | 1.42 (1.13 to 1.88) | 29 (24 to 34) | 20 (17 to 20) |
| 64 to 256 KB | 2.01 (1.87 to 2.19) | 149 (131 to 168) | 67 (62 to 67) |
| 256 KB to 1 MB | 1.99 (1.81 to 2.36) | 578 (494 to 649) | 266 (260 to 279) |
| over 1 MB | 2.18 (2.04 to 2.19) | 805 (791 to 898) | 382 (351 to 402) |
| all | 1.99 (1.82 to 2.22) | 275 (235 to 289) | 125 (122 to 132) |

#956 takes the corrections without the cache. Its gain is 1.87 (1.87 to 2.21), from three more pairs of runs in [results-956.json](results-956.json).

These runs are not the runs of the first table, so the milliseconds differ. In the runs of the first table the gain is 2.39, but there the corrected runs had no PDF reader and the others did. I use the lower number, from the pairs. A part of the gain is a cache of the last document. The first `admit` of a document gains less than the later ones.

| Correction | Gain in batches of five `admit` calls on one synthetic text of 500 KB, applied in this order |
|---|---:|
| Build one offset table for each document, not two or more | 1.24 |
| Store offsets only after a character of more than one byte | 1.40 |
| Use the string encoder of `json` in the digest | 1.35 |
| Replace the four special letters before the case fold | 1.21 |
| Skip the fold when no pack adds a word | 0.97 (no gain alone, it removes a copy) |
| Keep the offsets and the digest of the last document | 1.10 |

More is possible. In the corrected core, sentence limits, heading rows and key mentions take up to 32%, 32% and 23% of the time when the same document comes again. These are upper limits, not measured gains. A reordered pattern for the key mentions, not in this trial, takes 92 ms where the present one takes 237 ms.

## Rust, Go, or Python on the device

| | Python on the device | Go | Rust |
|---|---|---|---|
| Speed of three functions | 236.8 / 70.1 / 104.7 ms; corrected 230.7 / 8.1 / 7.7 ms | 19.4 / 1.4 / 2.9 ms | Not measured |
| Speed in the browser | Pyodide says 3 to 5 times slower than native Python. Not measured here | 69.3 / 7.5 / 8.2 ms in Node | Not measured |
| First load in the browser | 6.2 MB for the Pyodide runtime, plus 0.11 MB for the core | Prototype 0.99 MB. Complete core 1.3 to 3.5 MB (estimate) | 0.7 to 2.5 MB (estimate) |
| Start | Pyodide says 4 to 5 s for its start. 170 ms for a native process with the first `admit` | 25 ms for the prototype in js/wasm, from bytes in memory | Not measured |
| Work first | 35 to 85 agent sessions (estimate) | 114 to 238 (estimate) | 114 to 238 (estimate) |
| Work for each rule change | One core | Two cores | Two cores, or one if it also replaces Python |
| Browser | Pyodide | js/wasm, with the Go runtime and its garbage collector | wasm, no garbage collector |
| iOS and Android | CPython supports both at tier 3, its lowest tier | `gomobile` or a C library | C library or UniFFI for Swift and Kotlin |
| Desktop | Yes | Yes | Yes |
| Libraries for the core | None | None for decimals, JSON and SHA-256. NFC needs a table | Crates for big integers, SHA-256 and regex, or own code |
| Risk for the exact result | Low: the same code. The Unicode version must be fixed | High | High |

Sizes are with brotli. The browser sizes of Pyodide are from the headers of the published files,
not from a run.

## What depends on Python

The result of the core depends on Python in these places. I counted the sites by reading the 15
files. A second core gives the same bytes only if it handles each line.

| Part | Sites | What can differ | How a port keeps the bytes |
|---|---|---|---|
| `re` | 80 patterns, 56 calls with a region | Lookaround, overlap, the left neighbor of a region, the order of alternatives | 8 patterns go over as they are. 72 need a change or a small scanner. None needs backtracking or a back reference |
| Unicode properties, case and white space | 71 operations and the `split` and `strip` calls, 3 different case rules | The Unicode version of the interpreter | Generated tables of one fixed version |
| `decimal` | 3 exact contexts | More digits than a fixed size decimal type holds | An integer coefficient of any size, an exponent and the written place |
| Order | 71 sorts, 49 minimum or maximum calls | Ties, and two orders: JCS keys sort by UTF-16, receipt lists by code point | Stable sorts with both orders |
| Float text | 2 writers | JCS writes `1e-7`, Python `str` writes `1e-07`, and pack marks use the second | Both writers |
| Number types | Candidate and packet values | `1` and `1.0` have the same digest but not the same decision | Keep the type of the number token |
| Offsets, NFC, surrogates | 19 offset calls | Bytes, code points and UTF-16 units | An index from code points to bytes |

Two of these are faults today, with no port:

- **The receipt depends on the Python version.** Between Python 3.10 (Unicode
  13.0.0) and 3.14 (Unicode 16.0.0), 9,917 code points change between letter or number and
  neither. A packet with U+11F02 before a number gives one receipt on 3.10 and another on 3.13. The
  receipt does not record the Unicode version. That is #953.
- **JSON transport loses a type.** `1` is admitted and `1.0` is rejected, under one digest. That
  is #954.

Some unusual packets also raise a Python error in place of a refusal (#955). A port would have to
copy these accidents or the spec has to settle them. The spec is the cheaper place.

## The prototype

I ported three functions to Go: the key mentions, the document digest and the offset table. Go was
installed. Rust was not, so I have no Rust measurement. The prototype is not in the repository.

I compared it with Python on 236,469 cases: the documents of the 286 vectors, hand-written
edge cases, 200,000 generated inputs and all 1,112,064 Unicode scalar values in groups. There
were 0 differences. A part of the cases also ran on the js/wasm build.

| Milliseconds for each call | Key mentions | Document digest | Offset table |
|---|---:|---:|---:|
| Python 1.4.0 | 236.8 | 70.1 | 104.7 |
| Python, reordered pattern | 91.7 |  |  |
| Python, corrected | 230.7 | 8.1 | 7.7 |
| Go, native | 19.4 | 1.4 | 2.9 |
| Go, js/wasm | 69.3 | 7.5 | 8.2 |

The Go tables come from Unicode 15.1.0 of Python 3.13, generated by a script. The tables inside Go
1.27 are Unicode 17.0.0 and those inside Rust 1.100.1 are 18.0.0, so neither language can use its own
tables for this core.

The prototype is the easy part: it has no decimals, no general JSON and no admission.

## The estimate for a complete port

This section is a judgment, not a measurement. The counts of Python lines and of test files are
measured.

| | Rust | Go |
|---|---:|---:|
| Python code lines in the 15 core files | 6,645 | 6,645 |
| Code lines of the port | 15,450 (12,000 to 22,000) | 16,670 (13,000 to 23,000) |
| Tests, generators and comparison tools | 6,000 to 12,000 | 6,000 to 12,000 |
| Device interfaces and packages | 2,500 to 6,000 | 2,500 to 6,000 |
| PRs | 33 | 33 |
| Agent sessions | 114 to 238 | 114 to 238 |
| Owner reviews | 8 to 20 | 8 to 20 |

The numbers for Rust assume that reviewed libraries are permitted. Under the rule of today, a core
with no dependencies, I add 2,000 to 5,000 lines and 12 to 30 sessions for Rust, and 500 to 1,500
lines and 5 to 12 sessions for Go. One Rust core that also replaces the Python core is 126 to 268
sessions. Each total contains PRs 1 to 6 (21 to 45 sessions), which help in any case.

The order of the PRs:

1. PRs 1 to 6 help with no port at all: the rules for Unicode and numbers (#953, #954, #955), a
   packet runner that does not know the language, the Python corrections, a measurement on devices.
2. PRs 7 to 27 are the core: JSON and digests, Unicode, decimals, numbers and units, matching,
   packs and schemas, headings and tables, the admission loop, relations and records, `verify`.
3. PRs 28 to 33 are the interfaces for browser, iOS, Android and desktop, and the release.

**Tests.** 596 of the 917 JSON files in `conformance/` test the core. The other 321 test the
review service, the audit, the events and the store, and stay in Python. The 596 files are not
enough: all 18 complete receipts use ASCII input only. A port also needs a comparison on generated
packets and a replay of recorded runs.

**Release.** If Python also uses the new core, the single pure wheel becomes one wheel for each
platform. That is a release decision of the owner.

**Two cores that stay equal.** Each change goes spec, hand-written vectors, Python, second core,
then CI compares whole receipts in both directions. A release waits for both. From v1.0.0 to
v1.4.0 the core had 7 changes. I estimate 21 to 42 more agent sessions for a second core in that
period.

## When

**Now, with no port.** Settle #953, #954 and #955. Put the Python corrections into their own PR.

**Then, with the first version for a device.** Run the Python core on it and measure. I propose
these limits. They are a proposal, and they should be agreed before the measurement:

| Measure | Limit |
|---|---:|
| First load in the browser, compressed | 3 MB |
| Cold start in the browser | 250 ms |
| `admit` of 50 KB and ten candidates on a phone | 50 ms |
| `admit` of 500 KB and ten candidates on a phone | 200 ms |
| Receipts that differ | 0 |

The times are for warm calls, and 95 of 100 calls must meet them.

**Port when** a device that I need cannot run Python at all, or misses a limit by a factor of 2 or
more after the corrections. The first step is then a limited native trial: one number path, one
table, doubt, a full receipt and `verify`, in the browser and on both phones. The complete port
starts only if that trial has no different receipt, meets the limits and is at least 2 times better
on the measure that failed.

**In a browser the condition is already met on paper.** By its own published numbers Pyodide needs
6.2 MB against 3 MB, and 4 to 5 s against 250 ms. I chose the limits after I knew these numbers,
so they need a decision of their own. A page that a person opens once needs a native core under
these limits. A page that loads the runtime one time and keeps it, or an app that has Python inside,
may not. So the first question is which device, not which language.

**Large documents on a phone are the second risk.** For texts of 256 KB to 1 MB the corrected Python
takes 191 to 266 ms for each `admit` on this busy Mac, by the set of runs, against the 200 ms
that I propose for 500 KB. Most documents in this set are under 64 KB, where it takes about 20 ms.

**If a port starts**, I would take Go while the core may have no dependencies, and Rust if reviewed
libraries are permitted or if the same core must also replace the Python core.

## Limits

- The Mac was not quiet. The load was 4.8 to 16.1 on 10 cores. CPU time moves with the load: the passes of one version differ by up to 54%. I trust the ratios more than the seconds.
- I measured no phone, no Pyodide and no Rust. Their cells are published numbers or estimates.
- The report step of 0.13.0 uses the page layout and the one of 1.4.0 does not, because the recorded text goes in. The two versions are not a fair pair for `report`.
- An earlier set of runs under a higher load is not in the results. It gave the same decisions.
- The Python times of the prototype table are CPU time. The Go times are wall time.
- The wasm times are from Node, not from a browser.
- The synthetic text of the prototype is one text of 0.86 MB.
- The corrected core ran on Python 3.13 only, with the vectors and the core tests, not with the full suite.
