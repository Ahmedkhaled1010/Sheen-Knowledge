# story-lint step

Checks user stories for completeness and wording, using INVEST-style rules. Works on a Markdown file (no Azure DevOps needed)
or on `ado-query` output.

## Usage

```yaml
steps:
  - id: lint
    type: story-lint
    file: docs/stories.md                 # or: items: "{{ steps.query.output }}"
    # max_points: 8
    # fail_on: high                       # none | high | warn
    # id_pattern: 'US-\d+'
```
Markdown format: [docs/product/stories-template.md](../../docs/product/stories-template.md). Rules summary: [docs/product/definition-of-ready.md](../../docs/product/definition-of-ready.md).

## Rules

| Severity | Rule |
|---|---|
| high | no title; **no acceptance criteria**; duplicate id; duplicate title |
| warn | no "so that" value statement; not estimated; bigger than `max_points`; very short or vague acceptance criterion |
| info | not in "As a ... I want ... so that ..." form; names a technology or UI element (solution prescribed); mentions a dependency; title over 100 characters |

## Output
`stories` (normalized, ready for `ado-create` and `backlog-prioritize`), `results` (findings per story), `counts`, `ready_ids`
(no high findings), `clean_ids`, `summary`.

## Limits
Wording and completeness only. A clean story can still be the wrong story, and a flagged one can be fine in context.
Vague-word and technology lists are English only.

## Status
Version 0.1.0, pilot. Tested with sample Markdown and sample Azure DevOps items.
