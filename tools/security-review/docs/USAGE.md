> **1.0.0-rc1: the authoritative install and run instructions are in `INSTALL-AND-USAGE.md` (signed database store is mandatory). This older usage note predates the signed store.**

# Usage

Requirements: Windows (the pinned scanner binary is `osv-scanner_windows_amd64.exe`), Python 3.10+ (tested 3.14.2), standard library only. The lab scanner and database must exist at the paths in `config/engine.combined.json` (shared, referenced in place, read only).

## 1. Inside Claude Code: `/security-review`

Start Claude Code in this folder so the project skill and agent are discovered, then:

```
/security-review C:\path\to\project --out C:\path\to\output
```

The skill runs preflight, delegates the source review to `security-review-agent`, saves the agent's `sr.source/1` JSON outside the project, runs the combiner, and summarizes the generated report. This path has **not been exercised in a live Claude Code session** (see blockers B1 to B3).

## 2. Command line (tested)

```
python -B -I tools/sr.py preflight --root <project> [--json]
python -B -I tools/sr.py validate-source --file findings.json [--root <project>]
python -B -I tools/sr.py run --root <project> --out <output> [--source-findings findings.json] [--no-cve] [--force]
```

- `preflight` checks the engine copy against its manifest, the scanner hash, the database freshness, and lists detected ecosystems and whether lockfile / restore evidence exists (existence only; validity is decided by the engine).
- `validate-source` validates a findings file and, with `--root`, checks every `file:line` against the real files.
- `run` writes the deliverables. `--no-cve` makes the dependency component NOT_ASSESSED (`SKIPPED_BY_USER`), never CLEAN. Without `--source-findings` the source component is NOT_ASSESSED (`SOURCE_REVIEW_NOT_PROVIDED`).
- `--engine-dir` / `--engine-config` exist for tests only (a stub engine); the vendored-manifest check is skipped when used and the report says so.

Exit codes of `run`: 0 overall CLEAN and complete; 1 FINDINGS; 2 NOT_ASSESSED or incomplete; 3 SCAN_ERROR; 64 usage or guard error.

## 3. Read-only guarantees (enforced in code)

- The output folder must not be inside the project and the project must not be inside it.
- A non-empty output folder is only reused with `--force`, and only if it carries this product's marker file; only known product files are replaced.
- The engine runs with `python -B -I`, offline, with its working directory set to the output folder. The product never runs restore, build, package managers or any network operation.
- No file in the project is written. (Tested: a hash of the project tree is identical before and after.)

## 4. Dependency evidence

- NuGet: needs `packages.lock.json` and `obj/project.assets.json` per project. Missing or inconsistent evidence gives NOT_ASSESSED for that project with the engine's reason (for example `NO_LOCKFILE`, `PROJECT_LOCK_MISMATCH`). The product never produces evidence itself; producing it needs a restore, which is a separate, approved step.
- npm: needs `package-lock.json` or `npm-shrinkwrap.json`.
- Other ecosystems (Python, Maven, Gradle, Go, Cargo, Composer, Ruby, Dart, Swift, CocoaPods, legacy `packages.config`) are detected and reported as NOT_ASSESSED `NO_ADAPTER`; they are never silently skipped. Container images, CI actions, front-end libraries (libman) and IaC are listed as "not covered" with tasks.

## 5. Tests

```
python -B -m unittest discover -s tests            # 54 tests (49 component + 5 real-engine integration)
python -B -m unittest discover -s tests -p test_combined.py            # stub-engine tests only
python -B tests/mutation_check.py <path-to-this-folder>               # breaks 12 guards in a scratch copy; all must be caught
```

`test_engine_integration.py` runs the real vendored engine and scanner on three fixtures from the vendored copy and verifies that the shared scanner, the database, the vendored engine and the project fixtures are unchanged. It is skipped if the lab scanner or database is missing. The engine's own test suites are not part of this product's tests.
