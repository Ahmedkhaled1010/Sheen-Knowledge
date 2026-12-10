# incident-followup workflow

Keeps incident action items from fading away.

## What it does
Runs [`retro-actions`](../../steps/retro-actions/README.md) on the incident report's action items and **fails if an open action is overdue or has no owner**.
Use it at your team meeting or on a schedule until every action is done.

## Inputs
`report` (default `docs/incidents/report.md`), `today` (optional `YYYY-MM-DD`; empty = today, UTC).

## Run

```powershell
specify workflow run workflows\incident-followup\workflow.yml --input report=docs/incidents/2026-12-01-checkout.md
```
Mark an action done by changing `[ ]` to `[x]` in the report.

## Limits
It reads dates and checkboxes. It cannot tell whether an action was done well, or whether it prevents a repeat.

## Status
Version 0.1.0, pilot. Verified in real Spec Kit runs (passes when nothing is overdue, fails when an action is overdue).
