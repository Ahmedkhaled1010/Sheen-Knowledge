# acceptance-check step

Maps acceptance criteria to test results and manual evidence, and reports a status for every
criterion. **Nothing is assumed to pass.**

## Criteria file
One criterion per line with a unique id (see `docs/qc/acceptance-criteria-template.md`):

```
- AC-1: User can log in with valid credentials
## AC-3 Account locks after 5 failures
```
Bullets, headings, numbered items and `[ ]` boxes are accepted. The id pattern defaults to `AC-\d+`.

## How a criterion is covered
- **Tests:** a test covers a criterion when the id appears in its class name or name, as a whole
  token (`AC-1_valid_login` matches AC-1; it does not match AC-10). Results are read from JUnit XML
  and TRX files.
- **Manual:** a JSON file keyed by criterion id (`docs/qc/manual-results-template.json`). A manual
  result counts only with `result` (`pass` or `fail`), `by` and `evidence`; otherwise it is `manual_incomplete`.

## Status per criterion

| Status | Meaning |
|---|---|
| `verified` | at least one mapped test passed (or a complete manual pass) and nothing failed |
| `failed` | a mapped test failed, or a complete manual fail |
| `not_run` | every mapped test was skipped |
| `not_covered` | no test and no manual record maps to it |
| `manual_incomplete` | a manual record exists but lacks `by`, `evidence` or a valid `result` |

## Usage

```yaml
steps:
  - id: accept
    type: acceptance-check
    criteria: docs/acceptance-criteria.md
    results: ["**/TEST-*.xml", "**/*.trx"]
    # manual: docs/manual-results.json
    # id_pattern: 'AC-\d+'          # no capture groups needed
    # fail_on_failed: true
    # fail_on_uncovered: true       # not_covered, not_run, manual_incomplete
    # target: "."
```

## Output
`criteria` (per criterion: `id`, `text`, `status`, mapped `tests`, `manual`), `counts`, `total`,
`all_verified`, `unknown_ids` (tests that name an id missing from the criteria file), `result_files`,
`tests_read`, `matrix_md` (a Markdown table). The step fails when a failing status is switched on
and found.

## Limits
- Mapping is by name. A badly named test is not counted, which is why uncovered criteria fail by default.
- A passing test named after a criterion proves only that the test passed, not that the test is good.
- Skips `node_modules`, `bin`, `obj`, `target`, `dist` and similar folders when searching for results.

## Status
Version 0.1.0, pilot. Tested with sample criteria and result files and a stub of Spec Kit's imports.
