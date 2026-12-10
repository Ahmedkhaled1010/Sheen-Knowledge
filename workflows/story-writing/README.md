# story-writing workflow

Takes stories you wrote in Markdown, checks them, and creates them in Azure DevOps **only after a person approves**.

## What it does
1. **lint** (`story-lint`): stops on high findings (no acceptance criteria, duplicates). Local; no token needed.
2. **preview** (`ado-create`, preview): shows exactly what would be created. **No network call.**
3. **approve** (built-in human gate): asks "Create these work items?". Reject, or no answer, aborts and creates nothing.
4. **create** (`ado-create`, create, `confirm: true`): creates the items, skipping titles that already exist.

## Inputs
`stories` (default `docs/stories.md`; template [docs/product/stories-template.md](../../docs/product/stories-template.md)), `organization`, `project`, `base_url`.

## Before you run
For step 4 set `AZURE_DEVOPS_PAT` with the **`vso.work_write`** scope (a separate, short-lived token), see
[docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md). Steps 1 and 2 need no token.
Try the `validate` mode of `ado-create` first (it asks Azure DevOps to check the items without creating anything).

## Run

```powershell
specify workflow run workflows\story-writing\workflow.yml --input organization=my-org --input project="My Project"
```
Run it in an interactive terminal; the approval gate needs an answer.

## Limits
- Not run against a real organization. Field names follow the `agile` preset by default (edit the step for `scrum` or `basic`).
- Created items carry the tag `created-by-sheen` so you can review and remove them in Azure DevOps. The steps never delete.
- Existing-item detection is an exact title match.

## Status
Version 0.1.0, pilot.
