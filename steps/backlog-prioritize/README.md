# backlog-prioritize step

Ranks backlog items with a **transparent score**. Items missing an input are listed as `unscored`; nothing is guessed.

## Methods

| `method` | Score |
|---|---|
| `wsjf` (default) | (business value + time criticality + risk reduction) / points |
| `value_per_effort` | business value / points |

Inputs per item: `points` (or `effort`), `business_value` (or `value`), `time_criticality`, `risk_reduction`.

## Usage

```yaml
steps:
  - id: prioritize
    type: backlog-prioritize
    items: "{{ steps.query.output }}"       # ado-query output, or story-lint output (stories)
    method: value_per_effort
    # allow_missing_components: false       # true treats a missing time_criticality / risk_reduction as 0, and says so
    # fail_if_unscored: false
```

## Output
`ranked` (`rank`, `id`, `title`, `score`, `inputs`, `assumed_zero`), `unscored` (with `missing`), `formula`, `assumptions`, `markdown` (a table).
Ties are ranked by id, so the order is repeatable. The step fails only if nothing at all could be scored (or `fail_if_unscored`).

## Limits
- The score ranks the numbers you give it. It does not know your strategy, dependencies or deadlines. A person decides the order.
- `ado-query` does not fetch risk reduction by default, so `wsjf` will list items as unscored unless you add that field with `field_map` or use `allow_missing_components`.
- Points of 0 or below are unscored.

## Status
Version 0.1.0, pilot.
