"""Spec Kit workflow step: acceptance-criteria check.

Maps each acceptance criterion (a line such as ``- AC-1: The user can log in``)
to test results and optional manual evidence, and reports a status per
criterion. A criterion is only ``verified`` when at least one mapped test
passed (or a complete manual record says pass) and nothing mapped failed.

Mapping rule: a test covers a criterion when the criterion ID appears in the
test's class name or name (for example ``AC_1`` is NOT a match; use ``AC-1``).
Results are read from JUnit XML and TRX files. Nothing is assumed to pass:
no tests means ``not_covered``; only skipped tests means ``not_run``.

Manual results file (JSON): ``{"AC-3": {"result": "pass", "by": "Sam",
"date": "2026-12-01", "evidence": "evidence/ac3.png"}}``. A manual ``pass``
without ``by`` and ``evidence`` is ``manual_incomplete``.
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

_SKIP_DIRS = {".git", "node_modules", "bin", "obj", "target", "dist", ".gradle", ".idea", ".vs", "__pycache__", ".venv", "venv", ".angular"}
_TRX_NS = "{http://microsoft.com/schemas/VisualStudio/TeamTest/2010}"
_DEFAULT_ID = r"AC-\d+"
_MANUAL_RESULTS = ("pass", "fail")


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    if isinstance(value, list):
        return [_render(v, context) for v in value]
    return value


def find_files(root: Path, patterns: list[str]) -> list[Path]:
    """Files under root whose relative path matches any glob (** allowed). Skips build/vendor folders."""
    found: list[Path] = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for name in files:
            full = Path(base) / name
            rel = full.relative_to(root).as_posix()
            for pat in patterns:
                if fnmatch.fnmatch(rel, pat) or (pat.startswith("**/") and fnmatch.fnmatch(rel, pat[3:])):
                    found.append(full)
                    break
    return sorted(found)


def parse_criteria(text: str, id_pattern: str) -> tuple[dict[str, str], list[str]]:
    """Return ({id: text}, [duplicate ids])."""
    rx = re.compile(
        r"^\s*(?:[-*+]\s*|#+\s*|\d+[.)]\s*)?(?:\[[ xX]\]\s*)?\**(" + id_pattern + r")\**\s*[:.\-–—]?\s*(.*)$"
    )
    criteria: dict[str, str] = {}
    dupes: list[str] = []
    for line in text.splitlines():
        m = rx.match(line)
        if not m:
            continue
        cid, body = m.group(1), m.group(2).strip().strip("*").strip()
        if cid in criteria:
            dupes.append(cid)
            continue
        criteria[cid] = body
    return criteria, dupes


def parse_results(files: list[Path], root: Path) -> list[dict[str, str]]:
    """Per-test results from JUnit XML and TRX files: [{name, classname, outcome, source}]."""
    tests: list[dict[str, str]] = []
    for f in files:
        try:
            tree = ET.parse(f).getroot()
        except (ET.ParseError, OSError):
            continue
        source = f.relative_to(root).as_posix()
        for tc in tree.iter("testcase"):
            outcome = "passed"
            if tc.find("failure") is not None or tc.find("error") is not None:
                outcome = "failed"
            elif tc.find("skipped") is not None:
                outcome = "skipped"
            tests.append({"name": tc.get("name", ""), "classname": tc.get("classname", ""), "outcome": outcome, "source": source})
        for r in tree.iter(f"{_TRX_NS}UnitTestResult"):
            raw = (r.get("outcome") or "").lower()
            outcome = "passed" if raw == "passed" else "skipped" if raw in ("notexecuted", "pending", "inconclusive") else "failed"
            tests.append({"name": r.get("testName", ""), "classname": "", "outcome": outcome, "source": source})
    return tests


def evaluate(criteria: dict[str, str], tests: list[dict[str, str]], manual: dict[str, Any], id_pattern: str) -> tuple[list[dict[str, Any]], list[str]]:
    rx = re.compile(r"(?<![A-Za-z0-9])(" + id_pattern + r")(?![A-Za-z0-9])")
    by_id: dict[str, list[dict[str, str]]] = {cid: [] for cid in criteria}
    unknown: set[str] = set()
    for t in tests:
        for cid in {m.group(1) for m in rx.finditer(f"{t['classname']} {t['name']}")}:
            if cid in by_id:
                by_id[cid].append(t)
            else:
                unknown.add(cid)

    rows: list[dict[str, Any]] = []
    for cid, text in criteria.items():
        mapped = by_id[cid]
        rec = manual.get(cid) if isinstance(manual.get(cid), dict) else None
        outcomes = {t["outcome"] for t in mapped}
        status = "not_covered"
        manual_note = None
        if rec is not None:
            result = str(rec.get("result", "")).lower()
            complete = result in _MANUAL_RESULTS and bool(rec.get("by")) and bool(rec.get("evidence"))
            manual_note = {"result": result, "by": rec.get("by"), "date": rec.get("date"), "evidence": rec.get("evidence"), "complete": complete}
        if "failed" in outcomes or (manual_note and manual_note["complete"] and manual_note["result"] == "fail"):
            status = "failed"
        elif "passed" in outcomes or (manual_note and manual_note["complete"] and manual_note["result"] == "pass"):
            status = "verified"
        elif manual_note and not manual_note["complete"]:
            status = "manual_incomplete"
        elif outcomes == {"skipped"}:
            status = "not_run"
        rows.append({
            "id": cid, "text": text, "status": status,
            "tests": [{"name": t["name"], "classname": t["classname"], "outcome": t["outcome"], "source": t["source"]} for t in mapped],
            "manual": manual_note,
        })
    return rows, sorted(unknown)


def matrix_markdown(rows: list[dict[str, Any]]) -> str:
    lines = ["| Criterion | Status | Evidence |", "|---|---|---|"]
    for r in rows:
        ev = f"{len(r['tests'])} test(s)" + (", manual record" if r["manual"] else "")
        lines.append(f"| {r['id']}: {r['text'][:80]} | {r['status']} | {ev} |")
    return "\n".join(lines)


class AcceptanceCheckStep(StepBase):
    """Check acceptance criteria against test results and manual evidence."""

    type_key = "acceptance-check"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"acceptance-check step {config.get('id', '?')!r}"
        if not isinstance(config.get("criteria"), str) or not config.get("criteria"):
            errors.append(f"{label}: 'criteria' (path to the criteria file) is required.")
        results = config.get("results")
        if not isinstance(results, list) or not results or not all(isinstance(r, str) for r in results):
            errors.append(f"{label}: 'results' must be a non-empty list of glob strings, e.g. ['**/TEST-*.xml', '**/*.trx'].")
        for key in ("target", "manual", "id_pattern"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
        for key in ("fail_on_failed", "fail_on_uncovered"):
            if not isinstance(config.get(key, True), bool):
                errors.append(f"{label}: '{key}' must be true or false.")
        if isinstance(config.get("id_pattern"), str):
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
            id_pattern = config.get("id_pattern", _DEFAULT_ID)

            crit_path = Path(_render(config["criteria"], context))
            crit_path = crit_path if crit_path.is_absolute() else root / crit_path
            if not crit_path.is_file():
                raise ValueError(f"Criteria file not found: {crit_path}")
            criteria, dupes = parse_criteria(crit_path.read_text(encoding="utf-8", errors="replace"), id_pattern)
            if not criteria:
                raise ValueError(f"No acceptance criteria found in {crit_path} (expected lines like '- AC-1: ...').")
            if dupes:
                raise ValueError(f"Duplicate criterion id(s): {', '.join(sorted(set(dupes)))}.")

            manual: dict[str, Any] = {}
            manual_cfg = _render(config.get("manual"), context)
            if manual_cfg:
                mp = Path(manual_cfg)
                mp = mp if mp.is_absolute() else root / mp
                if not mp.is_file():
                    raise ValueError(f"Manual results file not found: {mp}")
                try:
                    loaded = json.loads(mp.read_text(encoding="utf-8"))
                except ValueError as exc:
                    raise ValueError(f"Manual results file is not valid JSON: {exc}") from None
                if not isinstance(loaded, dict):
                    raise ValueError("Manual results file must be a JSON object keyed by criterion id.")
                manual = loaded

            files = find_files(root, list(_render(config["results"], context)))
            tests = parse_results(files, root)
            rows, unknown = evaluate(criteria, tests, manual, id_pattern)

            counts: dict[str, int] = {}
            for r in rows:
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            blockers = []
            if config.get("fail_on_failed", True):
                blockers += [r["id"] for r in rows if r["status"] == "failed"]
            if config.get("fail_on_uncovered", True):
                blockers += [r["id"] for r in rows if r["status"] in ("not_covered", "not_run", "manual_incomplete")]
            output = {
                "criteria_file": str(crit_path),
                "result_files": [f.relative_to(root).as_posix() for f in files],
                "tests_read": len(tests),
                "criteria": rows,
                "counts": counts,
                "total": len(rows),
                "all_verified": counts.get("verified", 0) == len(rows),
                "unknown_ids": unknown,
                "matrix_md": matrix_markdown(rows),
            }
            if blockers:
                return StepResult(
                    status=StepStatus.FAILED, output=output,
                    error=f"acceptance-check step {step_id!r}: {len(blockers)} of {len(rows)} criteria not verified: "
                          + ", ".join(f"{b}={next(r['status'] for r in rows if r['id'] == b)}" for b in blockers),
                )
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"acceptance-check step {step_id!r} failed: {exc}")
