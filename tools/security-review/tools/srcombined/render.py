"""Markdown/JSON output: SECURITY-REPORT.md, SECURITY-TASKS.md, tasks/SEC-###.md, combined-results.json."""
import os

from .model import CLEAN, FINDINGS, NOT_ASSESSED, SCAN_ERROR, STATUSES, SEVERITIES, sev_rank, write_json, write_text

STATUS_HELP = {
    FINDINGS: "the assessment ran and found at least one issue",
    CLEAN: "the assessment completed with all required evidence and found nothing within its stated coverage; this is NOT a statement that the project is secure",
    NOT_ASSESSED: "a precondition was not met, so no vulnerability claim, clean or otherwise, is made",
    SCAN_ERROR: "the assessment was attempted but failed or produced inconsistent output; no claim is made",
}


def esc(s):
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        out.append("| " + " | ".join(esc(c) for c in r) + " |")
    return "\n".join(out)


def ev_line(e):
    rng = "%s-%s" % (e["line"], e["end_line"]) if e.get("end_line") else str(e["line"])
    chk = {"verified": "", "unchecked": " (not checked)"}.get(e.get("check"), " (%s)" % e.get("check"))
    return "`%s:%s`%s" % (e["file"], rng, chk)


def _sev_counts(rows, key="severity"):
    c = {s: 0 for s in SEVERITIES}
    c["UNKNOWN"] = 0
    for r in rows:
        c[r[key]] = c.get(r[key], 0) + 1
    return ", ".join("%s %d" % (s, c[s]) for s in SEVERITIES + ["UNKNOWN"] if c.get(s)) or "none"


def render_report(ctx):
    src, cve, cfg = ctx["source"], ctx["cve"], ctx["cfg"]
    L = []
    A = L.append
    A("# Security Review Report")
    A("")
    A(table(["Item", "Value"], [
        ["Target", ctx["root"]], ["Generated (UTC)", ctx["generated"]], ["Product", "%s %s" % (cfg["product"]["name"], cfg["product"]["version"])],
        ["Mode", "read-only; the target project was not modified"], ["Outputs", "SECURITY-REPORT.md, SECURITY-TASKS.md, tasks/SEC-###.md, combined-results.json, evidence/"]]))
    A("")
    A("> **Release candidate 1.0.0-rc1, not production ready.** " + " ".join(cfg["disclosures"][1:3]))
    A("")
    # 1 status
    A("## 1. Status at a glance")
    A("")
    A("**Overall: %s%s**" % (ctx["overall"], "" if ctx["complete"] else " (assessment INCOMPLETE)"))
    A("")
    A(table(["Component", "Status", "Complete", "Detail"], [
        ["Source-code review", src["status"], "yes" if src["complete"] else "no",
         "%d finding(s): %s" % (len(src["findings"]), _sev_counts(src["findings"]))],
        ["Dependency CVE scan", cve["status"], "yes" if cve["complete"] else "no",
         "%d unique advisor%s (%d project rows): %s; projects FINDINGS %d, CLEAN %d, NOT_ASSESSED %d, SCAN_ERROR %d" % (
             len(cve["unique"]), "y" if len(cve["unique"]) == 1 else "ies", len(cve["findings"]), _sev_counts(cve["unique"]),
             cve["summary"][FINDINGS], cve["summary"][CLEAN], cve["summary"][NOT_ASSESSED], cve["summary"][SCAN_ERROR])]]))
    A("")
    A("Status meanings: " + " ".join("**%s** = %s." % (s, STATUS_HELP[s]) for s in STATUSES))
    A("")
    A("Source findings and dependency advisories are separate tracks; their counts are never added together.")
    if ctx["incomplete_reasons"]:
        A("")
        A("**Why the assessment is incomplete:**")
        for r in ctx["incomplete_reasons"]:
            A("- " + r)
    # 2 priorities
    A("")
    A("## 2. Prioritized actions (Critical and High first)")
    A("")
    if ctx["priority"]:
        A(table(["Priority", "Severity", "Track", "Item", "Task"], [
            [r["priority"], r["severity"], r["track"] + (" (test only)" if r.get("scope") == "test" else ""), r["title"], r.get("task", "")] for r in ctx["priority"]]))
    else:
        A("No findings to prioritize. See section 6 for what was not assessed.")
    gap_tasks = [t for t in ctx["tasks"] if t["kind"] == "assessment"]
    if gap_tasks:
        A("")
        A("Assessment gaps (not findings):")
        A("")
        A(table(["Priority", "Task", "Gap"], [[t["priority"], t["id"], t["title"]] for t in gap_tasks]))
    # 3 source
    A("")
    A("## 3. Source-code review")
    A("")
    A("Status: **%s** (complete: %s)." % (src["status"], "yes" if src["complete"] else "no"))
    rv = src.get("reviewer") or {}
    if rv:
        A("Reviewer: %s" % ", ".join("%s=%s" % (k, v) for k, v in rv.items()))
    for r in src["reasons"]:
        A("- `%s`: %s" % (r["code"], r["detail"]))
    sc = src.get("scope") or {}
    if sc:
        A("")
        A("Scope: mode=%s; paths reviewed=%s; excluded=%s" % (sc.get("mode"), ", ".join(map(str, sc.get("paths_reviewed", []))) or "not stated",
                                                           ", ".join(map(str, sc.get("excluded", []))) or "none stated"))
        for lim in sc.get("limitations", []) or []:
            A("- Limitation: " + str(lim))
    if src["coverage"]:
        A("")
        A("### Coverage")
        A("")
        A(table(["Area", "Status", "Reason"], [[c["area"], c["status"], c["reason"]] for c in src["coverage"]]))
    for label, conf in (("Confirmed", "CONFIRMED"), ("Needs verification (probable)", "PROBABLE"), ("Informational / hardening", "INFORMATIONAL")):
        fs = [f for f in src["findings"] if f["confidence"] == conf]
        A("")
        A("### %s findings (%d)" % (label, len(fs)))
        if not fs:
            A("")
            A("None.")
            continue
        A("")
        A(table(["ID", "Severity", "Title", "Evidence (file:line)", "Task"], [
            [f["id"], f["severity"], f["title"], "; ".join(ev_line(e) for e in f["evidence"]), ctx["task_of"].get(("source", f["id"]), "")] for f in sorted(fs, key=lambda x: (sev_rank(x["severity"]), x["id"]))]))
        for f in sorted(fs, key=lambda x: (sev_rank(x["severity"]), x["id"])):
            A("")
            A("#### %s %s (%s, %s)" % (f["id"], f["title"], f["severity"], f["confidence"]))
            if f.get("category") or f.get("cwe"):
                A("Category: %s %s" % (f.get("category", ""), ("CWE: " + ", ".join(f["cwe"])) if f.get("cwe") else ""))
            for k, lab in (("description", "Description"), ("attack_scenario", "Attack scenario"), ("impact", "Impact"), ("recommendation", "Recommendation")):
                if f.get(k):
                    A("")
                    A("**%s:** %s" % (lab, f[k]))
            A("")
            A("**Evidence:**")
            for e in f["evidence"]:
                A("- " + ev_line(e))
                if e.get("excerpt"):
                    A("  ```")
                    A("  " + e["excerpt"].replace("\n", "\n  "))
                    A("  ```")
            if f.get("mitigations_checked"):
                A("")
                A("**Mitigations checked:** " + "; ".join(f["mitigations_checked"]))
            if f.get("verification_needed"):
                A("")
                A("**Verification still needed (not performed):** " + "; ".join(f["verification_needed"]))
            rel = [l for l in ctx["links"] if l["source_id"] == f["id"]]
            if rel:
                A("")
                A("**Related dependency advisories (not counted twice, not causal):** " + "; ".join("%s [%s]" % (", ".join(l["advisories"]), l["basis"]) for l in rel))
            A("")
            A("Static analysis only; not dynamically tested.")
    if src["rejected"]:
        A("")
        A("### Rejected source findings (not scored)")
        A("")
        A(table(["ID", "Title", "Problems"], [[r["id"], r["title"], "; ".join(r["problems"])] for r in src["rejected"]]))
    # 4 dependency
    A("")
    A("## 4. Dependency CVE scan")
    A("")
    A("Status: **%s** (complete: %s). Ecosystems scanned: %s." % (cve["status"], "yes" if cve["complete"] else "no", ", ".join(cve["ecosystems_scanned"]) or "none"))
    for r in cve["reasons"]:
        A("- `%s`: %s" % (r["code"], r["detail"]))
    if cve["status"] == CLEAN:
        A("")
        A("CLEAN here means: for the ecosystems scanned (%s), no known advisory in the snapshot below matched the resolved versions. Components listed under 'not covered' were not assessed." % ", ".join(cve["ecosystems_scanned"]))
    A("")
    A("### Per-project status")
    A("")
    if cve["projects"]:
        order = {s: i for i, s in enumerate((FINDINGS, SCAN_ERROR, NOT_ASSESSED, CLEAN))}
        A(table(["Project", "Scope", "Ecosystem", "Status", "Packages expected/scanned", "Reason or note"], [
            [p["id"], p["scope"], p["ecosystem"], p["status"], "%s/%s" % (p["packages_expected"], p["packages_scanned"]),
             "; ".join("%s: %s" % (r["code"], r["detail"]) for r in p["reasons"]) or ("%d finding row(s)" % p["finding_count"] if p["finding_count"] else "")]
            for p in sorted(cve["projects"], key=lambda p: (order[p["status"]], p["id"]))]))
    else:
        A("No project was scanned.")
    if cve["gaps"] or cve["uncovered"]:
        A("")
        A("### Not covered / not assessed")
        A("")
        A(table(["Kind", "Name", "Code", "Detail", "Paths (first)"], [[g["kind"], g["name"], g["code"], g["detail"], ", ".join(g["paths"][:5])] for g in cve["gaps"] + cve["uncovered"]]))
    A("")
    A("### Advisories (unique package, installed version, advisory)")
    A("")
    if cve["unique"]:
        us = sorted(cve["unique"], key=lambda u: (sev_rank(u["severity"]), u["package"].lower(), u["installed_version"], u["advisory_id"]))
        A(table(["Severity", "Package", "Installed", "Advisory / CVE", "Fixed in", "Kind", "Scope", "Projects"], [
            ["%s%s" % (u["severity"], (" (%s)" % u["severity_detail"].get("score")) if u["severity_detail"] and u["severity_detail"].get("score") else ""),
             u["package"], u["installed_version"], u["advisory_id"] + ((" / " + ", ".join(u["cve"])) if u["cve"] else ""),
             ", ".join(u["fixed_versions"]) or "none listed", "/".join(k for k in u["kinds"] if k), "/".join(u["scopes"]), ", ".join(u["projects"])] for u in us]))
        A("")
        A("Provenance (from the engine; identifiers shown exactly as reported):")
        A("")
        for u in us:
            sd = u["severity_detail"] or {}
            sn = u["snapshot"] or {}
            A("- **%s %s %s**: %s Severity basis: %s%s. Published %s, modified %s. Snapshot sha256 `%s`, last modified %s, age %s days. References: %s.%s" % (
                u["package"], u["installed_version"], u["advisory_id"], (u["summary"] or "").strip() + (" " if u["summary"] else ""),
                sd.get("basis", "n/a"), (", vector " + sd["vector"]) if sd.get("vector") else "", u["published"], u["modified"],
                (sn.get("sha256") or "")[:12], sn.get("last_modified"), sn.get("age_days"),
                ", ".join(r["url"] for r in u["references"][:3]) or "none", ("  NOTE: " + " ".join(u["id_notes"])) if u["id_notes"] else ""))
    else:
        A("No advisories were reported.")
    # 5 links
    A("")
    A("## 5. Cross-links between the two tracks")
    A("")
    if ctx["links"]:
        A(table(["Source finding", "Package", "Basis", "Advisories"], [[l["source_id"], l["package"], l["basis"], "; ".join(l["advisories"])] for l in ctx["links"]]))
        A("")
        A("A link means 'review together'. It does not mean one causes or proves the other. Each item is counted once in its own track.")
    else:
        A("No links were found.")
    # 6 gaps
    A("")
    A("## 6. Verification gaps and limitations")
    A("")
    for g in ctx["gaps_summary"]:
        A("- " + g)
    A("")
    A("Disclosures:")
    for d in cfg["disclosures"]:
        A("- " + d)
    # 7 provenance
    A("")
    A("## 7. Provenance and versions")
    A("")
    A(table(["Item", "Value"], ctx["provenance"]))
    if cve.get("database"):
        A("")
        A("Database provenance and freshness (a stale, invalid, unsigned or unavailable database never yields CLEAN):")
        A("")
        rows = []
        for k, d in cve["database"].items():
            rows += [[k, "Source", "%s%s" % (d["source"], (" from " + d["origin_url"]) if d.get("origin_url") else "")],
                     [k, "Snapshot id / sequence", "%s / %s" % (d.get("snapshot_id") or "n/a", d.get("sequence") if d.get("sequence") is not None else "n/a")],
                     [k, "SHA-256", d.get("sha256") or "n/a"],
                     [k, "Signature verified", "YES" if d.get("signature_verified") else "NO"],
                     [k, "Upstream last modified", d.get("upstream_last_modified") or "n/a"],
                     [k, "Last successful local update", d.get("last_successful_update") or "not recorded"],
                     [k, "Last update attempt", "%s: %s" % (d.get("last_attempt_at") or "not recorded", d.get("last_attempt_result") or "n/a")],
                     [k, "Confirmation (signed hub heartbeat)", d.get("confirmed_at") or "none"],
                     [k, "Freshness", "%s%s (age %s days)" % (d.get("freshness") or "n/a", (": " + d["freshness_reason"]) if d.get("freshness_reason") else "", d.get("age_days"))],
                     [k, "Records / status", "%s / %s" % (d.get("record_count"), "usable" if d.get("ok") else "NOT usable: %s %s" % (d.get("code"), d.get("detail")))]]
        A(table(["Ecosystem", "Field", "Value"], rows))
    elif cve.get("snapshots"):
        A("")
        A("Database snapshots:")
        A("")
        A(table(["Ecosystem", "ok", "age (days)", "freshness", "last modified", "sha256", "records"], [
            [k, v.get("ok"), v.get("age_days"), v.get("freshness"), (v.get("meta") or {}).get("last_modified"), ((v.get("meta") or {}).get("sha256") or "")[:12],
             (v.get("meta") or {}).get("record_count")] for k, v in cve["snapshots"].items()]))
    if src["warnings"]:
        A("")
        A("## 8. Source input warnings")
        A("")
        for w in src["warnings"]:
            A("- " + w)
    A("")
    A("*Static review and offline version matching only. No compliance claim is made.*")
    return "\n".join(L) + "\n"


def render_tasks_index(ctx):
    L = ["# Security Remediation Tasks", "",
         "Generated by %s %s on %s for `%s`. The review is read-only: **no task has been applied**. Remediation happens only when you explicitly request it for a specific task." % (
             ctx["cfg"]["product"]["name"], ctx["cfg"]["product"]["version"], ctx["generated"], ctx["root"]), "",
         "Priority: P0 immediate, P1 next release, P2 planned, P3 backlog. Task numbers are assigned per run in priority order and are not stable across runs.", ""]
    L.append(table(["Task", "Priority", "Type", "Severity", "Items", "Affected", "Title"], [
        ["[%s](tasks/%s.md)" % (t["id"], t["id"]), t["priority"], t["kind"], t["severity"], ", ".join(t["items"][:4]) + ("..." if len(t["items"]) > 4 else ""),
         ", ".join(t["affected"][:3]) + ("..." if len(t["affected"]) > 3 else ""), t["title"]] for t in ctx["tasks"]]))
    L += ["", "## Item to task map (no duplicates)", ""]
    rows = []
    for t in ctx["tasks"]:
        for it in t["items"]:
            rows.append([t["track"], it, t["id"]])
    L.append(table(["Track", "Item", "Task"], rows))
    return "\n".join(L) + "\n"


def render_task(t, ctx):
    L = ["# %s: %s" % (t["id"], t["title"]), "",
         "- **Priority:** %s" % t["priority"], "- **Type:** %s" % t["kind"], "- **Track:** %s" % t["track"],
         "- **Severity:** %s" % t["severity"], "- **Confidence / status:** %s" % t["confidence"], "- **Status:** Open (not started; nothing applied by the review)",
         "- **Items:** " + ", ".join(t["items"])]
    if t.get("cwe"):
        L.append("- **CWE:** " + ", ".join(t["cwe"]))
    L += ["", "## Affected", ""]
    L += ["- `%s`" % a for a in t["affected"]] or ["- (none listed)"]
    if t.get("evidence"):
        L += ["", "## Evidence (file:line)", ""] + ["- " + ev_line(e) for e in t["evidence"]]
    if t.get("dep"):
        L += ["", "## Advisory provenance", ""]
        for u in t["dep"]["advisories"]:
            L.append("- %s%s: severity %s; fixed versions %s; affected ranges %s; snapshot %s (last modified %s)%s" % (
                u["advisory_id"], (" / " + ", ".join(u["cve"])) if u["cve"] else "", u["severity"], ", ".join(u["fixed_versions"]) or "none listed",
                ", ".join(u["affected_ranges"]) or "n/a", ((u["snapshot"] or {}).get("sha256") or "")[:12], (u["snapshot"] or {}).get("last_modified"),
                ("; NOTE: " + " ".join(u["id_notes"])) if u["id_notes"] else ""))
        L.append("- Projects: " + ", ".join(t["dep"]["projects"]))
    L += ["", "## Background", "", t.get("background") or "(none)", "", "## Impact", "", t.get("impact") or "(none)", "",
          "## Required change", "", t["required_change"], "", "## Expected outcome", "", t["outcome"], "", "## Acceptance criteria", ""]
    L += ["- [ ] " + c for c in t["acceptance"]]
    if t.get("verification"):
        L += ["", "## Verification not yet performed (needs approval where active)", ""] + ["- " + v for v in t["verification"]]
    if t.get("related"):
        L += ["", "## Related items (not causal, not double counted)", ""]
        for l in t["related"]:
            L.append("- %s: %s (%s)" % (l["source_id"], "; ".join(l["advisories"]), l["basis"]))
    L += ["", "---", "Read-only note: this task was generated by the review. No project file was changed."]
    return "\n".join(L) + "\n"


def write_all(out, ctx, results):
    write_text(os.path.join(out, "SECURITY-REPORT.md"), render_report(ctx))
    write_text(os.path.join(out, "SECURITY-TASKS.md"), render_tasks_index(ctx))
    for t in ctx["tasks"]:
        write_text(os.path.join(out, "tasks", t["id"] + ".md"), render_task(t, ctx))
    write_json(os.path.join(out, "combined-results.json"), results)
