# sheen-incident

Incident review: check a blameless post-incident report, compute the timeline metrics, scan for secrets and personal data, follow up the actions, and ask a person to accept the review.
Includes `sheen-core`. Version 0.1.0, pilot.

## What it contains

| Type | Item | What it does |
|---|---|---|
| Step | [`incident-timeline`](../../steps/incident-timeline/README.md) | Timeline order, time zones, time to detect, acknowledge, mitigate, resolve |
| Step | [`incident-lint`](../../steps/incident-lint/README.md) | Sections, quantified impact, blame language, action items |
| Workflow | [`incident-review`](../../workflows/incident-review/README.md) | secrets, personal data, timeline, lint, actions, then human acceptance |
| Workflow | [`incident-followup`](../../workflows/incident-followup/README.md) | fails on overdue or unowned actions |
| Docs | `docs/incidents/` | report template and a guide to running a blameless review |

The workflows also use `secrets-scan` (`sheen-core`), `pii-scan` (`sheen-analyst`) and `retro-actions` (`sheen-scrum-master`).

## Setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```
These steps need only Python (provided by Spec Kit). No Azure DevOps access is needed.

## Principles built in
- Blameless: wording that points at people is flagged; the guide asks "how did the system allow this?".
- No guessed times: events without a time zone produce no durations.
- Actions that will happen: every action needs an owner and a due date, and overdue ones fail the follow-up.
- Shared safely: reports are scanned for secrets and personal data before acceptance.

## Known limits
- The checks are structure and wording heuristics. They cannot judge the analysis.
- Verified with sample reports in real Spec Kit runs; not used on a real incident yet. Acceptance by an actual answer was not exercised.
- `provides.bundles` resolves through a bundle catalog that does not exist yet; use the `--dev` installs until then.
