# daily-scrum workflow

A quick look at the board for the daily scrum. **Read-only** against Azure DevOps.

## What it does
1. **query** (`ado-query`): the sprint's items, with two date fields so blocked items get an age.
2. **wip** (`wip-check`, report only): work in progress per person (limit 3) and in-progress items with no owner.
3. **blocked** (`blocked-work`): blocked items and their age (over 2 days is flagged). **Fails if a blocked item has no owner.**

## Inputs
`organization`, `project`, `iteration` (required, no single quotes in the path), `base_url`.

## Before you run
Set `AZURE_DEVOPS_PAT` (scope `vso.work`), see [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md).

## Run

```powershell
specify workflow run workflows\daily-scrum\workflow.yml --input organization=my-org --input project="My Project" --input "iteration=My Project\Sprint 12"
```

## Limits
- The date fields (`Microsoft.VSTS.Common.StateChangeDate`, `System.ChangedDate`) are standard but **not verified** for your organization. If Azure DevOps rejects them, change `field_map` in the workflow.
- Blocked means tagged `blocked` or in a `Blocked` state; an untagged blocker will not appear.
- WIP numbers are a signal for the team, not a score for individuals. Not run against a real organization.

## Status
Version 0.1.0, pilot.
