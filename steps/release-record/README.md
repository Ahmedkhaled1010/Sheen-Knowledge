# release-record step

Keeps one JSON record per release and answers: "did every stage pass for the code we are about to release?"
Runbook: [docs/release/idea-to-release.md](../../docs/release/idea-to-release.md).

## Actions

| `action` | What it does |
|---|---|
| `init` | Creates `releases/<version>/record.json` with the required stages. **Never overwrites.** |
| `record` | Appends the result of one stage (`passed`, or `skipped` with a reason of at least 10 characters). Hashes evidence files. **Failures are not recorded.** |
| `check` | Verifies the record and **fails** unless the release is ready. |
| `show` | Summarizes the record. Read only; never fails because a stage is missing. |

## Usage

```yaml
steps:
  - id: record
    type: release-record
    action: record
    version: "1.4.0"
    stage: build
    summary: "pr-gate passed"
    # evidence: ["releases/1.4.0/evidence/results.xml", "C:/QC/notes.md"]   # files; must exist; hashed
    # status: passed                          # or skipped (with a summary that says why)
    # record: releases/1.4.0/record.json      # default; must be inside the project
    # stages: "~define,build,verify,secure,~package"   # init only; list or text; ~ = not tied to the code
    # ignore_paths: [docs]                    # check: changes here do not count as code changes
    # allow_skipped: false                    # check: a skipped stage normally fails
    # allow_no_git: false                     # check: a code-tied stage normally needs git
```

Default stages: `define`, `build`, `verify`, `secure`, `package` (`build`, `verify`, `secure` are tied to the code). `approval` can always be recorded.

## What `check` verifies
1. **Hash chain:** each entry holds the hash of the previous one; an edited, removed or reordered entry is reported.
2. **Stages:** every required stage has a latest entry that passed.
3. **Evidence:** files still exist and match their recorded SHA-256.
4. **Code-tied stages:** recorded on a clean tree, on a commit that is in this repository, with **no code change since** (files outside `releases/<version>/`, `.specify/workflows/runs` and `ignore_paths`; uncommitted and untracked files count).

Output: `ready`, `chain_ok`, `chain_issues`, `stages` (per stage: `status` `ok` / `missing` / `skipped` / `problem`, `issues`, `commit`, `by`, `summary`), `head`, `approved`, `summary`.

## Limits
- **Tamper-evident, not tamper-proof, and not a signature.** Someone who rewrites the whole file can recompute the hashes. Use git history and review for real assurance.
- `by` is the git user name of whoever ran the step.
- Without git, code-tied stages cannot be tied to the code and fail unless `allow_no_git` is set.
- Evidence is hashed as files; a directory is not hashed (record its manifest file instead). Evidence over 200 MB is refused.
- A stage entry says a run passed. It does not say the checks were enough.

## Status
Version 0.1.0, pilot. Tested against real git repositories (65 checks) and in real Spec Kit runs.
