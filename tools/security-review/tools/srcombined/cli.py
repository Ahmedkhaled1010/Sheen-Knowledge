"""Command line: preflight | validate-source | run.

Exit codes (run): 0 overall CLEAN and complete; 1 FINDINGS present; 2 NOT_ASSESSED/incomplete (no findings);
3 SCAN_ERROR (no findings); 64 usage or guard error.
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys

from . import VERSION, cve as cve_mod, detect as detect_mod, merge as merge_mod, render as render_mod, source as source_mod
from .model import CLEAN, FINDINGS, NOT_ASSESSED, SCAN_ERROR, load_json, rollup, write_json, write_text

PRODUCT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class UsageError(Exception):
    pass


def load_cfg(path=None):
    return load_json(path or os.path.join(PRODUCT_ROOT, "config", "combined.json"))


def _inside(child, parent):
    c, p = os.path.normcase(os.path.abspath(child)), os.path.normcase(os.path.abspath(parent))
    return c == p or c.startswith(p + os.sep)


def guard_paths(root, out, cfg, force):
    """Read-only guarantee: output must be outside the project, and only a product-marked directory may be reused."""
    if not os.path.isdir(root):
        raise UsageError("project root does not exist: %s" % root)
    if _inside(out, root) or _inside(root, out):
        raise UsageError("output folder must be separate from the project (neither inside the other): %s" % out)
    marker = os.path.join(out, cfg["output"]["marker_file"])
    if os.path.isdir(out) and os.listdir(out):
        if not os.path.isfile(marker):
            raise UsageError("output folder exists, is not empty and is not a previous security-review output: %s" % out)
        if not force:
            raise UsageError("output folder holds a previous run; pass --force to replace it: %s" % out)
        for name in ("SECURITY-REPORT.md", "SECURITY-TASKS.md", "combined-results.json", "RUN-MANIFEST.json"):
            p = os.path.join(out, name)
            if os.path.isfile(p):
                os.remove(p)
        for d in ("tasks", "evidence"):
            p = os.path.join(out, d)
            if os.path.isdir(p):
                shutil.rmtree(p)
    os.makedirs(out, exist_ok=True)
    write_text(marker, "security-review-combined output folder\n")


def _sha(path):
    try:
        return cve_mod.sha256_file(path)
    except OSError:
        return None


def cmd_preflight(a, cfg):
    det = detect_mod.detect(a.root, set(cfg["engine"]["supported_ecosystems"]))
    ev = detect_mod.evidence_presence(det["root"], [m for m in det["manifests"] if m["supported"]])
    gaps, uncovered = cve_mod.gaps_from_detection(det)
    engine_dir = os.path.abspath(a.engine_dir or os.path.join(PRODUCT_ROOT, cfg["engine"]["dir"]))
    engine_cfg = os.path.abspath(a.engine_config or os.path.join(PRODUCT_ROOT, cfg["engine"]["config"]))
    checks, _e, snaps = cve_mod.prerequisites(cfg, PRODUCT_ROOT, engine_dir, engine_cfg, det["supported_found"], check_manifest=a.engine_dir is None) \
        if det["supported_found"] else ([], None, {})
    agent_ok = os.path.isfile(os.path.join(PRODUCT_ROOT, cfg["agent"]["definition"]))
    res = {"root": det["root"], "ecosystems": det["ecosystems"], "supported_found": det["supported_found"], "unsupported_found": det["unsupported_found"],
           "evidence_presence": ev, "gaps": gaps, "uncovered": uncovered, "prerequisites": checks, "agent_definition_present": agent_ok,
           "ready_for_cve": bool(det["supported_found"]) and all(c["ok"] for c in checks), "truncated": det["truncated"]}
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        print("Project: %s" % res["root"])
        print("Ecosystems found: %s" % (res["ecosystems"] or "none"))
        print("Supported by the CVE engine: %s; not supported (will be NOT_ASSESSED): %s" % (res["supported_found"] or "none", res["unsupported_found"] or "none"))
        for e in ev:
            print("  evidence %-40s lockfile=%s assets=%s" % (e["path"], e["lockfile"], e["restore_assets"]))
        for c in checks:
            print("  [%s] %s: %s" % ("ok" if c["ok"] else "FAIL", c["id"], c["detail"]))
        print("Source-review agent definition present: %s" % agent_ok)
        print("Ready for dependency scan: %s" % res["ready_for_cve"])
    return 0


def cmd_validate(a, cfg):
    try:
        doc = load_json(a.file)
    except (OSError, ValueError) as e:
        print("cannot read %s: %s" % (a.file, e))
        return 64
    val = source_mod.validate(doc, root=a.root, required_areas=cfg["required_source_areas"])
    comp = source_mod.component(val, bool(a.root), cfg["required_source_areas"])
    print(json.dumps({"fatal": val["fatal"], "valid_findings": len(val["findings"]), "rejected": val["rejected"], "warnings": val["warnings"],
                      "status": comp["status"], "complete": comp["complete"], "reasons": comp["reasons"]}, indent=1))
    return 0 if not val["fatal"] and not val["rejected"] else 1


def _gaps_summary(src, cve):
    g = []
    if src["status"] != FINDINGS and src["status"] != CLEAN or not src["complete"]:
        for r in src["reasons"]:
            g.append("Source review: %s: %s" % (r["code"], r["detail"]))
    g.append("Source findings are static only; none was dynamically tested. Items needing runtime or deployment checks are listed per finding and in the tasks.")
    for r in cve["reasons"]:
        g.append("Dependency scan: %s: %s" % (r["code"], r["detail"]))
    for gp in cve["gaps"] + cve["uncovered"]:
        g.append("Not covered: %s (%s)" % (gp["name"], gp["detail"]))
    snaps = cve.get("snapshots") or {}
    for k, d in (cve.get("database") or {}).items():
        if not d.get("signature_verified"):
            g.append("Database %s is NOT signature-verified (%s); a CLEAN result is not possible." % (k, d.get("source")))
        if d.get("freshness") in ("warn", "stale") and d.get("freshness_reason"):
            g.append("Database %s freshness %s: %s" % (k, d["freshness"], d["freshness_reason"]))
    for k, v in snaps.items():
        if v.get("age_days") is not None:
            g.append("Database %s snapshot is %.2f days old (freshness %s); advisories published after its last-modified date are not covered." % (k, v["age_days"], v.get("freshness")))
    g.append("Dependency reachability and exploitability were not assessed; fixed-version compatibility was not checked.")
    return g


def cmd_run(a, cfg):
    root = os.path.abspath(a.root)
    out = os.path.abspath(a.out)
    guard_paths(root, out, cfg, a.force)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    det = detect_mod.detect(root, set(cfg["engine"]["supported_ecosystems"]))
    write_json(os.path.join(out, "evidence", "detection.json"), det)
    # source component
    if a.source_findings:
        try:
            doc = load_json(a.source_findings)
            val = source_mod.validate(doc, root=root, required_areas=cfg["required_source_areas"])
        except (OSError, ValueError) as e:
            val = {"fatal": "cannot read source findings: %s" % e, "findings": [], "rejected": [], "warnings": [], "coverage": [], "scope": {}, "reviewer": {}}
        shutil.copyfile(a.source_findings, os.path.join(out, "evidence", "source-findings.input.json")) if os.path.isfile(a.source_findings) else None
        src = source_mod.component(val, True, cfg["required_source_areas"], provided=True)
    else:
        src = source_mod.component(None, True, cfg["required_source_areas"], provided=False)
    # dependency component
    cve = cve_mod.run(root, out, det, cfg, PRODUCT_ROOT, engine_dir=a.engine_dir, engine_cfg=a.engine_config, no_cve=a.no_cve)
    # merge
    link_rows = merge_mod.links(src["findings"], cve["unique"], cfg["link_min_name_length"])
    prio = merge_mod.priority_list(cfg, src["findings"], cve["unique"])
    tasks = merge_mod.build_tasks(cfg, src, cve, link_rows)
    task_of = {}
    for t in tasks:
        if t["kind"] in ("source-fix", "source-verify"):
            task_of[("source", t["items"][0])] = t["id"]
    for r in prio:
        if r["track"] == "source":
            r["task"] = task_of.get(("source", r["key"]), "")
        else:
            pkg_ver = r["key"].split(" ")[0]
            for t in tasks:
                if t["kind"] == "dependency-upgrade" and t["affected"] and t["affected"][0] == pkg_ver:
                    r["task"] = t["id"]
                    break
    overall, complete, counts = rollup([(src["status"], src["complete"]), (cve["status"], cve["complete"])])
    incomplete = []
    if not src["complete"]:
        incomplete.append("Source-code review is %s: %s" % (src["status"], "; ".join(r["detail"] for r in src["reasons"]) or "see section 3"))
    if not cve["complete"]:
        incomplete.append("Dependency scan is %s: %s" % (cve["status"], "; ".join(r["detail"] for r in cve["reasons"][:6]) or "see section 4"))
    agent_def = os.path.join(PRODUCT_ROOT, cfg["agent"]["definition"])
    eng = cve.get("engine") or {}
    tool = cve.get("tool") or {}
    prov = [["Product", "%s %s" % (cfg["product"]["name"], cfg["product"]["version"])],
            ["Source-review agent definition (copy)", "%s sha256 %s" % (cfg["agent"]["definition"], (_sha(agent_def) or "missing")[:16])],
            ["Source reviewer reported", ", ".join("%s=%s" % kv for kv in (src.get("reviewer") or {}).items()) or "not provided"],
            ["CVE engine (vendored copy)", "%s, version %s, provenance verified: NO" % (eng.get("path", "not run"), eng.get("version"))],
            ["Vendored engine manifest checked", str(eng.get("vendored_manifest_checked"))],
            ["Scanner", "%s %s sha256 %s ok=%s" % (tool.get("name"), tool.get("version"), (tool.get("sha256") or "")[:12], tool.get("ok"))],
            ["Engine run (UTC)", "%s offline=%s exit=%s" % (eng.get("started"), eng.get("offline"), eng.get("exit_code"))],
            ["Python", sys.version.split()[0]]]
    ctx = {"root": root, "generated": now, "cfg": cfg, "source": src, "cve": cve, "overall": overall, "complete": complete,
           "incomplete_reasons": incomplete, "priority": prio, "tasks": tasks, "task_of": task_of, "links": link_rows,
           "gaps_summary": _gaps_summary(src, cve), "provenance": prov}
    results = {"schema": "sr.combined/1", "generated": now, "product": cfg["product"], "root": root, "overall": overall, "complete": complete,
               "components": {"source": src, "dependency": cve}, "priority": prio, "links": link_rows,
               "tasks": [{k: v for k, v in t.items() if k not in ("dep",)} for t in tasks], "disclosures": cfg["disclosures"]}
    render_mod.write_all(out, ctx, results)
    write_json(os.path.join(out, "RUN-MANIFEST.json"), {
        "product": cfg["product"], "generated": now, "root": root, "out": out, "argv": sys.argv[1:],
        "agent_definition_sha256": _sha(agent_def), "engine_manifest_sha256": _sha(os.path.join(PRODUCT_ROOT, cfg["engine"]["manifest"])),
        "combined_config_sha256": _sha(os.path.join(PRODUCT_ROOT, "config", "combined.json")), "engine": eng, "tool": tool,
        "snapshots": cve.get("snapshots"), "database": cve.get("database"), "overall": overall, "complete": complete,
        "statuses": {"source": src["status"], "dependency": cve["status"]}})
    print("overall: %s%s | source: %s | dependency: %s" % (overall, "" if complete else " (INCOMPLETE)", src["status"], cve["status"]))
    print("projects: %s" % cve["summary"])
    print("tasks: %d | report: %s" % (len(tasks), os.path.join(out, "SECURITY-REPORT.md")))
    if overall == FINDINGS:
        return 1
    if overall == CLEAN and complete:
        return 0
    return 3 if overall == SCAN_ERROR else 2


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sr.py", description="Security-Review-Combined orchestrator (read-only)")
    ap.add_argument("--config", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preflight")
    p.add_argument("--root", required=True)
    p.add_argument("--json", action="store_true")
    p.add_argument("--engine-dir", default=None, help="testing only: use another engine directory")
    p.add_argument("--engine-config", default=None)
    v = sub.add_parser("validate-source")
    v.add_argument("--file", required=True)
    v.add_argument("--root", default=None)
    r = sub.add_parser("run")
    r.add_argument("--root", required=True)
    r.add_argument("--out", required=True, help="output folder, must be outside the project")
    r.add_argument("--source-findings", default=None, help="sr.source/1 JSON produced by the source review")
    r.add_argument("--no-cve", action="store_true", help="skip the dependency scan (reported as NOT_ASSESSED, never CLEAN)")
    r.add_argument("--force", action="store_true", help="replace a previous security-review output folder")
    r.add_argument("--engine-dir", default=None, help="testing only: use another engine directory (manifest check is skipped)")
    r.add_argument("--engine-config", default=None)
    a = ap.parse_args(argv)
    cfg = load_cfg(a.config)
    try:
        return {"preflight": cmd_preflight, "validate-source": cmd_validate, "run": cmd_run}[a.cmd](a, cfg)
    except UsageError as e:
        print("error: %s" % e, file=sys.stderr)
        return 64
