# Implementation status (0.1.0-dev, 2026-11-30)

**Experimental working copy. Not production ready. No rollout, no automatic database distribution, no scheduling.**

## Implemented (code or files exist and were exercised)

| Area | What exists | How it was exercised |
|---|---|---|
| Orchestrator CLI | `tools/sr.py`: `preflight`, `validate-source`, `run` (about 1,300 lines in `tools/srcombined`) | 54 tests; runs on the real eShopOnWeb project |
| Discovery | 13 dependency-ecosystem rules, 6 uncovered-component rules, test-path classification, evidence presence | `TestDetect`; eShop preflight |
| Source input | `sr.source/1` contract, validation, `file:line` verification against real files, secret redaction, rejection list, coverage-based status | `TestSourceValidation`, `TestSourceStatus`; 10/10 evidence lines of the example matched the real eShop files |
| CVE component | prerequisites (engine manifest, scanner hash, database freshness), offline engine call (`python -B -I`, cwd = output folder), report validation, per-project guards, normalization, unsupported-ecosystem gaps | stub-engine tests (status matrix, failure modes); 5 real-engine integration tests; eShop run |
| Merge | priority table, production/test scope, per-item dedupe, cross-links, task generation (one task per item, no duplicates) | `TestMergeAndRender` |
| Output | `SECURITY-REPORT.md`, `SECURITY-TASKS.md`, `tasks/SEC-###.md`, `combined-results.json`, `RUN-MANIFEST.json`, `evidence/` | output tests; eShop run |
| Read-only guards | output outside project, marker-protected reuse, project hash unchanged | `TestGuards`, `test_project_not_modified`, integration `test_nothing_modified` |
| Guard strength | 12 deliberate breakages of those guards in a scratch copy | `tests/mutation_check.py`: 12 of 12 caught |
| Documentation | README, USAGE, DESIGN, BEHAVIORAL-SPEC, SOURCE-FINDINGS-CONTRACT, INTEGRATION-BLOCKERS, PROVENANCE | reviewed against the code |

**Test results (final run):** `python -B -m unittest discover -s tests` ran 54 tests, OK (49 stub-engine and unit tests, 5 real-engine integration tests; about 16 seconds).

**End-to-end run on eShopOnWeb** (read-only; real engine; example source findings): matched the earlier standalone CVE scan exactly: projects FINDINGS 8, CLEAN 1, NOT_ASSESSED 1 (`src/Web`, `PROJECT_LOCK_MISMATCH`), SCAN_ERROR 0; 25 unique advisories (1 Critical, 16 High, 7 Medium, 1 Low), 115 project rows; 34 tasks; 3 cross-links; overall FINDINGS and INCOMPLETE; the two AutoMapper CVE ids were flagged as unusual and left unchanged. The project (613 files hashed) and the shared scanner and database were unchanged afterwards.

## Reused (not rewritten, not modified)

- `security-review-agent` definition: verbatim copy.
- CVE engine: verbatim copy of `eval\engine-fixed\src` (417 files); used only through its CLI.
- OSV-Scanner v2.7.1 binary and the NuGet snapshot: shared lab files used in place, read only.
- Evaluation findings and rules: used as behavioral specification (`BEHAVIORAL-SPEC.md`), and the validated eShop findings as the example input.

## Missing (not built)

- Automated second-look validation pass (SKILL.md text only).
- Automated remediation (instructions only).
- Database download, distribution, scheduling or rollback. Freshness is reported only.
- Dependency adapters beyond NuGet and npm (would require changing the engine).
- Evidence generation (restore / lockfile creation); the product never runs it.
- Merge command for multi-agent source reviews; stable task identifiers across runs.
- Packaging, signing, CI, cross-platform scanner binaries.
- Production hardening, performance work on very large repositories, concurrency handling.

## Untested

- The `/security-review` skill in a live Claude Code session (discovery, front-matter, argument handling, name clash with the built-in skill).
- A real `security-review-agent` run producing the `sr.source/1` JSON block (the example input was built from the validated report, not produced by the agent).
- The agent's plugin-skill dependencies in this environment.
- The engine's own test suites; engine behaviour beyond the three fixtures and the eShop projects.
- Any ecosystem other than NuGet (npm path is wired but never run through the combiner; no npm fixture was used).
- Large repositories, repositories with spaces or non-ASCII paths, non-Windows platforms, Python versions other than 3.14.2.
- The optional validation pass, multi-agent merging, and the remediation procedure.
- Behaviour when the database is stale (covered only with a stub, not with a real 30-day-old snapshot).

## Provenance and disclosures

Engine provenance is **not verified** and the engine tests were **not re-run**; see `PROVENANCE.md`. Dependency results are offline version matches against a snapshot that was 10.3 days old at the end-to-end run (Last-Modified 2026-11-20). Reachability is not assessed.

## Integrity checks at the end of the build

Compared with hashes recorded earlier: the original agent file, `eval\engine-fixed\src` (417 files against the vendored manifest), the Release Candidate tree, the shared scanner and database, the seven existing report and data files under `Security-Review-Evidence`, and the eShopOnWeb dependency inputs were all unchanged. No `__pycache__` or `.pyc` files exist in this folder (tests run with `-B`). Almesreya was not accessed.
