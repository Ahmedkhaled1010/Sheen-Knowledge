# release-stage-build workflow

Stage 2 of the [release train](../../docs/release/idea-to-release.md), for **developers**.

## What it does
1. **gate** (calls the installed `pr-gate` workflow): build, test, lint, secrets scan and quality gate for .NET, Maven, Gradle and Angular projects.
2. **record** (`release-record`): writes the `build` entry **tied to the current commit**. Only reached if `pr-gate` passed.

## Before you run
Commit your code first. A `build` entry recorded with uncommitted changes cannot be tied to a commit, and the final check rejects it.
`pr-gate` must be installed (from `sheen-dev`) along with the toolchains for your stacks (`scripts\setup-dev.ps1`).

## Run

```powershell
specify workflow run workflows\release-stage-build\workflow.yml --input version=1.4.0
```

## Limits
It is only as good as `pr-gate` (see its README for coverage and lint requirements). Any later code change means running this stage again.

## Status
Version 0.1.0, pilot. The workflow-call mechanism was verified in real Spec Kit runs; `pr-gate` itself has not run on real projects.
