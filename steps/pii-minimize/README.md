# pii-minimize step

Writes a **minimized copy** of a CSV. The original is never changed, and an existing output file is never overwritten.

## Usage

```yaml
steps:
  - id: minimize
    type: pii-minimize
    input: analysis/data.csv
    out: C:\Analysis\minimized\data.csv         # a NEW file, OUTSIDE the project
    drop: [full_name, address]                  # columns removed
    hash: [customer_email]                      # columns replaced by a salted token
    salt_env: SHEEN_HASH_SALT                   # name of an environment variable (8+ characters)
    # drop_detected: true                       # also drop columns flagged by a pii-scan output
    # scan: "{{ steps.pii.output }}"
    # delimiter: ","
```
Give `drop`, `hash` or `drop_detected`; with none of them the copy would not be minimized.

## What it does
- **Drop:** the column is removed.
- **Hash:** each non-empty value becomes the first 16 hex characters of SHA-256(salt + value). Equal values get equal
  tokens, so joins and counts still work. The salt is read from the environment variable, never from the workflow file,
  and is never written to the output.
- **drop_detected:** drops the columns a `pii-scan` output flagged (pattern findings in a column, and sensitive column names).

## Rules
- Output must be outside the project, so minimized data is not committed by accident, and must not exist yet.
- Unknown columns, dropping every column, or dropping and hashing the same column are errors.
- A missing or short salt is an error.

## Limits
- **Hashing is pseudonymization, not anonymization.** Anyone with the salt, or who can guess the values, can re-identify them.
  Other columns can identify a person in combination (age, postcode, job). Re-run `pii-scan` on the copy and review it.
- Keep the salt secret and keep the copy away from the original.
- It works on one CSV at a time and does not touch free-text columns beyond dropping them.

## Status
Version 0.1.0, pilot. Tested with sample CSV files and a stub of Spec Kit's imports.
