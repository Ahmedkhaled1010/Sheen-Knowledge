# regression-run workflow

Builds and tests every project, keeps the evidence, and writes a QC report.

## What it does
1. **detect** (`detect-stack`): finds .NET, Maven, Gradle and Angular projects; fails if none.
2. **build** (`build-test`): build and test, without stopping on failure so the evidence is kept.
3. **evidence** (`evidence-collect`): copies result files and the build-test output into a dated folder.
4. **report** (`defect-report`): writes `defect-report.md`. Failing, missing or unrun tests are listed as
   risks and **fail** the run (`fail_on_risks: true`).

To turn a failure into a confirmed defect, add a `flaky-check` step with your test command and pass its
output to the report (`flaky:`).

## Run

```powershell
specify workflow run workflows\regression-run\workflow.yml
```

## Requirements
Toolchains for your stacks (`scripts\setup-dev.ps1`) and the Sheen steps (`scripts\setup.ps1`).

## Status
Version 0.1.0, pilot. Not yet run on real projects.
