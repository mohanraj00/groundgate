# Check values in a table with a unit, a scale and keyed rows

Use case 2 of [docs/use-cases.md](../../docs/use-cases.md). A made-up HTML table, "Road
spending by county", gives its numbers "(in thousands)", with a `$` in the first row. Each
county is a field, and each year is a key. Five candidates cite the value, the scale, the unit,
the row label and the column heading.

```bash
uv run python examples/table-units/run.py
```

The script reads the table with `groundgate.read.read`, admits the five candidates and prints
each decision. Two values are admitted. A value from the other column gets `KEY_NOT_AT_VALUE`.
A value with no scale item gets `PART_MISSING` with `missing: scale`, also when the extractor
applied the scale. The script stops with an error if an outcome differs from these.
[Check values in financial tables](../../docs/howto/tables.md) gives each rule.
