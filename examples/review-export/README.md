# Send the doubtful values to a person, and export the facts

Use case 4 of [docs/use-cases.md](../../docs/use-cases.md). A made-up service agreement gives
four candidates: one is admitted, two are flagged and one is rejected.

```bash
uv run python examples/review-export/run.py
```

The script works in a temporary store:

1. `admit_packet` decides the candidates and keeps the inputs.
2. `write_tasks` writes a task for each flagged value.
3. The reviewer "ana" confirms the setup fee and corrects the late charge. The script uses
   `Review`, which has the calls of the review page.
4. `write_resolution` resolves the answers.
5. `groundgate export --resolution` writes `facts@2`: each fact with its status and the span
   that it cites.

To answer the tasks in a browser, run `groundgate review serve` or
[examples/review-page](../review-page/README.md) on a store.
