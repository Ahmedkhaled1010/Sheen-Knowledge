# requirements-lint step

Checks requirement statements for problems that make them hard to build or test.

## Usage

```yaml
steps:
  - id: lint
    type: requirements-lint
    file: docs/requirements.md
    # id_pattern: 'REQ-\d+'
    # fail_on: high                 # none | high | warn
    # target: "."
```
Requirements are lines like `- REQ-1: The system must ...`. Indented lines below belong to the requirement above
(template: `docs/analysis/requirements-template.md`).

## Rules

| Severity | Rule |
|---|---|
| high | duplicate id; TBD / TBC / "to be defined"; fewer than 3 words |
| warn | vague wording (fast, user-friendly, easy, flexible, robust, scalable, appropriate, etc., and/or, as needed ...); a performance word with no number and unit; no `must` / `shall` / `will` |
| info | `should` (optional wording); more than 45 words; several "and"s (may be several requirements) |

## Output
Per requirement: `id`, `line`, `text`, `findings`. Also `total`, `clean`, `counts`. Fails according to `fail_on`.

## Limits
Wording heuristics only. A clean requirement can still be wrong, incomplete or untestable for other reasons, and a flagged one
may be fine in context. The vague-word list is English only.

## Status
Version 0.1.0, pilot. Tested with sample requirements and a stub of Spec Kit's imports.
