# test-planning workflow

Checks a test plan before testing starts, then asks a person to approve it.

## What it does
1. **lint** (`testplan-lint`): required sections, measurable exit criteria, complete test cases, and **traceability**: every acceptance criterion is covered by at least one case. Stops on high findings.
2. **approve** (built-in human gate): shows the plan and the summary ("12 cases ...; 5 of 5 criteria covered; 0 high, 2 warn") and asks "Approve this test plan?". Reject, or no answer, aborts.

## Inputs
`plan` (default `docs/qc/test-plan.md`; template [docs/qc/structured-test-plan-template.md](../../docs/qc/structured-test-plan-template.md)), `criteria` (default `docs/acceptance-criteria.md`; template [docs/qc/acceptance-criteria-template.md](../../docs/qc/acceptance-criteria-template.md)).

## Run

```powershell
specify workflow run workflows\test-planning\workflow.yml --input plan=docs/qc/release-1.4-plan.md
```
Run it in an interactive terminal; with closed input the gate aborts as "rejected".

## Next
Run your tests, then `test-execution-status` to compare the plan with the results.

## Limits
It checks completeness and links, not whether the plan would find the bugs. Approval is a recorded choice, not a signature.
Verified with sample plans in real Spec Kit runs; an actual approval (answering the gate) was not exercised.

## Status
Version 0.1.0, pilot.
