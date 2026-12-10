# calc-check step

Recomputes figures that a report states and compares them with the stated values.

## Usage

```yaml
steps:
  - id: calc
    type: calc-check
    checks_file: analysis/checks.json     # a JSON list, or give 'checks:' inline
    # fail_on_mismatch: true
    # target: "."
```

Each check (`docs/analysis/checks-example.json`):

```json
{"name": "Average order value", "file": "analysis/data.csv", "op": "mean", "column": "amount",
 "where": {"segment": "SMB"}, "expected": "42.15", "tolerance": 0.005}
```

`op` is `count`, `sum`, `mean`, `median`, `min`, `max` or `distinct` (`column` is required except for `count`).
`where` keeps only rows whose column equals the value.

## How a figure is compared
- By default the computed value is **rounded to the number of decimals in the stated value**: a stated `12.35`
  matches a computed `12.3456`, a stated `12.4` does not. Give the stated value as a string (`"42.10"`) to keep a trailing zero.
- `tolerance` compares with an absolute tolerance instead.

## Never "verified" by accident
- A non-numeric value in a numeric column is an **error**, not skipped. Empty and null cells are ignored and counted (`nulls_ignored`).
- An unknown column, a missing file, or no rows after filtering is an error.
- No checks at all is an error: nothing was recomputed.

## Output
Per check: `status` (`match`, `mismatch`, `error`), `computed`, `expected`, `difference`, `rows_used`, `nulls_ignored`.
Also `counts`, `all_match`. The step fails on any mismatch or error unless `fail_on_mismatch: false`.

## Limits
A match shows the stated figure equals a recomputation from this file with this filter. It does not show that the data,
the filter or the method are right, or that the figure is the one the reader needs.

## Status
Version 0.1.0, pilot. Tested with sample CSV files and a stub of Spec Kit's imports.
