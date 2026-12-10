# sheen-dev

Developer bundle for **.NET**, **Java (Maven and Gradle)** and **Angular**. Includes `sheen-core`.
Version 0.1.0, pilot.

## What it contains

| Type | Item | What it does |
|---|---|---|
| Step | [`detect-stack`](../../steps/detect-stack/README.md) | Finds .NET, Maven, Gradle and Angular projects (report only) |
| Step | [`build-test`](../../steps/build-test/README.md) | Build, test, coverage and lint with one output contract for every stack |
| Step | [`quality-gate`](../../steps/quality-gate/README.md) | Fails on failing or missing tests, low coverage, lint errors, High findings |
| Workflow | [`pr-gate`](../../workflows/pr-gate/README.md) | detect, build-test, secrets-scan, then the gate: one "ready to merge?" verdict |
| Bundle | `sheen-core` | Code review, security review, secrets scan, onboarding check |

## Setup (once per machine)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1          # Sheen tooling, steps, security database
powershell -ExecutionPolicy Bypass -File scripts\setup-dev.ps1      # toolchains for your stacks
```

`setup-dev.ps1` takes `-Stacks dotnet,java,angular` (default: all), `-Yes` to skip questions and
`-SkipMavenGradle`. It installs, after asking: .NET SDK 8, Temurin JDK 21, Node.js LTS and Chrome
(for Karma) with winget, and downloads Maven 3.9.9 and the latest Gradle with SHA-512 / SHA-256
verification into `%USERPROFILE%\tools`. Projects with `mvnw` / `gradlew` wrappers do not need the
global Maven or Gradle. The Angular CLI is not installed globally: `build-test` uses each project's
own `npx ng`.

Then run the gate on a project:

```powershell
specify workflow run workflows\pr-gate\workflow.yml
```

## What the gate checks (defaults)
- Any failing test, any project with no tests, or a missing tool: **fail**.
- Coverage below 70%, or no coverage report: **fail** (set `min_coverage` / `coverage_unknown` to change).
- Lint errors: **fail**; lint not configured: warning.
- Any secret found: **fail**.

Add `code-review` and `security-review` steps to count their High findings too (see the `quality-gate` README).

## Known limits
- **Not run on real projects yet.** The steps were tested with stubbed tool output (61 checks) and in
  real Spec Kit only for the no-project case and for a typed hand-off from detection to the gate.
- Coverage needs coverlet (.NET), JaCoCo (Maven and Gradle) or a coverage reporter (Angular) in the project.
- Maven and Gradle lint need `lint_commands` (for example Checkstyle) because they are not configured by default.
- Angular `ng test` flags target the current Angular CLI; Karma is being phased out upstream. Not verified per version.
- The Gradle path was tested only for the "tool missing" case.
- The `dotnet-test` step folder is an empty placeholder superseded by `build-test`.
- `provides.bundles` (the reference to `sheen-core`) resolves through a bundle catalog, which does not
  exist yet. Until one is published, install `sheen-core` first or use the `--dev` installs in `setup.ps1`.
