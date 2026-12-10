# security-review step (pilot)

Read-only security review for Spec Kit workflows, using the
**Security Review + CVE 1.0.0-rc1** package in [tools/security-review](../../tools/security-review).

> Pilot. The package is a release candidate, "not production ready": engine
> provenance is not verified, the vulnerability database is updated manually,
> only NuGet and npm dependencies are scanned, and it runs on Windows only.
> See `tools/security-review/KNOWN-LIMITATIONS.md`.

## Setup (each machine, once)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

This installs prerequisites, configures the package, creates your own signing
key and signed vulnerability database, and installs the step.

## Usage

```yaml
steps:
  - id: sec
    type: security-review
    # target: "."              # project to scan (default: project root)
    # out: "C:\\Reports\\x"    # output folder, must be OUTSIDE the target
    # no_cve: false            # skip the dependency scan (reported NOT_ASSESSED)
    # source_review: false     # true = also run the AI source review via claude -p
    # fail_on_findings: false  # fail the step on FINDINGS or NOT_ASSESSED
    # model: sonnet            # only with source_review: true
    # timeout: 3600
```

- **Default mode** runs `sr.py run` directly: dependency CVE scan only. The
  source component is NOT_ASSESSED.
- **`source_review: true`** runs `claude -p /security-review` from the package
  folder. The package documents that path as *not exercised in a live Claude
  Code session*, so treat it as experimental. Source code is sent to Anthropic
  through your own Claude account.

Exit status mapping (default mode): 0 CLEAN, 1 FINDINGS and 2 NOT_ASSESSED are
normal outcomes (the step completes); 3 SCAN_ERROR and 64 usage error fail the
step. CLEAN is only possible with a fresh, signed database and a complete scan.

## Output

| Field | Meaning |
|---|---|
| `status` | CLEAN, FINDINGS, NOT_ASSESSED (default mode); `SEE_REPORT` with `source_review` |
| `exit_code` | Raw exit code |
| `out`, `report`, `tasks` | Paths to the output folder, `SECURITY-REPORT.md`, `SECURITY-TASKS.md` |
| `console` | Last part of the tool's console output |

The target project is never modified. Keep `tools/security-review/data/`
(signing key, store) private; it is git-ignored.
