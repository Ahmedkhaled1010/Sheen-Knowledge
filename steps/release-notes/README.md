# release-notes step

Builds release notes from work items and writes a Markdown file **outside the project**.

## Usage

```yaml
steps:
  - id: notes
    type: release-notes
    items: "{{ steps.query.output }}"          # ado-query output
    version: "1.4.0"
    # include_types: [User Story, Product Backlog Item, Feature, Bug]   # default
    # exclude_tags: [internal, no-release-notes]                         # default, case-insensitive
    # out: C:\PO\release-notes\1.4.0           # default: Documents\Sheen-Release-Notes\<version>-<UTC>
    # write_report: true
```

## What it does
- Groups into **New features and improvements** (User Story, Product Backlog Item, Feature), **Fixes** (Bug) and **Other changes**.
- Leaves out items with an excluded tag, a type that is not included, or no title, and lists them under `skipped` with the reason.
- Sorts by id and links each line to its work item. Writes `RELEASE-NOTES-<version>.md`; never overwrites an existing file.
- Fails if nothing qualified, rather than writing empty notes.

## Limits
- **Titles are used exactly as written.** Engineering titles are rarely customer-ready, so a person must review the file before publishing.
- It does not know what shipped, only what the query returned. Check your WIQL.
- The folder must be outside the project.

## Status
Version 0.1.0, pilot.
