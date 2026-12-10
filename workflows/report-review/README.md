# report-review workflow

A second pair of eyes on a finished analysis report.

## What it does
1. **calc** (`calc-check`): recomputes the figures listed in the checks file from the data.
2. **lint** (`report-lint` with `fail_on: warn`): fails on missing sections **and** on causal wording with no stated design or percentages with no sample size.

## Inputs
`report` (default `analysis/report.md`) and `checks` (default `analysis/checks.json`).

## Run

```powershell
specify workflow run workflows\report-review\workflow.yml
```

## Limits
Reviewers still need to judge the method and the conclusions. See the step READMEs.

## Status
Version 0.1.0, pilot.
