# scope-change step

Compares two backlog snapshots by item id.

## Usage

```yaml
steps:
  - id: scope
    type: scope-change
    before: backlog-2026-11.json              # a list, an ado-query output, or a JSON file holding either
    after: backlog-2026-12.json
    # threshold_percent: 20                   # fail if points change by more than this
    # fail_on_unestimated_added: false        # fail if an added item has no estimate
```
Make snapshots with the `snapshot-backlog` workflow.

## Output
`added`, `removed`, `changed` (which of title, state, type, iteration, points changed), `points_before`, `points_after`, `points_delta`,
`percent_change`, `unestimated_added`, `unestimated_before`, `unestimated_after`, `summary`.

## Rules
- Only numeric points are summed. Items without points are listed, **never counted as 0**.
- If there were no points before, the percentage cannot be computed; with a threshold set that is a failure, not a pass.

## Limits
It compares two lists. It does not know why scope changed or whether it was approved.

## Status
Version 0.1.0, pilot.
