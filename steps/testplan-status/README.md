# testplan-status step

Compares a test plan with **real results** and answers: which planned cases passed, failed or did not run, and are the exit rules met?

## Usage

```yaml
steps:
  - id: status
    type: testplan-status
    plan: docs/qc/test-plan.md
    results: ["**/TEST-*.xml", "**/*.trx"]         # JUnit XML and TRX files
    # manual: docs/qc/manual-results.json          # keyed by case id
    # require_pass_priorities: [P1]                # every case of these priorities must pass (default P1)
    # min_pass_percent: 100                        # share of ALL planned cases that passed (default 100)
    # max_failed: 0
    # fail_if_not_ready: true
```

## Matching
A planned case matches results when its id (`TC-12`) appears as a **whole token** in a test's class name or name (`TC-1` does not match `TC-10`).
Manual cases use a JSON file keyed by case id:

```json
{"TC-3": {"result": "pass", "by": "Sam", "date": "2026-12-01", "evidence": "shots/tc3.png"}}
```
`result` is `pass`, `fail` or `blocked`. A manual result needs `by` and `evidence` to count.

## Case status

| Status | Meaning |
|---|---|
| `passed` | a mapped test passed (or a complete manual pass) and nothing failed |
| `failed` | a mapped test failed, or a complete manual fail |
| `blocked` | a complete manual record says blocked |
| `manual_incomplete` | a manual record exists but lacks `by`, `evidence` or a valid `result` |
| `not_run` | no result, or only skipped tests |

**A planned case with no result is never counted as passed.**

## Exit rules
`ready_to_exit` is true only if all P1 cases (or the priorities you list) passed, no more than `max_failed` cases failed, and at least `min_pass_percent` of **all** planned cases passed.
These rules come from this step's settings, so keep them equal to the plan's *Exit criteria* section.

## Output
`cases`, `counts`, `by_priority`, `unplanned_ids` (results naming a case that is not in the plan), `ready_to_exit`, `reasons`, `pass_percent`, `summary`.

## Limits
- It reads results; it does not run tests. Run them first so fresh result files exist.
- Matching is by name, so a badly named test is not counted (which is why unmatched cases show as not run).
- A passing test named after a case shows the test passed, not that the test is a good one.

## Status
Version 0.1.0, pilot.
