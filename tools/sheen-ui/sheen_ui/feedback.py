"""Optional workflow feedback, stored locally as JSON Lines. No network, no analytics service.

One line per answer, in <project>\\.specify\\sheen\\feedback.jsonl:
  {"v": 1, "timestamp": "...Z", "workflow": "test-planning", "status": "completed",
   "helped": "yes|partial|no", "problem": false, "note": "..."}

It never stores workflow inputs, run ids, file paths, secrets or names. The free-text note (only asked when there was a problem) is capped and
scrubbed on a best-effort basis (emails, token-like strings, credentials in URLs, user names in Windows paths, and any secret typed into this
session); the page tells people not to type personal data, because no scrubbing is perfect.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path
from typing import Any, Iterable

FILE_REL = ".specify/sheen/feedback.jsonl"
HELPED = ("yes", "partial", "no")
PROBLEM = ("yes", "no")
FINAL_STATUSES = ("completed", "failed", "aborted")
MAX_NOTE = 300
MAX_NOTE_INPUT = 2000
MAX_FILE = 1_000_000
REDACTED = "[removed]"

_PATTERNS = [
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),                      # e-mail address
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"),                                  # bearer token
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),                                    # private key header
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),                                         # AWS key id
    re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"),                         # credentials inside a URL
    re.compile(r"(?i)\b(?:pat|token|password|passwd|secret|api[_-]?key)\s*[:=]\s*\S+"),   # key = value
    re.compile(r"\b(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{24,}\b"),   # a long mixed token-like string
]
_USER_PATH = re.compile(r"(?i)([A-Za-z]:\\Users\\)[^\\/\s]+")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class FeedbackError(ValueError):
    pass


def clean_note(text: str, secrets: Iterable[str] = ()) -> tuple[str, bool]:
    """(note, changed). Collapses whitespace, removes secret-looking text and secrets of this session, caps the length."""
    if len(text) > MAX_NOTE_INPUT:
        raise FeedbackError("the note is too long")
    out = _CONTROL.sub(" ", text)
    out = re.sub(r"\s+", " ", out).strip()
    before = out
    for secret in secrets:
        if secret and len(secret) >= 4:
            out = out.replace(secret, REDACTED)
    for pat in _PATTERNS:
        out = pat.sub(REDACTED, out)
    out = _USER_PATH.sub(r"\1[user]", out)
    changed = out != before
    if len(out) > MAX_NOTE:
        out = out[: MAX_NOTE - 1].rstrip() + "…"
    return out, changed


def make_entry(workflow: str, status: str, helped: str, problem: str, note: str = "", secrets: Iterable[str] = (),
               now: _dt.datetime | None = None) -> tuple[dict[str, Any], bool]:
    if status not in FINAL_STATUSES:
        raise FeedbackError("feedback is only collected for a finished run")
    if helped not in HELPED:
        raise FeedbackError("helped must be yes, partial or no")
    if problem not in PROBLEM:
        raise FeedbackError("problem must be yes or no")
    cleaned, changed = clean_note(note or "", secrets) if problem == "yes" else ("", False)
    now = now or _dt.datetime.now(_dt.timezone.utc)
    entry = {"v": 1, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow": workflow, "status": status,
             "helped": helped, "problem": problem == "yes", "note": cleaned}
    return entry, changed


def path_for(project: Path | str) -> Path:
    return Path(project) / FILE_REL


def append(project: Path | str, entry: dict[str, Any]) -> Path:
    p = path_for(project)
    if p.exists() and p.stat().st_size > MAX_FILE:
        raise FeedbackError("the feedback file is full; move it somewhere else and try again")
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")
    return p


def read_all(project: Path | str) -> list[dict[str, Any]]:
    p = path_for(project)
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("workflow"):
            out.append(d)
    return out


def summarize(entries: list[dict[str, Any]]) -> dict[str, Any]:
    by: dict[str, dict[str, int]] = {}
    for e in entries:
        w = by.setdefault(str(e.get("workflow")), {"count": 0, "yes": 0, "partial": 0, "no": 0, "problems": 0})
        w["count"] += 1
        if e.get("helped") in HELPED:
            w[e["helped"]] += 1
        if e.get("problem"):
            w["problems"] += 1
    return {"total": len(entries), "workflows": by}


def render_text(project: Path | str, entries: list[dict[str, Any]], last: int = 10) -> str:
    if not entries:
        return f"No feedback yet. It is stored in {path_for(project)} when someone sends it from the Sheen UI."
    s = summarize(entries)
    lines = [f"{s['total']} feedback {'entry' if s['total'] == 1 else 'entries'} in {path_for(project)}", "", f"  {'workflow':28} {'count':>5} {'yes':>4} {'partly':>6} {'no':>3} {'problems':>8}"]
    for w, c in sorted(s["workflows"].items()):
        lines.append(f"  {w:28} {c['count']:5} {c['yes']:4} {c['partial']:6} {c['no']:3} {c['problems']:8}")
    notes = [e for e in entries if e.get("note")][-last:]
    if notes:
        lines += ["", "Latest notes:"]
        lines += [f"  {e.get('timestamp', '')[:10]} {e.get('workflow')} ({e.get('status')}): {e['note']}" for e in notes]
    return "\n".join(lines)
