# sheen-qc

QC bundle: plan tests with proven traceability, track the plan against real results, verify acceptance criteria, keep evidence, find flaky tests, report defects honestly, and sign off a release.
Includes `sheen-core`. Version 0.2.0, pilot.

## What it contains

| Type | Item | What it does |
|---|---|---|
| Step | [`testplan-lint`](../../steps/testplan-lint/README.md) | Checks a structured test plan and proves every acceptance criterion is covered by a test case |
| Step | [`testplan-status`](../../steps/testplan-status/README.md) | Planned cases against real results and manual records; never counts a case with no result as passed |
| Step | [`acceptance-check`](../../steps/acceptance-check/README.md) | Criteria to tests and manual evidence; nothing assumed to pass |
| Step | [`evidence-collect`](../../steps/evidence-collect/README.md) | Result files into a dated folder with a hash manifest |
| Step | [`flaky-check`](../../steps/flaky-check/README.md) | Runs tests repeatedly; flags unstable tests and reproduced failures |
| Step | [`defect-report`](../../steps/defect-report/README.md) | Confirmed defects, risks and suggestions, kept apart |
| Workflow | [`test-planning`](../../workflows/test-planning/README.md) | Lints the plan against the acceptance criteria, then a person approves it |
| Workflow | [`test-execution-status`](../../workflows/test-execution-status/README.md) | Plan versus results, with exit rules |
| Workflow | [`acceptance-verification`](../../workflows/acceptance-verification/README.md) | Fails unless every criterion is verified |
| Workflow | [`regression-run`](../../workflows/regression-run/README.md) | Build, test, evidence, report |
| Workflow | [`release-signoff`](../../workflows/release-signoff/README.md) | All checks, then a human approval |
| Templates | `docs/qc/` | Acceptance criteria, manual results, test case, test plan, **structured test plan** (`structured-test-plan-template.md`) |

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
- Not run on real projects yet. Steps were tested with sample files; `flaky-check` with a real command. The planning steps were tested with sample plans in real Spec Kit runs.
- The test plan checks cover completeness and links, not whether the plan would find the bugs. Exit rules in `testplan-status` must be kept equal to the plan's exit criteria by hand.
- Criteria are matched to tests by name (`AC-1` in the test name). Teams must follow the convention.
- `provides.bundles` resolves through a bundle catalog that does not exist yet; use the `--dev` installs until then.
