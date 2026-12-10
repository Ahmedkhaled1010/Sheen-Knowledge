"""Combine the source and dependency components: prioritization, cross-links, task list.

Rules:
  * Source findings and dependency advisories are separate tracks and are never summed into one count.
  * Each item appears once in the priority list; a link between tracks is a pointer, not a second item.
  * Links are 'related, not causal'. Basis is either 'declared' (the agent named the package) or
    'name-mention' (the package name appears verbatim in the finding text; only for names long enough
    to be distinctive).
"""
import re

from .model import PRIORITIES, sev_rank, NOT_ASSESSED, SCAN_ERROR, SEVERITIES


def source_priority(cfg, f):
    return cfg["priority"]["source"].get(f["severity"], "P2")


def dep_priority(cfg, u):
    table = "dependency_test" if set(u["scopes"]) == {"test"} else "dependency_production"
    return cfg["priority"][table].get(u["severity"], "P2")


def _mention(text, name):
    return re.search(r"(?<![A-Za-z0-9_.-])" + re.escape(name) + r"(?![A-Za-z0-9_-])", text, re.I) is not None


def links(source_findings, dep_unique, min_len):
    by_pkg = {}
    for u in dep_unique:
        by_pkg.setdefault(u["package"].lower(), []).append(u)
    out = []
    for f in source_findings:
        hay = " ".join([f.get("title", ""), f.get("description", ""), f.get("impact", "")] +
                       [e.get("excerpt", "") or "" for e in f["evidence"]] + [e["file"] for e in f["evidence"]])
        seen = set()
        for name in f.get("related_packages", []) or []:
            if name.lower() in by_pkg and name.lower() not in seen:
                seen.add(name.lower())
                out.append(_link(f, by_pkg[name.lower()], "declared"))
        for low, us in by_pkg.items():
            if low in seen or len(low) < min_len:
                continue
            if _mention(hay, us[0]["package"]):
                seen.add(low)
                out.append(_link(f, us, "name-mention"))
    return out


def _link(f, us, basis):
    return {"source_id": f["id"], "package": us[0]["package"], "basis": basis,
            "advisories": sorted({"%s@%s %s" % (u["package"], u["installed_version"], u["advisory_id"]) for u in us}),
            "note": "related by area or package; not causal; no exploit path assessed; counted once per track"}


def priority_list(cfg, source_findings, dep_unique):
    rows = []
    for f in source_findings:
        rows.append({"track": "source", "key": f["id"], "title": f["title"], "severity": f["severity"], "priority": source_priority(cfg, f),
                     "confidence": f["confidence"]})
    for u in dep_unique:
        rows.append({"track": "dependency", "key": "%s@%s %s" % (u["package"], u["installed_version"], u["advisory_id"]),
                     "title": "%s %s: %s" % (u["package"], u["installed_version"], u["advisory_id"]),
                     "severity": u["severity"], "priority": dep_priority(cfg, u), "scope": "test" if set(u["scopes"]) == {"test"} else "production"})
    rows.sort(key=lambda r: (PRIORITIES.index(r["priority"]), sev_rank(r["severity"]), 0 if r["track"] == "source" else 1, r["key"]))
    return rows


def _gap_priority(cfg, scope):
    t = cfg["priority"]["assessment_gap"]
    return t.get(scope, t["default"])


def build_tasks(cfg, src, cve, link_rows):
    """Return the ordered task list (IDs assigned by the caller). One task per remediation item, no duplicates."""
    tasks = []
    # --- source findings: one task each
    for f in src["findings"]:
        ev = ["%s:%s" % (e["file"], e["line"]) for e in f["evidence"]]
        crit = f.get("acceptance_criteria") or [
            "The condition described at %s no longer holds in the code" % ev[0],
            "A regression test covers the scenario",
            "Re-running /security-review no longer reports this finding, or re-rates it with new evidence"]
        verify = list(f.get("verification_needed", []))
        tasks.append({
            "kind": "source-fix" if f["confidence"] != "PROBABLE" else "source-verify", "track": "source",
            "title": f["title"], "priority": source_priority(cfg, f), "severity": f["severity"], "confidence": f["confidence"],
            "items": [f["id"]], "affected": ev, "evidence": f["evidence"],
            "background": f.get("description", ""), "impact": f.get("impact", ""),
            "required_change": f.get("recommendation") or "Describe and apply a fix for the condition above (the review did not supply one).",
            "outcome": "The weakness at %s is removed or mitigated and the result is verified." % ev[0],
            "acceptance": crit, "verification": verify, "cwe": f.get("cwe", []),
            "related": [l for l in link_rows if l["source_id"] == f["id"]]})
    # --- dependency: one task per package@version (all advisories and projects together)
    groups = {}
    for u in cve["unique"]:
        groups.setdefault((u["ecosystem"], u["package"], u["installed_version"]), []).append(u)
    for (eco, pkg, ver), us in sorted(groups.items(), key=lambda kv: (min(PRIORITIES.index(dep_priority(cfg, u)) for u in kv[1]),
                                                                       min(sev_rank(u["severity"]) for u in kv[1]), kv[0])):
        pr = min((dep_priority(cfg, u) for u in us), key=PRIORITIES.index)
        sev = min((u["severity"] for u in us), key=sev_rank)
        projects = sorted({p for u in us for p in u["projects"]})
        kinds = sorted({k for u in us for k in u["kinds"] if k})
        adv = ["%s%s (%s, fixed: %s)" % (u["advisory_id"], (" / " + ", ".join(u["cve"])) if u["cve"] else "", u["severity"],
                                         ", ".join(u["fixed_versions"]) or "none listed") for u in us]
        tasks.append({
            "kind": "dependency-upgrade", "track": "dependency", "title": "Upgrade %s %s (%s)" % (pkg, ver, eco),
            "priority": pr, "severity": sev, "confidence": "ADVISORY-MATCH", "items": [u["advisory_id"] for u in us],
            "affected": ["%s@%s" % (pkg, ver)] + projects, "evidence": [],
            "background": "The offline advisory snapshot matches %s %s (%s) in %d project(s). Advisories: %s." % (
                pkg, ver, "/".join(kinds) or "kind unknown", len(projects), "; ".join(adv)),
            "impact": "Version-range match only; reachability and exploitability were not assessed.",
            "required_change": "Find the parent package that brings in %s (the lockfile records direct or transitive), then raise it to a version "
                               "at or above a fixed version listed for each advisory that is compatible with the project. Fixed versions come from the "
                               "advisory records; compatibility was not checked." % pkg,
            "outcome": "%s %s no longer matches the listed advisories." % (pkg, ver),
            "acceptance": ["Parent package identified and recorded", "Version raised, or the risk accepted with an owner and reason",
                           "Project tests pass", "A new dependency scan no longer reports these advisories for this package"],
            "verification": ["Re-run the dependency scan after regenerating the lockfile (restore is a separate approved step)"],
            "cwe": [], "related": [l for l in link_rows if l["package"].lower() == pkg.lower()],
            "dep": {"advisories": us, "projects": projects}})
    # --- dependency assessment gaps: one task per reason code (projects listed together)
    by_reason = {}
    for p in cve["projects"]:
        if p["status"] in (NOT_ASSESSED, SCAN_ERROR):
            for r in p["reasons"] or [{"code": "UNKNOWN", "detail": "no reason recorded"}]:
                by_reason.setdefault((p["status"], r["code"]), []).append((p, r))
    for (st, code), rows in sorted(by_reason.items()):
        projs = sorted({p["id"] for p, _r in rows})
        scope = "production" if any(p["scope"] == "production" for p, _r in rows) else "test"
        tasks.append({
            "kind": "assessment", "track": "dependency", "title": "Resolve %s (%s) for %d project(s)" % (code, st, len(projs)),
            "priority": _gap_priority(cfg, "production" if st == SCAN_ERROR else scope), "severity": "UNKNOWN", "confidence": st,
            "items": [code], "affected": projs, "evidence": [],
            "background": "; ".join(sorted({r["detail"] for _p, r in rows}))[:1500],
            "impact": "These projects have no valid dependency result: no vulnerability claim, clean or otherwise, can be made for them.",
            "required_change": "Provide the missing or consistent dependency evidence (for example a lockfile generated for the matching configuration), "
                               "or fix the cause below, then re-run the scan. Producing evidence may need a restore, which this product never runs.",
            "outcome": "Each listed project reaches FINDINGS or CLEAN, or the reason it cannot is recorded.",
            "acceptance": ["Re-scan returns FINDINGS or CLEAN for every listed project", "If it stays NOT_ASSESSED, the reason is recorded and no clean claim is made"],
            "verification": [], "cwe": [], "related": []})
    # --- ecosystem gaps and uncovered components
    for g in cve["gaps"] + cve["uncovered"]:
        gp = cfg["priority"].get("uncovered_component", "P2") if g in cve["uncovered"] else _gap_priority(cfg, "default")
        tasks.append({
            "kind": "assessment", "track": "dependency", "title": "Cover %s (not assessed)" % g["name"], "priority": gp,
            "severity": "UNKNOWN", "confidence": NOT_ASSESSED, "items": [g["code"] + ":" + g["name"]], "affected": g["paths"],
            "evidence": [], "background": g["detail"] + " (%d path(s) found)" % g["count"],
            "impact": "Vulnerabilities in this area are neither found nor excluded.",
            "required_change": "Choose and run an approved advisory source for this area, or record explicitly that it is out of scope.",
            "outcome": "A recorded advisory check or an explicit out-of-scope decision.",
            "acceptance": ["A result or an explicit decision is recorded for this area"], "verification": [], "cwe": [], "related": []})
    # --- prerequisite failures
    for r in cve["reasons"]:
        if r["code"].startswith("PREREQUISITE_") or r["code"] in ("ENGINE_FAILED", "ENGINE_TIMEOUT", "ENGINE_REPORT_UNPARSABLE", "ENGINE_REPORT_INCONSISTENT"):
            tasks.append({
                "kind": "assessment", "track": "dependency", "title": "Fix CVE scan blocker %s" % r["code"], "priority": "P1",
                "severity": "UNKNOWN", "confidence": cve["status"], "items": [r["code"]], "affected": [], "evidence": [],
                "background": r["detail"], "impact": "The dependency scan could not run or could not be trusted; no dependency claim is made.",
                "required_change": "Resolve the blocker named above (see INTEGRATION-BLOCKERS.md) and re-run.",
                "outcome": "The dependency scan runs and produces a validated result.",
                "acceptance": ["Preflight passes", "A re-run produces FINDINGS, CLEAN or per-project NOT_ASSESSED with project reasons"],
                "verification": [], "cwe": [], "related": []})
    # --- source component gaps
    if src["status"] in (NOT_ASSESSED, SCAN_ERROR) or src["coverage_gaps"] or src["rejected"]:
        parts = [r["detail"] for r in src["reasons"]]
        for rj in src["rejected"]:
            parts.append("rejected %s: %s" % (rj["id"], "; ".join(rj["problems"])))
        tasks.append({
            "kind": "assessment", "track": "source", "title": "Complete the source-code review (%s)" % src["status"], "priority": "P1",
            "severity": "UNKNOWN", "confidence": src["status"], "items": [r["code"] for r in src["reasons"]] or ["SOURCE_GAP"],
            "affected": [g["area"] for g in src["coverage_gaps"]], "evidence": [], "background": " | ".join(parts)[:2000],
            "impact": "Source-code risk is not fully assessed; no clean claim can be made.",
            "required_change": "Re-run the source review for the missing scope or areas, and fix any rejected findings so they validate.",
            "outcome": "A full-scope review with every required area Reviewed, or Not applicable with a reason.",
            "acceptance": ["Source status is FINDINGS or CLEAN with complete coverage", "No finding is rejected"],
            "verification": [], "cwe": [], "related": []})
    order = {"source": 0, "dependency": 1}
    tasks.sort(key=lambda t: (PRIORITIES.index(t["priority"]), 0 if t["kind"] != "assessment" else 1, sev_rank(t["severity"]) if t["severity"] in SEVERITIES else 9,
                              order[t["track"]], t["title"]))
    for i, t in enumerate(tasks, 1):
        t["id"] = "SEC-%03d" % i
    return tasks
