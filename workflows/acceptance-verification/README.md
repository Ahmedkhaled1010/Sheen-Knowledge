# acceptance-verification workflow

Checks that every acceptance criterion is verified by a passing test or a complete manual record.

## What it does
Runs [`acceptance-check`](../../steps/acceptance-check/README.md) against the result files already in
the project (`**/TEST-*.xml` and `**/*.trx`) and **fails** if any criterion is failed, not covered,
not run or has an incomplete manual record. Run your tests first so fresh results exist.

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `criteria` | `docs/acceptance-criteria.md` | Criteria file (template: `docs/qc/acceptance-criteria-template.md`) |
| `manual` | empty | Optional manual results JSON (template: `docs/qc/manual-results-template.json`) |

## Run

```powershell
specify workflow run workflows\acceptance-verification\workflow.yml
```
Check how to pass inputs against your Spec Kit version.

## Status
Version 0.1.0, pilot. Not yet run on a real project.
