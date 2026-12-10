# Test plan: <release or feature>

The `test-planning` workflow checks this structure and proves that every acceptance criterion is covered by at least one test case.
Replace everything in angle brackets. Keep the headings and the `Covers:` / `Expected:` lines: the checks read them.

## Scope
<What is being tested: features, components, platforms, versions. Be specific enough that someone could tell whether a change is in or out.>

## Out of scope
<What is NOT tested, and why. An honest list is better than an implied "everything else is fine".>

## Approach
<How testing will be done: levels (unit, integration, end to end), automation versus manual, tools, who does what.>

## Entry criteria
<What must be true before testing starts: build available, environment ready, test data loaded, criteria agreed.>

## Exit criteria
<When testing is done, in measurable terms. For example: all P1 cases pass, at least 95% of all cases pass, no open critical or high defects, every acceptance criterion verified.>

## Test data and environments
<Environments (names, versions), test accounts, data sets. Do not put real personal data or secrets here.>

## Risks
Give each risk a level and name the test cases that mitigate it. A high risk must name at least one existing case.

- R-1: <What could go wrong> | level: high | mitigation: TC-1, TC-3
- R-2: <What could go wrong> | level: medium | mitigation: TC-2

## Test cases

### TC-1: <Short title in the user's words>
Covers: AC-1
Type: automated
Priority: P1
Risk: R-1
Preconditions: <State needed before the test>
Steps:
1. <Action>
2. <Action>
Expected: <What a tester can observe, with a number or exact text where possible>

### TC-2: <A negative case: invalid input, rejected, denied>
Covers: AC-1
Type: automated
Priority: P2
Risk: R-2
Expected: <The error shown, within a number and unit>

### TC-3: <A manual case>
Covers: AC-2
Type: manual
Priority: P1
Steps:
1. <Action>
2. <Action>
Expected: <Observable result>

## Naming tests so results can be matched
Put the case id in the name of the automated test (for example `TC-1_login_with_valid_credentials`) and in the manual results file
(`docs/qc/manual-results-template.json`, keyed `TC-3`). `testplan-status` matches results to cases by that id.
