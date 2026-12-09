"""Source-review input: validation of the agent's structured findings and the source component status.

The agent (read-only, cannot write files) returns a JSON block; the entry point saves it and this module
validates it. Invalid findings are never dropped silently: they are listed as rejected with reasons.
"""
import os
import re

from .model import CLEAN, FINDINGS, NOT_ASSESSED, SCAN_ERROR, norm_severity

CONFIDENCES = ("CONFIRMED", "PROBABLE", "INFORMATIONAL")
AREA_STATUSES = ("Reviewed", "Partially reviewed", "Not applicable", "Not reviewed")
MAX_CHECK_BYTES = 8 * 1024 * 1024

_KEY = r"(?:passw(?:or)?d|pwd|secret|api[_-]?key|token|accountkey|sas)\w*"
SECRET_RE = re.compile(r"(?i)(?P<k>" + _KEY + r"\s*[=:]\s*[\"']?)(?P<v>(?!\*{2,}|<?redacted|\[redacted)[^\s\"';,*]{6,})")
OTHER_SECRETS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\."),
]


def redact(text):
    """Replace secret-looking values. Returns (new_text, count)."""
    if not isinstance(text, str):
        return text, 0
    n = 0

    def sub(m):
        nonlocal n
        n += 1
        return m.group("k") + "****"
    out = SECRET_RE.sub(sub, text)
    for rx in OTHER_SECRETS:
        out, k = rx.subn("[REDACTED]", out)
        n += k
    return out, n


def _norm(s):
    return re.sub(r"\s+", "", s or "")


def _check_evidence(root, ev):
    """Return (status, note). status: verified | missing_file | line_out_of_range | unchecked."""
    full = os.path.normpath(os.path.join(root, ev["file"]))
    if not full.startswith(os.path.normpath(root)):
        return "missing_file", "path escapes the project root"
    if not os.path.isfile(full):
        return "missing_file", "file not found"
    try:
        if os.path.getsize(full) > MAX_CHECK_BYTES:
            return "unchecked", "file too large to verify"
        with open(full, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError as e:
        return "unchecked", "unreadable: %s" % e
    last = ev.get("end_line") or ev["line"]
    if ev["line"] < 1 or last > len(lines) or last < ev["line"]:
        return "line_out_of_range", "file has %d lines" % len(lines)
    ex = ev.get("excerpt")
    if ex and "****" not in ex and len(_norm(ex)) >= 6:
        lo, hi = max(0, ev["line"] - 3), min(len(lines), last + 2)
        window = _norm("".join(lines[lo:hi]))
        if _norm(ex) not in window:
            return "verified", "EXCERPT_MISMATCH: excerpt not found within 2 lines of the cited range"
    return "verified", ""


def validate(doc, root=None, required_areas=()):
    """Validate a parsed sr.source/1 document.

    Returns dict(fatal=str|None, findings=[...], rejected=[...], warnings=[...], coverage=[...], scope={...}, reviewer={...}).
    """
    res = {"fatal": None, "findings": [], "rejected": [], "warnings": [], "coverage": [], "scope": {}, "reviewer": {}}
    if not isinstance(doc, dict) or doc.get("schema") != "sr.source/1":
        res["fatal"] = "input is not an sr.source/1 document (missing or wrong 'schema')"
        return res
    if not isinstance(doc.get("findings"), list):
        res["fatal"] = "'findings' must be a list"
        return res
    res["scope"] = doc.get("scope") if isinstance(doc.get("scope"), dict) else {}
    res["reviewer"] = doc.get("reviewer") if isinstance(doc.get("reviewer"), dict) else {}
    res["profile"] = doc.get("profile") if isinstance(doc.get("profile"), dict) else {}
    cov = doc.get("coverage") if isinstance(doc.get("coverage"), list) else []
    for c in cov:
        if isinstance(c, dict) and c.get("area"):
            st = c.get("status")
            if st not in AREA_STATUSES:
                res["warnings"].append("coverage area %r has invalid status %r; treated as Not reviewed" % (c.get("area"), st))
                st = "Not reviewed"
            res["coverage"].append({"area": str(c["area"]), "status": st, "reason": str(c.get("reason", ""))})
    seen = set()
    for i, raw in enumerate(doc["findings"]):
        problems, warns = [], []
        if not isinstance(raw, dict):
            res["rejected"].append({"id": "#%d" % i, "title": "", "problems": ["finding is not an object"]})
            continue
        fid = str(raw.get("id") or "").strip()
        if not fid:
            fid = "SRC-%03d" % (i + 1)
            warns.append("missing id; assigned %s" % fid)
        if fid in seen:
            problems.append("duplicate id %s" % fid)
        title = str(raw.get("title") or "").strip()
        if not title:
            problems.append("missing title")
        sev = norm_severity(raw.get("severity"))
        if sev in (None, "UNKNOWN"):
            problems.append("invalid severity %r (use CRITICAL/HIGH/MEDIUM/LOW/INFORMATIONAL)" % (raw.get("severity"),))
        conf = str(raw.get("confidence") or "").strip().upper()
        if conf not in CONFIDENCES:
            problems.append("invalid confidence %r (use CONFIRMED/PROBABLE/INFORMATIONAL)" % (raw.get("confidence"),))
        evs = []
        ev_in = raw.get("evidence")
        if not isinstance(ev_in, list) or not ev_in:
            problems.append("no file:line evidence")
            ev_in = []
        redactions = 0
        for e in ev_in:
            if not isinstance(e, dict) or not isinstance(e.get("file"), str) or not isinstance(e.get("line"), int) or isinstance(e.get("line"), bool):
                problems.append("evidence entry needs string 'file' and integer 'line'")
                continue
            f = e["file"].replace("\\", "/").strip()
            if (not f or f.startswith("/") or re.match(r"^[A-Za-z]:", f) or ".." in f.split("/")):
                problems.append("evidence path must be relative and inside the project: %r" % e["file"])
                continue
            item = {"file": f, "line": e["line"]}
            if isinstance(e.get("end_line"), int) and not isinstance(e.get("end_line"), bool):
                item["end_line"] = e["end_line"]
            if isinstance(e.get("excerpt"), str):
                item["excerpt"], k = redact(e["excerpt"])
                redactions += k
            if root:
                st, note = _check_evidence(root, item)
                item["check"] = st
                if note:
                    item["check_note"] = note
                if st in ("missing_file", "line_out_of_range"):
                    problems.append("evidence %s:%s %s (%s)" % (f, e["line"], st.replace("_", " "), note))
                elif note.startswith("EXCERPT_MISMATCH"):
                    warns.append("evidence %s:%s %s" % (f, e["line"], note))
            else:
                item["check"] = "unchecked"
            evs.append(item)
        out = {"id": fid, "title": title, "severity": sev, "confidence": conf, "evidence": evs}
        for k in ("category", "description", "impact", "attack_scenario", "recommendation", "cvss_vector", "priority_hint"):
            if isinstance(raw.get(k), str):
                out[k], kk = redact(raw[k])
                redactions += kk
        for k in ("cwe", "acceptance_criteria", "verification_needed", "related_packages", "mitigations_checked"):
            if isinstance(raw.get(k), list):
                vals = []
                for v in raw[k]:
                    s, kk = redact(str(v))
                    redactions += kk
                    vals.append(s)
                out[k] = vals
        if redactions:
            warns.append("%d secret-looking value(s) redacted from the finding text" % redactions)
        out["redactions"] = redactions
        if problems:
            res["rejected"].append({"id": fid, "title": title, "problems": problems})
            continue
        seen.add(fid)
        out["warnings"] = warns
        res["findings"].append(out)
        for w in warns:
            res["warnings"].append("%s: %s" % (fid, w))
    return res


def component(val, root_given, required_areas, provided=True):
    """Compute the source component result from a validate() result (or None when not provided)."""
    if not provided:
        return {"status": NOT_ASSESSED, "complete": False,
                "reasons": [{"code": "SOURCE_REVIEW_NOT_PROVIDED",
                             "detail": "no source-review findings were supplied; the source-code review was not performed or not ingested"}],
                "findings": [], "rejected": [], "warnings": [], "coverage": [], "scope": {}, "reviewer": {}, "coverage_gaps": []}
    if val["fatal"]:
        return {"status": SCAN_ERROR, "complete": False,
                "reasons": [{"code": "SOURCE_INPUT_INVALID", "detail": val["fatal"]}],
                "findings": [], "rejected": [], "warnings": val["warnings"], "coverage": [], "scope": {}, "reviewer": {}, "coverage_gaps": []}
    reasons = []
    by_area = {c["area"]: c for c in val["coverage"]}
    gaps = []
    for a in required_areas:
        c = by_area.get(a)
        if c is None:
            gaps.append({"area": a, "status": "Not reported", "reason": "area missing from the coverage list"})
        elif c["status"] == "Not applicable":
            if not c["reason"].strip():
                gaps.append({"area": a, "status": "Not applicable", "reason": "marked Not applicable without a reason"})
        elif c["status"] != "Reviewed":
            gaps.append(c)
    mode = (val["scope"] or {}).get("mode")
    complete = True
    if mode != "full":
        complete = False
        reasons.append({"code": "SCOPE_NOT_FULL", "detail": "review mode is %r, not 'full'" % (mode,)})
    if gaps:
        complete = False
        reasons.append({"code": "COVERAGE_INCOMPLETE",
                        "detail": "required areas not fully reviewed: " + ", ".join("%s (%s)" % (g["area"], g["status"]) for g in gaps)})
    if val["rejected"]:
        complete = False
        reasons.append({"code": "FINDINGS_REJECTED",
                        "detail": "%d finding(s) failed validation and are listed as rejected, not scored" % len(val["rejected"])})
    if not root_given:
        complete = False
        reasons.append({"code": "EVIDENCE_NOT_CHECKED", "detail": "no project root given; file:line evidence was not checked against files"})
    if val["findings"]:
        status = FINDINGS
    elif val["rejected"]:
        status = SCAN_ERROR
    elif complete:
        status = CLEAN
    else:
        status = NOT_ASSESSED
    return {"status": status, "complete": complete, "reasons": reasons, "findings": val["findings"],
            "rejected": val["rejected"], "warnings": val["warnings"], "coverage": val["coverage"],
            "scope": val["scope"], "reviewer": val["reviewer"], "profile": val.get("profile", {}), "coverage_gaps": gaps}
