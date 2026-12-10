# code-review workflow

AI code review of the current branch, report only. Nothing in the project is changed.

## What it does
Runs one step, [`code-review`](../../steps/code-review/README.md), which uses Alibaba Open Code
Review in delegation mode through Claude Code with your own account. It reviews the range
`<base>...HEAD`.

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `base` | `master` | Branch or commit to compare against |

The step timeout is 1800 seconds.

## Requirements
`ocr` CLI, Claude Code signed in, and the `open-code-review@open-code-review` plugin.
`scripts\setup.ps1` installs them.

## Run

```powershell
specify workflow run workflows\code-review\workflow.yml
```

Check the exact run syntax and input flag against your Spec Kit version.

## Output
The review report, plus an `OCR_SUMMARY` with the counts of High and Medium issues and
reviewed files. See the step README for all fields.

## Privacy
Code diffs are sent to Anthropic through your own Claude account.

## Status
Version 1.0.0. Not verified end to end on this machine.
