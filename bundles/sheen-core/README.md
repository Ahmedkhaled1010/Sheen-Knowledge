# sheen-core

Shared base that every Sheen role bundle (dev, QC, analyst, product owner,
scrum master) will include. Version 0.1.0, pilot.

## What it contains

| Type | Item | State |
|---|---|---|
| Step | `env-check` | New. Reports which required and optional tools are installed. Installs nothing. |
| Step | `secrets-scan` | New. Pattern scan of tracked files. Reports file, line and type, never the value. |
| Step | `code-review` | Existing. AI review with Open Code Review, report only. |
| Step | `security-review` | Existing. Dependency CVE scan (NuGet, npm), pilot. |
| Workflow | `onboarding` | New. Runs `env-check` (required: git, python, claude, specify). |
| Workflow | `secrets-scan` | New. Fails if anything that looks like a secret is found. |
| Workflow | `code-review`, `security-review` | Existing. |
| Extension | `security-review` 2.0.0 | Existing, already in `.specify/extensions/`. Not part of the bundle manifest (its catalog is discovery-only); install it separately, see `scripts/setup.ps1`. |

## Setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
specify workflow run workflows\onboarding\workflow.yml
```

Check the run command syntax against your Spec Kit version.

## Using the new steps

```yaml
steps:
  - id: scan
    type: secrets-scan
    # target: "."                  # default: project root
    # exclude: ["docs/**"]         # glob list, paths relative to target
    # fail_on_findings: true       # false = report only
  - id: tools
    type: env-check
    # required: [git, python]      # default: git, python, claude, specify
    # optional: [node, dotnet]     # reported, never fails
    # fail_on_missing: true
```

### secrets-scan limits
- It is a **pattern scan**. A clean result means nothing matched, not that no secrets exist.
- It can flag harmless strings. Put `secrets-scan:ignore` on that line to skip it.
- Patterns: private-key headers, AWS access key ids, GitHub and Slack tokens, Azure storage keys,
  JWTs, and quoted `password` / `secret` / `api_key` style assignments.
- If it reports something, treat the value as exposed and rotate it. Never paste it into a ticket or chat.
- Text files up to 1 MB are scanned; binary files are skipped.

## Not in this version
- The `decision` step: third-party, source unknown here, and it needs a local Laya server (`scripts\start-laya.ps1`).
- A company-conventions extension and a decision-log workflow: not built yet.
- An approval-gate step: Spec Kit may already provide a built-in gate; check before building one.

## Relationship to `sheen-knowledge`
`bundles/sheen-knowledge` is the earlier all-in-one bundle and is unchanged. `sheen-core`
is the start of the role-based layout; once the role bundles exist, `sheen-knowledge` can be retired.

## Tests
The two new steps were exercised with a test harness that stubs the Spec Kit imports
(17 checks, all passed on Python 3.14). They have **not** been run inside a real Spec Kit install.
