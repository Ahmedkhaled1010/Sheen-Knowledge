"""Test helpers: temporary projects and a stub CVE engine (so combiner logic is tested without the real scanner)."""
import copy
import hashlib
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PRODUCT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PRODUCT, "tools"))

from srcombined import cli  # noqa: E402

os.environ.pop("SR_STORE_CONFIG", None)      # tests must never pick up a developer's real store configuration
_orig_load_cfg = cli.load_cfg


def _stub_mode_cfg(path=None):
    """Stub-engine tests exercise the combiner logic with a stub engine that has no signed store. They run the product config in the explicit
    legacy mode (snapshot.require_signed=false); the stub's snapshots claim signature_ok=True, as the signed engine would. Signed-store
    behaviour is tested separately (tests/test_signed_store.py) with the unmodified product configuration."""
    cfg = _orig_load_cfg(path)
    cfg["snapshot"] = dict(cfg.get("snapshot") or {}, require_signed=False, store_config="config/__no_store_in_tests__.json")
    return cfg


def product_cfg_without_machine_store(path=None):
    """The unmodified product configuration, except that a store configured on THIS machine (config/snapshot-store.json) is ignored, so tests are
    independent of the installation they run in. Tests that need a store name it explicitly through SR_STORE_CONFIG."""
    cfg = _orig_load_cfg(path)
    cfg["snapshot"] = dict(cfg.get("snapshot") or {}, store_config="config/__no_store_in_tests__.json")
    return cfg


cli.load_cfg = _stub_mode_cfg

STUB_RUN = r'''
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
S = json.load(open(os.path.join(HERE, "stub.json"), encoding="utf-8"))
cmd = sys.argv[1]
if cmd == "snapshot-info":
    if S.get("snapshot_exit", 0):
        sys.exit(S["snapshot_exit"])
    print(json.dumps(S["snapshot"], indent=1))
    sys.exit(0)
if cmd == "scan":
    out = sys.argv[sys.argv.index("--out") + 1]
    ev = sys.argv[sys.argv.index("--evidence-dir") + 1]
    os.makedirs(os.path.join(ev, "osv"), exist_ok=True)
    for p in S["report"].get("projects", []):
        f = (p.get("scanner") or {}).get("json_file")
        if f:
            open(os.path.join(ev, "osv", f), "w").write("{}")
    json.dump(S["report"], open(out, "w", encoding="utf-8"))
    sys.exit(S.get("scan_exit", 0))
sys.exit(9)
'''


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()


def tree_hash(root):
    """Hash of every file (path + content) below root, ignoring __pycache__."""
    h = hashlib.sha256()
    for dp, dn, fns in os.walk(root):
        dn[:] = sorted(d for d in dn if d != "__pycache__")
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            h.update(os.path.relpath(p, root).encode())
            h.update(sha(p).encode())
    return h.hexdigest()


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def snapshot(freshness="ok", ok=True, age=3.0, signed=True):
    return {"ecosystem": "NuGet", "ok": ok, "signature_ok": signed, "code": None, "detail": "sha256 verified; 10 records", "age_days": age, "freshness": freshness,
            "meta": {"sha256": "ab" * 32, "last_modified": "2026-11-20T00:00:00Z", "record_count": 10}}


def finding(pkg="Foo.Bar", ver="1.0.0", adv="GHSA-aaaa-bbbb-cccc", sev="HIGH", cve="CVE-2024-0001", fixed=("1.0.1",), kind="direct", aliases=None):
    return {"project": "x", "ecosystem": "nuget", "package": pkg, "resolved_version": ver, "dependency_kind": kind, "dev_dependency": None,
            "advisory_id": adv, "aliases": aliases if aliases is not None else [cve], "summary": "test advisory",
            "severity": {"label": sev, "score": 7.5, "vector": "CVSS:3.1/AV:N", "basis": "database label"},
            "affected_ranges": [">=1.0.0 <1.0.1"], "fixed_versions": list(fixed), "references": [{"type": "WEB", "url": "https://example.test/adv"}],
            "published": "2024-01-01T00:00:00Z", "modified": "2024-01-02T00:00:00Z", "source": "stub", "snapshot": {"sha256": "ab" * 32, "last_modified": "x", "age_days": 3.0},
            "evidence": {"lockfile": "packages.lock.json", "scanner_output": "out.json"}, "assessment": "range match", "reachability": "not assessed"}


def project(pid, status, findings=(), reasons=(), scanned=5, db_loaded=True, net=0, eco="nuget"):
    return {"id": pid, "path": pid, "ecosystem": eco, "status": status, "reasons": list(reasons), "limitations": [], "input_files": {"packages.lock.json": "00"},
            "packages_expected": scanned, "packages_scanned": scanned if status in ("FINDINGS", "CLEAN") else None, "withdrawn_ignored": 0,
            "scanner": {"exit_code": 1 if status == "FINDINGS" else 0, "db_loaded": db_loaded, "network_attempts": net, "json_file": pid.replace("/", "_") + ".osv.json"} if status in ("FINDINGS", "CLEAN") else {},
            "findings": [dict(f, project=pid) for f in findings]}


def report(projects, snap_fresh="ok", offline=True, tool_ok=True, summary=None):
    cnt = {s: sum(1 for p in projects if p["status"] == s) for s in ("FINDINGS", "CLEAN", "NOT_ASSESSED", "SCAN_ERROR")}
    return {"schema_version": "1", "engine": {"version": "9.9.9-stub"}, "run": {"started": "2026-01-01T00:00:00Z", "offline": offline, "root": "x"},
            "tool": {"name": "osv-scanner", "version": "0", "path": "x", "sha256": "cd" * 32, "expected_sha256": "cd" * 32, "ok": tool_ok, "detail": ""},
            "snapshots": {"NuGet": snapshot(snap_fresh)}, "summary": summary or cnt, "projects": projects}


class Env:
    """A temp workspace: project dir, output dir, stub engine dir."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="srctest_")
        self.base = self.tmp.name
        self.proj = os.path.join(self.base, "proj")
        self.out = os.path.join(self.base, "out")
        self.eng = os.path.join(self.base, "engine")
        os.makedirs(self.proj)
        self.exe = write(os.path.join(self.base, "osv.exe"), "stub scanner")
        write(os.path.join(self.eng, "run.py"), STUB_RUN)
        write(os.path.join(self.eng, "engine", "__init__.py"), 'ENGINE_VERSION = "9.9.9-stub"\n')
        self.cfg_path = os.path.join(self.base, "engine.json")
        self.set_engine_cfg()
        self.stub({"snapshot": snapshot(), "report": report([])})

    def cleanup(self):
        self.tmp.cleanup()

    def set_engine_cfg(self, exe=None, sha_override=None):
        exe = exe or self.exe
        write(self.cfg_path, json.dumps({"osv_version": "0", "osv_exe": exe, "osv_sha256": sha_override or (sha(exe) if os.path.isfile(exe) else "00"),
                                         "db_root": self.base, "allowed_exit_codes": [0, 1], "scan_timeout_s": 60, "thresholds": {"warn_days": 14, "stale_days": 30}}))

    def stub(self, d):
        write(os.path.join(self.eng, "stub.json"), json.dumps(d))

    def csproj(self, rel):
        return write(os.path.join(self.proj, rel), "<Project Sdk='Microsoft.NET.Sdk'/>")

    def run(self, *extra, source=None, no_cve=False, force=False):
        args = ["run", "--root", self.proj, "--out", self.out, "--engine-dir", self.eng, "--engine-config", self.cfg_path]
        if source:
            args += ["--source-findings", source]
        if no_cve:
            args += ["--no-cve"]
        if force:
            args += ["--force"]
        args += list(extra)
        code = cli.main(args)
        results = None
        rp = os.path.join(self.out, "combined-results.json")
        if os.path.isfile(rp):
            with open(rp, encoding="utf-8") as fh:
                results = json.load(fh)
        return code, results


def source_doc(findings=None, mode="full", coverage="all", extra_cov=None):
    cfg = cli.load_cfg()
    areas = cfg["required_source_areas"]
    cov = [{"area": a, "status": "Reviewed", "reason": ""} for a in areas] if coverage == "all" else list(coverage)
    cov += extra_cov or []
    return {"schema": "sr.source/1", "reviewer": {"name": "test"}, "scope": {"mode": mode, "paths_reviewed": ["."], "excluded": [], "limitations": []},
            "coverage": cov, "findings": findings or []}


def sfinding(fid="F-01", sev="HIGH", conf="CONFIRMED", file="a/a.cs", line=1, excerpt=None, **kw):
    d = {"id": fid, "title": "Title " + fid, "severity": sev, "confidence": conf, "evidence": [{"file": file, "line": line}]}
    if excerpt:
        d["evidence"][0]["excerpt"] = excerpt
    d.update(kw)
    return d


def rd(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def deepcopy(x):
    return copy.deepcopy(x)
