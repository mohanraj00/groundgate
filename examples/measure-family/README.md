# Measure an extractor on one document family

Use case 8 of [docs/use-cases.md](../../docs/use-cases.md). The family is made-up invoices with
one field, `total_due`. A simulated extractor cites the subtotal as the total on some invoices,
changes a digit on some, and misses one.

```bash
uv run python examples/measure-family/run.py
```

The script works in a temporary folder:

1. It writes a profile, a gold set of 20 labelled invoices and a split file (4 for
   calibration, 16 for the test). `groundgate calibrate measure` gives the miss rate 0.25 and
   12 admitted values with 0 errors, with the bound 0.2209.
2. It decides 12 more invoices with the profile, adds each receipt with `calibrate audit add`,
   and picks the audit tasks with `calibrate audit pick`. A task has no proposed value. The
   script then writes the labels of the person as `labels.jsonl`.
3. `calibrate measure --audit` counts the audit labels too: the miss rate is 0.1786, and 23
   admitted values with 0 errors give the bound 0.1221.

These numbers are about made-up invoices and a simulated extractor only. They are not a claim
about real documents. [groundgate calibrate](../../docs/calibrate.md) gives each format.
