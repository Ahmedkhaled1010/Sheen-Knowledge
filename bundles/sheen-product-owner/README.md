# sheen-product-owner

Product owner bundle: query the Azure DevOps backlog, lint and rank stories, create work items **only after approval**, release notes, and scope-change review.
Includes `sheen-core`. Version 0.1.0, pilot.

## What it contains

| Type | Item | What it does |
|---|---|---|
| Step | [`ado-query`](../../steps/ado-query/README.md) | Read-only WIQL query, normalized items |
| Step | [`ado-create`](../../steps/ado-create/README.md) | Creates work items: preview by default, confirm required, never updates or deletes |
| Step | [`story-lint`](../../steps/story-lint/README.md) | INVEST-style story checks from Markdown or Azure DevOps |
| Step | [`backlog-prioritize`](../../steps/backlog-prioritize/README.md) | Transparent score (WSJF or value per effort); missing inputs are listed, not guessed |
| Step | [`release-notes`](../../steps/release-notes/README.md) | Release notes from work items, written outside the project |
| Step | [`scope-change`](../../steps/scope-change/README.md) | Added, removed, changed items and the points delta |
| Workflow | [`backlog-refinement`](../../workflows/backlog-refinement/README.md) | query, lint, rank (read-only) |
| Workflow | [`story-writing`](../../workflows/story-writing/README.md) | lint, preview, **human approval**, create |
| Workflow | [`release-notes`](../../workflows/release-notes/README.md) | query, notes |
| Workflow | [`snapshot-backlog`](../../workflows/snapshot-backlog/README.md) | save the backlog as JSON |
| Workflow | [`scope-change-review`](../../workflows/scope-change-review/README.md) | compare two snapshots |
| Docs | `docs/product/` | token setup, WIQL examples, story template, definition of ready |

## Azure DevOps access (read this first)
Use **your own organization-scoped personal access token** with the minimum scope, in an environment variable for one terminal session.
Never put it in a file, chat or ticket. See [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md).
Microsoft recommends Entra tokens for automation and its PAT retirement dates are inconsistent, so check your organization's PAT policy.

## Setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```
These steps need only Python (provided by Spec Kit). `snapshot-backlog` also uses `evidence-collect` from `sheen-qc`.

## Known limits
- **Not tested against a real Azure DevOps organization.** Tests used a local fake server (134 checks, including that the token is never leaked or forwarded to a redirect target, creates need confirmation and are never auto-retried, and WIQL input is escaped).
- Field names for story points, acceptance criteria and business value come from process presets that are not verified for your organization. Use `ado-create` `validate` mode first.
- Iteration and sprint endpoints are not used (their documentation was not confirmed); filter by iteration path in WIQL instead.
- `provides.bundles` resolves through a bundle catalog that does not exist yet; use the `--dev` installs until then.
