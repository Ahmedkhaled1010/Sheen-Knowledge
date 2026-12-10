# onboarding workflow

Checks that a new member's machine has the tools Sheen workflows need. Report only.

## What it does
Runs one step, [`env-check`](../../steps/env-check/README.md):

- **Required** (the workflow fails if any is missing): `git`, `python`, `claude`, `specify`
- **Optional** (reported only): `node`, `npm`, `ocr`, `uv`, `dotnet`, `java`, `mvn`, `gradle`, `ng`

## Run

```powershell
specify workflow run workflows\onboarding\workflow.yml
```

Check the exact run syntax against your Spec Kit version.

## If it fails
The error lists the missing required tools. Run `scripts\setup.ps1`, which installs git,
Node and Python (with your approval) and sets up the review steps. Claude Code and Spec Kit
must be installed by you, and Claude Code must be signed in with your own account.

## What it does not check
That Claude Code is signed in, that tool versions are recent enough, or that the security
vulnerability database or Laya server is set up.

## Status
Version 0.1.0, pilot.
