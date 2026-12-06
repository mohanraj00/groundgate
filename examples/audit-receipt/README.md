# Audit a past decision

Use case 9 of [docs/use-cases.md](../../docs/use-cases.md). A made-up grant letter gives two
values. The run of last year kept its packet in a store.

```bash
uv run python examples/audit-receipt/run.py
```

The script works in a temporary store:

1. `admit_packet` decides the values and keeps each input and the receipt by its digest.
2. `load_packet` reads the inputs back, and `gg.admit` decides again. The canonical bytes of
   the new receipt are the bytes of the stored receipt, and `groundgate verify --store` prints
   `receipt verified`.
3. A copy of the receipt says that the flagged first payment was admitted. `gg.verify` finds
   two problems: the receipt digest does not match its body, and the decision differs.
