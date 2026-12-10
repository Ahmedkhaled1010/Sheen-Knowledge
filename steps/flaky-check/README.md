# flaky-check step

Runs a test command several times and compares each test's outcome between runs.

## Usage

```yaml
steps:
  - id: flaky
    type: flaky-check
    command: [dotnet, test, "--logger", "trx"]     # a list, no shell
    results: ["**/*.trx"]                          # result files each run writes (JUnit XML or TRX)
    runs: 3                                        # 2 to 20, default 3
    # fail_on_flaky: true
    # timeout: 1800                                # seconds, per run
    # target: "."                                  # working directory
```

## Output

| Field | Meaning |
|---|---|
| `flaky` | Tests that pass in some runs and fail in others, with the outcome of each run |
| `consistent_failures` | Tests that fail in **every** run: a reproduced failure |
| `inconsistent_presence` | Tests missing from some runs |
| `stable_passing` | Tests that passed in every run |
| `runs` | Per run: exit code, tests read, failed count |

The step fails when a flaky test is found and `fail_on_flaky` is true. A reproduced failure is
reported but does not fail this step; `defect-report` turns it into a confirmed defect.

## Never "stable" without evidence
A run that writes no readable result files is an error, and result files older than the start of the
run are ignored. A timeout or an unstartable command is an error too.

## Limits
- Three runs can miss a rare flake. Use more `runs` for suspect tests.
- The command runs project code from a workflow file. Only use it on code you trust.
- Each run executes the full command, so it can be slow. Narrow the command to the suspect tests.

## Status
Version 0.1.0, pilot. Tested with a real command that alternates outcomes (no mocks) and a stub of Spec Kit's imports.
