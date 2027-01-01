# groundgate.store.recheck.drift()

Release: 1.6.0 (spec 1.0).

`drift` reads the source of a stored packet again with the installed reader, and gives each old
admitted fact one outcome. [groundgate drift](../cli/drift.md) is the same call on the command line.

## Call

```text
drift(store, packet, judgments=()) -> dict
```

| Argument | What it is |
|---|---|
| `store` | The store that holds the packet, its reading and its source. The call writes the new reading and the new packet to it. |
| `packet` | The key of the packet, from [admit_packet()](admit-packet.md) with a `reading`. |
| `judgments` | New judgments for a changed text, as for [recheck()](recheck.md). |

## Example

```python
import tempfile
from pathlib import Path

from groundgate.store import FolderStore
from groundgate.store.packets import admit_packet, put_reading
from groundgate.store.recheck import drift

schema = {"fields": {"late_fee": {"type": "number", "unit": "USD", "aliases": ["Late fee"]}}}
evidence = [{"text": "$2.00"}, {"role": "field", "text": "Late fee"}]
fee = {"id": "fee", "field": "late_fee", "value": "2.00", "unit": "USD", "evidence": evidence}
with tempfile.TemporaryDirectory() as root, FolderStore(Path(root) / "store") as store:
    file = Path(root) / "fees.txt"
    file.write_text("Late fee: $2.00 for each week.", encoding="utf-8")
    reading, doc = put_reading(store, file)
    packet, _ = admit_packet(store, doc.text, schema, [fee], reading=reading)
    report = drift(store, packet)
    print(report["counts"]["same"], report["old"]["reader"] == report["new"]["reader"])
```

```text
1 True
```

## Result

The `recheck@1` report as a dict ([design, section 7](../design/recheck.md#7-the-report)).
`report["new"]["packet"]` is the old packet for the next `recheck`. The receipt of the old packet
stays as it is.

## Errors

- `ValueError`: `packet` is not a store key.
- `StoreError`: the packet names no reading, the source is not in the store, an adapter made the
  reading, or the reading names no source format.
- `ReadError`: the installed reader refuses the source.

## See also

- [groundgate drift](../cli/drift.md)
- [recheck()](recheck.md)
