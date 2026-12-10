# build-test step

Builds, tests and optionally lints .NET, Maven, Gradle and Angular projects with **one output
contract**, so workflows do not care which stack they run on. It never reports tests as passed
unless they ran.

## Usage

```yaml
steps:
  - id: build
    type: build-test
    # projects: "{{ steps.detect.output.projects }}"   # from detect-stack; default: detect here
    # checks: [build, test]       # any of: build, test, lint
    # only: [dotnet, angular]     # limit to some stacks
    # fail_on_failure: true       # false = always complete; let quality-gate decide
    # install: true               # Angular: run npm ci / npm install when node_modules is missing
    # timeout: 1800               # seconds per command
    # lint_commands:              # needed for Maven and Gradle lint
    #   maven: [mvn, -B, checkstyle:check]
    #   gradle: [gradle, checkstyleMain]
```

## What runs

| Stack | test | build only | lint | Results read from |
|---|---|---|---|---|
| .NET | `dotnet test` (TRX + coverlet) | `dotnet build` | `dotnet format --verify-no-changes` | TRX, Cobertura |
| Maven | `mvnw` or `mvn -B test` | `package -DskipTests` | `lint_commands.maven` | Surefire/Failsafe JUnit XML, `jacoco.xml` |
| Gradle | `gradlew` or `gradle test` | `assemble` | `lint_commands.gradle` | JUnit XML, `jacocoTestReport.xml` |
| Angular | `npx ng test --watch=false --code-coverage` (+ `--browsers=ChromeHeadless` for Karma) | `npx ng build` | `npx ng lint` | Console counts (best effort), `coverage-summary.json` / `lcov.info` |

Project wrappers (`mvnw`, `gradlew`) are preferred over global tools. `test` also compiles, so
`build` is only run on its own when `test` is not requested.

## Output

Per project: `stack`, `path`, `status`, `total`, `passed`, `failed`, `skipped`, `coverage`, and one
entry per check (`build`, `test`, `lint`) with `status`, `command`, `exit_code`, `seconds`, `tail`.

`status` values: `passed`, `failed`, `no_tests`, `tool_missing`, `not_configured` (lint only),
`timeout`, `error`.

Also `summary` (`tests_total`, `passed`, `failed`, `skipped`, `coverage_by_project`, `coverage_min`,
`lint_failed`, `projects_not_passed`, `all_passed`) and `unsupported` (for example plain Node projects).

## Never pass on missing evidence
- A tool that is not installed is `tool_missing`, not passed.
- A run that exits 0 but produces no readable test results is `no_tests`, not passed.
- Only result files newer than the start of the run are used, so a stale report cannot hide a failure.
- Coverage is `null` unless a coverage report was found. It is never guessed.
- If no supported project is found, the step fails ("nothing was tested").

## Limits
- Coverage needs tooling in the project: coverlet (in most .NET test templates), JaCoCo for
  Maven/Gradle (configure it and, for Gradle, finalize `test` with `jacocoTestReport`), and a coverage
  reporter for Angular. Without it, coverage is unknown and the quality gate says so.
- Angular test counts are read from Karma or Vitest console text and may be `null`; the exit code
  still decides pass or fail. The `ng test` flags follow the current Angular CLI and Karma runner and
  are **not verified** against every Angular version (Karma is being phased out upstream).
- Maven/Gradle lint is not configured by default (it needs a plugin in the project).
- Each command can run project code (build scripts, tests). Only run it on code you trust.
- Install toolchains with `scripts\setup-dev.ps1`.

## Status
Version 0.1.0, pilot. Tested with stubbed tool output (61 checks together with `detect-stack` and
`quality-gate`); **not yet run against real .NET, Maven, Gradle or Angular projects**.
