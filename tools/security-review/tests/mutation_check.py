"""Mutation sanity check: break each guard in a scratch COPY of the product and require the tests to fail.
Usage: python -B tests/mutation_check.py <product-folder>   (the product itself is never modified)."""
import os
import shutil
import subprocess
import sys
import tempfile

SRC = sys.argv[1]
MUT = [
    ("guard_project removed (CLEAN accepted blindly)", "tools/srcombined/cve.py",
     "    st = p[\"status\"]\n    eco = OSV_NAME", "    return p[\"status\"], []\n    st = p[\"status\"]\n    eco = OSV_NAME"),
    ("rollup ignores incompleteness", "tools/srcombined/model.py",
     "complete = bool(items) and all(c for _s, c in items) and counts[NOT_ASSESSED] == 0 and counts[SCAN_ERROR] == 0",
     "complete = True"),
    ("output-inside-project guard removed", "tools/srcombined/cli.py",
     "    if _inside(out, root) or _inside(root, out):", "    if False:"),
    ("source CLEAN without complete coverage", "tools/srcombined/source.py",
     "    elif complete:\n        status = CLEAN", "    elif True:\n        status = CLEAN"),
    ("unsupported ecosystem no longer a gap", "tools/srcombined/cve.py",
     "    items = [(x[\"status\"], True) for x in projects] + [(NOT_ASSESSED, False) for _ in gaps]",
     "    items = [(x[\"status\"], True) for x in projects]"),
    ("evidence file check disabled", "tools/srcombined/source.py",
     "    if not os.path.isfile(full):\n        return \"missing_file\", \"file not found\"", "    if False:\n        return \"missing_file\", \"file not found\""),
    ("secret redaction disabled", "tools/srcombined/source.py",
     "    out = SECRET_RE.sub(sub, text)", "    out = text"),
    ("stale DB accepted as clean", "tools/srcombined/cve.py",
     "if snap.get(\"freshness\") not in (\"ok\", \"warn\") or not snap.get(\"ok\"):", "if False:"),
    ("summary consistency check removed", "tools/srcombined/cve.py",
     "    if rep.get(\"summary\") != count:", "    if False:"),
    ("--force deletes unmarked folders (marker check removed)", "tools/srcombined/cli.py",
     "        if not os.path.isfile(marker):\n            raise UsageError(", "        if False:\n            raise UsageError("),
    ("test-only dependency treated as production", "tools/srcombined/merge.py",
     "table = \"dependency_test\" if set(u[\"scopes\"]) == {\"test\"} else \"dependency_production\"", "table = \"dependency_production\""),
    ("every advisory gets own task (no package grouping)", "tools/srcombined/merge.py",
     "groups.setdefault((u[\"ecosystem\"], u[\"package\"], u[\"installed_version\"]), []).append(u)",
     "groups.setdefault((u[\"ecosystem\"], u[\"package\"], u[\"installed_version\"], u[\"advisory_id\"]), []).append(u)"),
]
survived = []
for name, rel, old, new in MUT:
    d = tempfile.mkdtemp(prefix="mut_")
    try:
        shutil.copytree(SRC, os.path.join(d, "p"), ignore=shutil.ignore_patterns("__pycache__", ".git"))
        f = os.path.join(d, "p", rel)
        s = open(f, encoding="utf-8").read()
        if old not in s:
            print("PATTERN NOT FOUND:", name)
            survived.append(name + " (pattern)")
            continue
        open(f, "w", encoding="utf-8").write(s.replace(old, new, 1))
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_combined.py"],
                           cwd=os.path.join(d, "p"), capture_output=True, text=True, timeout=600)
        killed = r.returncode != 0
        print(("KILLED   " if killed else "SURVIVED ") + name)
        if not killed:
            survived.append(name)
    finally:
        shutil.rmtree(d, ignore_errors=True)
print("survivors:", survived)
