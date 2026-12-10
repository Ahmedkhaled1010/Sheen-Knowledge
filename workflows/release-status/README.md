# release-status workflow

Shows where a release stands. Read only.

## What it does
Runs [`release-record`](../../steps/release-record/README.md) with `action: show`: which stages passed, which are missing, stale or have problems, whether the chain is intact, and whether the release is approved.
It does **not** fail because a stage is missing; use `release-approve` (or the `check` action) to enforce readiness.

## Run

```powershell
specify workflow run workflows\release-status\workflow.yml --input version=1.4.0
```

## Status
Version 0.1.0, pilot.
