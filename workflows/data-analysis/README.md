# data-analysis workflow

Checks an analysis end to end: no personal data, usable data, figures that recompute, and a report that states its assumptions.

## What it does
1. **pii** (`pii-scan`): fails if the data file holds personal data patterns. Minimize it first with `minimize-data`.
2. **profile** (`data-profile`): fails on high data-quality issues (empty file, ragged rows, mostly-null columns).
3. **calc** (`calc-check`): recomputes every figure in your checks file; fails on a mismatch or error.
4. **lint** (`report-lint`): fails if Purpose, Data, Method, Assumptions, Limitations or Findings is missing or empty.

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `data` | `analysis/data.csv` | CSV inside the project |
| `report` | `analysis/report.md` | Report (template: `docs/analysis/analysis-report-template.md`) |
| `checks` | `analysis/checks.json` | Figures to recompute (example: `docs/analysis/checks-example.json`) |

## Run

```powershell
specify workflow run workflows\data-analysis\workflow.yml
```
Pass an input with `--input name=value`, for example `--input report=analysis/other.md`.

## Limits
These checks catch missing evidence and arithmetic slips. They do not judge the method, the data's fitness for the question, or causal claims beyond wording.

## Status
Version 0.1.0, pilot. Not yet run on a real analysis.
