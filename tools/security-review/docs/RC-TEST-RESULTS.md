# Test results: 1.0.0-rc1 (actual runs, 2026-12-01/02)

## 1. Product regression suite (frozen development tree)
`python -B -m unittest discover -s tests`: **74 tests, OK** (about 43 s). Covers the combiner (statuses, guards, merge, report, tasks), 5 real-engine integration tests, 11 signed-store tests (real vendored Hub/engine, throw-away test keys: tampered zip, tampered manifest, unpinned signer, missing/malformed store config, stale snapshot, fallback to last known-good, unsigned never CLEAN), the R2/R3 product tests, and read-only guards.

## 2. Same suite inside the installed package copy
Fresh copy of this package, `python install.py`, then the suite: **58 tests, OK, 4 skipped** (the skipped real-engine tests need the lab database layout that is not shipped).

## 3. Vendored engine suites (run in an isolated copy of the fixed vendored tree during the R2/R3 milestone; not re-run for the package, which contains the same engine files, verified by manifest)
test_engine OK; test_remediation 38 OK; test_stage3_defects 10 OK; test_hardening OK; test_snapdist 100 OK (the first run errored 10 times because the lab NuGet database was not present in the copy; with it supplied, all 100 passed). R2/R3 regression tests fail on the old engine and pass on the fixed one. Not run: mutation_check.py, test_updater, test_audit, test_operations, test_pilot.

## 4. End-to-end demonstration (installed package copy, real engine, real scanner, signed store)
Target: scratch project with 3 NuGet projects (`stj-8.0.3` vulnerable, `stj-8.0.5` current, `e-float-nolock` without lockfile) and one C# controller with a SQL injection, a reflected XSS and a hardcoded credential.
1. `python install.py`: manifest, scanner hash, config generated.
2. Signed store created with the documented `snapdist keygen` + `hub-update` commands (demo used a local stand-in for the OSV download and a demo passphrase; real use downloads from OSV).
3. Preflight: all checks ok, database verified (signature, sha256, 2020 records, freshness ok).
4. Source review by `security-review-agent` (6 findings: 1 Critical, 1 High, 1 Medium, 2 Low, 1 Info); JSON saved to a staging folder outside the output folder; `validate-source`: 6 valid, 0 rejected.
5. `sr.py run`: overall **FINDINGS (INCOMPLETE)**; source FINDINGS; dependency FINDINGS: `stj-8.0.3` FINDINGS, `stj-8.0.5` CLEAN, `e-float-nolock` NOT_ASSESSED (NO_LOCKFILE); 9 tasks; `SECURITY-REPORT.md`, `SECURITY-TASKS.md`, `tasks/SEC-001..009.md`, `combined-results.json`, `RUN-MANIFEST.json`, `evidence/` written; staged findings copied to `evidence/source-findings.input.json` (byte-identical). Report section 7: source "signed store", snapshot id, signature verified YES, freshness ok, last successful update and confirmation shown.
6. Target project files compared with the originals afterwards: unchanged.
The demo exercised the packaged tools with the skill's documented steps; the `/security-review` skill itself was not launched from the packaged copy (it needs Claude Code started in that folder).

## 5. Defects found and fixed while packaging
- Installer produced an invalid engine config (path escaping): installer now builds it from JSON.
- Tests picked up a store configured on the machine they ran on: tests now ignore the machine store unless they name one.
- Installer flagged the user's own `data/` and store configuration as unexpected files: now allowed.
