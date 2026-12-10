# sprint-planning workflow

A check to run in sprint planning, before the team commits. **Read-only** against Azure DevOps.

## What it does
1. **query** (`ado-query`): the items in the sprint's iteration (User Story, Product Backlog Item, Bug).
2. **ready** (`story-lint`, report only): which stories are not ready (no acceptance criteria, no estimate, too big ...).
3. **plan** (`plan-check`): compares the commitment with capacity and recent velocity. **Fails on high flags**: over capacity, mostly unestimated, or nothing to compare with.

## Inputs
`organization`, `project`, `iteration` (required, for example `MyProject\Sprint 12`, no single quotes), `capacity`, `velocity` (for example `21,18,25`), `goal`, `base_url`.
A first sprint can have no velocity; give a capacity instead.

## Before you run
Set `AZURE_DEVOPS_PAT` (scope `vso.work`), see [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md).

## Run

```powershell
specify workflow run workflows\sprint-planning\workflow.yml --input organization=my-org --input project="My Project" --input "iteration=My Project\Sprint 12" --input capacity=40 --input velocity=21,18,25 --input goal="Customers can reset their own password"
```

## Limits
It informs the team; it never approves a plan. Not run against a real organization. Work item type names and field names depend on your process template.

## Status
Version 0.1.0, pilot.
