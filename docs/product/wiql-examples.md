# WIQL examples

WIQL is Azure DevOps' query language. States, work item types and field names depend on your process template, so check
these against your own project (Boards > Queries shows the real names). These are examples, not tested against your organization.

Items to refine (Agile uses User Story, Scrum uses Product Backlog Item):
```
SELECT [System.Id] FROM WorkItems
WHERE [System.WorkItemType] IN ('User Story','Product Backlog Item')
  AND [System.State] IN ('New','Approved')
ORDER BY [System.Id]
```

Items finished in one sprint (replace the iteration path and the done state):
```
SELECT [System.Id] FROM WorkItems
WHERE [System.IterationPath] = 'MyProject\Sprint 12'
  AND [System.State] IN ('Closed','Done')
ORDER BY [System.Id]
```

Items tagged for a release:
```
SELECT [System.Id] FROM WorkItems
WHERE [System.Tags] CONTAINS 'release-1.4'
ORDER BY [System.Id]
```

Notes
- Select only `[System.Id]`; the step fetches the fields it needs.
- A single quote inside a string is written twice: `'Dev''s story'`.
- The step fails if the query returns more than `max_items` (default 500) instead of cutting the list silently.
