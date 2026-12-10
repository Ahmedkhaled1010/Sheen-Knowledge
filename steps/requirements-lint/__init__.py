"""Spec Kit workflow step: requirements lint.

Checks requirement statements (lines such as ``- REQ-1: The system must ...``)
for problems that make a requirement hard to build or test:

high  duplicate id, TBD / TBC / "to be defined", fewer than 3 words
warn  vague wording (fast, user-friendly, etc., as needed ...), a performance
      word with no number and unit, no obligation word (must / shall / will)
info  weak "should", very long, several "and"s (may be more than one requirement)

These are wording heuristics. They cannot tell whether a requirement is right.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_DEFAULT_ID = r"REQ-\d+"
_TBD = re.compile(r"\b(tbd|tbc|tba|to be (defined|determined|confirmed|decided)|\?\?)\b", re.I)
_VAGUE = re.compile(
    r"\b(user[- ]friendly|easy|easily|intuitive|flexible|robust|scalable|efficient(ly)?|appropriate(ly)?|adequate(ly)?|reasonable|"
    r"as needed|if possible|where possible|minimal|minimise|minimize|maximi[sz]e|optimal|state[- ]of[- ]the[- ]art|etc\.?|and/or|"
    r"and so on|various|several|some|sufficient|seamless(ly)?|modern|best practice)\b", re.I)
_PERF = re.compile(r"\b(fast|quick(ly)?|slow|responsive(ly)?|real[- ]time|instant(ly)?|high performance|low latency|lightweight)\b", re.I)
_MEASURE = re.compile(r"\d+(\.\d+)?\s?(ms|milliseconds?|s|sec(onds?)?|min(utes?)?|h|hours?|%|rps|requests?|users?|mb|gb|kb)\b", re.I)
_MODAL = re.compile(r"\b(must|shall|will)\b", re.I)
_WEAK = re.compile(r"\bshould\b", re.I)


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def parse_requirements(text: str, id_pattern: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Requirements with continuation lines joined. Returns (requirements, duplicate ids)."""
    rx = re.compile(r"^\s*(?:[-*+]\s*|#+\s*|\d+[.)]\s*)?\**(" + id_pattern + r")\**\s*[:.\-–—]?\s*(.*)$")
    reqs: list[dict[str, Any]] = []
    seen: set[str] = set()
    dupes: list[str] = []
    for n, line in enumerate(text.splitlines(), 1):
        m = rx.match(line)
        if m:
            rid, body = m.group(1), m.group(2).strip().strip("*").strip()
            if rid in seen:
                dupes.append(rid)
            seen.add(rid)
            reqs.append({"id": rid, "text": body, "line": n})
        elif reqs and line.startswith((" ", "\t")) and line.strip() and not line.lstrip().startswith(("-", "*", "+", "#")):
            reqs[-1]["text"] += " " + line.strip()
    return reqs, dupes


def lint_requirement(req: dict[str, Any]) -> list[dict[str, str]]:
    text, out = req["text"], []

    def add(sev: str, rule: str, detail: str) -> None:
        out.append({"severity": sev, "rule": rule, "detail": detail})

    words = len(re.findall(r"\w+", text))
    if words < 3:
        add("high", "too-short", "Fewer than 3 words; this is not a testable statement.")
    if _TBD.search(text):
        add("high", "tbd", "Contains TBD/TBC or 'to be defined'; the requirement is not finished.")
    vague = sorted({m.group(0).lower() for m in _VAGUE.finditer(text)})
    if vague:
        add("warn", "vague-wording", "Vague wording: " + ", ".join(vague) + ". Replace with something a test can check.")
    if _PERF.search(text) and not _MEASURE.search(text):
        add("warn", "unmeasurable-performance", "A performance word is used without a number and unit (for example '2 seconds', '95%').")
    if not _MODAL.search(text):
        if _WEAK.search(text):
            add("info", "weak-obligation", "'should' is optional wording. Use 'must' or 'shall' if it is required.")
        else:
            add("warn", "no-obligation-word", "No 'must', 'shall' or 'will'; it is unclear whether this is required.")
    if words > 45:
        add("info", "long", f"{words} words; consider splitting.")
    if len(re.findall(r"\band\b", text, re.I)) >= 3:
        add("info", "compound", "Several 'and's; this may be more than one requirement.")
    return out


class RequirementsLintStep(StepBase):
    """Lint requirement statements."""

    type_key = "requirements-lint"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"requirements-lint step {config.get('id', '?')!r}"
        if not isinstance(config.get("file"), str) or not config.get("file"):
            errors.append(f"{label}: 'file' (path to the requirements Markdown) is required.")
        if config.get("fail_on", "high") not in ("none", "high", "warn"):
            errors.append(f"{label}: 'fail_on' must be none, high or warn.")
        if "id_pattern" in config:
            if not isinstance(config["id_pattern"], str):
                errors.append(f"{label}: 'id_pattern' must be a string.")
            else:
                try:
                    re.compile(config["id_pattern"])
                except re.error as exc:
                    errors.append(f"{label}: 'id_pattern' is not a valid regex: {exc}")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            root = Path(_render(config.get("target"), context) or context.project_root or ".").resolve()
            path = Path(_render(config["file"], context))
            path = path if path.is_absolute() else root / path
            if not path.is_file():
                raise ValueError(f"File not found: {path}")
            reqs, dupes = parse_requirements(path.read_text(encoding="utf-8", errors="replace"), config.get("id_pattern", _DEFAULT_ID))
            if not reqs:
                raise ValueError(f"No requirements found in {path} (expected lines like '- REQ-1: The system must ...').")
            items = []
            for r in reqs:
                f = lint_requirement(r)
                if r["id"] in dupes:
                    f.insert(0, {"severity": "high", "rule": "duplicate-id", "detail": f"{r['id']} is used more than once."})
                items.append({"id": r["id"], "line": r["line"], "text": r["text"], "findings": f})
            allf = [f for i in items for f in i["findings"]]
            counts = {s: sum(1 for f in allf if f["severity"] == s) for s in ("high", "warn", "info")}
            clean = sum(1 for i in items if not i["findings"])
            output = {"file": str(path), "requirements": items, "total": len(items), "clean": clean, "counts": counts,
                      "note": "Wording heuristics only. A clean requirement can still be wrong or incomplete."}
            fail_on = config.get("fail_on", "high")
            if (fail_on == "high" and counts["high"]) or (fail_on == "warn" and (counts["high"] or counts["warn"])):
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"requirements-lint step {step_id!r}: {counts['high']} high and {counts['warn']} warning finding(s) "
                                        f"across {len(items)} requirement(s).")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"requirements-lint step {step_id!r} failed: {exc}")
