# Known limitations and deferred features (1.0.0-rc1)

Not production ready. Demonstration and pilot evaluation only.

## Deferred by decision (not built or not enabled in this release)
- Automatic/scheduled database updates: updates are manual (`snapdist hub-update`). Scheduler scripts exist in the vendored snapdist but were never registered or executed.
- Hub/client infrastructure, LAN distribution with mutual TLS, the offline-bundle workflow and distribution status reporting: code exists in the vendored snapdist (lab-tested) but is not part of the supported RC workflow and was not validated across machines.
- Advanced key management (offline root key, trust bundles, rotation, revocation, recovery): the RC uses one local signing key with a static trust file. Real key custody (DPAPI/HSM, offline root) is not validated.
- New scanning capabilities: no reachability analysis; no container/IaC/CI/front-end-library scanning (reported as NOT_ASSESSED gaps). Only NuGet and npm dependencies are scanned; other ecosystems are NOT_ASSESSED.

## Blockers R1 and R17
Both concern the pilot hierarchy (root-signed trust bundle) and emergency key revocation/re-signing, which this RC does not use. They are documented as known limitations; no new development was done on them. Regression tests for them exist in the vendored `test_remediation.py` and passed in the earlier engine run, but this release does not claim they are closed. Fixed in this RC cycle: R2 (malformed restore evidence could yield CLEAN) and R3 (advisories dropped on a co-occurring scan error); see `docs/MILESTONE-2-R2-R3.md`.

## Other limitations
- Source review is static and AI-performed (`security-review-agent`); first-pass severity may be overstated; the optional second validation pass is instructions only. Findings are not dynamically tested.
- Engine provenance is not verified and is no longer byte-identical to its lab source (two documented fixes).
- The database comes from OSV, which publishes no signature: trust rests on TLS, transfer hashes and your local signing key. Results are version-range matches only.
- Windows only (pinned scanner binary). Tested on Python 3.14.2. The skill was exercised from a development folder; the `--user-install` path was not exercised.
- `tests\` in this package need the lab database layout for some real-engine tests (they skip otherwise). The full regression suite was run in the development tree (`docs/RC-TEST-RESULTS.md`).
