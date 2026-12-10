# security-review workflow (pilot)

Read-only security review of the project's dependencies, using the Security Review + CVE
1.0.0-rc1 package in `tools/security-review`.

## What it does
Runs one step, [`security-review`](../../steps/security-review/README.md), with a 3600 second
timeout. By default this is the **dependency CVE scan only** (NuGet and npm). The source-code
review component is reported as NOT_ASSESSED unless the step is configured with
`source_review: true`.

## Requirements
- Python 3.10+, `cryptography`, and the package configured by `install.py`
- A **signed vulnerability database** created on your machine. Without it the scan reports NOT_ASSESSED.

`scripts\setup.ps1` does all of this, including creating your own signing key (you choose
the passphrase) and downloading the database.

## Run

```powershell
specify workflow run workflows\security-review\workflow.yml
```

Check the exact run syntax against your Spec Kit version.

## Output
The report, task list and per-item task files are written **outside the project**, by default
under `Documents\Security-Review-Output\<project>-<UTC time>\`:
`SECURITY-REPORT.md`, `SECURITY-TASKS.md`, `tasks\SEC-###.md`.

Statuses are FINDINGS, CLEAN, NOT_ASSESSED or SCAN_ERROR. FINDINGS and NOT_ASSESSED are
normal outcomes; SCAN_ERROR fails the workflow. CLEAN needs a fresh, signed database and a
complete scan, and never means "secure".

## Limits (from the package)
Release candidate, not production ready. Engine provenance is unverified. The database is
updated manually (`scripts\setup.ps1 -UpdateDatabase`). Only NuGet and npm are scanned;
Maven, Gradle and other ecosystems are NOT_ASSESSED. Windows only.

## Status
Version 0.1.0, pilot.
