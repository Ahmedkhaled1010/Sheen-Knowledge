# Running a blameless incident review

## Principles
- **Learn how the system allowed it.** People act reasonably with the information and tools they had. If a person could make the mistake, the system made it easy.
- **No names as causes.** Write "the deploy tool had no confirmation step", not "Dave deployed the wrong build".
- **Several causes, not one.** Ask what else had to be true: missing alert, untested change, unclear runbook, risky default.
- **Actions that change the system.** "Be more careful" is not an action. A checklist, an alert, a guard rail, a test is.
- **Share it.** The point is that other teams learn too, so write it so they can.

## Before the meeting
1. Copy `docs/incidents/incident-report-template.md` and fill the timeline from logs, chat and alerts. Use time zones.
2. Run the check: `specify workflow run workflows\incident-review\workflow.yml --input report=docs/incidents/<file>.md`.
   It scans for secrets and personal data, checks the timeline, lints the report, and checks that every action has an owner and a due date.
3. Fix what it reports. It runs the steps in order and stops at the first one that fails.

## In the meeting
- Walk the timeline first, then detection, then contributing factors. Ask "why was that possible?" not "who did that?".
- Agree actions with owners and dates. Prefer a few that will happen to a long list.
- The workflow's last step asks a person to accept the review. Reject if the report is not ready; the run stops.

## After the meeting
- Follow up on actions: `specify workflow run workflows\incident-followup\workflow.yml --input report=docs/incidents/<file>.md`
  (fails if an open action is overdue or has no owner). Run it at your team meeting or on a schedule.
- Feed the lessons into the team retrospective (`docs/scrum/retro-actions-template.md` uses the same action format).

## Severity (an example scale; use your own)
| Level | Example |
|---|---|
| SEV1 | Most customers cannot use the product, or data is lost or exposed |
| SEV2 | A major feature is down or badly degraded for many customers |
| SEV3 | A feature is degraded for some customers; a workaround exists |
| SEV4 | Minor impact, no customer-visible outage |

## What the checks cannot do
They check structure and wording: sections, numbers, time zones, blame phrases, owners and dates. They cannot tell whether the analysis is right,
and blame can hide in polite words. A person has to read it.
