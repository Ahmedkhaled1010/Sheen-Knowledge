"""Project discovery: which ecosystems and components exist, and whether dependency evidence is present.

Read-only. Presence of a lockfile is NOT validity: validity is decided by the CVE engine.
"""
import os
import re

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", ".tox", "__pycache__",
    "bin", "obj", "dist", "build", "target", ".idea", ".vs", ".claude", ".mypy_cache",
    ".pytest_cache", "site-packages",
}
MAX_FILES = 300000

# (ecosystem, predicate on lower-case file name)
ECOSYSTEM_RULES = [
    ("nuget", lambda n: n.endswith((".csproj", ".fsproj", ".vbproj"))),
    ("nuget-legacy", lambda n: n == "packages.config"),
    ("npm", lambda n: n == "package.json"),
    ("pypi", lambda n: n in ("pyproject.toml", "pipfile", "pipfile.lock", "poetry.lock", "setup.py")
        or (n.startswith("requirements") and n.endswith(".txt"))),
    ("maven", lambda n: n == "pom.xml"),
    ("gradle", lambda n: n in ("build.gradle", "build.gradle.kts")),
    ("go", lambda n: n == "go.mod"),
    ("cargo", lambda n: n == "cargo.toml"),
    ("composer", lambda n: n == "composer.json"),
    ("rubygems", lambda n: n == "gemfile"),
    ("pub", lambda n: n == "pubspec.yaml"),
    ("swift", lambda n: n == "package.swift"),
    ("cocoapods", lambda n: n == "podfile"),
]

# Components that carry dependencies or versions but are outside the CVE engine's ecosystems.
COMPONENT_RULES = [
    ("container-images", lambda n, d: n == "dockerfile" or n.startswith("dockerfile.") or n.endswith(".dockerfile")),
    ("compose-images", lambda n, d: n.startswith("docker-compose") and n.endswith((".yml", ".yaml"))),
    ("ci-actions", lambda n, d: d.replace("\\", "/").endswith(".github/workflows") and n.endswith((".yml", ".yaml"))),
    ("frontend-libman", lambda n, d: n == "libman.json"),
    ("iac-bicep", lambda n, d: n.endswith(".bicep")),
    ("iac-terraform", lambda n, d: n.endswith(".tf")),
]


def detect(root, supported):
    """Walk root and return a detection record. `supported` is the set of engine-supported ecosystems."""
    root = os.path.abspath(root)
    manifests, components = [], []
    skipped, n_files, truncated = set(), 0, False
    for dirpath, dirnames, filenames in os.walk(root):
        keep = []
        for d in dirnames:
            if d.lower() in SKIP_DIRS and d != ".github":
                skipped.add(os.path.relpath(os.path.join(dirpath, d), root).replace("\\", "/"))
            else:
                keep.append(d)
        dirnames[:] = sorted(keep)
        for fn in sorted(filenames):
            n_files += 1
            if n_files > MAX_FILES:
                truncated = True
                break
            low = fn.lower()
            rel = os.path.relpath(os.path.join(dirpath, fn), root).replace("\\", "/")
            for eco, pred in ECOSYSTEM_RULES:
                if pred(low):
                    manifests.append({"ecosystem": eco, "path": rel, "supported": eco in supported})
                    break
            for kind, pred in COMPONENT_RULES:
                if pred(low, dirpath):
                    components.append({"kind": kind, "path": rel})
        if truncated:
            break
    ecos = {}
    for m in manifests:
        ecos[m["ecosystem"]] = ecos.get(m["ecosystem"], 0) + 1
    return {
        "root": root,
        "manifests": manifests,
        "ecosystems": dict(sorted(ecos.items())),
        "supported_found": sorted({m["ecosystem"] for m in manifests if m["supported"]}),
        "unsupported_found": sorted({m["ecosystem"] for m in manifests if not m["supported"]}),
        "components": components,
        "skipped_dirs": sorted(skipped),
        "files_seen": n_files,
        "truncated": truncated,
    }


def evidence_presence(root, manifests):
    """Preliminary evidence presence per supported manifest (existence only, never validity)."""
    out = []
    for m in manifests:
        d = os.path.dirname(os.path.join(root, m["path"]))
        if m["ecosystem"] == "nuget":
            lock = os.path.isfile(os.path.join(d, "packages.lock.json"))
            assets = os.path.isfile(os.path.join(d, "obj", "project.assets.json"))
            out.append({"path": m["path"], "ecosystem": "nuget", "lockfile": lock, "restore_assets": assets,
                        "present": lock and assets})
        elif m["ecosystem"] == "npm":
            lock = os.path.isfile(os.path.join(d, "package-lock.json")) or os.path.isfile(os.path.join(d, "npm-shrinkwrap.json"))
            out.append({"path": m["path"], "ecosystem": "npm", "lockfile": lock, "restore_assets": None, "present": lock})
    return out


_TEST_SEG = re.compile(r"(^|[._-])tests?($|[._-])")


def is_test_path(path, extra_markers=()):
    """True when any directory segment looks like test code (UnitTests, tests, Foo.Tests, ...)."""
    segs = [s.lower() for s in path.replace("\\", "/").split("/") if s]
    markers = {m.lower() for m in extra_markers}
    for s in segs:
        if s.endswith("tests") or s.startswith("test") or _TEST_SEG.search(s) or s in markers:
            return True
    return False
