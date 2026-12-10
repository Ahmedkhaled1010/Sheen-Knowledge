# test-execution-status workflow

Plan versus reality: which planned cases passed, failed or did not run, and are the exit rules met?

## What it does
Runs [`testplan-status`](../../steps/testplan-status/README.md) against the result files in the project (`**/TEST-*.xml`, `**/*.trx`) and an optional manual results file, with these exit rules:

| Rule | Value |
|---|---|
| every P1 case passed | yes |
| at least this share of all planned cases passed | 95% |
| failed cases allowed | 0 |

It **fails** if the rules are not met. A planned case with no result counts as **not run**, never as passed.
Edit `workflow.yml` so the rules equal the plan's *Exit criteria* section.

## Inputs
`plan` (default `docs/qc/test-plan.md`), `manual` (optional JSON keyed by case id; template `docs/qc/manual-results-template.json`).

## Run

```powershell
specify workflow run workflows\test-execution-status\workflow.yml --input plan=docs/qc/release-1.4-plan.md --input manual=docs/qc/manual-results.json
```
Run your tests first so fresh result files exist. Name automated tests with the case id (`TC-1_login_with_valid_credentials`).

## Limits
Matching is by name. It reads results; it does not run tests. Verified with sample results in real Spec Kit runs.

## Status
Version 0.1.0, pilot.
