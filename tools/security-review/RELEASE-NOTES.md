# Release notes: Security Review + CVE 1.0.0-rc1

One `/security-review` skill: source review + CVE/GHSA scan + consolidation + unified report and tasks.

Included in this release: signed snapshot store wired into preflight, scan and report (database provenance and freshness table; CLEAN impossible on unsigned, invalid, stale or unavailable data); engine fixes R2 and R3 with regression tests and an updated vendored manifest; installer with SHA-256 verification; bundled pinned OSV-Scanner v2.7.1; single-machine signed-store setup instructions.

Test results: `docs/RC-TEST-RESULTS.md`. Deferred features and limitations: `KNOWN-LIMITATIONS.md`. Install and use: `INSTALL-AND-USAGE.md`.
