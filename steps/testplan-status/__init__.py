"""Spec Kit workflow step: test plan status.

Compares a structured test plan with real results and answers: which planned
test cases passed, failed or did not run, and are the exit rules met?

A planned case is matched to results when its id (``TC-12``) appears as a whole
token in a test's class name or name (JUnit XML and TRX files). Manual cases
are recorded in a JSON file keyed by case id::

    {"TC-7": {"result": "pass", "by": "Sam", "date": "2026-12-01", "evidence": "shots/tc7.png"}}

``result`` is pass, fail or blocked. A manual pass without ``by`` and
``evidence`` is ``manual_incomplete``.

Case status: passed (a mapped test passed, none failed), failed, not_run (nothing ran
or only skipped), manual_incomplete, blocked. A planned case with no result is NEVER
counted as passed.

Exit rules (set them to mirror the plan's exit criteria):
  require_pass_priorities  every case of these priorities must be passed (default P1)
  min_pass_percent         share of ALL planned cases that passed (default 100)
  max_failed               failed cases allowed (default 0)
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_CASE_HEAD = re.compile(r"^\s*#{2,6}\s*(TC-\d+)\s*[:.\-–—]?\s*(.*?)\s*#*\s*$")
_PRIORITY = re.compile(r"^\s*priority\s*:\s*(P[1-4])", re.I)
_SKIP_DIRS = {".git", "node_modules", "bin", "obj", "target", "dist", ".gradle", ".idea", ".vs", "__pycache__", ".venv", "venv", ".angular"}
_TRX_NS = "{http://microsoft.com/schemas/VisualStudio/TeamTest/2010}"
_MANUAL = ("pass", "fail", "blocked")


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    if isinstance(value, list):
        return [_render(v, context) for v in value]
    return value


def plan_cases(text: str) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    cur = None
    for line in text.splitlines():
        h = _CASE_HEAD.match(line)
        if h:
            cur = {"id": h.group(1), "title": h.group(2), "priority": None}
            cases.append(cur)
        elif re.match(r"^\s*#{1,6}\s", line):
            cur = None
        elif cur is not None:
            m = _PRIORITY.match(line)
            if m and not cur["priority"]:
                cur["priority"] = m.group(1).upper()
    return cases


def find_files(root: Path, patterns: list[str]) -> list[Path]:
    found: list[Path] = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for name in files:
            full = Path(base) / name
            rel = full.relative_to(root).as_posix()
            if any(fnmatch.fnmatch(rel, p) or (p.startswith("**/") and fnmatch.fnmatch(rel, p[3:])) for p in patterns):
                found.append(full)
    return sorted(found)


def parse_results(files: list[Path]) -> list[dict[str, str]]:
    tests: list[dict[str, str]] = []
    for f in files:
        try:
            tree = ET.parse(f).getroot()
        except (ET.ParseError, OSError):
            continue
        for tc in tree.iter("testcase"):
            outcome = "failed" if (tc.find("failure") is not None or tc.find("error") is not None) else "skipped" if tc.find("skipped") is not None else "passed"
            tests.append({"name": tc.get("name", ""), "classname": tc.get("classname", ""), "outcome": outcome})
        for r in tree.iter(f"{_TRX_NS}UnitTestResult"):
            raw = (r.get("outcome") or "").lower()
            tests.append({"name": r.get("testName", ""), "classname": "", "outcome": "passed" if raw == "passed" else "skipped" if raw in ("notexecuted", "pending", "inconclusive") else "failed"})
    return tests


def evaluate_cases(cases: list[dict[str, Any]], tests: list[dict[str, str]], manual: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    rx = re.compile(r"(?<![A-Za-z0-9])(TC-\d+)(?![A-Za-z0-9])")
    mapped: dict[str, list[dict[str, str]]] = {c["id"]: [] for c in cases}
    unplanned: set[str] = set()
    for t in tests:
        for cid in {m.group(1) for m in rx.finditer(f"{t['classname']} {t['name']}")}:
            if cid in mapped:
                mapped[cid].append(t)
            else:
                unplanned.add(cid)
    rows = []
    for c in cases:
        outcomes = {t["outcome"] for t in mapped[c["id"]]}
        rec = manual.get(c["id"]) if isinstance(manual.get(c["id"]), dict) else None
        status = "not_run"
        note = None
        if rec is not None:
            result = str(rec.get("result", "")).lower()
            complete = result in _MANUAL and bool(rec.get("by")) and bool(rec.get("evidence"))
            note = {"result": result, "by": rec.get("by"), "complete": complete}
        if "failed" in outcomes or (note and note["complete"] and note["result"] == "fail"):
            status = "failed"
        elif "passed" in outcomes or (note and note["complete"] and note["result"] == "pass"):
            status = "passed"
        elif note and note["complete"] and note["result"] == "blocked":
            status = "blocked"
        elif note and not note["complete"]:
            status = "manual_incomplete"
        rows.append({"id": c["id"], "title": c["title"], "priority": c["priority"], "status": status, "tests": len(mapped[c["id"]]), "manual": note})
    return rows, sorted(unplanned)


def exit_check(rows: list[dict[str, Any]], require: list[str], min_pct: float, max_failed: int) -> dict[str, Any]:
    reasons: list[str] = []
    passed = sum(1 for r in rows if r["status"] == "passed")
    failed = sum(1 for r in rows if r["status"] == "failed")
    pct = round(passed / len(rows) * 100, 1) if rows else 0.0
    for pr in require:
        bad = [r["id"] for r in rows if (r["priority"] or "").upper() == pr.upper() and r["status"] != "passed"]
        if bad:
            reasons.append(f"{pr} cases not passed: {', '.join(bad)}")
    if failed > max_failed:
        reasons.append(f"{failed} failed case(s), more than the {max_failed} allowed")
    if pct < min_pct:
        reasons.append(f"{pct}% of planned cases passed, below the {min_pct:g}% minimum")
    if not rows:
        reasons.append("the plan has no test cases")
    return {"ready_to_exit": not reasons, "reasons": reasons, "pass_percent": pct}


class TestPlanStatusStep(StepBase):
    """Track a test plan against real results."""

    type_key = "testplan-status"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"testplan-status step {config.get('id', '?')!r}"
        if not isinstance(config.get("plan"), str) or not config.get("plan"):
            errors.append(f"{label}: 'plan' (path to the test plan) is required.")
        res = config.get("results")
        if not isinstance(res, list) or not res or not all(isinstance(r, str) for r in res):
            errors.append(f"{label}: 'results' must be a non-empty list of globs, e.g. ['**/TEST-*.xml', '**/*.trx'].")
        for key in ("manual", "target"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
        rp = config.get("require_pass_priorities", ["P1"])
        if not isinstance(rp, list) or not all(isinstance(p, str) for p in rp):
            errors.append(f"{label}: 'require_pass_priorities' must be a list such as ['P1'].")
        mp = config.get("min_pass_percent", 100)
        if isinstance(mp, bool) or not isinstance(mp, (int, float)) or not 0 <= mp <= 100:
            errors.append(f"{label}: 'min_pass_percent' must be a number from 0 to 100.")
        mf = config.get("max_failed", 0)
        if isinstance(mf, bool) or not isinstance(mf, int) or mf < 0:
            errors.append(f"{label}: 'max_failed' must be a non-negative integer.")
        if not isinstance(config.get("fail_if_not_ready", True), bool):
            errors.append(f"{label}: 'fail_if_not_ready' must be true or false.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            root = Path(_render(config.get("target"), context) or context.project_root or ".").resolve()
            plan = Path(_render(config["plan"], context))
            plan = plan if plan.is_absolute() else root / plan
            if not plan.is_file():
                raise ValueError(f"Test plan not found: {plan}")
            cases = plan_cases(plan.read_text(encoding="utf-8", errors="replace"))
            if not cases:
                raise ValueError(f"No test cases found in {plan} (expected headings like '### TC-1: Title').")
            manual: dict[str, Any] = {}
            mp = _render(config.get("manual"), context)
            if mp:
                m = Path(mp)
                m = m if m.is_absolute() else root / m
                if not m.is_file():
                    raise ValueError(f"Manual results file not found: {m}")
                try:
                    manual = json.loads(m.read_text(encoding="utf-8"))
                except ValueError as exc:
                    raise ValueError(f"Manual results file is not valid JSON: {exc}") from None
                if not isinstance(manual, dict):
                    raise ValueError("Manual results file must be a JSON object keyed by case id.")
            files = find_files(root, list(_render(config["results"], context)))
            tests = parse_results(files)
            rows, unplanned = evaluate_cases(cases, tests, manual)
            counts: dict[str, int] = {}
            for r in rows:
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            by_priority: dict[str, dict[str, int]] = {}
            for r in rows:
                d = by_priority.setdefault(r["priority"] or "none", {})
                d[r["status"]] = d.get(r["status"], 0) + 1
            ex = exit_check(rows, list(config.get("require_pass_priorities", ["P1"])), config.get("min_pass_percent", 100), config.get("max_failed", 0))
            out = {"plan": str(plan), "cases": rows, "counts": counts, "total": len(rows), "by_priority": by_priority,
                   "unplanned_ids": unplanned, "result_files": len(files), "tests_read": len(tests), **ex,
                   "summary": f"{counts.get('passed', 0)} of {len(rows)} cases passed, {counts.get('failed', 0)} failed, {counts.get('not_run', 0)} not run"
                              + ("; ready to exit" if ex["ready_to_exit"] else "; NOT ready to exit"),
                   "note": "A planned case with no result is never counted as passed. The exit rules come from this step's settings; keep them equal to the plan's exit criteria."}
            if not ex["ready_to_exit"] and config.get("fail_if_not_ready", True):
                return StepResult(status=StepStatus.FAILED, output=out, error=f"testplan-status step {step_id!r}: {out['summary']}. " + "; ".join(ex["reasons"]))
            return StepResult(status=StepStatus.COMPLETED, output=out)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"testplan-status step {step_id!r} failed: {exc}")
