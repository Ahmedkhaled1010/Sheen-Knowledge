# Hub and clients: signed snapshot store (milestone 1 of the final product)

**Release status: NOT PRODUCTION READY. Release candidate not yet reached.** Only milestone 1 (signed store integrated into scan, preflight and report) is implemented. Hub scheduling, LAN mTLS, offline bundles and the Stage 7/8 blockers are NOT yet integrated or validated; see "Remaining work".

## What changed in milestone 1

- `tools/store_info.py` (new): read-only subprocess helper. It resolves the signed store with the vendored engine's own `snapshot.resolve` (snapdist) and prints JSON. The orchestrator still never imports the vendored engine, and the vendored tree is unmodified (its manifest still verifies).
- `tools/srcombined/cve.py`: `load_store_config`, `effective_engine_config` (snapshot_store wired into the engine config used for the scan and saved as `evidence/cve/engine-config.effective.json`), `database_info`, and prerequisites that use the store. New CLEAN guard `COMBINER_GUARD_UNVERIFIED_DB`.
- `config/combined.json`: new `snapshot` block (`require_signed: true`, `store_config`, `store_config_env`). Disclosure text updated.
- Report (`SECURITY-REPORT.md` section 7), `combined-results.json` and `RUN-MANIFEST.json` now carry, per ecosystem: source, snapshot id/sequence, SHA-256, signature verified, upstream last-modified, last successful local update, last update attempt and result, confirmation timestamp, freshness and reason.

## Rules now enforced

1. Scans use only signature-verified snapshots. With no store configured (or a named config that is missing or malformed) the dependency component is NOT_ASSESSED (`PREREQUISITE_SNAPSHOT_STORE`) and the engine is not run.
2. An invalid store (tampered zip, tampered manifest, unpinned signer) is NOT_ASSESSED (`PREREQUISITE_DATABASE_<ECO>`).
3. A stale snapshot still reports findings but never CLEAN. An unsigned snapshot never yields CLEAN.
4. If the active version fails verification the engine falls back to the newest fully valid version (last known-good); the report shows `source: fallback`.
5. `snapshot.require_signed=false` is an explicit legacy mode for the old unsigned lab layout: findings are reported, CLEAN is impossible.

## Per-machine store configuration

Create `config/snapshot-store.json` (or point `SR_STORE_CONFIG` at a file). Relative paths resolve against the file:

```json
{ "root": "C:\\ProgramData\\SecurityReview\\store", "trust": "C:\\ProgramData\\SecurityReview\\trust.json" }
```

Pilot mode (root-signed trust bundle, revocation via bundle): `{ "root": "...", "trust_bundle": "...", "root_pub": "<base64 pinned root public key>" }`. Optional `thresholds`. The store folder is maintained by snapdist (`python -I -s -m snapdist hub-update|agent-pull|import-bundle --config <snapdist config>` from `vendor/cve-engine`). Use test keys only until real key custody exists.

## Tests (milestone 1)

`tests/test_signed_store.py` (11 tests, real vendored Hub and engine, throw-away keys, local fake upstream): end-to-end signed scan keeps FINDINGS/CLEAN semantics and shows full provenance; preflight uses the store; no store, missing or malformed config, tampered zip, tampered manifest and unpinned signer all give NOT_ASSESSED with no CLEAN (and no engine run when no store); a 40-day-old signed snapshot reports findings but no CLEAN; a destroyed active version falls back to the last known-good; an unsigned snapshot is never CLEAN. Existing 54 tests still pass after stub adaptation (full run: 69 tests OK).

## Remaining work (not done, not claimed)

R1 (pilot controls in the packaged CLI), R2/R3 (NuGet CLEAN gate, dropped FINDINGS; both live in the vendored engine, so fixing them means changing vendored code and its manifest, which needs an explicit decision), R17 (re-signing after emergency revocation); product-level hub command and daily scheduled task with a least-privilege account (register/unregister scripts exist only as generated, unexecuted output); mTLS LAN pull; offline bundle export/import and distribution status reporting; key management, rotation and recovery documentation; install/hub/client/offline instructions; release notes; scheduler registration in a disposable environment; multi-machine validation.
