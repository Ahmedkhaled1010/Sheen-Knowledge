# release-init workflow

Starts the release record for a version. Part of the [release train](../../docs/release/idea-to-release.md).

## What it does
Runs [`release-record`](../../steps/release-record/README.md) with `action: init`: creates `releases/<version>/record.json` listing the stages the release needs.
It **never overwrites** an existing record. Commit the file afterwards.

## Inputs
`version` (required), `stages` (optional; empty = `define, build, verify, secure, package`; a leading `~` means the stage is not tied to the code, for example `~define,build,~package`).

## Run

```powershell
specify workflow run workflows\release-init\workflow.yml --input version=1.4.0
```

## Status
Version 0.1.0, pilot.
