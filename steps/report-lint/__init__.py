"""Spec Kit workflow step: analysis report lint.

Checks an analysis report written in Markdown for:

* Required sections (default: Purpose, Data, Method, Assumptions, Limitations,
  Findings), each with some content.
* Causal wording (causes, leads to, drives, due to ...) when the report states
  no study design (randomized, experiment, A/B test, causal analysis ...).
  Correlation is not causation; the report must say how a causal claim was tested.
* Percentages with no sample size (n =, sample size) anywhere in the report.
* Optionally a confidentiality label.

These are heuristics on wording and structure. They cannot judge whether the
analysis is correct; they only catch what a report forgot to say.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_DEFAULT_SECTIONS = ["Purpose", "Data", "Method", "Assumptions", "Limitations", "Findings"]
_CAUSAL = re.compile(
    r"\b(causes?|caused|causing|leads? to|led to|results? in|resulted in|drives?|drove|driven by|due to|because of|"
    r"impact of|effect of|responsible for|contributes? to|triggered by)\b", re.I)
_DESIGN = re.compile(
    r"\b(randomi[sz]ed|randomi[sz]ation|controlled experiment|a/b test|ab test|causal (analysis|inference|model)|"
    r"difference-in-differences|instrumental variable|regression discontinuity|natural experiment)\b", re.I)
_PERCENT = re.compile(r"\d+(\.\d+)?\s?%")
_SAMPLE = re.compile(r"\b(n\s?=\s?\d|sample size|respondents|observations|records|rows)\b", re.I)
_CONF = re.compile(r"\b(confidential|internal use|classification|public)\b", re.I)
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def sections_of(text: str) -> list[dict[str, Any]]:
    """Headings with their body word counts (body runs to the next heading of the same or higher level)."""
    lines = text.splitlines()
    heads = [(i, len(m.group(1)), m.group(2)) for i, line in enumerate(lines) for m in [_HEADING.match(line)] if m]
    out = []
    for idx, (i, level, title) in enumerate(heads):
        end = len(lines)
        for j, lvl, _ in heads[idx + 1:]:
            if lvl <= level:
                end = j
                break
        body = " ".join(lines[i + 1:end])
        out.append({"title": title, "level": level, "line": i + 1, "words": len(re.findall(r"\w+", body))})
    return out


def lint(text: str, required: list[str], min_words: int, require_confidentiality: bool) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    secs = sections_of(text)
    for want in required:
        match = [s for s in secs if want.lower() in s["title"].lower()]
        if not match:
            findings.append({"severity": "high", "rule": "missing-section", "line": None, "detail": f"No '{want}' section."})
        elif max(s["words"] for s in match) < min_words:
            findings.append({"severity": "high", "rule": "empty-section", "line": match[0]["line"],
                             "detail": f"'{match[0]['title']}' has fewer than {min_words} words."})
    has_design = bool(_DESIGN.search(text))
    for n, line in enumerate(text.splitlines(), 1):
        if _HEADING.match(line):
            continue
        m = _CAUSAL.search(line)
        if m:
            findings.append({
                "severity": "info" if has_design else "warn", "rule": "causal-wording", "line": n,
                "detail": f"'{m.group(0)}': " + ("a study design is mentioned elsewhere; check it supports this claim."
                                                  if has_design else "no study design (randomized, experiment, causal analysis) is stated. "
                                                                     "Correlation is not causation; say how this was tested or reword."),
            })
    if _PERCENT.search(text) and not _SAMPLE.search(text):
        findings.append({"severity": "warn", "rule": "no-sample-size", "line": None,
                         "detail": "Percentages appear but no sample size (n =, sample size, records) is stated."})
    if require_confidentiality and not _CONF.search(text):
        findings.append({"severity": "warn", "rule": "no-confidentiality-label", "line": None,
                         "detail": "No confidentiality or classification label found."})
    return findings


class ReportLintStep(StepBase):
    """Lint an analysis report for missing sections and unsupported causal wording."""

    type_key = "report-lint"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"report-lint step {config.get('id', '?')!r}"
        if not isinstance(config.get("report"), str) or not config.get("report"):
            errors.append(f"{label}: 'report' (path to a Markdown file) is required.")
        req = config.get("required_sections", _DEFAULT_SECTIONS)
        if not isinstance(req, list) or not all(isinstance(r, str) and r for r in req):
            errors.append(f"{label}: 'required_sections' must be a list of section names.")
        mw = config.get("min_words", 15)
        if isinstance(mw, bool) or not isinstance(mw, int) or mw < 0:
            errors.append(f"{label}: 'min_words' must be a non-negative integer.")
        if config.get("fail_on", "high") not in ("none", "high", "warn"):
            errors.append(f"{label}: 'fail_on' must be none, high or warn.")
        if not isinstance(config.get("require_confidentiality", False), bool):
            errors.append(f"{label}: 'require_confidentiality' must be true or false.")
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
            findings = lint(text, list(config.get("required_sections", _DEFAULT_SECTIONS)), config.get("min_words", 15),
                            config.get("require_confidentiality", False))
            counts = {s: sum(1 for f in findings if f["severity"] == s) for s in ("high", "warn", "info")}
            output = {"report": str(path), "findings": findings, "counts": counts, "sections": [s["title"] for s in sections_of(text)],
                      "note": "Heuristic checks of structure and wording only. They cannot tell whether the analysis is correct."}
            fail_on = config.get("fail_on", "high")
            if (fail_on == "high" and counts["high"]) or (fail_on == "warn" and (counts["high"] or counts["warn"])):
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"report-lint step {step_id!r}: {counts['high']} high, {counts['warn']} warning finding(s) in {path.name}.")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"report-lint step {step_id!r} failed: {exc}")
