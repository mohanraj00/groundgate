# groundgate.store.recheck.recheck()

Release: 1.6.0 (spec 1.0).

`recheck` admits the candidates of a stored packet again on a new capture of the same source, and
gives each old admitted fact one outcome. [groundgate recheck](../cli/recheck.md) is the same call on
the command line.

## Call

```text
recheck(store, packet, reading, pin, judgments=()) -> dict
```

| Argument | What it is |
|---|---|
| `store` | The store that holds the packet and the reading. The call writes the new packet to it. |
| `packet` | The key of the old packet, from [admit_packet()](admit-packet.md). |
| `reading` | The key of a reading of the new capture. |
| `pin` | The source pin of the new capture (SPEC §4.14). |
| `judgments` | New judgments, each with `document_sha256`, `candidate_sha256` and `judgment` ([design, section 4](../design/recheck.md#4-judgments)). |

## Example

```python
import hashlib
import tempfile
from pathlib import Path

from groundgate.store import FolderStore
from groundgate.store.packets import admit_packet, put_reading
from groundgate.store.recheck import recheck

schema = {"fields": {"late_fee": {"type": "number", "unit": "USD", "aliases": ["Late fee"]}}}
evidence = [{"text": "$2.00"}, {"role": "field", "text": "Late fee"}]
fee = {"id": "fee", "field": "late_fee", "value": "2.00", "unit": "USD", "evidence": evidence}
old = "Late fee: $2.00 for each week."
with tempfile.TemporaryDirectory() as root, FolderStore(Path(root) / "store") as store:
    packet, _ = admit_packet(store, old, schema, [fee])
    for new in (f"The rules.\n\n{old}", f"Late fees.\n{old}", "Late fee: $2.50 for each week."):
        file = Path(root) / "new.txt"
        file.write_text(new, encoding="utf-8")
        digest = "sha256:" + hashlib.sha256(file.read_bytes()).hexdigest()
        pin = {"groundgate_pin": 1, "source_sha256": digest, "retrieved": "2026-12-01"}
        reading, _ = put_reading(store, file, document=True)
        report = recheck(store, packet, reading, {**pin, "origin": "supplied"})
        (fact,) = report["facts"]
        print(fact["outcome"], fact["value"], fact["new"]["codes"])
```

```text
same 2 []
same 2 []
lost 2 ['QUOTE_NOT_FOUND']
```

## Result

The `recheck@1` report as a dict. [docs/design/recheck.md](../design/recheck.md) gives the members, the
order of the outcomes and the rule for the same place. The same inputs give the same report. The
receipt of each old packet stays as it is.

If the call cannot decide on the new reading, the report has `null` as the new packet, and each fact
is `not_checked` with a `reason`. The reason `reader` says that another reader read the new capture:
call [drift()](drift.md) on the old packet first.

## Errors

- `ValueError`: `packet` is not a store key.
- `PacketError`: the pin is not valid (SPEC §4.14), or a judgment does not have its three members.
- `StoreError`: the old packet, its receipt or the new reading is not in the store, or it does not
  match its key or its format. If another input of the old packet is not in the store, there is no
  error: the report gives the reason `old_packet`.

## See also

- [groundgate recheck](../cli/recheck.md)
- [load_packet()](load-packet.md)
- [Use case 5](../use-cases.md#5-pin-a-source-document-and-find-an-edition-change)
