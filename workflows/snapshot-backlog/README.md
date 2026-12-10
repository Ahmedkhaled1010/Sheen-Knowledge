# snapshot-backlog workflow

Saves the current backlog to a JSON file so you can compare it later (`scope-change-review`). **Read-only** against Azure DevOps.

## What it does
1. **query** (`ado-query`): your WIQL.
2. **save** (`evidence-collect`): writes `backlog.json` and a `manifest.json` (hash, git info) into a new folder **outside the project**.

## Inputs
`organization`, `project`, `wiql`, `out` (a new folder, required), `base_url`.

## Run

```powershell
specify workflow run workflows\snapshot-backlog\workflow.yml --input organization=my-org --input project="My Project" --input wiql="SELECT [System.Id] FROM WorkItems WHERE [System.State] <> 'Removed'" --input out=C:\PO\snapshots\2026-12-01
```

## Limits
`evidence-collect` comes from `sheen-qc`. Backlog titles and descriptions may be confidential; keep the folder private. Not run against a real organization.

## Status
Version 0.1.0, pilot.
