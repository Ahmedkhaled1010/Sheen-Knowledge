# release-approve workflow

The last step of the [release train](../../docs/release/idea-to-release.md): check the record, then ask a person.

## What it does
1. **check** (`release-record`): **fails** unless the hash chain is intact, every stage passed, evidence still matches, and no code changed after the code-tied stages.
2. **approve** (built-in human gate): shows the record and a summary ("3 of 3 stages ok") and asks "Approve the release?". Reject, or no answer, aborts.
3. **record** (`release-record`): writes the `approval` entry (who ran it, when, on which commit).

## Run
In an interactive terminal, after committing the updated record:

```powershell
specify workflow run workflows\release-approve\workflow.yml --input version=1.4.0
```

## Limits
- With closed or piped input the gate aborts as "rejected" (verified in testing), and nothing is recorded.
- An approval is a recorded choice by whoever ran the step. It is **not a signature**; use branch protection and review for real accountability.
- Approval is tied to the current commit; changing code afterwards means checking again.

## Status
Version 0.1.0, pilot. The check, the gate display and the abort were verified in real Spec Kit runs; an actual approval was not exercised.
