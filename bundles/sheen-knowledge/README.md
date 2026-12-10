# Sheen Knowledge bundle

Reusable engineering workflows and custom workflow steps.

## Quick setup (once per machine)

From the repo root:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

It is safe to re-run; finished parts are skipped. It will:

1. Check git 2.41+, Node.js and Python 3.10+, and offer to install missing ones with `winget` (use `-Yes` to skip the questions).
2. Set up **code-review**: `ocr` CLI, the Claude Code plugin `open-code-review@open-code-review`, and the step.
3. Set up **security-review**: `pip install cryptography`, verify the package in `tools\security-review` against its SHA-256 manifest, and write its config.
4. Create **your own** signing key and signed vulnerability database (OSV, NuGet + npm; internet needed, a few hundred MB). You choose the passphrase; it is never stored. Skip with `-SkipDatabase`.
5. Install **Laya**, the local server the `decision` step needs, into `%USERPROFILE%\laya` (outside the repo; about 1-1.5 GB now plus about 0.8 GB of models on first start). Skip with `-SkipLaya`; change the folder with `-LayaHome`.
6. Install the `security-review` step and run a final preflight.

**Laya requirements** (only needed for the `decision` step):
- About 3 GB free disk on the install drive (use `-LayaHome E:\laya` if C: is short on space).
- About 8 GB of free RAM plus virtual memory when it starts. Close heavy apps first.
- If it fails with "paging file is too small" (error 1455), free space on C: or raise the Windows paging file.
- Internet for about 1.5 GB of install files and about 0.8 GB of model on first start.

**Before using the `decision` step**, start Laya in its own PowerShell window and keep it open:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-laya.ps1
```

The first start downloads the model. Use `-Offline` afterwards. Check with `Invoke-RestMethod http://127.0.0.1:8000/health`. Setup does not start the server; it only installs it.

**You must still have yourself:** Claude Code (signed in with your own account) and Spec Kit (`specify`). The script reports them if missing but does not install them.

Refresh the vulnerability database any time (manual by design): `scripts\setup.ps1 -UpdateDatabase`.

Check it worked:

```powershell
specify workflow step list     # code-review and security-review must appear
ocr --version
```

## Spec Kit bundle + step catalog (optional, unverified)

`bundle.yml` now lists the components under `provides:` (extension `security-review`,
workflows and steps `code-review` and `security-review`). Per the Spec Kit docs a bundle
is a manifest only: it cannot carry code, and custom steps resolve only through a **step
catalog**, not from the `steps\` folder. So:

- `catalog\steps.json` is the step catalog. Regenerate it after ANY change to a step:
  `scripts\build-step-catalog.ps1` (per-file SHA-256; bump the step version too). It is
  only a file until it is pushed and served over HTTPS.
- `scripts\setup.ps1 -UseBundle` registers that catalog and runs `specify bundle install`.
  The `--dev` step installs still run afterwards as a fallback.
- Bundle install does not run scripts, so `setup.ps1` is still needed for tooling
  (ocr, plugin, security package, signing key).

Not verified: the exact catalog/bundle command behavior (`specify` is not installed where this was
written), how workflows and the extension resolve without catalogs, and whether a raw GitHub URL is
accepted as a catalog URL. Run `specify bundle validate --path bundles\sheen-knowledge` first.

## Workflows

| Workflow | Step | Notes |
|---|---|---|
| `workflows\code-review` | `code-review` | AI review of `master...HEAD` with Open Code Review, report only |
| `workflows\security-review` | `security-review` | Dependency CVE scan (NuGet, npm). Pilot. See `steps\security-review\README.md` |

Run, for example: `specify workflow run workflows\code-review\workflow.yml` (check the syntax against your Spec Kit version).

## Things to know

- **security-review is a pilot.** The package is a release candidate and says it is not production ready: engine provenance is unverified, database updates are manual, only NuGet and npm are scanned, Windows only. Details: `tools\security-review\KNOWN-LIMITATIONS.md`.
- **Keep `tools\security-review\data\` private.** It holds your signing key and is git-ignored. Do not copy it to other machines.
- **Do not edit files under `tools\security-review`.** `.gitattributes` keeps bytes unchanged so the hash check passes; any change makes `install.py` report a mismatch.
- **Privacy:** code-review diffs (and security-review source review, if enabled) are sent to Anthropic through your own Claude account.
