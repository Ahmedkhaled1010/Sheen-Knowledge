# retro-actions step

Tracks retrospective action items so they do not fade away.

## Format
One action per line (template: [docs/scrum/retro-actions-template.md](../../docs/scrum/retro-actions-template.md)):

```
- [ ] A-1: Fix the flaky build | owner: Sam | due: 2026-12-20
- [ ] A-2: Agree a review rota @priya | due: 2026-12-11
- [x] A-3: Pair on deployments | owner: Lee | due: 2026-12-03
```
`owner:` or an `@name` mention gives the owner. Dates are `YYYY-MM-DD`. A leading id (default `A-<number>`) is optional.

## Usage

```yaml
steps:
  - id: actions
    type: retro-actions
    file: docs/retro/actions.md
    # previous: docs/retro/previous.md       # last retro's file, to find actions still open
    # today: "2026-12-10"                    # default: today, UTC
    # fail_on_overdue: false
    # fail_on_unowned: false
    # fail_on_undated: false
    # fail_on_stale: false
    # require_actions: false
    # id_pattern: 'A-\d+'
```

## Statuses and output
`done`, `overdue` (open with a past due date), `due_soon` (within 3 days), `open`. Lists for `overdue`, `unowned`, `undated`,
`stale`, plus `counts`, `no_actions` and `summary`.
- **Stale** = open now and open in the previous file, matched by id or by the same wording. The team said it would act and did not.
- A due date that is not `YYYY-MM-DD` is never turned into a date: the action is listed as undated and counted under `bad_date`.
- Duplicate ids are an error.

## Limits
It reads a list. It does not know whether an action is a good one or whether doing it helped. Fewer, clearer actions beat a long list.

## Status
Version 0.1.0, pilot.
