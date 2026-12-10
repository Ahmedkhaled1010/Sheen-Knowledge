# sheen-qc

QC bundle: verify acceptance criteria, keep evidence, find flaky tests, report defects honestly, and sign off a release.
Includes `sheen-core`. Version 0.1.0, pilot.

## What it contains

| Type | Item | What it does |
|---|---|---|
| Step | [`acceptance-check`](../../steps/acceptance-check/README.md) | Criteria to tests and manual evidence; nothing assumed to pass |
| Step | [`evidence-collect`](../../steps/evidence-collect/README.md) | Result files into a dated folder with a hash manifest |
| Step | [`flaky-check`](../../steps/flaky-check/README.md) | Runs tests repeatedly; flags unstable tests and reproduced failures |
| Step | [`defect-report`](../../steps/defect-report/README.md) | Confirmed defects, risks and suggestions, kept apart |
| Workflow | [`acceptance-verification`](../../workflows/acceptance-verification/README.md) | Fails unless every criterion is verified |
| Workflow | [`regression-run`](../../workflows/regression-run/README.md) | Build, test, evidence, report |
| Workflow | [`release-signoff`](../../workflows/release-signoff/README.md) | All checks, then a human approval |
| Templates | `docs/qc/` | Acceptance criteria, manual results, test case, test plan |

The regression and sign-off workflows reuse `detect-stack`, `build-test` and `quality-gate` from `sheen-dev`.

## How QC principles map to the tools
- Assess against stated acceptance criteria: `acceptance-check`.
- Separate confirmed defects from risks and suggestions: `defect-report`.
- Reproducible evidence: `evidence-collect`, reproduction commands, `flaky-check`.
- Never suppress failures or report unrun tests as passed: `not_covered`, `not_run`, `no_tests`, `tool_missing` all fail by default.

## Setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\setup-dev.ps1      # toolchains, if you run builds and tests
```

## Known limits
- Not run on real projects yet. Steps were tested with sample files; `flaky-check` with a real command.
- A test planning workflow is not built; use the templates in `docs/qc/`.
- Criteria are matched to tests by name (`AC-1` in the test name). Teams must follow the convention.
- `provides.bundles` resolves through a bundle catalog that does not exist yet; use the `--dev` installs until then.
