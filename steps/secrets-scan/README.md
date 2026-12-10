# secrets-scan step

Report-only scan of a project's files for things that look like exposed secrets.
It reports the **file, line and type** of each hit and never the value itself.

## What it scans
Files tracked by git (including new untracked files that are not ignored). Outside a git
repo it walks the folder and skips `.git`, `node_modules`, `bin`, `obj`, `dist`, `.venv`.
Binary files and files over 1 MB are skipped.

## What it looks for

| Type | Example it matches |
|---|---|
| `private-key` | PEM private-key block headers (RSA, EC, DSA, OpenSSH, PGP) |
| `aws-access-key-id` | `AKIA...` / `ASIA...` ids |
| `github-token` | `ghp_...`, `github_pat_...` |
| `slack-token` | `xoxb-...` and similar |
| `azure-storage-key` | `AccountKey=...` |
| `jwt` | three-part `eyJ...` tokens |
| `hardcoded-credential` | quoted values assigned to `password`, `secret`, `api_key`, `token` style names |

## Usage

```yaml
steps:
  - id: scan
    type: secrets-scan
    # target: "."               # folder to scan (default: project root)
    # exclude: ["docs/**"]      # glob patterns relative to target
    # fail_on_findings: true    # false = report only, step still completes
```

Put `secrets-scan:ignore` on a line to skip it (for example a documented fake value).

## Output

| Field | Meaning |
|---|---|
| `scanned_files` | Number of text files scanned |
| `total` | Number of findings |
| `by_type` | Findings per type |
| `findings` | List of `{file, line, type}`; no values |
| `note` | Reminder of the limits below |

The step **fails** when there are findings and `fail_on_findings` is true (the default).

## Limits
- It is a **pattern scan**. A clean result means nothing matched, not that no secrets exist.
- It can flag harmless strings (use the ignore marker) and miss secrets with unusual formats.
- It does not scan git history. A secret removed from the files may still be in old commits.
- If it reports something, treat the value as exposed and rotate it. Do not paste it into tickets or chat.

## Status
Version 0.1.0, pilot. Tested with a harness that stubs Spec Kit's imports; not yet run inside a real Spec Kit install.
