# release-stage-package workflow

Stage 5 of the [release train](../../docs/release/idea-to-release.md), for the **product owner**. Read-only against Azure DevOps.

## What it does
1. **query** (`ado-query`): the items tagged `release-<version>`.
2. **notes** (`release-notes`): writes `RELEASE-NOTES-<version>.md` outside the project (internal items left out).
3. **record** (`release-record`): writes the `package` entry with the notes file as **hashed evidence**, so a later edit of the notes shows up in the check.

## Inputs
`version`, `organization`, `project` (required), `out` (empty = `Documents\Sheen-Release-Notes`), `base_url`.

## Before you run
Set `AZURE_DEVOPS_PAT` (scope `vso.work`), see [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md).

## Run

```powershell
specify workflow run workflows\release-stage-package\workflow.yml --input version=1.4.0 --input organization=my-org --input project="My Project"
```

## Limits
Titles are used as written; a person must review the notes before publishing. If you edit the notes after this stage, run it again (the hash will no longer match). Not run against a real organization.

## Status
Version 0.1.0, pilot.
