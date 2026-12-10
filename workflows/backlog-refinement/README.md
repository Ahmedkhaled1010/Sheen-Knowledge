# backlog-refinement workflow

Query the backlog, find stories that are not ready, and rank them. **Read-only.**

## What it does
1. **query** (`ado-query`): runs your WIQL.
2. **lint** (`story-lint`, report only): lists what each story is missing.
3. **prioritize** (`backlog-prioritize`, value per effort): ranks stories that have a business value and points; the rest are listed as not scored.

## Inputs
`organization`, `project`, `wiql` (default: User Story / Product Backlog Item in New or Approved), `base_url` (empty for dev.azure.com).

## Before you run
Set `AZURE_DEVOPS_PAT` (scope `vso.work`) as in [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md).

## Run

```powershell
specify workflow run workflows\backlog-refinement\workflow.yml --input organization=my-org --input project="My Project"
```

## Limits
Not run against a real organization. Story points and business value field names depend on your process template (see the `ado-query` README).

## Status
Version 0.1.0, pilot.
