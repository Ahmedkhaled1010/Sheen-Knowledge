# blocked-work step

Lists blocked work items, how long they have been blocked, and blocked items nobody owns.

## Usage

```yaml
steps:
  - id: blocked
    type: blocked-work
    items: "{{ steps.query.output }}"
    # blocked_tags: [blocked]                   # default
    # blocked_states: [Blocked]                 # default
    # max_days: 2                               # older than this is "over the limit"
    # fail_on_over_limit: false
    # fail_on_unowned: false
    # fail_on_any: false
```

## What counts as blocked
An item with a blocked **tag** (default `blocked`, case-insensitive) or in a blocked **state** (default `Blocked`).

## Age
Age needs dates, which `ado-query` does not fetch by default. Add them with `field_map` (the `daily-scrum` workflow does):

```yaml
field_map:
  state_changed: Microsoft.VSTS.Common.StateChangeDate
  changed: System.ChangedDate
```
- State-blocked: days since `state_changed`. Tag-blocked: days since `changed` (the last change of any kind, so it can be **shorter** than the real time blocked).
- With no usable date the age is `None`, the basis is `unknown`, and the item is **never** counted as over the limit. It is listed under `age_unknown`.
- The date field names are standard but **not verified** for your organization.

## Output
`blocked` (oldest first: `id`, `title`, `state`, `assigned_to`, `unowned`, `blocked_by`, `age_days`, `age_basis`, `over_limit`, `url`), `count`,
`over_limit`, `unowned`, `age_unknown`, `summary`.

## Limits
It finds what is marked blocked. A blocker nobody has tagged will not appear. Moving a blocker onto an owner is a conversation, not a tool.

## Status
Version 0.1.0, pilot.
