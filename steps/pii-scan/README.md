# pii-scan step

Report-only scan for personal data. It reports **file, column or line, and type** and never the value.

## Usage

```yaml
steps:
  - id: pii
    type: pii-scan
    include: ["analysis/*.csv", "docs/**/*.md"]   # globs relative to target (default: **/*.csv)
    # fail_on_findings: true        # fail when a pattern matches
    # fail_on_column_hints: false   # also fail on sensitive column names
    # delimiter: ","
    # target: "."
```

## What it looks for

| Type | How |
|---|---|
| `email` | address pattern |
| `phone` | international numbers (`+` or `00` prefix) |
| `payment-card` | 13-19 digits that pass the Luhn check |
| `iban` | IBAN pattern that passes the mod-97 check |
| `emirates-id` | `784-YYYY-NNNNNNN-C` |
| `us-ssn` | `NNN-NN-NNNN` |
| `ipv4` | IPv4 address |
| column hints | header names such as name, email, phone, address, birth, salary, passport, iban, card, gender |

CSV and TSV files are scanned cell by cell. `.txt .md .json .log .yml .yaml .xml .sql` are scanned line by line.
Other file types are listed under `skipped`. Files over 50 MB are skipped and listed.

## Output
`findings` (`file`, `where`, `type`, `count`, `first_rows_or_lines`), `total`, `by_type`, `column_hints`,
`skipped`, `files_scanned`. If nothing matched the globs the step fails: nothing was scanned.

## Limits
- A pattern scan. It misses free-text names and addresses, and national ids it has no pattern for.
- It can flag harmless numbers. Review before acting.
- A clean result does **not** mean the data holds no personal data.
- If it finds something, do not paste the value anywhere; use `pii-minimize` to make a safer copy.

## Status
Version 0.1.0, pilot. Tested with fake personal data built at run time; the tests check that no value appears in any output.
