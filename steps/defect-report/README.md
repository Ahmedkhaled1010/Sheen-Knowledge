# defect-report step

Writes one QC report that keeps **confirmed defects**, **risks** and **suggestions** apart.

## Usage

```yaml
steps:
  - id: report
    type: defect-report
    title: "Release 1.2"
    acceptance: "{{ steps.accept.output }}"    # acceptance-check output (optional)
    flaky: "{{ steps.flaky.output }}"          # flaky-check output (optional)
    tests: "{{ steps.build.output }}"          # build-test output (optional)
    # out: C:\QC\reports\release-1.2           # default: Documents\Sheen-QC-Reports\<title>-<UTC>
    # fail_on_confirmed_defects: false
    # fail_on_risks: false
    # write_report: true
```
Give at least one input.

## How items are classified

| Kind | When |
|---|---|
| **Confirmed defect** | a test failed in **every** `flaky-check` run, or a criterion has a complete manual fail (name and evidence) |
| **Risk** | a failure seen once and not yet reproduced; criteria that are `not_covered`, `not_run` or `manual_incomplete`; flaky tests; a missing tool; a project with no tests |
| **Suggestion** | lint or coverage not set up; unsupported projects; tests naming an unknown criterion id |

Each item names its source, the evidence it came from, and a reproduction command only when an earlier
step actually ran one. The report states that anything not in the inputs was not checked.

## Output
`report_path` (`defect-report.md`) and `json_path` (`defect-report.json`) outside the project, plus
`counts`, `items`, `sources` and the Markdown text. With both `fail_on_*` flags off (default) the step
only reports; switch them on to block a run (the report is written first).

## Limits
- Without `flaky-check`, no automated failure can be called "confirmed". That is deliberate: a single failed run is a risk until reproduced.
- It classifies by rules, not by judgment. Severity and priority are not assigned here.
- The report folder must be outside the project.

## Status
Version 0.1.0, pilot. Tested with sample inputs and a stub of Spec Kit's imports.
