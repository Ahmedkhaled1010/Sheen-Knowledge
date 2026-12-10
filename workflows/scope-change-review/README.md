# scope-change-review workflow

Compares two backlog snapshots and **fails if an added item has no estimate** (hidden scope).

## What it does
Runs [`scope-change`](../../steps/scope-change/README.md) on two `backlog.json` files from `snapshot-backlog`. Reports added, removed and changed items and
the points delta. Items without points are listed, never counted as 0.

## Inputs
`before` and `after`: paths to the snapshot files (required).

## Run

```powershell
specify workflow run workflows\scope-change-review\workflow.yml --input before=C:\PO\snapshots\2026-11-01\backlog.json --input after=C:\PO\snapshots\2026-12-01\backlog.json
```
To fail on a percentage change, add `threshold_percent` to the step in `workflow.yml`.

## Limits
It compares lists; it does not know why scope changed or whether it was approved. No Azure DevOps access needed.

## Status
Version 0.1.0, pilot.
