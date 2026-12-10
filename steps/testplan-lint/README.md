# testplan-lint step

Checks a **structured test plan** and proves **traceability**: every acceptance criterion is covered by at least one test case, and every test case points at a real criterion.
Template: [docs/qc/structured-test-plan-template.md](../../docs/qc/structured-test-plan-template.md).

## Usage

```yaml
steps:
  - id: lint
    type: testplan-lint
    plan: docs/qc/test-plan.md
    criteria: docs/acceptance-criteria.md          # strongly recommended: enables the traceability check
    # required_sections: [Scope, Out of scope, Approach, Entry criteria, Exit criteria, Test data and environments, Risks]   # default
    # min_words: 8
    # fail_on: high                                # none | high | warn
    # id_pattern: 'AC-\d+'
```

## Test case format
```
### TC-1: Login with valid credentials
Covers: AC-1, AC-2
Type: automated            (must say automated or manual)
Priority: P1               (P1 highest to P4)
Risk: R-1                  (optional)
Preconditions: A registered user exists
Steps:
1. Open the login page
2. Enter valid credentials
Expected: The dashboard opens within 2 seconds and shows the user's name
```
Risks go in a **Risks** section: `- R-1: Login is slow under load | level: high | mitigation: TC-1, TC-2`.

## Findings

| Severity | Rule |
|---|---|
| high | leftover `<placeholders>` from the template; a required section is missing or empty; no test cases; a case with no `Covers`, no `Expected`, no title, or a duplicate id; a manual case with no `Steps`; **an acceptance criterion covered by no case**; a high risk with no mitigation that names an existing case |
| warn | exit criteria with no measurable condition; a case covering an unknown criterion; a vague `Expected` (works, correctly, properly ... with no number); no type or priority; a risk with no level; a mitigation or `Risk:` naming something that does not exist; no criteria file given (traceability not checked) |
| info | no negative or error case; a case with more than 15 steps |

## Output
`findings`, `cases`, `matrix` (criterion to case ids), `uncovered`, `risks`, `stats` (cases, automated, manual, P1, criteria covered, risks), `counts`, `sections`, `summary`.
Without a criteria file the step says plainly that traceability was **not** checked.

## Limits
- It checks completeness and links. It does not tell whether the plan would find the bugs, whether the criteria are right, or whether the priorities make sense.
- The "negative case" and "vague expected result" checks are English wording heuristics.
- Leftover `<placeholders>` from the template are a high finding, so an unfilled plan cannot pass.

## Status
Version 0.1.0, pilot. Tested with sample plans (61 checks together with `testplan-status`).
