# pr-gate workflow

One "ready to merge?" check for a project, with a single combined verdict.

## What it does
1. **detect** (`detect-stack`): finds .NET, Maven, Gradle and Angular projects; fails if none.
2. **build** (`build-test`): build, test and lint every project (`fail_on_failure: false`, so the gate decides).
3. **secrets** (`secrets-scan`): looks for exposed secrets (`fail_on_findings: false`).
4. **gate** (`quality-gate`): fails if any test fails or is missing, coverage is below 70%, lint has errors,
   or a secret is found.

Add `code-review` or `security-review` steps and pass their outputs to the gate (`review:`, `security:`)
to count their High findings too. They are not included by default: they are slow, and they send code
to Anthropic (`code-review`) or need the signed database (`security-review`).

## Run

```powershell
specify workflow run workflows\pr-gate\workflow.yml
```

Check the exact run syntax against your Spec Kit version.

## Requirements
The toolchains for your stacks (`scripts\setup-dev.ps1`) and the Sheen steps (`scripts\setup.ps1`).

## Reading the result
A failed gate lists each broken rule with details. `tool_missing`, `no_tests` and unknown coverage are
failures by design: the gate does not pass on evidence it does not have. To relax a rule, edit the
`rules:` block (for example `coverage_unknown: warn` or `min_coverage: null`).

## Status
Version 0.1.0, pilot. Not yet run against real projects.
