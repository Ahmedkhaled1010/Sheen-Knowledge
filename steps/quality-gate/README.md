# quality-gate step

Fails a workflow when a quality rule is broken. It reads the outputs of earlier steps and
**never passes on missing evidence**.

## Usage

```yaml
steps:
  - id: gate
    type: quality-gate
    tests: "{{ steps.build.output }}"        # build-test output
    secrets: "{{ steps.secrets.output }}"    # secrets-scan output (optional)
    review: "{{ steps.review.output }}"      # code-review output (optional)
    security: "{{ steps.sec.output }}"       # security-review output (optional)
    rules:
      fail_on_test_failure: true
      fail_on_no_tests: true
      min_coverage: 70              # 0-100, or null to switch coverage off
      coverage_unknown: fail        # fail | warn
      fail_on_lint_errors: true
      fail_on_lint_not_configured: false
      fail_on_high_findings: true
    # allow_missing: false          # true = a rule with no input is not a failure
```

The values shown are the defaults. Only rules you switch on are evaluated.

## Rules

| Rule | Fails when |
|---|---|
| tests | any test fails, or a project is `failed`, `tool_missing` or (with `fail_on_no_tests`) `no_tests` |
| coverage | a project is below `min_coverage`, or has no coverage report (when `coverage_unknown: fail`) |
| lint | a project's lint check failed; `not_configured` is a warning unless `fail_on_lint_not_configured` |
| high_findings | any secret found, any `code-review` High issue, or any CRITICAL/HIGH row in the security-review results |

## Missing evidence
A rule that is switched on but has no usable input is `not_evaluated` and **counts as a failure**
(set `allow_missing: true` to allow it). Examples: no `build-test` output, `lint` not requested in
`build-test`, a `code-review` run without an OCR summary, or an unreadable security-review result.

## Output

`passed`, `results` (one entry per rule: `rule`, `status`, `detail`), `failed_rules`, `warnings`,
`rules` (the effective rules). Rule status is `passed`, `failed`, `warning`, `not_evaluated` or `skipped`.

## Limits
- Every secret counts as High. A pattern match can be a false positive; review before rotating.
- Security-review severities come from `combined-results.json` in that step's output folder
  (`priority` rows). Its fixtures or noisy scans will count, so scan the right folder.
- The default `min_coverage` of 70 is a starting point, not a Sheen decision. Set your own.

## Status
Version 0.1.0, pilot. Tested with stubbed inputs; not yet run in a real workflow with real build output.
