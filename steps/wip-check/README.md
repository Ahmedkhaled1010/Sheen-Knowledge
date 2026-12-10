# wip-check step

Checks work in progress against limits and finds in-progress items with no owner.

## Usage

```yaml
steps:
  - id: wip
    type: wip-check
    items: "{{ steps.query.output }}"
    # in_progress_states: [Active, In Progress, Committed, Doing]    # default
    # wip_per_person: 3                                              # default
    # wip_total: 12                                                  # default: no team limit
    # fail_on_over_limit: false
    # fail_on_unowned: false
```

## Output
`in_progress`, `people_with_wip`, `over_person_limit` (only people over the limit, with their item ids), `over_team_limit`,
`unowned_in_progress`, `max_per_person`, `limits`, `summary`.

## Rules
- Only items in an `in_progress_states` state count (case-insensitive). Check your process's state names.
- People within the limit are not listed and nobody is ranked.
- Items with no owner that are in progress are listed.

## Limits
A signal for the team to discuss (too much started, too little finished), **not a score for individuals**. Large items and small items count the same.
The limits are starting points; use what your team agreed (see `docs/scrum/working-agreements-template.md`).

## Status
Version 0.1.0, pilot.
