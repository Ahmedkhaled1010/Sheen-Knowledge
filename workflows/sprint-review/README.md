# sprint-review workflow

A report for the sprint review meeting. **Read-only** against Azure DevOps.

## What it does
1. **query** (`ado-query`): the sprint's items (everything except Removed).
2. **report** (`sprint-report`): items and points by state, completion, not-done items (carry-over candidates), unestimated items. Writes `SPRINT-REPORT-<name>.md` **outside the project**.

## Inputs
`organization`, `project`, `iteration` (required, no single quotes in the path), `name`, `out` (empty = `Documents\Sheen-Sprint-Reports`), `base_url`.

## Before you run
Set `AZURE_DEVOPS_PAT` (scope `vso.work`), see [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md).

## Run

```powershell
specify workflow run workflows\sprint-review\workflow.yml --input organization=my-org --input project="My Project" --input "iteration=My Project\Sprint 12" --input name="Sprint 12"
```

## Limits
It shows the state when it ran, not the sprint's history: no burndown, no mid-sprint scope, no per-person ranking. Check your process's done states (default Done and Closed).
Not run against a real organization.

## Status
Version 0.1.0, pilot.
