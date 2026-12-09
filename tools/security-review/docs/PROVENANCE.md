# Provenance record (what was copied, from where, and what is NOT verified)

## Copies made (2026-11-30)

| Item | Source | Copy | sha256 / manifest | How the copy was checked |
|---|---|---|---|---|
| Source-review agent | `C:\Users\Abdeen\.claude\agents\security-review-agent.md` | `.claude/agents/security-review-agent.md` | `889f39323085e2fc0249829d119aca0e4ce9d048ec04e35c1b3d1e1a36c03a46` (also `vendor/MANIFEST.agent.sha256`) | byte comparison at copy time; the original's hash was equal when this record was written |
| CVE engine | `C:\Users\Abdeen\Documents\Security-Review-Lab\eval\engine-fixed\src` (417 files, `__pycache__` and `*.pyc` excluded) | `vendor/cve-engine/` | file-by-file manifest `vendor/MANIFEST.cve-engine.sha256`, itself `d8798d3413c37ab9fbf72581a335b8d6536b14736e629889c1116ef1c411d55b` | per-file hash comparison between source and copy at copy time; checked again by `preflight` and by the tests |
| Engine configuration | values of `eval\engine-fixed\src\config\engine.json` | `config/engine.combined.json` (new file, same content) | `1a0a3b4a3f72183897839013dba9ba5f904e3ed596e9c0d38c3d0cbef89d1b38` | content copied; it points at the **shared** scanner and database |

## Shared files used in place (not copied, not modified)

| Item | Path | Value |
|---|---|---|
| OSV-Scanner v2.7.1 | `Security-Review-Lab\cve-engine\tools\osv-scanner_windows_amd64.exe` | sha256 `7121dcf420aefbbf89a7f0050c4d3094e079ff93afd334dfc96f16b02ec85800` (pinned in the engine config; checked on every run) |
| NuGet advisory snapshot | `Security-Review-Lab\cve-engine\db\osv-scalibr\NuGet\all.zip` | sha256 `2ba92e1454ecfbb7392132e375da71ae68dcce683636f870f8244c7d18eff95b`, Last-Modified 2026-11-20T14:48:20Z (verified by the engine against its sidecar on every run) |

## What is NOT verified

- **Engine provenance.** `eval\engine-fixed\src` reports `ENGINE_VERSION = "0.3.0-rc1"`, the same string as the Release Candidate (`stage7\release-candidate\cve-engine-0.3.0-rc1`). It was not diffed against the Release Candidate, and the claims in the lab notes (`fixes.diff`, stage evidence folders, "validated") were not independently confirmed. Its README header still says v0.1.1. The copy is byte-identical to what was at that path, which is all that is established.
- **Engine tests.** The engine's test suites were not re-run, here or in the previous phases. Test-result documents inside the engine folder describe an earlier run and were not checked against this code.
- **OSV-Scanner signature.** Per the engine README, the SLSA provenance subject digest matched in the lab but the Sigstore signature was not verified.
- **Agent.** The agent file has no version field; its declared model is `sonnet`. Its dependency on plugin skills was not checked (blocker B3).
- **Advisory data.** Identifiers and descriptions come from the OSV snapshot through the engine and are shown as reported; they were not cross-checked at their primary sources.

## What was not touched

The original agent file, `eval\engine-fixed\src`, the Release Candidate, the shared scanner and database, and the existing reports under `Security-Review-Evidence` were not modified by building this product (hash comparisons at the end of the build are recorded in `docs/IMPLEMENTATION-STATUS.md`). The Almesreya repository was not accessed.
