"""Spec Kit workflow step: QC defect report.

Turns the outputs of earlier steps into one Markdown report that keeps three
things apart:

* Confirmed defects - a failure that REPRODUCED (failed in every run of
  ``flaky-check``), or a manual failure recorded with a name and evidence.
* Risks - failures seen once and not yet reproduced, unverified acceptance
  criteria, flaky tests, missing tools, projects without tests.
* Suggestions - lint not configured, unsupported projects, unknown ids.

Nothing is invented: every item names the input it came from, and reproduction
commands are only the ones the earlier steps actually ran.
Inputs (each is the ``output`` of an earlier step): acceptance, flaky, tests.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _dict(v: Any) -> dict[str, Any] | None:
    return v if isinstance(v, dict) else None


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _item(kind: str, title: str, detail: str, source: str, evidence: list[str] | None = None, reproduce: str | None = None) -> dict[str, Any]:
    return {"kind": kind, "title": title, "detail": detail, "source": source, "evidence": evidence or [], "reproduce": reproduce}


def classify(acceptance: dict[str, Any] | None, flaky: dict[str, Any] | None, tests: dict[str, Any] | None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    reproduced: dict[str, str] = {}
    flaky_cmd = flaky.get("command") if flaky else None

    if flaky:
        for c in flaky.get("consistent_failures", []):
            reproduced[c["test"]] = c["test"]
            items.append(_item("confirmed", f"Test fails every run: {c['test']}",
                               f"Failed in all {c.get('runs')} runs of flaky-check, so the failure reproduces.",
                               "flaky-check", [c["test"]], flaky_cmd))
        for f in flaky.get("flaky", []):
            items.append(_item("risk", f"Flaky test: {f['test']}",
                               "Outcome changes between runs: " + ", ".join(f.get("outcomes", [])) + ". Results from this test are not reliable.",
                               "flaky-check", [f["test"]], flaky_cmd))
        for p in flaky.get("inconsistent_presence", []):
            items.append(_item("risk", f"Test missing from some runs: {p['test']}",
                               f"Seen in {p['seen_in_runs']} of {p['of']} runs.", "flaky-check", [p["test"]], flaky_cmd))

    if acceptance:
        for row in acceptance.get("criteria", []):
            cid, text, status = row.get("id"), row.get("text", ""), row.get("status")
            failing = [t for t in row.get("tests", []) if t.get("outcome") == "failed"]
            names = [f"{t.get('classname', '')}::{t.get('name', '')}".strip(":") for t in failing]
            manual = row.get("manual") or {}
            if status == "failed":
                manual_fail = manual.get("complete") and manual.get("result") == "fail"
                if manual_fail or any(n in reproduced for n in names):
                    why = "recorded manually by " + str(manual.get("by")) if manual_fail else "the failing test reproduced in every flaky-check run"
                    items.append(_item("confirmed", f"{cid} fails: {text}", why[0].upper() + why[1:] + ".",
                                       "acceptance-check", names + ([str(manual.get("evidence"))] if manual_fail else [])))
                else:
                    items.append(_item("risk", f"{cid} failed once, not yet reproduced: {text}",
                                       "Failed in one run. Run flaky-check or repeat the test to confirm before calling it a defect.",
                                       "acceptance-check", names, flaky_cmd))
            elif status == "not_covered":
                items.append(_item("risk", f"{cid} has no test or manual evidence: {text}", "Nothing maps to this criterion, so it is unverified.", "acceptance-check"))
            elif status == "not_run":
                items.append(_item("risk", f"{cid} tests did not run: {text}", "Every mapped test was skipped.", "acceptance-check"))
            elif status == "manual_incomplete":
                items.append(_item("risk", f"{cid} manual record incomplete: {text}", "A manual result needs 'result' (pass or fail), 'by' and 'evidence'.", "acceptance-check"))
        for uid in acceptance.get("unknown_ids", []):
            items.append(_item("suggestion", f"Tests reference unknown criterion {uid}", "A test names an id that is not in the criteria file. Add the criterion or fix the test name.", "acceptance-check"))

    if tests:
        for p in tests.get("projects", []):
            name = f"{p.get('stack')}:{p.get('path')}"
            status = p.get("status")
            t = p.get("test") or {}
            cmd = t.get("command")
            if status == "failed" and not (flaky and flaky.get("consistent_failures")):
                items.append(_item("risk", f"Failing tests in {name}, not yet reproduced",
                                   f"{p.get('failed')} failing test(s) in one run. Repeat the run to confirm.", "build-test", [name], cmd))
            elif status == "tool_missing":
                items.append(_item("risk", f"Could not test {name}: tool missing", (t.get("hint") or "A required tool is not installed.") + " Nothing was verified for this project.", "build-test", [name]))
            elif status == "no_tests":
                items.append(_item("risk", f"No tests ran in {name}", t.get("note") or "No readable test results were produced.", "build-test", [name], cmd))
            if p.get("coverage") is None and status == "passed":
                items.append(_item("suggestion", f"Coverage unknown for {name}", "No coverage report was found. Add coverlet, JaCoCo or a coverage reporter.", "build-test", [name]))
            lint = p.get("lint") or {}
            if lint.get("status") == "not_configured":
                items.append(_item("suggestion", f"Lint not configured for {name}", lint.get("hint", "Configure a linter."), "build-test", [name]))
        for u in tests.get("unsupported", []):
            items.append(_item("suggestion", f"Unsupported project not tested: {u.get('stack')}:{u.get('path')}", "build-test does not cover this stack.", "build-test"))
    return items


def render_markdown(title: str, items: list[dict[str, Any]], sources: list[str], generated: str) -> str:
    groups = {"confirmed": "Confirmed defects", "risk": "Risks", "suggestion": "Suggestions"}
    counts = {k: sum(1 for i in items if i["kind"] == k) for k in groups}
    lines = [f"# {title}", "", f"Generated {generated} UTC from: {', '.join(sources)}.", "",
             "| Confirmed defects | Risks | Suggestions |", "|---|---|---|",
             f"| {counts['confirmed']} | {counts['risk']} | {counts['suggestion']} |", ""]
    lines += ["A confirmed defect is a failure that reproduced or a manual failure with named evidence. "
              "A risk is something unverified or unreliable. A suggestion is an improvement. "
              "This report only covers what the listed inputs show; anything not listed was not checked.", ""]
    for kind, heading in groups.items():
        lines.append(f"## {heading} ({counts[kind]})")
        lines.append("")
        group = [i for i in items if i["kind"] == kind]
        if not group:
            lines += ["None found in the inputs given.", ""]
            continue
        for n, i in enumerate(group, 1):
            lines.append(f"{n}. **{i['title']}** (from {i['source']})")
            lines.append(f"   - {i['detail']}")
            if i["evidence"]:
                lines.append("   - Evidence: " + "; ".join(f"`{e}`" for e in i["evidence"]))
            if i["reproduce"]:
                lines.append(f"   - Reproduce: `{i['reproduce']}`")
        lines.append("")
    return "\n".join(lines)


class DefectReportStep(StepBase):
    """Write a QC report separating confirmed defects, risks and suggestions."""

    type_key = "defect-report"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"defect-report step {config.get('id', '?')!r}"
        for key in ("title", "out"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
        for key in ("fail_on_confirmed_defects", "fail_on_risks", "write_report"):
            if not isinstance(config.get(key, False if key != "write_report" else True), bool):
                errors.append(f"{label}: '{key}' must be true or false.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            inputs = {k: _dict(_render(config.get(k), context)) for k in ("acceptance", "flaky", "tests")}
            sources = [k for k, v in inputs.items() if v is not None]
            if not sources:
                raise ValueError("No inputs: give at least one of acceptance, flaky or tests (outputs of earlier steps).")
            title = _render(config.get("title"), context) or "QC report"
            items = classify(inputs["acceptance"], inputs["flaky"], inputs["tests"])
            counts = {k: sum(1 for i in items if i["kind"] == k) for k in ("confirmed", "risk", "suggestion")}
            now = datetime.now(timezone.utc)
            markdown = render_markdown(str(title), items, sources, now.strftime("%Y-%m-%d %H:%M:%S"))

            report_path = json_path = None
            if config.get("write_report", True):
                root = Path(context.project_root or ".").resolve()
                out_cfg = _render(config.get("out"), context)
                out = Path(out_cfg).resolve() if out_cfg else \
                    Path.home() / "Documents" / "Sheen-QC-Reports" / f"{_SAFE.sub('_', str(title))[:40]}-{now.strftime('%Y%m%dT%H%M%S')}"
                if _inside(out, root) or _inside(root, out):
                    raise ValueError("Report folder must be outside the project (neither inside the other).")
                out.mkdir(parents=True, exist_ok=True)
                report_path, json_path = out / "defect-report.md", out / "defect-report.json"
                report_path.write_text(markdown, encoding="utf-8")
                json_path.write_text(json.dumps({"title": title, "generated_utc": now.isoformat(timespec="seconds"),
                                                 "sources": sources, "counts": counts, "items": items}, indent=2), encoding="utf-8")
            output = {"report_path": str(report_path) if report_path else None,
                      "json_path": str(json_path) if json_path else None,
                      "counts": counts, "items": items, "sources": sources, "markdown": markdown}

            problems = []
            if config.get("fail_on_confirmed_defects", False) and counts["confirmed"]:
                problems.append(f"{counts['confirmed']} confirmed defect(s)")
            if config.get("fail_on_risks", False) and counts["risk"]:
                problems.append(f"{counts['risk']} risk(s)")
            if problems:
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"defect-report step {step_id!r}: " + " and ".join(problems) + f". Report: {report_path}")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"defect-report step {step_id!r} failed: {exc}")
