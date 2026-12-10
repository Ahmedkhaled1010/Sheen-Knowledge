# release-stage-verify workflow

Stage 3 of the [release train](../../docs/release/idea-to-release.md), for **QC**.

## What it does
1. **regression** (calls the installed `regression-run` workflow): build and test every project, keep evidence, fail on failing, missing or unrun tests.
2. **acceptance** (calls the installed `acceptance-verification` workflow): every acceptance criterion is verified by a passing test or a complete manual record.
3. **record** (`release-record`): writes the `verify` entry **tied to the current commit**.

## Inputs
`version`, `criteria` (default `docs/acceptance-criteria.md`), `manual` (optional manual results JSON). Templates in `docs/qc/`.

## Before you run
Commit your code first. Install `regression-run` and `acceptance-verification` (from `sheen-qc`) and the toolchains for your stacks.

## Run

```powershell
specify workflow run workflows\release-stage-verify\workflow.yml --input version=1.4.0
```

## Limits
`acceptance-verification` reads result files already in the project, which the regression run just produced. Criteria are matched to tests by name. Any later code change means running this stage again.

## Status
Version 0.1.0, pilot. The workflow-call mechanism was verified in real Spec Kit runs; the called workflows have not run on real projects.
