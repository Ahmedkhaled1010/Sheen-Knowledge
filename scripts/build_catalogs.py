"""Generate catalog/workflows.json and catalog/bundles.json (Spec Kit catalogs for Sheen).

Run with the Python that has PyYAML (Spec Kit's own), from anywhere:
  <specify-python> scripts/build_catalogs.py --tag bundles-v0.2.0 [--ref master] [--repo owner/name]

- workflows.json: one entry per non-empty workflows/*/workflow.yml, pinned by SHA-256 of the
  LF-normalized file (what GitHub serves), URL = raw.githubusercontent.com/<repo>/<ref>/...
- bundles.json: runs `specify bundle build` for every bundles/*/bundle.yml into dist/ (git-ignored),
  pins each zip by SHA-256, URL = GitHub Release asset for --tag.
  Upload the zips in dist/ to that release UNCHANGED, or the hash check fails.

This only writes files. Publishing (push, release) is a separate, deliberate action.
Re-run after ANY change to a workflow or bundle, and bump its version.
"""
import argparse, hashlib, json, re, shutil, subprocess, sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def lf_sha(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def repo_from_origin() -> str:
    url = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"],
                         capture_output=True, text=True, check=True).stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(\.git)?$", url)
    if not m:
        sys.exit(f"Could not derive owner/name from remote '{url}'. Pass --repo.")
    return m.group(1)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(obj, indent=2) + "\n").encode("utf-8"))  # UTF-8, no BOM, LF


def build_workflows(repo: str, ref: str) -> int:
    base = f"https://raw.githubusercontent.com/{repo}/{ref}"
    entries = {}
    for yml in sorted((ROOT / "workflows").glob("*/workflow.yml")):
        data = yml.read_bytes()
        if not data.strip():
            print(f"[skip] {yml.parent.name}: empty placeholder")
            continue
        doc = yaml.safe_load(data)
        w = doc["workflow"]
        entries[w["id"]] = {
            "id": w["id"], "name": w.get("name", w["id"]), "version": str(w["version"]),
            "description": (doc.get("x-sheen") or {}).get("summary") or w.get("description", ""),
            "url": f"{base}/workflows/{yml.parent.name}/workflow.yml", "sha256": lf_sha(data),
        }
        print(f"[ok]   workflow {w['id']} {w['version']}")
    write_json(ROOT / "catalog" / "workflows.json", {"schema_version": "1.0", "workflows": entries})
    return len(entries)


def build_bundles(repo: str, tag: str, specify: str) -> int:
    dist = ROOT / "dist"
    if dist.exists():
        shutil.rmtree(dist)
    dist.mkdir()
    entries = {}
    for yml in sorted((ROOT / "bundles").glob("*/bundle.yml")):
        doc = yaml.safe_load(yml.read_bytes())
        b, prov = doc["bundle"], doc.get("provides") or {}
        subprocess.run([specify, "bundle", "build", "--path", str(yml.parent), "--output", str(dist)],
                       check=True, capture_output=True)
        zp = dist / f"{b['id']}-{b['version']}.zip"
        if not zp.exists():
            sys.exit(f"Expected {zp} after build; got: {[p.name for p in dist.iterdir()]}")
        entries[b["id"]] = {
            "id": b["id"], "name": b["name"], "version": str(b["version"]), "role": b.get("role", ""),
            "description": b.get("description", ""), "author": b.get("author", ""),
            "license": b.get("license", ""),
            "download_url": f"https://github.com/{repo}/releases/download/{tag}/{zp.name}",
            "sha256": hashlib.sha256(zp.read_bytes()).hexdigest(),
            "requires": {"speckit_version": (doc.get("requires") or {}).get("speckit_version", "")},
            "provides": {k: len(v) for k, v in prov.items()},
            "tags": doc.get("tags") or [], "verified": False,
        }
        print(f"[ok]   bundle {b['id']} {b['version']}")
    # A bundle that pins another bundle must pin the version this catalog advertises,
    # or `specify bundle install` fails ("pins X 0.1.0, but catalog offers 0.1.1").
    stale = []
    for yml in sorted((ROOT / "bundles").glob("*/bundle.yml")):
        doc = yaml.safe_load(yml.read_bytes())
        for ref in (doc.get("provides") or {}).get("bundles", []) or []:
            have = entries.get(ref["id"], {}).get("version")
            if have != str(ref["version"]):
                stale.append(f"{doc['bundle']['id']} pins {ref['id']} {ref['version']}, catalog has {have}")
    if stale:
        sys.exit("Stale bundle pins:\n  " + "\n  ".join(stale))
    write_json(ROOT / "catalog" / "bundles.json", {"schema_version": "1.0", "bundles": entries})
    return len(entries)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tag", required=True, help="GitHub Release tag that will hold the bundle zips")
    ap.add_argument("--ref", default="master", help="git ref for workflow raw URLs (a tag is safer)")
    ap.add_argument("--repo", help="owner/name (default: from the origin remote)")
    ap.add_argument("--specify", default="specify", help="path to the specify executable")
    a = ap.parse_args()
    repo = a.repo or repo_from_origin()
    nw = build_workflows(repo, a.ref)
    nb = build_bundles(repo, a.tag, a.specify)
    base = f"https://raw.githubusercontent.com/{repo}/{a.ref}/catalog"
    print(f"\n{nw} workflows, {nb} bundles. Zips are in {ROOT / 'dist'}.")
    print(f"Catalog URLs once pushed:\n  {base}/bundles.json\n  {base}/steps.json\n  {base}/workflows.json")


if __name__ == "__main__":
    main()
