# ado-create step

Creates Azure DevOps work items. **Preview by default.** Nothing is ever updated or deleted.

## Modes

| `mode` | What happens |
|---|---|
| `preview` (default) | Builds and returns the exact requests. **No network call**, no token needed. |
| `validate` | Sends each item with `validateOnly=true`: Azure DevOps checks it and creates nothing. |
| `create` | Creates the items. Needs `confirm: true`, which a workflow sets only **after a person approved the preview**. |

## Usage

```yaml
steps:
  - id: preview
    type: ado-create
    organization: my-org
    project: My Project
    items: "{{ steps.lint.output.stories }}"     # list of {title, description, acceptance_criteria, points, priority, tags, type, ...}
    mode: preview
    # type: User Story            # default type; an item can set its own
    # process: agile              # agile | scrum | basic (points and acceptance-criteria field names)
    # area_path: "My Project\\Team A"
    # iteration_path: "My Project\\Sprint 12"
    # tag: created-by-sheen       # marker tag added to every created item
    # skip_existing: true         # skip a title that already exists as the same type
    # max_items: 25               # at most 200
```
Use the `story-writing` workflow, which lints, previews, asks a person, then creates.

## Token
Needs **Work Items (Read & write)** (`vso.work_write`) for `validate` and `create`. Use a separate short-lived token and
see [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md).

## Safeguards
- Refuses `create` without `confirm: true`, more than `max_items` items, a missing or over-long title, and repeated titles in one run.
- With `skip_existing` (default) it asks Azure DevOps first and skips an exact title match. Titles are escaped in the WIQL query.
- **Stops at the first failure** and reports what was already handled.
- A rate-limited **create is never retried automatically**; reads are.
- Descriptions and criteria are HTML-escaped. Every item gets the marker tag so you can find and review what it created.
- Redirects are refused, HTTPS only, the token never appears in output or errors.

## Output
`results` per item (`action`: `would_create`, `validated`, `created`, `skipped_existing`; `id`, `url`; in preview the full `request`),
`counts`, `total`, `summary`.

## Limits
- Existing-item detection is an exact title match for the same type and project; a renamed duplicate will not be found.
- Preview does not check for existing items.
- The `process` preset field names are **not verified** for your organization; use `validate` first.
- Tested against a local fake server, **not** a real organization. Run `validate` before the first real `create`.

## Status
Version 0.1.0, pilot.
