# ado-query step

**Read-only** Azure DevOps work item query (WIQL). Returns normalized work items for the other product-owner steps.

## Before you use it
Create your own organization-scoped personal access token with **Work Items (Read)** (`vso.work`) and set it for one terminal
session. See [docs/product/ado-token-setup.md](../../docs/product/ado-token-setup.md). The token is read from the environment
variable `AZURE_DEVOPS_PAT` (change with `pat_env`), never from the workflow file.

## Usage

```yaml
steps:
  - id: query
    type: ado-query
    organization: my-org
    project: My Project
    wiql: "SELECT [System.Id] FROM WorkItems WHERE [System.State] = 'New' ORDER BY [System.Id]"
    # process: agile              # agile | scrum | basic: preset for points / acceptance-criteria field names
    # field_map: {points: Custom.Size}   # override any field (name -> Azure DevOps field reference name)
    # max_items: 500              # 1-20000; the step FAILS if there are more, unless allow_truncated: true
    # base_url: https://tfs.example.com/tfs/Collection   # Azure DevOps Server (https only)
    # pat_env: AZURE_DEVOPS_PAT
```
See [docs/product/wiql-examples.md](../../docs/product/wiql-examples.md).

## Output
`items`, each with `id`, `type`, `title`, `state`, `assigned_to` (display name), `tags` (list), `iteration`, `priority`,
`description` and `acceptance_criteria` (HTML converted to text), `points`, `business_value`, `time_criticality`, `url`.
Also `count`, `truncated`, `missing_ids`, `query_as_of`.

## What it calls (Azure DevOps REST, api-version 7.1)
`POST {org}/{project}/_apis/wit/wiql` and `GET {org}/{project}/_apis/wit/workitems?ids=...&fields=...` (200 ids per call).
Confirmed in Microsoft's documentation: PAT authentication, the WIQL and work item endpoints, the 200-id limit.

## Security
- Token only from the environment; never printed, never in output; removed from any error text.
- **Redirects are refused**, so the token cannot be forwarded to another host.
- HTTPS only (plain HTTP is allowed solely for localhost, for tests).
- Never fails silently: too many results, or an item that cannot be read, is an error.

## Limits (not verified against your organization)
- The field names for story points, acceptance criteria, business value and time criticality come from the `process` preset,
  which is based on common Azure DevOps process templates and is **not** verified for your organization. A wrong name makes Azure DevOps reject the request;
  fix it with `field_map`. Risk reduction is not included by default.
- Rate-limit handling (retry after `Retry-After`) is generic and was tested only against a local fake server.
- Tested against a local fake Azure DevOps server, **not** a real organization.

## Status
Version 0.1.0, pilot.
