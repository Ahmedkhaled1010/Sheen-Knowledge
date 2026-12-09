# Security Review + CVE 1.0.0-rc1: install and use

One product, one skill: `/security-review`. A single run performs (1) a full-repository static source-code security review, (2) an offline CVE/GHSA dependency scan (NuGet and npm) against a signature-verified database, (3) consolidation and prioritisation, and (4) one `SECURITY-REPORT.md`, one `SECURITY-TASKS.md` and one task file per item. The target project is never modified.

**Status: release candidate for demonstration and pilot evaluation. NOT production ready.** See `KNOWN-LIMITATIONS.md`.

## 1. Requirements
- Windows, Python 3.10+ (tested 3.14.2), Claude Code.
- `python -m pip install cryptography` (signature verification).
- Nothing else is installed. The OSV-Scanner binary (v2.7.1, pinned by SHA-256) ships in `tools\osv-scanner\`.

## 2. Install
1. Unzip/copy this folder anywhere (example `C:\SecurityReview`).
2. `cd C:\SecurityReview` then `python install.py` (checks every file against `MANIFEST.sha256`, checks the scanner hash, writes `config\engine.combined.json` for this location). `python install.py --verify-only` only verifies.
3. Use it either way:
   - **From the folder (simplest):** `cd C:\SecurityReview`, start `claude`, type `/security-review <path-to-project>`.
   - **From anywhere:** `python install.py --user-install` copies the skill and agent into `%USERPROFILE%\.claude`; then run `setx SR_HOME "C:\SecurityReview"` once and open a new terminal.

## 3. Create the signed database store (once per machine; mandatory)
Scans use ONLY a signature-verified snapshot store. Without one, dependency results are NOT_ASSESSED (the source review still runs). Single-machine setup with the bundled snapdist tool (needs internet once to download the OSV dumps; npm is about 220 MB):

```
cd C:\SecurityReview\vendor\cve-engine
set SNAPDIST_KEY_PASSPHRASE=<choose a passphrase>
python -B -E -s -m snapdist keygen --key-out C:\SecurityReview\data\hub.pem --trust-out C:\SecurityReview\data\trust.json
```

Create `C:\SecurityReview\data\hub.json`:

```
{ "root": "C:\\SecurityReview\\data\\store", "trust": "C:\\SecurityReview\\data\\trust.json",
  "key_provider": {"provider": "passphrase-file", "path": "C:\\SecurityReview\\data\\hub.pem"},
  "hub_id": "local-1", "ecosystems": ["NuGet", "npm"] }
```

Download, verify, sign and install the snapshots (run again whenever you want fresher data; updates are manual in this release; `SNAPDIST_KEY_PASSPHRASE` must be set):

```
python -B -E -s -m snapdist hub-update --config C:\SecurityReview\data\hub.json
```

Tell the product where the store is: create `C:\SecurityReview\config\snapshot-store.json` (or point the `SR_STORE_CONFIG` variable at such a file):

```
{ "root": "C:\\SecurityReview\\data\\store", "trust": "C:\\SecurityReview\\data\\trust.json" }
```

Keep `hub.pem` and its passphrase private: whoever holds them can sign databases this machine will trust. A failed update never replaces the installed snapshot; the previous verified version stays active.

## 4. Run
In Claude Code: `/security-review C:\path\to\project` (optional: `--out DIR`, `--no-cve`, `--force`). The skill runs preflight, delegates the source review to the `security-review-agent`, saves its findings to a staging folder outside the output folder, runs the combiner, and summarises the result. Default output: `%USERPROFILE%\Documents\Security-Review-Output\<project>-<UTC time>\` containing `SECURITY-REPORT.md`, `SECURITY-TASKS.md`, `tasks\SEC-###.md`, `combined-results.json`, `RUN-MANIFEST.json`, `evidence\`.

Without Claude: `python -B -I tools\sr.py preflight --root <project>` and `python -B -I tools\sr.py run --root <project> --out <new-folder> [--source-findings findings.json]`. Exit codes: 0 CLEAN and complete, 1 FINDINGS, 2 NOT_ASSESSED/incomplete, 3 SCAN_ERROR, 64 usage error.

## 5. Reading the result
Statuses are never blurred: FINDINGS, CLEAN, NOT_ASSESSED, SCAN_ERROR. CLEAN needs a signed, fresh database, verified restore evidence and a complete scan, and never means "secure". Report section 7 shows the database source, snapshot id and hash, signature status, upstream date, last successful update, last attempt, confirmation time and freshness (warn after 14 days, no CLEAN after 30; stale data still reports findings).

## 6. Safety guarantees in this release
Target read-only; outputs outside the project; signed store required; an unsigned, invalid, untrusted or stale database never gives CLEAN; a failed or unverifiable NuGet restore never gives CLEAN; advisories found alongside a scan error are kept and flagged PARTIAL_FINDINGS; an incomplete scan is never called clean.
