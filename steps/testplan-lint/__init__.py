"""Spec Kit workflow step: test plan lint.

Checks a structured test plan (template: docs/qc/structured-test-plan-template.md)
and, given the acceptance criteria file, proves TRACEABILITY: every criterion is
covered by at least one test case, and every test case points at a real criterion.

Test case format::

    ### TC-1: Login with valid credentials
    Covers: AC-1, AC-2
    Type: automated            (automated | manual | negative-automated ...; free text, must start with automated or manual)
    Priority: P1               (P1 highest .. P4)
    Risk: R-1                  (optional)
    Preconditions: A registered user exists
    Steps:
    1. Open the login page
    2. Enter valid credentials
    Expected: The dashboard opens within 2 seconds and shows the user's name

Risks (in a "Risks" section)::

    - R-1: Payment provider outage during checkout | level: high | mitigation: TC-4, TC-5

high  leftover <placeholders> from the template; required section missing or empty; no test cases; a case with no Covers, no Expected,
      no title, a duplicate id, or a manual case with no Steps; an acceptance criterion no case covers;
      a high risk with no mitigation that names an existing case
warn  exit criteria not measurable; case refers to an unknown criterion or case; vague Expected;
      no priority or type; a risk with no level
info  no negative or error case; very long steps list

It checks the plan's completeness and links, not whether the plan would find the bugs.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_DEFAULT_SECTIONS = ["Scope", "Out of scope", "Approach", "Entry criteria", "Exit criteria", "Test data and environments", "Risks"]
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_CASE_HEAD = re.compile(r"^\s*#{2,6}\s*(TC-\d+)\s*[:.\-–—]?\s*(.*?)\s*#*\s*$")
_KEY = re.compile(r"^\s*(covers|type|priority|risk|preconditions|steps|expected)\s*:\s*(.*)$", re.I)
_VAGUE = re.compile(r"\b(works?|working|correct(ly)?|proper(ly)?|as expected|fine|ok|good|successful(ly)?)\b", re.I)
_MEASURE = re.compile(r"(\d|\ball\b|\bevery\b|\bno (open|failed|critical|high)\b|\bzero\b|%)", re.I)
_NEGATIVE = re.compile(r"\b(invalid|error|reject(s|ed)?|denied|unauthori[sz]ed|forbidden|fails?|timeout|empty|missing|wrong|negative|malformed)\b", re.I)
_ID = r"AC-\d+"


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def parse_criteria(text: str, id_pattern: str) -> dict[str, str]:
    rx = re.compile(r"^\s*(?:[-*+]\s*|#+\s*|\d+[.)]\s*)?(?:\[[ xX]\]\s*)?\**(" + id_pattern + r")\**\s*[:.\-–—]?\s*(.*)$")
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = rx.match(line)
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2).strip().strip("*").strip()
    return out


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


def parse_cases(text: str, id_pattern: str) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    key: str | None = None
    for n, line in enumerate(text.splitlines(), 1):
        h = _CASE_HEAD.match(line)
        if h:
            cur = {"id": h.group(1), "title": h.group(2), "line": n, "covers": [], "type": None, "priority": None, "risk": None,
                   "preconditions": "", "steps": [], "expected": ""}
            cases.append(cur)
            key = None
            continue
        if _HEADING.match(line):
            cur, key = None, None          # any other heading ends the case
            continue
        if cur is None:
            continue
        k = _KEY.match(line)
        if k:
            key, val = k.group(1).lower(), k.group(2).strip()
            if key == "covers":
                cur["covers"] = re.findall(id_pattern, val)
            elif key in ("type", "priority", "risk"):
                cur[key] = val or None
            elif key == "steps" and val:
                cur["steps"].append(val)
            elif key in ("preconditions", "expected"):
                cur[key] = val
            continue
        if not line.strip():
            continue
        if key == "steps":
            m = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$", line)
            cur["steps"].append(m.group(1) if m else line.strip())
        elif key in ("expected", "preconditions"):
            cur[key] = (cur[key] + " " + line.strip()).strip()
    return cases


def parse_risks(secs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    risks = []
    for s in secs:
        if "risk" not in s["title"].lower():
            continue
        for line in s["body"].splitlines():
            m = re.match(r"^\s*(?:[-*+]|\d+[.)])\s*(R-\d+)\s*[:.\-]?\s*(.*)$", line)
            if not m:
                continue
            parts = [p.strip() for p in m.group(2).split("|")]
            risk = {"id": m.group(1), "text": parts[0], "level": None, "mitigation": []}
            for p in parts[1:]:
                kv = re.match(r"^(level|mitigation)\s*:\s*(.*)$", p, re.I)
                if kv and kv.group(1).lower() == "level":
                    risk["level"] = kv.group(2).strip().lower() or None
                elif kv:
                    risk["mitigation"] = re.findall(r"TC-\d+", kv.group(2))
            risks.append(risk)
    return risks


def lint(text: str, criteria: dict[str, str], required: list[str], min_words: int, id_pattern: str) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    def add(sev: str, rule: str, detail: str, line: int | None = None) -> None:
        findings.append({"severity": sev, "rule": rule, "line": line, "detail": detail})

    # Leftover template placeholders such as <release or feature> mean the plan was never filled in.
    ph_lines = [n for n, line in enumerate(text.splitlines(), 1) if re.search(r"<[A-Za-z][^<>\n]{2,}>", line)]
    if ph_lines:
        add("high", "unfilled-placeholder", f"{len(ph_lines)} line(s) still hold template placeholders in angle brackets (first at line {ph_lines[0]}). Fill them in or remove them.", ph_lines[0])

    secs = sections_of(text)
    for want in required:
        hit = [s for s in secs if want.lower() in s["title"].lower()]
        if not hit:
            add("high", "missing-section", f"No '{want}' section.")
        elif max(s["words"] for s in hit) < min_words:
            add("high", "empty-section", f"'{hit[0]['title']}' has fewer than {min_words} words.", hit[0]["line"])
    exit_sec = [s for s in secs if "exit criteria" in s["title"].lower()]
    if exit_sec and not _MEASURE.search(" ".join(s["body"] for s in exit_sec)):
        add("warn", "exit-criteria-not-measurable", "Exit criteria have no number or 'all/every/no ...' condition, so nobody can tell when testing is done.", exit_sec[0]["line"])

    cases = parse_cases(text, id_pattern)
    if not cases:
        add("high", "no-test-cases", "No test cases found (expected headings like '### TC-1: Title').")
    seen: dict[str, int] = {}
    for c in cases:
        seen[c["id"]] = seen.get(c["id"], 0) + 1
    ids = set(seen)
    for c in cases:
        if seen[c["id"]] > 1:
            add("high", "duplicate-case-id", f"{c['id']} is used more than once.", c["line"])
        if not c["title"].strip():
            add("high", "case-no-title", f"{c['id']} has no title.", c["line"])
        if not c["covers"]:
            add("high", "case-covers-nothing", f"{c['id']} has no 'Covers:' line, so it is not linked to any acceptance criterion.", c["line"])
        for ac in c["covers"]:
            if criteria and ac not in criteria:
                add("warn", "unknown-criterion", f"{c['id']} covers {ac}, which is not in the acceptance criteria file.", c["line"])
        if not c["expected"].strip():
            add("high", "case-no-expected", f"{c['id']} has no expected result, so it cannot pass or fail.", c["line"])
        elif _VAGUE.search(c["expected"]) and not re.search(r"\d", c["expected"]):
            add("warn", "vague-expected", f"{c['id']}: the expected result uses vague words ({_VAGUE.search(c['expected']).group(0)!r}); say what is observable.", c["line"])
        t = (c["type"] or "").lower()
        if not t:
            add("warn", "case-no-type", f"{c['id']} has no Type (automated or manual).", c["line"])
        elif not (t.startswith("automated") or t.startswith("manual") or "automated" in t or "manual" in t):
            add("warn", "case-bad-type", f"{c['id']}: Type should say automated or manual (found {c['type']!r}).", c["line"])
        if "manual" in t and not c["steps"]:
            add("high", "manual-no-steps", f"{c['id']} is manual but has no Steps.", c["line"])
        if not c["priority"]:
            add("warn", "case-no-priority", f"{c['id']} has no Priority (P1 highest to P4).", c["line"])
        if len(c["steps"]) > 15:
            add("info", "long-steps", f"{c['id']} has {len(c['steps'])} steps; consider splitting it.", c["line"])

    matrix: dict[str, list[str]] = {ac: [] for ac in criteria}
    for c in cases:
        for ac in c["covers"]:
            if ac in matrix and c["id"] not in matrix[ac]:
                matrix[ac].append(c["id"])
    uncovered = [ac for ac, v in matrix.items() if not v]
    for ac in uncovered:
        add("high", "criterion-not-covered", f"{ac} ({criteria[ac][:60]}) is covered by no test case.")

    risks = parse_risks(secs)
    for r in risks:
        if not r["level"]:
            add("warn", "risk-no-level", f"{r['id']} has no level (high, medium or low).")
        elif r["level"] == "high":
            real = [t for t in r["mitigation"] if t in ids]
            if not real:
                add("high", "high-risk-not-mitigated", f"{r['id']} is a high risk but names no existing test case as mitigation.")
        for t in r["mitigation"]:
            if t not in ids:
                add("warn", "unknown-mitigation-case", f"{r['id']} names {t}, which is not a test case in this plan.")
    for c in cases:
        if c["risk"]:
            for rid in re.findall(r"R-\d+", c["risk"]):
                if rid not in {r["id"] for r in risks}:
                    add("warn", "unknown-risk", f"{c['id']} refers to {rid}, which is not listed under Risks.", c["line"])

    if cases and not any(_NEGATIVE.search(f"{c['title']} {c['expected']} {c['type'] or ''}") for c in cases):
        add("info", "no-negative-cases", "No case looks like a negative or error case (invalid input, rejected, denied ...). Consider adding some.")

    stats = {"cases": len(cases), "manual": sum(1 for c in cases if "manual" in (c["type"] or "").lower()),
             "automated": sum(1 for c in cases if "automated" in (c["type"] or "").lower()),
             "p1": sum(1 for c in cases if (c["priority"] or "").upper().startswith("P1")),
             "criteria": len(criteria), "criteria_covered": len(criteria) - len(uncovered), "risks": len(risks)}
    return {"findings": findings, "cases": cases, "matrix": matrix, "uncovered": uncovered, "risks": risks, "stats": stats,
            "sections": [s["title"] for s in secs]}


class TestPlanLintStep(StepBase):
    """Lint a structured test plan and prove traceability."""

    type_key = "testplan-lint"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"testplan-lint step {config.get('id', '?')!r}"
        if not isinstance(config.get("plan"), str) or not config.get("plan"):
            errors.append(f"{label}: 'plan' (path to the test plan) is required.")
        for key in ("criteria", "id_pattern", "target"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
        req = config.get("required_sections", _DEFAULT_SECTIONS)
        if not isinstance(req, list) or not all(isinstance(r, str) and r for r in req):
            errors.append(f"{label}: 'required_sections' must be a list of section names.")
        mw = config.get("min_words", 8)
        if isinstance(mw, bool) or not isinstance(mw, int) or mw < 0:
            errors.append(f"{label}: 'min_words' must be a non-negative integer.")
        if config.get("fail_on", "high") not in ("none", "high", "warn"):
            errors.append(f"{label}: 'fail_on' must be none, high or warn.")
        if "id_pattern" in config and isinstance(config["id_pattern"], str):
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

            def read(rel: str, what: str) -> str:
                p = Path(rel)
                p = p if p.is_absolute() else root / p
                if not p.is_file():
                    raise ValueError(f"{what} not found: {p}")
                return p.read_text(encoding="utf-8", errors="replace")

            plan_path = _render(config["plan"], context)
            text = read(plan_path, "Test plan")
            if not text.strip():
                raise ValueError("Test plan is empty.")
            id_pattern = config.get("id_pattern", _ID)
            crit_path = _render(config.get("criteria"), context)
            criteria = parse_criteria(read(crit_path, "Criteria file"), id_pattern) if crit_path else {}
            if crit_path and not criteria:
                raise ValueError(f"No acceptance criteria found in {crit_path} (expected lines like '- AC-1: ...').")
            res = lint(text, criteria, list(config.get("required_sections", _DEFAULT_SECTIONS)), config.get("min_words", 8), id_pattern)
            if not crit_path:
                res["findings"].append({"severity": "warn", "rule": "no-criteria-file", "line": None,
                                        "detail": "No criteria file was given, so traceability from acceptance criteria to test cases was NOT checked."})
            counts = {s: sum(1 for f in res["findings"] if f["severity"] == s) for s in ("high", "warn", "info")}
            st = res["stats"]
            res.update({"counts": counts, "plan": str(plan_path),
                        "summary": f"{st['cases']} cases ({st['automated']} automated, {st['manual']} manual); "
                                   + (f"{st['criteria_covered']} of {st['criteria']} criteria covered; " if crit_path else "traceability not checked; ")
                                   + f"{counts['high']} high, {counts['warn']} warn",
                        "note": "Completeness and links only. It does not tell whether the plan would find the bugs."})
            fail_on = config.get("fail_on", "high")
            if (fail_on == "high" and counts["high"]) or (fail_on == "warn" and (counts["high"] or counts["warn"])):
                return StepResult(status=StepStatus.FAILED, output=res, error=f"testplan-lint step {step_id!r}: {res['summary']}.")
            return StepResult(status=StepStatus.COMPLETED, output=res)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"testplan-lint step {step_id!r} failed: {exc}")
