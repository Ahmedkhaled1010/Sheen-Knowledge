"""Shared constants and small helpers."""
import json
import os

FINDINGS = "FINDINGS"
CLEAN = "CLEAN"
NOT_ASSESSED = "NOT_ASSESSED"
SCAN_ERROR = "SCAN_ERROR"
STATUSES = (FINDINGS, CLEAN, NOT_ASSESSED, SCAN_ERROR)

SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFORMATIONAL"]
SEV_RANK = {s: i for i, s in enumerate(SEVERITIES)}
PRIORITIES = ["P0", "P1", "P2", "P3"]


def norm_severity(v):
    s = str(v or "").strip().upper()
    if s in ("INFO", "INFORMATION", "INFORMATIONAL"):
        return "INFORMATIONAL"
    if s == "MODERATE":
        return "MEDIUM"
    if s in SEV_RANK or s == "UNKNOWN":
        return s
    return None


def sev_rank(s):
    """Ordering rank; UNKNOWN sorts with MEDIUM so it is never buried."""
    return SEV_RANK.get(s, SEV_RANK["MEDIUM"])


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def write_json(path, obj):
    write_text(path, json.dumps(obj, indent=1, sort_keys=False))


def rollup(items):
    """Roll component statuses into one headline.

    items: iterable of (status, complete). Headline precedence: FINDINGS if any finding exists,
    else SCAN_ERROR, else NOT_ASSESSED, else CLEAN. CLEAN only when every item is CLEAN and complete.
    Returns (headline, complete, per_status_counts).
    """
    items = list(items)
    counts = {s: 0 for s in STATUSES}
    for st, _c in items:
        counts[st] += 1
    complete = bool(items) and all(c for _s, c in items) and counts[NOT_ASSESSED] == 0 and counts[SCAN_ERROR] == 0
    if counts[FINDINGS]:
        head = FINDINGS
    elif counts[SCAN_ERROR]:
        head = SCAN_ERROR
    elif counts[NOT_ASSESSED] or not items:
        head = NOT_ASSESSED
    elif complete:
        head = CLEAN
    else:
        head = NOT_ASSESSED
    return head, complete, counts
