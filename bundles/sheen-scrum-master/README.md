# sheen-scrum-master

Scrum master bundle: a sprint planning check, a daily blocked-work and WIP check, a sprint review report, and retrospective action tracking.
Includes `sheen-core`. Version 0.1.0, pilot.

## What it contains

| Type | Item | What it does |
|---|---|---|
| Step | [`plan-check`](../../steps/plan-check/README.md) | Commitment vs capacity and velocity; flags unestimated and oversized items; never approves a plan |
| Step | [`blocked-work`](../../steps/blocked-work/README.md) | Blocked items, their age, and blockers nobody owns |
| Step | [`wip-check`](../../steps/wip-check/README.md) | Work in progress against limits; unowned in-progress items |
| Step | [`sprint-report`](../../steps/sprint-report/README.md) | Items and points by state, completion, carry-over candidates |
| Step | [`retro-actions`](../../steps/retro-actions/README.md) | Open, overdue, unowned and repeated retro actions |
| Workflow | [`sprint-planning`](../../workflows/sprint-planning/README.md) | query, story readiness, plan check |
| Workflow | [`daily-scrum`](../../workflows/daily-scrum/README.md) | query, WIP check, blocked-work check |
| Workflow | [`sprint-review`](../../workflows/sprint-review/README.md) | query, sprint report |
| Workflow | [`retrospective`](../../workflows/retrospective/README.md) | retro action tracking (no Azure DevOps) |
| Docs | `docs/scrum/` | retro actions, sprint goal and working agreement templates |

The workflows reuse `ado-query` and `story-lint` from `sheen-product-owner`.

## Azure DevOps access
Three of the four workflows read Azure DevOps with **your own organization-scoped personal access token** (scope `vso.work`, read only), set for one terminal session.
All of them are read-only: nothing here creates or changes a work item. See [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md).

## Principles built in
- Signals for the team, not scores for individuals: nobody is ranked, and only people over a WIP limit are named.
- Missing data is never guessed: unestimated items are not counted as 0 points, an unknown blocked age is never "over the limit", an unreadable date is never turned into a date.
- Velocity is for the team that produced it, not for comparing teams.

## Setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```
These steps need only Python (provided by Spec Kit).

## Known limits
- **Not tested against a real Azure DevOps organization.** Tests used a local fake server and sample data.
- The date fields used for blocked-item age and the process-specific field names are standard but not verified for your organization.
- Sprint data is the state at query time. There is no history, so no burndown or mid-sprint scope; use `snapshot-backlog` and `scope-change` (from `sheen-product-owner`).
- Iteration endpoints are not used; the sprint is selected by iteration path in WIQL.
- `provides.bundles` resolves through a bundle catalog that does not exist yet; use the `--dev` installs until then.
