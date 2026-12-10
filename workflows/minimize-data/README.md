# minimize-data workflow

Makes a safer copy of a CSV before analysis.

## What it does
1. **scan** (`pii-scan`, report only): finds personal data patterns and sensitive column names.
2. **minimize** (`pii-minimize`): writes a copy **outside the project** with every flagged column dropped.

The original is never changed and the output file must not exist yet.

## Inputs

| Input | Meaning |
|---|---|
| `data` | CSV inside the project (default `analysis/data.csv`) |
| `out` | A new file path outside the project (required) |

## After it runs
Re-run `pii-scan` on the copy and review it. Other columns can still identify a person in combination. To hash a column
instead of dropping it, use the `pii-minimize` step directly (`hash:` and `salt_env:`); hashing is pseudonymization, not anonymization.

## Run

```powershell
specify workflow run workflows\minimize-data\workflow.yml --input out=C:\Analysis\minimized\data.csv
```

## Limits
It only drops what the scan flagged. The scan is a pattern scan and can miss personal data.

## Status
Version 0.1.0, pilot.
