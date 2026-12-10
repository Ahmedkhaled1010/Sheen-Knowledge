# release-stage-secure workflow

Stage 4 of the [release train](../../docs/release/idea-to-release.md).

## What it does
1. **scan** (calls the installed `secrets-scan` workflow): looks for exposed secrets in the project's files.
2. **record** (`release-record`): writes the `secure` entry **tied to the current commit**.

## Before you run
Commit your code first. Install `secrets-scan` (from `sheen-core`).

## Run

```powershell
specify workflow run workflows\release-stage-secure\workflow.yml --input version=1.4.0
```

## Limits
A pattern scan: passing means nothing matched, not that there are no secrets. It does not scan git history. To add a dependency CVE scan (NuGet and npm only), call the `security-review` workflow in this one.

## Status
Version 0.1.0, pilot. Verified end to end in real Spec Kit runs against a real git repository.
