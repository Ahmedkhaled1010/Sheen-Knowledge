# release-stage-define workflow

Stage 1 of the [release train](../../docs/release/idea-to-release.md), for the **product owner**. Read-only against Azure DevOps.

## What it does
1. **query** (`ado-query`): the items tagged `release-<version>`.
2. **ready** (`story-lint`, `fail_on: high`): every story has a title and acceptance criteria, with no duplicates.
3. **record** (`release-record`): writes the `define` entry. Only reached if 1 and 2 passed.

## Inputs
`version`, `organization`, `project` (required), `base_url`.

## Before you run
Tag the release's items `release-<version>` in Azure DevOps. Set `AZURE_DEVOPS_PAT` (scope `vso.work`), see [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md).

## Run

```powershell
specify workflow run workflows\release-stage-define\workflow.yml --input version=1.4.0 --input organization=my-org --input project="My Project"
```

## Limits
Not tied to the code, so it is not invalidated by code changes. Story lint checks completeness, not whether the stories are right. Not run against a real organization.

## Status
Version 0.1.0, pilot.
