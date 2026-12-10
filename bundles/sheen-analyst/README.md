# sheen-analyst

Analyst bundle: personal-data scan and minimization, data profiling, calculation re-check, report lint and requirements lint.
Includes `sheen-core`. Version 0.1.0, pilot.

## What it contains

| Type | Item | What it does |
|---|---|---|
| Step | [`pii-scan`](../../steps/pii-scan/README.md) | Finds personal-data patterns; never outputs the value |
| Step | [`pii-minimize`](../../steps/pii-minimize/README.md) | Writes a copy with columns dropped or hashed (salted) |
| Step | [`data-profile`](../../steps/data-profile/README.md) | Types, nulls, duplicates, ranges, outliers, quality issues |
| Step | [`calc-check`](../../steps/calc-check/README.md) | Recomputes stated figures from the data |
| Step | [`report-lint`](../../steps/report-lint/README.md) | Required sections, causal wording, sample sizes |
| Step | [`requirements-lint`](../../steps/requirements-lint/README.md) | Vague, TBD, duplicate or unmeasurable requirements |
| Workflow | [`data-analysis`](../../workflows/data-analysis/README.md) | pii-scan, profile, calc-check, report-lint |
| Workflow | [`report-review`](../../workflows/report-review/README.md) | calc-check and a strict report-lint |
| Workflow | [`requirements-analysis`](../../workflows/requirements-analysis/README.md) | requirements-lint |
| Workflow | [`minimize-data`](../../workflows/minimize-data/README.md) | Scan, then drop flagged columns into a safe copy |
| Templates | `docs/analysis/` | Report, checks example, assumptions log, requirements, metric dictionary |

## How analysis principles map to the tools
- Use only authorized, relevant data; minimize personal data: `pii-scan`, `pii-minimize`, `minimize-data`.
- State assumptions and limitations: `report-lint` requires both sections.
- Check calculations: `calc-check` recomputes them from the data.
- Do not imply causation from correlation: `report-lint` flags causal wording with no stated design.

## Setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```
These steps need only Python, which Spec Kit already provides; no extra packages.

## Known limits
- Not run on real analyses yet. Steps were tested with sample files (117 checks, including that no personal value appears in any output).
- Everything is heuristic: the PII scan, the causal-wording check and the requirements lint can miss things and can flag harmless ones.
- CSV only; no Excel, Parquet or database inputs.
- `provides.bundles` resolves through a bundle catalog that does not exist yet; use the `--dev` installs until then.
