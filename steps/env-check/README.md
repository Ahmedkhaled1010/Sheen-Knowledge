# env-check step

Report-only check that the command-line tools a Sheen workflow needs are installed on
this machine. It installs nothing and changes nothing.

## Usage

```yaml
steps:
  - id: tools
    type: env-check
    # required: [git, python, claude, specify]   # default list; missing ones fail the step
    # optional: [node, npm, ocr, uv, dotnet, java, mvn, gradle, ng]   # reported only
    # fail_on_missing: true                      # false = report only
```

## How it works
For each name it looks the command up on `PATH` and, if found, runs `<tool> --version`
(15 second limit) and records the first line.

## Output

| Field | Meaning |
|---|---|
| `required` | Per tool: `found`, `path`, `version` |
| `optional` | Same, for the optional tools |
| `missing_required` | Names of required tools that were not found |
| `missing_optional` | Names of optional tools that were not found |

The step **fails** if a required tool is missing and `fail_on_missing` is true (the default).
The error points to `scripts\setup.ps1`, which installs most of them.

## Limits
- It checks that a command exists and answers `--version`, not that it is the right version
  or that you are signed in (for example, `claude` being on PATH does not mean it is signed in).
- A tool that does not support `--version` is reported as found with no version.

## Status
Version 0.1.0, pilot. Tested with a harness that stubs Spec Kit's imports; not yet run inside a real Spec Kit install.
