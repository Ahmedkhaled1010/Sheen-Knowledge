# data-profile step

Profiles a CSV file and lists data-quality issues. Standard library only.

## Usage

```yaml
steps:
  - id: profile
    type: data-profile
    file: analysis/data.csv
    # delimiter: ","          # single character
    # fail_on: none           # none | high | warn
    # include_values: false   # true adds the 5 most common values for non-personal columns
    # max_rows: 2000000
    # target: "."
```

## What it reports
Per column: `type` (`int`, `float`, `date`, `bool`, `string`, `mixed`, `empty`), `nulls`, `null_rate`, `distinct`,
`leading_trailing_space`, and for numbers `min`, `max`, `mean`, `median`, `outliers_iqr`; for dates `min` and `max`.
Overall: `rows`, `duplicate_rows`, `issues`, `issue_counts`, `truncated`.

| Severity | Examples |
|---|---|
| `high` | empty file, no data rows, rows with the wrong number of fields, duplicate column names, more than 50% null in a column |
| `warn` | 20-50% null, mixed types, leading or trailing spaces, duplicate rows, an `*_id` column whose values repeat, truncated profile |
| `info` | constant column, many outliers (IQR rule) |

Null means empty, `null`, `none`, `nan`, `n/a`, `na`, `-` or `#N/A`.

## Privacy
The output is aggregates only. Example values are off by default, and never included for columns whose
name looks personal (name, email, phone, address, birth, salary ...). Min and max are still shown for numbers and dates.

## Limits
- It cannot tell whether values are correct, only whether they look consistent.
- Types are inferred from the text. A column of ids that look like numbers is `int`.
- Outliers use a simple IQR rule and are information, not errors.
- Files over 500 MB are refused; profile a sample.

## Status
Version 0.1.0, pilot. Tested with sample CSV files and a stub of Spec Kit's imports.
