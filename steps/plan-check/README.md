# plan-check step

Compares a sprint commitment with capacity and recent velocity before the team commits. It **informs the team; it never approves a plan.**

## Usage

```yaml
steps:
  - id: plan
    type: plan-check
    items: "{{ steps.query.output }}"           # ado-query output: the items in the sprint
    capacity_points: 40                         # optional
    velocity_history: [21, 18, 25]              # optional, oldest first (or the text "21,18,25")
    sprint_goal: "Customers can reset their own password"
    # velocity_window: 3                        # average of the last N sprints
    # overcommit_factor: 1.2
    # max_points: 8
    # require_goal: true
    # allow_no_reference: false                 # true for a team's first sprint
    # fail_on: high                             # none | high | warn
```

## Flags

| Severity | Rule |
|---|---|
| high | committed points above capacity |
| high | more than 30% of items unestimated (the size of the commitment is unknown) |
| high | neither capacity nor velocity given (nothing to compare with); `allow_no_reference: true` switches this off |
| warn | committed points above average velocity x `overcommit_factor` |
| warn | unestimated items; items bigger than `max_points` |
| warn | no sprint goal |

## Output
`committed_points`, `unestimated`, `too_big`, `capacity_points`, `average_velocity`, `velocity_used`, `ratio_to_capacity`,
`ratio_to_velocity`, `flags`, `counts`, `summary`. Unestimated items are listed and not counted as 0.

## Limits
- Velocity is a planning aid for the team that produced it. Do not use it to compare teams or people.
- Points are a team's relative sizing, so a commitment can pass this check and still be unwise.
- Capacity and velocity are what you provide; the step does not look them up.

## Status
Version 0.1.0, pilot.
