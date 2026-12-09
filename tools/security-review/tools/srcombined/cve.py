"""CVE engine wrapper: prerequisites, invocation, validation and normalization of the engine report.

The engine is reused unchanged (vendored copy). This module only calls its CLI (`snapshot-info`, `scan`),
never imports it, never lets it touch the network, and never lets it write inside the target project.
Rules enforced here on top of the engine:
  * CLEAN is only accepted when the engine's own evidence fields support it and the database is not stale.
  * Anything inconsistent becomes SCAN_ERROR; missing prerequisites become NOT_ASSESSED.
  * Unsupported ecosystems and uncovered components are explicit gaps, never silent.
"""
import hashlib
import json
import os
import re
import subprocess
import sys

from . import detect as detect_mod
from .model import CLEAN, FINDINGS, NOT_ASSESSED, SCAN_ERROR, STATUSES, load_json, rollup

OSV_NAME = {"nuget": "NuGet", "npm": "npm"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_manifest(base_dir, manifest_path):
    """Verify a vendored tree against a sha256sum-style manifest. Returns (ok, problems)."""
    problems = []
    expected = {}
    try:
        with open(manifest_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if not line.strip():
                    continue
                digest, name = line.split(" ", 1)
                name = name.lstrip("*").lstrip()
                if name.startswith("./"):
                    name = name[2:]
                expected[name] = digest
    except OSError as e:
        return False, ["manifest unreadable: %s" % e]
    for name, digest in expected.items():
        p = os.path.join(base_dir, name)
        if not os.path.isfile(p):
            problems.append("missing: " + name)
        elif sha256_file(p) != digest:
            problems.append("hash mismatch: " + name)
    for dp, dn, fns in os.walk(base_dir):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for fn in fns:
            if fn.endswith(".pyc"):
                continue
            rel = os.path.relpath(os.path.join(dp, fn), base_dir).replace("\\", "/")
            if rel not in expected:
                problems.append("unexpected file: " + rel)
    return (not problems), problems


def _py():
    return sys.executable or "python"


def _decode_stream(text):
    dec, i, out = json.JSONDecoder(), 0, []
    text = text or ""
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        obj, i = dec.raw_decode(text, i)
        out.append(obj)
    return out


def _engine_version(engine_dir):
    try:
        with open(os.path.join(engine_dir, "engine", "__init__.py"), encoding="utf-8") as fh:
            m = re.search(r'ENGINE_VERSION\s*=\s*"([^"]+)"', fh.read())
            return m.group(1) if m else None
    except OSError:
        return None


def id_notes(advisory_id, aliases):
    """Notes about identifier shape. Identifiers are never altered; unusual shapes are only flagged."""
    notes = []
    for ident in [advisory_id] + list(aliases or []):
        if ident.startswith("GHSA-") and not re.fullmatch(r"GHSA(-[23456789cfghjmpqrvwx]{4}){3}", ident):
            notes.append("%s: unusual GHSA identifier shape" % ident)
        m = re.fullmatch(r"CVE-(\d{4})-(\d+)", ident)
        if m and len(m.group(2)) >= 6:
            notes.append("%s: sequence number has %d digits; unusual-looking, shown as reported, verify at the primary source"
                         % (ident, len(m.group(2))))
    return notes


def _result(status, complete, reasons, **extra):
    r = {"status": status, "complete": complete, "reasons": reasons, "projects": [], "findings": [], "unique": [],
         "gaps": [], "uncovered": [], "snapshots": {}, "engine": {}, "tool": {}, "ecosystems_scanned": [], "limitations": [],
         "prerequisites": [], "database": {}, "summary": {s: 0 for s in STATUSES}}
    r.update(extra)
    return r


def gaps_from_detection(det):
    """Return (gaps, uncovered). Gaps change the status (a dependency ecosystem or discovery limit was not assessed).
    Uncovered components (container images, CI actions, front-end libraries, IaC) are disclosed prominently and become
    tasks, but do not by themselves downgrade a complete scan of the supported ecosystems."""
    gaps, uncovered = [], []
    for eco in det["unsupported_found"]:
        paths = [m["path"] for m in det["manifests"] if m["ecosystem"] == eco]
        gaps.append({"kind": "unsupported-ecosystem", "name": eco, "status": NOT_ASSESSED, "code": "NO_ADAPTER",
                     "detail": "dependency manifests found but the CVE engine has no adapter for %s; not assessed" % eco,
                     "paths": paths[:20], "count": len(paths)})
    kinds = {}
    for c in det["components"]:
        kinds.setdefault(c["kind"], []).append(c["path"])
    for kind, paths in sorted(kinds.items()):
        uncovered.append({"kind": "uncovered-component", "name": kind, "status": NOT_ASSESSED, "code": "COMPONENT_NOT_COVERED",
                          "detail": "%s found; the CVE engine does not scan this component type; not assessed" % kind,
                          "paths": paths[:20], "count": len(paths)})
    if det.get("truncated"):
        gaps.append({"kind": "discovery", "name": "file-limit", "status": NOT_ASSESSED, "code": "DISCOVERY_TRUNCATED",
                     "detail": "discovery stopped at the file limit; manifests may be missing", "paths": [], "count": 0})
    return gaps, uncovered


def load_store_config(cfg, product_root):
    """Per-machine signed-store configuration. Returns (store|None, path, error|None).

    Location: the file named by the environment variable in cfg["snapshot"]["store_config_env"] (default SR_STORE_CONFIG), else
    cfg["snapshot"]["store_config"] below the product folder. Keys: root (store folder), and either trust (static pinned-key file) or
    trust_bundle + root_pub (pilot mode: root-signed bundle); optional thresholds. Relative paths are resolved against the config file.
    A named-but-unreadable or malformed file is an error (fail closed), never a silent fallback to unsigned data."""
    sc = cfg.get("snapshot") or {}
    env_name = sc.get("store_config_env", "SR_STORE_CONFIG")
    env_val = os.environ.get(env_name)
    path = os.path.abspath(env_val or os.path.join(product_root, sc.get("store_config", "config/snapshot-store.json")))
    if not os.path.isfile(path):
        return None, path, ("%s is set but the file does not exist: %s" % (env_name, path)) if env_val else None
    try:
        d = load_json(path)
    except (OSError, ValueError) as e:
        return None, path, "snapshot store config unreadable: %s" % e
    base = os.path.dirname(path)

    def p(v):
        return v if not v or os.path.isabs(v) else os.path.normpath(os.path.join(base, v))
    if not isinstance(d, dict) or not d.get("root"):
        return None, path, "snapshot store config needs a 'root'"
    st = {"root": p(d["root"])}
    if d.get("trust_bundle") and d.get("root_pub"):
        st.update(trust_bundle=p(d["trust_bundle"]), root_pub=d["root_pub"])
    elif d.get("trust"):
        st["trust"] = p(d["trust"])
    else:
        return None, path, "snapshot store config needs 'trust' or both 'trust_bundle' and 'root_pub' (pinned keys)"
    if isinstance(d.get("thresholds"), dict):
        st["thresholds"] = d["thresholds"]
    return st, path, None


def effective_engine_config(ecfg, store):
    """Engine config with snapshot_store wired in (the product's engine.combined.json itself stays machine-independent)."""
    out = dict(ecfg)
    if store:
        out["snapshot_store"] = store
    return out


def _store_info(engine_dir, ecfg_effective, ecosystems, product_root):
    """Resolve the signed store through the helper subprocess. Returns {OSV eco: result} or raises RuntimeError."""
    import tempfile
    helper = os.path.join(product_root, "tools", "store_info.py")
    with tempfile.TemporaryDirectory(prefix="sr_store_") as td:
        cp = os.path.join(td, "engine.effective.json")
        with open(cp, "w", encoding="utf-8") as fh:
            json.dump(ecfg_effective, fh)
        p = subprocess.run([_py(), "-B", "-I", helper, engine_dir, cp, ",".join(ecosystems)], capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError("store_info exit %s: %s" % (p.returncode, (p.stderr or "").strip()[-300:]))
    docs = _decode_stream(p.stdout)
    if not docs or not isinstance(docs[0], dict):
        raise RuntimeError("store_info returned no data")
    return docs[0]


def database_info(snapshots, infos=None, mode="unknown"):
    """The per-ecosystem database provenance and freshness block shown in every report.

    snapshots: the engine's own snapshot descriptions (what was scanned, or what preflight resolved); infos: preflight resolve results
    that also carry the store status.json (last attempt / last success), which the engine report does not."""
    rows = {}
    for eco, v in (snapshots or {}).items():
        meta = v.get("meta") or {}
        st = ((infos or {}).get(eco) or {}).get("status") or v.get("status") or {}
        signed = bool(v.get("signature_ok"))
        rows[eco] = {
            "mode": mode, "source": ("signed store (%s)" % (v.get("source") or "pointer")) if signed else ("unsigned legacy snapshot" if v.get("ok") else "none"),
            "origin_url": meta.get("source_url"), "snapshot_id": os.path.basename(v["db_root"]) if signed and v.get("db_root") else None,
            "sequence": v.get("sequence"), "sha256": meta.get("sha256"), "signature_verified": signed,
            "upstream_last_modified": meta.get("last_modified"), "retrieved_at": meta.get("retrieved_at"),
            "last_successful_update": st.get("last_successful_update_at"), "last_attempt_at": st.get("last_attempt_at"),
            "last_attempt_result": st.get("last_attempt_result"), "confirmed_at": v.get("confirmed_at"),
            "freshness": v.get("freshness"), "freshness_reason": v.get("freshness_reason") or "", "age_days": v.get("age_days"),
            "ok": bool(v.get("ok")), "code": v.get("code"), "detail": v.get("detail"), "record_count": meta.get("record_count") or v.get("record_count")}
    return rows


def prerequisites(cfg, product_root, engine_dir, engine_cfg_path, ecosystems, check_manifest):
    """Check everything needed before running. Returns (checks, engine_cfg|None, snapshots).

    Snapshot source: the signed store when one is configured (only verified snapshots are accepted); otherwise, only if cfg snapshot.require_signed
    is false, the legacy unsigned layout (findings can still be reported, CLEAN never)."""
    checks, snaps, ecfg = [], {}, None

    def add(cid, ok, detail):
        checks.append({"id": cid, "ok": ok, "detail": detail})
        return ok
    run_py = os.path.join(engine_dir, "run.py")
    add("python", sys.version_info >= (3, 10), "python %s" % sys.version.split()[0])
    if not add("engine_present", os.path.isfile(run_py), run_py):
        return checks, None, snaps
    if check_manifest:
        ok, probs = verify_manifest(engine_dir, os.path.join(product_root, cfg["engine"]["manifest"]))
        add("engine_integrity", ok, "vendored engine matches its manifest" if ok else "; ".join(probs[:5]))
    else:
        add("engine_integrity", True, "not checked (engine directory overridden; testing only)")
    try:
        ecfg = load_json(engine_cfg_path)
    except (OSError, ValueError) as e:
        add("engine_config", False, "unreadable engine config %s: %s" % (engine_cfg_path, e))
        return checks, None, snaps
    add("engine_config", True, engine_cfg_path)
    exe = ecfg.get("osv_exe", "")
    if not add("scanner_present", os.path.isfile(exe), exe):
        return checks, ecfg, snaps
    got = sha256_file(exe)
    add("scanner_hash", got == ecfg.get("osv_sha256"), "sha256 %s (pinned %s)" % (got[:12], str(ecfg.get("osv_sha256"))[:12]))
    store, store_path, store_err = load_store_config(cfg, product_root)
    require_signed = (cfg.get("snapshot") or {}).get("require_signed", True)
    if store_err:
        add("snapshot_store", False, store_err)
        return checks, ecfg, snaps
    if store:
        add("snapshot_store", True, "signed snapshot store %s (config %s)" % (store["root"], store_path))
        try:
            infos = _store_info(engine_dir, effective_engine_config(ecfg, store), ecosystems, product_root)
        except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError) as e:
            add("database_store", False, "signed store could not be resolved: %s" % e)
            return checks, ecfg, snaps
        for eco in ecosystems:
            info = infos.get(OSV_NAME.get(eco, eco))
            if not info:
                add("database_" + eco, False, "no information for %s" % eco)
                continue
            snaps[eco] = info
            add("database_" + eco, bool(info.get("ok")) and bool(info.get("signature_ok")),
                "%s age %s days freshness %s%s: %s" % (info.get("ecosystem") or OSV_NAME.get(eco, eco), info.get("age_days"), info.get("freshness"),
                                                      (" (%s)" % info["freshness_reason"]) if info.get("freshness_reason") else "", info.get("detail")))
        return checks, ecfg, snaps
    if require_signed:
        add("snapshot_store", False, "no signed snapshot store is configured (looked for %s or the %s variable); scans use only signature-verified "
            "snapshots, so no dependency result is produced. See docs/HUB-AND-CLIENTS.md." % (store_path, (cfg.get("snapshot") or {}).get("store_config_env", "SR_STORE_CONFIG")))
        return checks, ecfg, snaps
    add("snapshot_store", True, "NOT CONFIGURED: legacy unsigned snapshot in use (snapshot.require_signed=false); findings may be reported, CLEAN is not possible")
    for eco in ecosystems:
        p = subprocess.run([_py(), "-B", "-I", run_py, "snapshot-info", "--ecosystems", eco, "--config", engine_cfg_path],
                           capture_output=True, text=True, timeout=120)
        try:
            docs = _decode_stream(p.stdout)
            info = docs[0] if docs else None
        except ValueError:
            info = None
        if p.returncode != 0 or not info:
            add("database_" + eco, False, "snapshot-info failed (exit %s)" % p.returncode)
            continue
        snaps[eco] = info
        add("database_" + eco, bool(info.get("ok")), "%s age %.2f days freshness %s: %s" % (
            info.get("ecosystem"), info.get("age_days") or -1, info.get("freshness"), info.get("detail")))
    return checks, ecfg, snaps


def _validate_report(rep, ecosystems):
    errs = []
    if not isinstance(rep, dict) or rep.get("schema_version") != "1":
        return ["engine report schema_version is not '1'"]
    if not rep.get("run", {}).get("offline"):
        errs.append("engine run was not offline")
    projects = rep.get("projects")
    if not isinstance(projects, list):
        return errs + ["engine report has no project list"]
    count = {s: 0 for s in STATUSES}
    for p in projects:
        if p.get("status") not in STATUSES:
            errs.append("project %s has unknown status %r" % (p.get("id"), p.get("status")))
        else:
            count[p["status"]] += 1
        if p.get("ecosystem") not in ecosystems:
            errs.append("project %s has unexpected ecosystem %r" % (p.get("id"), p.get("ecosystem")))
    if rep.get("summary") != count:
        errs.append("engine summary %s does not match recount %s" % (rep.get("summary"), count))
    if not rep.get("tool", {}).get("ok"):
        errs.append("engine reports the scanner as not ok")
    return errs


def _guard_project(p, snapshots):
    """Re-check the engine's per-project status. Returns (status, extra_reasons)."""
    st = p["status"]
    eco = OSV_NAME.get(p["ecosystem"], p["ecosystem"])
    snap = snapshots.get(eco) or {}
    sc = p.get("scanner") or {}
    if st == FINDINGS and not p.get("findings"):
        return SCAN_ERROR, [{"code": "COMBINER_GUARD_EMPTY_FINDINGS", "detail": "engine says FINDINGS but returned no finding records"}]
    if st == CLEAN:
        bad = []
        if p.get("reasons"):
            bad.append("engine returned reasons with CLEAN")
        if not sc.get("db_loaded"):
            bad.append("no evidence the database loaded")
        if sc.get("network_attempts"):
            bad.append("network attempts recorded")
        if not (p.get("packages_scanned") or 0) > 0:
            bad.append("zero packages scanned")
        if bad:
            return SCAN_ERROR, [{"code": "COMBINER_GUARD_CLEAN", "detail": "; ".join(bad)}]
        if not snap.get("signature_ok"):
            return NOT_ASSESSED, [{"code": "COMBINER_GUARD_UNVERIFIED_DB",
                                   "detail": "database snapshot is not signature-verified (signed store required); CLEAN is not accepted"}]
        if snap.get("freshness") not in ("ok", "warn") or not snap.get("ok"):
            return NOT_ASSESSED, [{"code": "COMBINER_GUARD_STALE_DB",
                                   "detail": "database freshness is %r; CLEAN is not accepted" % snap.get("freshness")}]
    return st, []


def normalize(rep, ecosystems, test_markers, evidence_dir, out_dir):
    """Turn the engine report into the combined CVE component result."""
    snaps = rep.get("snapshots", {})
    projects, unique = [], {}
    for p in rep["projects"]:
        status, extra = _guard_project(p, snaps)
        reasons = list(p.get("reasons") or []) + extra
        is_test = detect_mod.is_test_path(p["id"], test_markers)
        findings = []
        for f in p.get("findings") or []:
            row = {
                "project": p["id"], "scope": "test" if is_test else "production", "ecosystem": p["ecosystem"],
                "package": f["package"], "installed_version": f["resolved_version"], "dependency_kind": f.get("dependency_kind"),
                "dev_dependency": f.get("dev_dependency"), "advisory_id": f["advisory_id"], "aliases": f.get("aliases", []),
                "cve": [a for a in f.get("aliases", []) if a.startswith("CVE-")],
                "summary": f.get("summary"), "severity": (f.get("severity") or {}).get("label", "UNKNOWN"),
                "severity_detail": f.get("severity"), "affected_ranges": f.get("affected_ranges", []),
                "fixed_versions": f.get("fixed_versions", []), "references": f.get("references", []),
                "published": f.get("published"), "modified": f.get("modified"), "source": f.get("source"),
                "snapshot": f.get("snapshot"), "evidence": f.get("evidence"), "reachability": f.get("reachability"),
                "id_notes": id_notes(f["advisory_id"], f.get("aliases", [])),
            }
            findings.append(row)
            key = (row["ecosystem"], row["package"], row["installed_version"], row["advisory_id"])
            u = unique.setdefault(key, {"ecosystem": row["ecosystem"], "package": row["package"],
                                        "installed_version": row["installed_version"], "advisory_id": row["advisory_id"],
                                        "aliases": row["aliases"], "cve": row["cve"], "summary": row["summary"],
                                        "severity": row["severity"], "severity_detail": row["severity_detail"],
                                        "fixed_versions": row["fixed_versions"], "affected_ranges": row["affected_ranges"],
                                        "references": row["references"], "published": row["published"],
                                        "modified": row["modified"], "snapshot": row["snapshot"], "id_notes": row["id_notes"],
                                        "projects": [], "kinds": [], "scopes": []})
            for k, v in (("projects", row["project"]), ("kinds", row["dependency_kind"]), ("scopes", row["scope"])):
                if v not in u[k]:
                    u[k].append(v)
        raw_out = (p.get("scanner") or {}).get("json_file")
        projects.append({
            "id": p["id"], "ecosystem": p["ecosystem"], "scope": "test" if is_test else "production", "status": status,
            "engine_status": p["status"], "reasons": reasons, "limitations": p.get("limitations", []),
            "packages_expected": p.get("packages_expected"), "packages_scanned": p.get("packages_scanned"),
            "withdrawn_ignored": p.get("withdrawn_ignored"), "input_files": p.get("input_files", {}),
            "scanner": {k: v for k, v in (p.get("scanner") or {}).items() if k in ("exit_code", "db_loaded", "network_attempts")},
            "scanner_output": _find_file(evidence_dir, raw_out, out_dir), "finding_count": len(findings),
        })
        projects[-1]["_findings"] = findings
    all_findings = [f for p in projects for f in p.pop("_findings")]
    uniq = sorted(unique.values(), key=lambda u: (u["package"].lower(), u["installed_version"], u["advisory_id"]))
    return projects, all_findings, uniq


def _find_file(base, name, out_dir):
    if not name or not base or not os.path.isdir(base):
        return None
    for dp, _dn, fns in os.walk(base):
        if name in fns:
            return os.path.relpath(os.path.join(dp, name), out_dir).replace("\\", "/")
    return None


def run(root, out_dir, det, cfg, product_root, engine_dir=None, engine_cfg=None, no_cve=False):
    """Run the CVE component. Always returns a result dict; never raises for expected failures."""
    gaps, uncovered = gaps_from_detection(det)
    if no_cve:
        return _result(NOT_ASSESSED, False, [{"code": "SKIPPED_BY_USER", "detail": "dependency CVE scan was skipped by request"}], gaps=gaps, uncovered=uncovered)
    ecosystems = det["supported_found"]
    if not ecosystems:
        code = "NO_ADAPTER" if det["unsupported_found"] else "NO_MANIFESTS"
        detail = ("dependency manifests exist only for ecosystems without an engine adapter: " + ", ".join(det["unsupported_found"])
                  if det["unsupported_found"] else "no dependency manifests were found; nothing was scanned (this is not a clean result)")
        return _result(NOT_ASSESSED, False, [{"code": code, "detail": detail}], gaps=gaps, uncovered=uncovered)
    override = engine_dir is not None
    engine_dir = os.path.abspath(engine_dir or os.path.join(product_root, cfg["engine"]["dir"]))
    engine_cfg = os.path.abspath(engine_cfg or os.path.join(product_root, cfg["engine"]["config"]))
    checks, ecfg, snaps = prerequisites(cfg, product_root, engine_dir, engine_cfg, ecosystems, check_manifest=not override)
    eng_meta = {"path": engine_dir, "version": _engine_version(engine_dir), "vendored_manifest_checked": not override,
                "provenance_verified": False}
    store, _sp, _se = load_store_config(cfg, product_root)
    mode = "signed-store" if store else "legacy-unsigned"
    snaps_by_osv = {OSV_NAME.get(k, k): v for k, v in snaps.items()}
    failed = [c for c in checks if not c["ok"]]
    if failed:
        return _result(NOT_ASSESSED, False,
                       [{"code": "PREREQUISITE_" + c["id"].upper(), "detail": c["detail"]} for c in failed],
                       prerequisites=checks, gaps=gaps, uncovered=uncovered, engine=eng_meta, snapshots=snaps_by_osv,
                       database=database_info(snaps_by_osv, snaps_by_osv, mode))
    ev_dir = os.path.join(out_dir, "evidence", "cve", "scan")
    os.makedirs(ev_dir, exist_ok=True)
    report_path = os.path.join(out_dir, "evidence", "cve", "engine-report.json")
    scan_cfg = engine_cfg
    if store:   # the engine scans ONLY what the signed store resolves; the effective config is kept as evidence
        scan_cfg = os.path.join(out_dir, "evidence", "cve", "engine-config.effective.json")
        with open(scan_cfg, "w", encoding="utf-8") as fh:
            json.dump(effective_engine_config(ecfg, store), fh, indent=1)
    cmd = [_py(), "-B", "-I", os.path.join(engine_dir, "run.py"), "scan", "--root", root, "--ecosystems", ",".join(ecosystems),
           "--out", report_path, "--evidence-dir", ev_dir, "--config", scan_cfg]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=cfg["engine"].get("timeout_s", 900), cwd=out_dir)
    except subprocess.TimeoutExpired:
        return _result(SCAN_ERROR, False, [{"code": "ENGINE_TIMEOUT", "detail": "engine scan exceeded the time limit"}],
                       prerequisites=checks, gaps=gaps, uncovered=uncovered, engine=eng_meta)
    with open(os.path.join(out_dir, "evidence", "cve", "engine-console.txt"), "w", encoding="utf-8") as fh:
        fh.write("exit=%s\n--- stdout ---\n%s\n--- stderr ---\n%s\n" % (p.returncode, p.stdout, p.stderr))
    if p.returncode not in (0, 2) or not os.path.isfile(report_path):
        return _result(SCAN_ERROR, False, [{"code": "ENGINE_FAILED", "detail": "engine exit code %s; report %s" % (
            p.returncode, "present" if os.path.isfile(report_path) else "missing")}], prerequisites=checks, gaps=gaps, uncovered=uncovered, engine=eng_meta)
    try:
        rep = load_json(report_path)
    except ValueError as e:
        return _result(SCAN_ERROR, False, [{"code": "ENGINE_REPORT_UNPARSABLE", "detail": str(e)}], prerequisites=checks, gaps=gaps, uncovered=uncovered, engine=eng_meta)
    errs = _validate_report(rep, set(ecosystems))
    if errs:
        return _result(SCAN_ERROR, False, [{"code": "ENGINE_REPORT_INCONSISTENT", "detail": "; ".join(errs)}],
                       prerequisites=checks, gaps=gaps, uncovered=uncovered, engine=eng_meta)
    projects, findings, uniq = normalize(rep, ecosystems, cfg.get("test_path_markers", []), ev_dir, out_dir)
    eng_meta.update({"version": (rep.get("engine") or {}).get("version") or eng_meta["version"], "exit_code": p.returncode,
                     "started": (rep.get("run") or {}).get("started"), "offline": (rep.get("run") or {}).get("offline")})
    tool = rep.get("tool", {})
    summary = {s: sum(1 for x in projects if x["status"] == s) for s in STATUSES}
    items = [(x["status"], True) for x in projects] + [(NOT_ASSESSED, False) for _ in gaps]
    head, complete, _c = rollup(items) if items else (NOT_ASSESSED, False, {})
    reasons = []
    if gaps:
        reasons.append({"code": "COVERAGE_GAPS", "detail": "%d gap(s): %s" % (len(gaps), ", ".join(g["name"] for g in gaps))})
    for x in projects:
        for r in x["reasons"]:
            if x["status"] in (NOT_ASSESSED, SCAN_ERROR):
                reasons.append({"code": r["code"], "detail": "%s: %s" % (x["id"], r["detail"])})
    res = _result(head, complete, reasons, projects=projects, findings=findings, unique=uniq, gaps=gaps, uncovered=uncovered, prerequisites=checks,
                  engine=eng_meta, snapshots=rep.get("snapshots", {}), database=database_info(rep.get("snapshots", {}), snaps_by_osv, mode),
                  ecosystems_scanned=ecosystems, summary=summary,
                  tool={k: tool.get(k) for k in ("name", "version", "sha256", "expected_sha256", "ok")})
    res["limitations"] = ["version-range matching against an offline snapshot; reachability and exploitability not assessed"]
    res["raw_report"] = "evidence/cve/engine-report.json"
    return res
