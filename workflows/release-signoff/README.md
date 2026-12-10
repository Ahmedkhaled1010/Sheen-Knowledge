# release-signoff workflow

Collects the QC evidence for a release and ends with a **human approval**.

## What it does
1. **detect**, **build** (`build-test`: build, test, lint), **secrets** (`secrets-scan`): run the checks without stopping on failure.
2. **accept** (`acceptance-check`): maps your criteria to the results.
3. **evidence** (`evidence-collect`): saves result files and outputs. This runs before any gate, so a blocked release keeps its record.
4. **report** (`defect-report`): writes the QC report; **fails on confirmed defects**.
5. **gate** (`quality-gate`): fails on failing or missing tests, coverage below 70%, lint errors, or a secret.
6. **signoff** (built-in `gate`): shows the report and asks a person to approve or reject. Risks and suggestions are
   in the report; approving them is the human's decision. Reject aborts the run.

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `criteria` | `docs/acceptance-criteria.md` | Acceptance criteria file |
| `manual` | empty | Optional manual results JSON |

## Run

```powershell
specify workflow run workflows\release-signoff\workflow.yml
```
Run it in an interactive terminal. With no input available (for example piped or closed stdin) the human gate aborted the run as "rejected" in testing; Spec Kit documents that it can also pause for `specify workflow resume`, which was not exercised.

## Limits
- An approval is a recorded choice, not a signature. Keep the evidence folder and report with your release record.
- Not run on a real project yet. The human gate was shown the report in a test, but an approval was not exercised.

## Status
Version 0.1.0, pilot.
