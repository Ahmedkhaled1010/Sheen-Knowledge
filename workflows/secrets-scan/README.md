# secrets-scan workflow

Scans the project for things that look like exposed secrets and fails if it finds any.

## What it does
Runs one step, [`secrets-scan`](../../steps/secrets-scan/README.md), with
`fail_on_findings: true`. It excludes `tools/security-review/**`, the vendored third-party
package and its test fixtures.

The result lists **file, line and type** only, never the secret value.

## Run

```powershell
specify workflow run workflows\secrets-scan\workflow.yml
```

Check the exact run syntax against your Spec Kit version.

## If it reports something
1. Treat the value as exposed and **rotate it**. Removing it from the file is not enough
   if it was ever committed, because it remains in git history.
2. Do not paste the value into tickets or chat.
3. If it is a harmless fake, add `secrets-scan:ignore` to that line.

## Limits
A pattern scan: a clean result means nothing matched, not that no secrets exist. It does
not scan git history.

## Status
Version 0.1.0, pilot.
