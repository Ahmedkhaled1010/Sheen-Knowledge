"""Spec Kit workflow step: post-incident report lint.

Checks a post-incident (blameless postmortem) report in Markdown for:

high  a missing or empty required section; no action items
warn  severity not stated; impact with no number; blame language aimed at people
info  a single stated cause (incidents rarely have one); action items that are all
      one type (prevent, detect, mitigate)

Default required sections (a name with ``|`` accepts any alternative):
Summary, Impact, Timeline, Detection, Root cause|Contributing factors, Resolution,
What went well, What went badly|What went wrong, Action items, Lessons.

These are heuristics on structure and wording. They cannot tell whether the analysis
is right, and blame language can hide in polite words. The goal of a postmortem is
to learn how the SYSTEM allowed the failure, not to find a person to blame.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_DEFAULT_SECTIONS = ["Summary", "Impact", "Timeline", "Detection", "Root cause|Contributing factors", "Resolution",
                     "What went well", "What went badly|What went wrong", "Action items", "Lessons"]
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_SEVERITY = re.compile(r"\b(sev[ -]?[0-5]|severity\s*[:=]?\s*[0-5a-z]+|p[0-4])\b", re.I)
_BLAME = re.compile(
    r"\b(human error|operator error|user error|careless(ly)?|negligen(t|ce)|incompetent|lazy|stupid|idiot|"
    r"should have known|should have noticed|failed to (notice|check|read|test|follow)|forgot to|didn'?t bother|"
    r"(his|her|their) (mistake|fault|error)|(is|was) (at fault|to blame|responsible for the (outage|incident|failure))|"
    r"blame[sd]?|fault of)\b", re.I)
_CAUSE_FACTORS = re.compile(r"\b(contributing|factors?|also|combined with|in addition|second(ly)?|both)\b", re.I)
_ACTION = re.compile(r"^\s*[-*+]\s*\[( |x|X)\]\s*(.*)$")
_TYPES = ("prevent", "detect", "mitigate")


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def sections_of(text: str) -> list[dict[str, Any]]:
    lines = text.splitlines()
    heads = [(i, len(m.group(1)), m.group(2)) for i, line in enumerate(lines) for m in [_HEADING.match(line)] if m]
    out = []
    for idx, (i, level, title) in enumerate(heads):
        end = len(lines)
        for j, lvl, _ in heads[idx + 1:]:
            if lvl <= level:
                end = j
                break
        body = "\n".join(lines[i + 1:end])
        out.append({"title": title, "line": i + 1, "words": len(re.findall(r"\w+", body)), "body": body})
    return out


def _find(secs: list[dict[str, Any]], spec: str) -> list[dict[str, Any]]:
    alts = [a.strip().lower() for a in spec.split("|") if a.strip()]
    return [s for s in secs if any(a in s["title"].lower() for a in alts)]


def lint(text: str, required: list[str], min_words: int) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []

    def add(sev: str, rule: str, detail: str, line: int | None = None) -> None:
        findings.append({"severity": sev, "rule": rule, "line": line, "detail": detail})

    secs = sections_of(text)
    for spec in required:
        hit = _find(secs, spec)
        label = spec.split("|")[0]
        if not hit:
            add("high", "missing-section", f"No '{label}' section.")
        elif max(s["words"] for s in hit) < min_words and "action" not in spec.lower():
            add("high", "empty-section", f"'{hit[0]['title']}' has fewer than {min_words} words.", hit[0]["line"])

    if not _SEVERITY.search(text):
        add("warn", "no-severity", "No severity is stated (for example 'Severity: SEV2').")
    impact = _find(secs, "Impact")
    if impact and not re.search(r"\d", " ".join(s["body"] for s in impact)):
        add("warn", "impact-not-quantified", "The Impact section has no number (users affected, duration, orders, money). Say how big it was.")

    for n, line in enumerate(text.splitlines(), 1):
        if _HEADING.match(line):
            continue
        phrases = sorted({m.group(0).lower() for m in _BLAME.finditer(line)})
        if phrases:
            quoted = ", ".join(f"'{x}'" for x in phrases)
            add("warn", "blame-language", f"{quoted}: describe what the system allowed (missing check, unclear alert, risky default), not who erred.", n)

    cause = _find(secs, "Root cause|Contributing factors")
    if cause:
        body = " ".join(s["body"] for s in cause)
        bullets = len(re.findall(r"^\s*(?:[-*+]|\d+[.)])\s+\S", body, flags=re.M))
        if bullets < 2 and not _CAUSE_FACTORS.search(body):
            add("info", "single-cause", "Only one cause is described. Incidents usually have several contributing factors; consider what else had to be true.", cause[0]["line"])

    actions = [_ACTION.match(l) for l in text.splitlines()]
    actions = [a for a in actions if a]
    if not actions:
        add("high", "no-actions", "No action items (lines like '- [ ] A-1: ... | owner: ... | due: ...').")
    else:
        lower = " ".join(a.group(2).lower() for a in actions)
        present = [t for t in _TYPES if f"[{t}]" in lower or f"{t}:" in lower]
        if len(present) == 1:
            add("info", "one-action-type", f"All typed actions are '{present[0]}'. Consider prevent, detect and mitigate actions.")
    return findings


class IncidentLintStep(StepBase):
    """Lint a post-incident report."""

    type_key = "incident-lint"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"incident-lint step {config.get('id', '?')!r}"
        if not isinstance(config.get("report"), str) or not config.get("report"):
            errors.append(f"{label}: 'report' (path to the incident report) is required.")
        req = config.get("required_sections", _DEFAULT_SECTIONS)
        if not isinstance(req, list) or not req or not all(isinstance(r, str) and r for r in req):
            errors.append(f"{label}: 'required_sections' must be a non-empty list of section names.")
        mw = config.get("min_words", 10)
        if isinstance(mw, bool) or not isinstance(mw, int) or mw < 0:
            errors.append(f"{label}: 'min_words' must be a non-negative integer.")
        if config.get("fail_on", "high") not in ("none", "high", "warn"):
            errors.append(f"{label}: 'fail_on' must be none, high or warn.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            root = Path(_render(config.get("target"), context) or context.project_root or ".").resolve()
            path = Path(_render(config["report"], context))
            path = path if path.is_absolute() else root / path
            if not path.is_file():
                raise ValueError(f"Report not found: {path}")
            text = path.read_text(encoding="utf-8", errors="replace")
            if not text.strip():
                raise ValueError("Report is empty.")
            findings = lint(text, list(config.get("required_sections", _DEFAULT_SECTIONS)), config.get("min_words", 10))
            counts = {s: sum(1 for f in findings if f["severity"] == s) for s in ("high", "warn", "info")}
            out = {"report": str(path), "findings": findings, "counts": counts, "sections": [s["title"] for s in sections_of(text)],
                   "summary": f"{counts['high']} high, {counts['warn']} warn, {counts['info']} info",
                   "note": "Heuristics on structure and wording. They cannot tell whether the analysis is right, and blame can hide in polite words."}
            fail_on = config.get("fail_on", "high")
            if (fail_on == "high" and counts["high"]) or (fail_on == "warn" and (counts["high"] or counts["warn"])):
                return StepResult(status=StepStatus.FAILED, output=out, error=f"incident-lint step {step_id!r}: {out['summary']} in {path.name}.")
            return StepResult(status=StepStatus.COMPLETED, output=out)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"incident-lint step {step_id!r} failed: {exc}")
