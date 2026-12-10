# Idea to release: the release train

A release takes days or weeks and several roles, so it cannot be one workflow run. Instead each stage runs when its work is done,
and records its result in one file per release: `releases/<version>/record.json`. A final check refuses to release unless every
stage passed **for the code you are about to ship**.

## The journey

| # | Stage | Role | Workflow | What it proves | Tied to the code? |
|---|---|---|---|---|---|
| 0 | start | release owner | `release-init` | creates the record | n/a |
| 1 | `define` | product owner | `release-stage-define` | every story tagged `release-<version>` has a title and acceptance criteria | no |
| 2 | `build` | developers | `release-stage-build` | `pr-gate` passes: build, test, lint, secrets, quality gate | **yes** |
| 3 | `verify` | QC | `release-stage-verify` | regression run passes and every acceptance criterion is verified | **yes** |
| 4 | `secure` | anyone | `release-stage-secure` | the secrets scan finds nothing | **yes** |
| 5 | `package` | product owner | `release-stage-package` | release notes written (and hashed) | no |
| 6 | approval | release owner | `release-approve` | check passes, a person approves | **yes** |
| - | status | anyone | `release-status` | what is done, missing or stale | n/a |

"Tied to the code" means the result is only valid for the commit it ran on. If code changes afterwards, that stage must run again.

## Run it

```powershell
# 0. once per release, then commit the record
specify workflow run workflows\release-init\workflow.yml --input version=1.4.0
git add releases; git commit -m "Start release 1.4.0 record"

# 1. product owner (needs AZURE_DEVOPS_PAT, see docs/product/ado-token-setup.md)
specify workflow run workflows\release-stage-define\workflow.yml --input version=1.4.0 --input organization=my-org --input project="My Project"

# 2-4. on the commit you intend to ship (commit first, see the rules below)
specify workflow run workflows\release-stage-build\workflow.yml  --input version=1.4.0
specify workflow run workflows\release-stage-verify\workflow.yml --input version=1.4.0
specify workflow run workflows\release-stage-secure\workflow.yml --input version=1.4.0

# 5. product owner
specify workflow run workflows\release-stage-package\workflow.yml --input version=1.4.0 --input organization=my-org --input project="My Project"

# commit the updated record, then check and approve (interactive terminal)
git add releases; git commit -m "Record release 1.4.0 stages"
specify workflow run workflows\release-approve\workflow.yml --input version=1.4.0
```
Check progress any time: `specify workflow run workflows\release-status\workflow.yml --input version=1.4.0`.

## Rules that make the record trustworthy
1. **Only passes are recorded.** If a stage workflow fails, nothing is written; the stage just stays missing. Fix the problem and run it again.
2. **Commit before a code-tied stage.** If code has uncommitted changes when the stage is recorded, the entry cannot be tied to a commit and the check rejects it.
3. **Code changes invalidate code-tied stages.** After a code commit, run `build`, `verify` and `secure` again; the latest entry for each stage wins.
   Commits that only touch `releases/<version>/` do not count, and neither does Spec Kit's own run state (`.specify/workflows/runs`).
   Other paths that should not count (for example `docs`) can be listed in `ignore_paths` on the check.
4. **Keep evidence in the release folder or outside the project.** An evidence file left untracked elsewhere in the project counts as an uncommitted code change.
5. **Commit the record.** It is the audit trail; its git history shows who recorded what and when.
6. **Item tagging.** The product-owner stages select items tagged `release-<version>` (for example `release-1.4.0`). Use the same tag everywhere.

## What the final check verifies
- the hash chain is intact (an edited, removed or reordered entry is detected);
- every required stage has a latest entry that passed (a skipped stage fails unless skipping is allowed);
- evidence files still match the hashes recorded;
- for each code-tied stage: it was recorded on a clean tree, its commit is in this repository, and no code changed since.

## What this is not
- **Not a signature.** The hash chain detects accidents and casual edits. Someone who can rewrite the whole file can recompute the hashes; rely on git history, branch protection and review for real assurance.
- **Not a judgment.** Passing stages means the checks passed, not that the release is a good idea. The approval is a recorded choice by the person who ran the step.
- **Not proof of what you did not check.** A pattern scan that finds nothing does not prove there are no secrets; story lint does not prove the stories are right.
- Failures are not recorded, so the record shows what passed, not everything that was tried.

## Customizing
- Different stages: `release-init --input stages="build,verify,~package"` (a leading `~` means not tied to the code). Stage workflows only record stages that exist in the record.
- A team without Azure DevOps can drop `define` and `package` from `stages` and skip those workflows.
- To add a stage, write a workflow that ends with a `release-record` step (`action: record`, `stage: <name>`) and add the name to `stages`.
