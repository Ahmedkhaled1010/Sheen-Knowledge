# Installing Sheen as Spec Kit bundles

Status: the catalog files and the generator exist; **not yet published or tested end to end** (needs the Release below).
The web UI (`scripts\sheen.ps1`, `registry\`) is not part of any bundle: bundles are manifests only. Clone the repo for the UI.

## For the team (after the maintainer has published)

Run once per machine, then once per project. `<raw>` is `https://raw.githubusercontent.com/Ahmedkhaled1010/Sheen-Knowledge/master/catalog`.

```powershell
specify bundle catalog add <raw>/bundles.json --id sheen --policy install-allowed
specify workflow step catalog add <raw>/steps.json --name sheen
specify workflow catalog add <raw>/workflows.json --name sheen

specify bundle install sheen-qc        # or sheen-dev, sheen-core, ... (every role bundle includes sheen-core)
```

The `security-review` extension is not part of any bundle (its catalog is discovery-only). Install it separately, once per project, from your clone of this repo:

```powershell
specify extension add --dev <path-to>\Sheen-Knowledge\.specify\extensions\security-review
specify extension list     # should show Security Review (v2.0.0), Enabled
```

(`scripts\setup.ps1` does not install the extension. It sets up the `security-review` workflow's package, vulnerability database and steps.)

## For the maintainer: publish a new version

1. Change the workflows/bundles and **bump each changed bundle's version** in its `bundle.yml`.
2. Regenerate the catalogs (writes `catalog\workflows.json`, `catalog\bundles.json`, and the zips in `dist\`):
   ```powershell
   & "$env:APPDATA\uv\tools\specify-cli\Scripts\python.exe" -I scripts\build_catalogs.py --tag bundles-v0.2.0
   ```
   If steps changed, also run `scripts\build-step-catalog.ps1`.
3. Merge to `master` (the catalog URLs point at `master`).
4. Create the GitHub Release `bundles-v0.2.0` and attach every zip from `dist\` **unchanged**. Rebuilding changes the hashes.
5. Test on a clean folder: the three `catalog add` commands, then `specify bundle install sheen-qc`.
