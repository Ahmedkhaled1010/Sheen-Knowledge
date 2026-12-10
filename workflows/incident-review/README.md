# incident-review workflow

Checks a post-incident report end to end, then asks a person to accept it.

## What it does (in order; it stops at the first step that fails)
1. **secrets** (`secrets-scan`): no secrets in the incident folder (a report is shared widely).
2. **pii** (`pii-scan`): no personal data patterns in the report (emails, phone numbers, card numbers ...). Values are never shown.
3. **timeline** (`incident-timeline`): every event has a time zone; durations are computed (time to detect, mitigate, resolve).
4. **lint** (`incident-lint`): required sections, quantified impact, action items. Blame language is a warning.
5. **actions** (`retro-actions`): every action item has an **owner and a due date**.
6. **accept** (built-in human gate): shows the metrics and the action summary and asks "Accept this incident review?". Reject, or no answer, aborts.

## Inputs
`report` (default `docs/incidents/report.md`), `folder` (default `docs/incidents`, scanned for secrets; run from the project root).

## Run

```powershell
specify workflow run workflows\incident-review\workflow.yml --input report=docs/incidents/2026-12-01-checkout.md
```
Run it in an interactive terminal; with closed input the gate aborts as "rejected". Guide: [docs/incidents/blameless-guide.md](../../docs/incidents/blameless-guide.md).

## Limits
- The checks cover structure and wording. A person has to judge the analysis.
- Blame language only warns; read the warnings.
- Acceptance is a recorded choice in the terminal, not a signature.
- Tested in real Spec Kit runs with sample reports (good report, secret, personal data, missing time zone, missing section, unowned or undated action, unfilled template). Acceptance by an actual answer was not exercised.

## Status
Version 0.1.0, pilot.
