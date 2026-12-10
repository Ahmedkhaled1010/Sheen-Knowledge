# sprint-report step

Summarizes a sprint from its work items. Use it to prepare the sprint review.

## Usage

```yaml
steps:
  - id: report
    type: sprint-report
    items: "{{ steps.query.output }}"          # ado-query output for the sprint's items
    name: "Sprint 12"
    # start: "2026-12-01"
    # end: "2026-12-14"
    # done_states: [Done, Closed]              # default; use your process's done states
    # min_completion: 70                       # fail if fewer than 70% of points are done
    # write_report: true                       # writes SPRINT-REPORT-<name>.md outside the project
    # out: C:\Scrum\reports\sprint-12
```

## Output
`items`, `items_done`, `points_total`, `points_done`, `completion_items`, `completion_points`, `by_state`
(items and points), `by_type`, `not_done` (carry-over candidates), `unestimated`, `unassigned_not_done`,
`markdown`, `path`.

## Rules
- Points are summed only where estimated. Unestimated items are listed, **never counted as 0**.
- A state counts as done only if it is in `done_states` (case-insensitive). Check the names in your process.
- It refuses an empty sprint (nothing to report), and `min_completion` fails when completion cannot be computed.
- Report files are written outside the project and never overwritten.

## Limits
- **State at query time, not history.** It cannot show a burndown, scope added mid-sprint, or when items changed state. Use `snapshot-backlog` at the start of the sprint and `scope-change` to see scope changes.
- It reports totals by state and type. It deliberately does **not** rank or score people; do not use sprint numbers to judge individuals.
- Which items belong to the sprint is decided by your WIQL query.

## Status
Version 0.1.0, pilot.
