# release-notes workflow

Release notes from the work items of a release. **Read-only** against Azure DevOps.

## What it does
1. **query** (`ado-query`): your WIQL (states differ by process template; examples in [docs/product/wiql-examples.md](../../docs/product/wiql-examples.md)).
2. **notes** (`release-notes`): groups features and fixes, leaves out `internal` items, writes `RELEASE-NOTES-<version>.md` outside the project.

## Inputs
`organization`, `project`, `version`, `wiql` (all required), `base_url`.

## Before you run
Set `AZURE_DEVOPS_PAT` (scope `vso.work`), see [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md).

## Run

```powershell
specify workflow run workflows\release-notes\workflow.yml --input organization=my-org --input project="My Project" --input version=1.4.0 --input wiql="SELECT [System.Id] FROM WorkItems WHERE [System.Tags] CONTAINS 'release-1.4'"
```

## Limits
Titles are used as written; review the file before publishing. Not run against a real organization.

## Status
Version 0.1.0, pilot.
