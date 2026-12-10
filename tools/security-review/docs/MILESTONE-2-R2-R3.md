# Milestone 2: blockers R2 and R3 (vendored engine)

Authorised modification of `vendor/cve-engine/` only. **Not production ready.** R1 and R17 are untouched.

## Finding at the start
The vendored engine already contained the Stage 8 remediation of R2 (assets must match the lockfile; pruned packages only when the restore recorded them) and R3 (SCAN_ERROR keeps advisories, flagged `PARTIAL_FINDINGS`), with five engine tests. The Stage 8-prep threat model still lists both as OPEN because it predates that remediation. Reproducing the original wording against the vendored engine in an isolated copy showed that each blocker still had one residual hole.

## R2: root cause and fix
- **Root cause:** `engine/adapters/nuget.py`, assets-vs-lockfile check in `inspect()`: the block ended in `except Exception: pass`. If `obj/project.assets.json` parsed as JSON but `libraries` was malformed (`[1]`, `[null]`, `[{}]`, ...), the check raised, the exception was swallowed, and `restore_unverified` was left unset: restore evidence was neither verified nor flagged and a genuine-looking project went **CLEAN**. A list of id strings (`["Name/1.0.0"]`) was also accepted as libraries.
- **Fix:** `libraries` must be an object keyed by strings, otherwise it raises; the handler now sets `restore_unverified` (kind `unreadable`, code `RESTORE_FAILED`) instead of passing. Result: NOT_ASSESSED, never CLEAN. Valid assets are unaffected (control test stays CLEAN).

## R3: root cause and fix
- **Root cause:** `engine/core/osvrunner.py`, `run()`: `if res["errors"]: return res` executed BEFORE the scanner output file was read. Any pre-parse scan error (`NETWORK_ATTEMPT_DETECTED`, `EXIT_CODE`, `NO_DB_LOAD_EVIDENCE`, `ZERO_PACKAGES_SCANNED`) discarded advisory records the scanner had written. Reproduced: three fake-scanner modes each wrote a valid vulnerability record plus one such error; the engine returned SCAN_ERROR with 0 findings and no `PARTIAL_FINDINGS` flag, while the raw JSON in evidence held the vulnerability. (The earlier remediation only covered errors raised after parsing, e.g. package count mismatch.)
- **Fix:** the output is now read best-effort even when pre-parse errors exist. Status stays SCAN_ERROR; the existing orchestrator logic flags the list `PARTIAL_FINDINGS`. No extra error code is added when the output cannot be parsed in that case, and the exit-code/record consistency checks still run only when there was no earlier error (behaviour otherwise unchanged).

## Changed files (all under `vendor/cve-engine/`)
| File | Change | sha256 before | sha256 after |
|---|---|---|---|
| engine/adapters/nuget.py | R2 fix | de6be5466bb8b5cc59970b19aabf360eac64cd2cd382a9cbd9c3facb18e2b263 | f082d4ae3b3ac89baa062349087c6588fa57494af62a39ac564c2bf344248a83 |
| engine/core/osvrunner.py | R3 fix | 8b404b9d1434bd3c8cf2fd376ffa37585d1125416796fc717b4e21dc3f458341 | 69fcabd113cd561d8c53c3ec54677c1b506ecd8237baa6e89fa99bb1c12643f1 |
| tests/fake_osv.py | 3 new fake modes | 6ed60dc534b3fb1ebe24932150bd5ecea54d7481fdd129ae08df3d60feaa53a3 | 0ec902f08ca31241178ff3d11a80b253a3b1a24e3f0379549c57765f66784887 |
| tests/test_engine.py | 3 R3 tests | 67c0934faefbd378a876c54cdc7d62adbb80190b85784301be88d32bca18a12a | 233916e20b7a871b129d83d1548d9a808c21a5816618f535d8d24f5353305a27 |
| tests/test_remediation.py | 1 R2 test (6 malformed shapes) | 34480012b15cb5fe328335b6ae1cab25b53327fb683bc9a40cbe3a04325e5ba5 | d5a463f70a08bdc2324bc7e4a87e7dee556e64593fa2683fa37efec6b821ea74 |

`vendor/MANIFEST.cve-engine.sha256`: exactly those 5 lines changed. Manifest file sha256 before `d8798d3413c37ab9fbf72581a335b8d6536b14736e629889c1116ef1c411d55b`, after `5acb4b992189dc05411bdd0b9b178f98294d4cd7849b4d586d03b6463b49b83a`. All 417 files verify; no files added or removed. Full before/after tree hashes were kept outside the product (session scratchpad).

## Product-side
`tests/test_r2r3_product.py` (4 tests): partial findings under SCAN_ERROR reach report, priority list and tasks and the project stays SCAN_ERROR; an unverified-restore NOT_ASSESSED never becomes CLEAN; engine CLEAN-with-reasons and FINDINGS-without-records are rejected. `tests/test_signed_store.py::test_r2_malformed_restore_assets_never_clean_end_to_end` runs R2 through the real engine and a signed store. No product code change was needed; the product already preserved the engine's decisions.

## Remaining (not in this milestone)
R1, R17; scheduling, hub service, mTLS, offline distribution; installation and release documentation. `test_snapdist.py` needs the lab NuGet database at `<engine>/db/osv-scalibr/NuGet/` (not vendored); it was supplied in an isolated copy only.
