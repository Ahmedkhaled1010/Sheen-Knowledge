"""Installer / verifier for Security Review + CVE 1.0.0-rc1.  python install.py [--verify-only] [--user-install]

1. Verifies every shipped file against MANIFEST.sha256 (SHA-256) and the pinned OSV-Scanner hash.
2. Writes config/engine.combined.json with absolute paths for THIS folder (from config/engine.combined.template.json).
3. Checks Python (>= 3.10) and the 'cryptography' package (needed for signature verification).
4. --user-install: copies the /security-review skill and its agent into ~/.claude (skills/ and agents/) and prints the SR_HOME value to set.
Nothing else is modified. It never touches a target project, never downloads anything and never runs a scan.
"""
import hashlib
import os
import shutil
import sys

HOME = os.path.dirname(os.path.abspath(__file__))
GENERATED = {"config/engine.combined.json", "config/snapshot-store.json"}      # plus everything under data/ (your keys and store)
PINNED = "7121dcf420aefbbf89a7f0050c4d3094e079ff93afd334dfc96f16b02ec85800"


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def verify():
    problems, expected = [], {}
    mp = os.path.join(HOME, "MANIFEST.sha256")
    if not os.path.isfile(mp):
        return ["MANIFEST.sha256 is missing"]
    for line in open(mp, encoding="utf-8"):
        line = line.rstrip("\n")
        if line.strip():
            d, n = line.split(" ", 1)
            expected[n.lstrip("*").strip()] = d
    for n, d in expected.items():
        p = os.path.join(HOME, n)
        if not os.path.isfile(p):
            problems.append("missing: " + n)
        elif sha(p) != d:
            problems.append("hash mismatch: " + n)
    for dp, dn, fns in os.walk(HOME):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for fn in fns:
            rel = os.path.relpath(os.path.join(dp, fn), HOME).replace("\\", "/")
            if rel not in expected and rel not in GENERATED and not rel.startswith("data/") and rel != "MANIFEST.sha256" and not fn.endswith(".pyc"):
                problems.append("unexpected file: " + rel)
    return problems


def main(argv):
    ok = True
    probs = verify()
    print("[%s] manifest: %s" % ("ok" if not probs else "FAIL", "all files match MANIFEST.sha256" if not probs else "; ".join(probs[:8])))
    ok &= not probs
    exe = os.path.join(HOME, "tools", "osv-scanner", "osv-scanner_windows_amd64.exe")
    good = os.path.isfile(exe) and sha(exe) == PINNED
    print("[%s] scanner: pinned sha256 %s" % ("ok" if good else "FAIL", PINNED[:12]))
    ok &= good
    py = sys.version_info >= (3, 10)
    print("[%s] python %s (>= 3.10 required)" % ("ok" if py else "FAIL", sys.version.split()[0]))
    ok &= py
    try:
        import cryptography  # noqa: F401
        crypto = True
    except ImportError:
        crypto = False
    print("[%s] 'cryptography' package (signature verification): %s" % ("ok" if crypto else "FAIL", "present" if crypto else "missing: run  python -m pip install cryptography"))
    ok &= crypto
    if "--verify-only" in argv:
        return 0 if ok else 1
    if not ok:
        print("Not configuring: fix the failures above first.")
        return 1
    import json
    with open(os.path.join(HOME, "config", "engine.combined.template.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    cfg = {k: (os.path.normpath(v.replace("@SR_HOME@", HOME)) if isinstance(v, str) and "@SR_HOME@" in v else v) for k, v in cfg.items()}
    with open(os.path.join(HOME, "config", "engine.combined.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    if not os.path.isfile(cfg["osv_exe"]):
        print("[FAIL] scanner not found at %s" % cfg["osv_exe"])
        return 1
    print("[ok] wrote config/engine.combined.json for %s" % HOME)
    if "--user-install" in argv:
        cl = os.path.join(os.path.expanduser("~"), ".claude")
        for src, dst in ((os.path.join(HOME, ".claude", "skills", "security-review"), os.path.join(cl, "skills", "security-review")),
                         (os.path.join(HOME, ".claude", "agents", "security-review-agent.md"), os.path.join(cl, "agents", "security-review-agent.md"))):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.isdir(src):
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(src, dst)
            print("[ok] installed %s" % dst)
        print("Now set the environment variable (new terminals only):\n    setx SR_HOME \"%s\"" % HOME)
    else:
        print("Run Claude Code FROM this folder (cd \"%s\") and type /security-review <target-path>.  (Use --user-install to use it from any folder.)" % HOME)
    print("Next: create the signed database store (INSTALL-AND-USAGE.md, section 3). Without it dependency results are NOT_ASSESSED by design.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
