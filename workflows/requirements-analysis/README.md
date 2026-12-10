# requirements-analysis workflow

Lints a requirements document before it goes to design or development.

## What it does
Runs [`requirements-lint`](../../steps/requirements-lint/README.md) and **fails on high findings**: duplicate ids, TBDs and
statements too short to test. Warnings (vague wording, unmeasurable performance words, missing `must`/`shall`) are reported in the output.

## Inputs
`file` (default `docs/requirements.md`). Template: `docs/analysis/requirements-template.md`.

## Run

```powershell
specify workflow run workflows\requirements-analysis\workflow.yml
```

## Limits
Wording heuristics only; a person still has to judge whether the requirements are right and complete.

## Status
Version 0.1.0, pilot.
