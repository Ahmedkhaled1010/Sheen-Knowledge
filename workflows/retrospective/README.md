# retrospective workflow

Keeps retrospective actions honest. **No Azure DevOps access needed.**

## What it does
Runs [`retro-actions`](../../steps/retro-actions/README.md) on the actions file: open, done, overdue, due soon, without an owner, without a due date,
and (with a previous file) still open from last time. **Fails if an open action has no owner**; the rest is reported.

## Inputs
`actions` (default `docs/retro/actions.md`), `previous` (optional), `today` (optional `YYYY-MM-DD`).
Template: [docs/scrum/retro-actions-template.md](../../docs/scrum/retro-actions-template.md).

## Run

```powershell
specify workflow run workflows\retrospective\workflow.yml --input actions=docs/retro/2026-12-14.md --input previous=docs/retro/2026-11-30.md
```
To fail on overdue or repeated actions, set `fail_on_overdue` or `fail_on_stale` in the step.

## Limits
It reads a list. It cannot tell whether an action is a good one or whether it helped.

## Status
Version 0.1.0, pilot.
