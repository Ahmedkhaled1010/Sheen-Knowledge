# detect-stack step

Report-only detection of the projects in a folder. It runs nothing and changes nothing.

## What it detects

| Stack | Found by | Notes |
|---|---|---|
| `dotnet` | `*.sln` / `*.slnx`, otherwise `*.csproj`, `*.fsproj`, `*.vbproj` | A solution covers its nested projects (no duplicates) |
| `maven` | `pom.xml` | Only the top-most pom; modules are built by their parent |
| `gradle` | `settings.gradle(.kts)` or `build.gradle(.kts)` | One project per top-most folder |
| `angular` | `angular.json` together with `package.json` | |
| `node` | `package.json` without `angular.json` | Reported as **unsupported**, never silently skipped |

Skipped folders: `.git`, `node_modules`, `bin`, `obj`, `target`, `build`, `dist`, `.gradle`, `.idea`,
`.vs`, `.angular`, `coverage`, virtual environments. A monorepo can have several stacks.

## Usage

```yaml
steps:
  - id: detect
    type: detect-stack
    # target: "."            # folder to scan (default: project root)
    # exclude: ["tools/*"]   # glob patterns relative to target
    # max_depth: 4           # how deep to look (default 4)
    # fail_if_none: false    # true = fail when no supported project is found
```

## Output

| Field | Meaning |
|---|---|
| `projects` | List of `{stack, path, marker, supported}`; `path` is relative to the root (`.` for the root) |
| `stacks` | Sorted supported stacks found, for example `["angular", "dotnet"]` |
| `unsupported` | Projects found but not supported by `build-test` |
| `count` | Number of projects found |

Feed `projects` to `build-test` with `projects: "{{ steps.detect.output.projects }}"`.

## Limits
Detection is by marker files only. It does not check that a project builds or that tests exist.
The detection code is duplicated in `build-test` (each step installs on its own); both copies
are kept identical and compared in tests.

## Status
Version 0.1.0, pilot. Tested with sample folder layouts and a stub of Spec Kit's imports.
