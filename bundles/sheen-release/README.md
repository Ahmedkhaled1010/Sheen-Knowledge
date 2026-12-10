# sheen-release

The idea-to-release train: product owner, developers, QC and a release owner each run their stage when their work is done,
and a tamper-evident record decides whether the release can be approved. Includes `sheen-core`, `sheen-dev`, `sheen-qc` and `sheen-product-owner`.
Version 0.1.0, pilot. Runbook: [docs/release/idea-to-release.md](../../docs/release/idea-to-release.md).

## What it contains

| Type | Item | What it does |
|---|---|---|
| Step | [`release-record`](../../steps/release-record/README.md) | `init`, `record`, `check`, `show` for `releases/<version>/record.json` |
| Workflow | [`release-init`](../../workflows/release-init/README.md) | start the record |
| Workflow | [`release-stage-define`](../../workflows/release-stage-define/README.md) | product owner: stories are complete |
| Workflow | [`release-stage-build`](../../workflows/release-stage-build/README.md) | developers: `pr-gate` passes |
| Workflow | [`release-stage-verify`](../../workflows/release-stage-verify/README.md) | QC: regression run and acceptance criteria |
| Workflow | [`release-stage-secure`](../../workflows/release-stage-secure/README.md) | secrets scan |
| Workflow | [`release-stage-package`](../../workflows/release-stage-package/README.md) | product owner: release notes |
| Workflow | [`release-approve`](../../workflows/release-approve/README.md) | check the record, then a person approves |
| Workflow | [`release-status`](../../workflows/release-status/README.md) | where the release stands |

## Why a record, not one big workflow
A release spans days and roles. Each stage records only when it passes, and the final check refuses to release if any stage is missing,
the record was edited, evidence changed, or code changed after a code-tied stage ran. Re-running a stage after a change makes it current again.

## Setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\setup-dev.ps1
```
The stage workflows call workflows from `sheen-dev` (`pr-gate`), `sheen-qc` (`regression-run`, `acceptance-verification`) and `sheen-core` (`secrets-scan`), so install those too.
The product-owner stages need your own Azure DevOps token ([docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md)).

## Known limits
- **Tamper-evident, not tamper-proof, and not a signature.** Use git history, branch protection and review for real assurance.
- Failures are not recorded; the record shows what passed.
- Verified in real Spec Kit runs against a real git repository (init, a workflow-call stage, record, check, drift, tamper, the approval gate). The build, verify, define and package stages were **not** run end to end on real projects or a real Azure DevOps organization.
- An actual approval (answering the gate) was not exercised.
- `provides.bundles` resolves through a bundle catalog that does not exist yet; use the `--dev` installs until then.
