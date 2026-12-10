# evidence-collect step

Copies test and coverage result files into a dated evidence folder **outside the project**, with a
manifest. The project is never modified.

## Usage

```yaml
steps:
  - id: evidence
    type: evidence-collect
    include: ["**/TEST-*.xml", "**/*.trx"]     # globs relative to the target
    data:                                       # optional: save step outputs as JSON
      build-test-output: "{{ steps.build.output }}"
    # out: C:\QC\evidence\release-1.2           # default: Documents\Sheen-QC-Evidence\<project>-<UTC>
    # max_total_mb: 50
    # target: "."
```
Give at least one of `include` or `data`.

## Result
```
<out>\manifest.json      created time, project path, git commit/branch/dirty flag, SHA-256 per file
<out>\files\...          copies, same relative paths
<out>\<name>.json        one per data entry
```
Output fields: `out`, `manifest`, `copied`, `data_files`, `skipped`, `total_bytes`, `git`.

## Rules
- The evidence folder must be outside the project and empty or new.
- Symlinks are not followed; `node_modules`, `bin`, `obj`, `target`, `dist` and similar folders are skipped.
- Files beyond `max_total_mb` are skipped and listed under `skipped`; nothing is cut silently.
- If nothing matched and there is no data, the step fails: there is no evidence to keep.

## Limits
- Evidence can contain sensitive text (logs, stack traces). Review it before sharing; do not collect files that hold secrets.
- The manifest records hashes at copy time. It is not a tamper-proof signature.
- .NET results written to a temporary folder by `build-test` are not in the project; save them with `data` (the build-test output).

## Status
Version 0.1.0, pilot. Tested with sample folders and a stub of Spec Kit's imports.
