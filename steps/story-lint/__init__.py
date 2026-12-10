"""Spec Kit workflow step: user story lint (INVEST-style).

Checks stories from a Markdown file or from Azure DevOps items (``ado-query`` output)
against rules that map to INVEST. It judges wording and completeness only, never
whether a story is a good idea.

Markdown format (see docs/product/stories-template.md)::

    ### US-1: Reset my password
    As a customer, I want to reset my password so that I can get back into my account.
    Points: 3
    Priority: 2
    Tags: auth, self-service
    Acceptance criteria:
    - Given a registered email, when I request a reset, then I get an email within 1 minute.
    - An unknown email shows the same message as a known one.

Rules: high - no acceptance criteria, no title, duplicate id or title.
warn - no value statement (so that / in order to), not estimated, bigger than max_points,
vague or very short acceptance criteria. info - not in "As a" form, solution prescribed,
dependency mentioned, very long title.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_ID = r"US-\d+"
_VAGUE = re.compile(
    r"\b(user[- ]friendly|easy|easily|intuitive|flexible|robust|scalable|fast|quick(ly)?|efficient(ly)?|appropriate(ly)?|adequate(ly)?|"
    r"reasonable|as needed|if possible|etc\.?|and/or|seamless(ly)?|nice|good|better|properly|correctly)\b", re.I)
_SOLUTION = re.compile(r"\b(sql|database table|api endpoint|microservice|react|angular|vue|css|json|rest api|dropdown|stored procedure|kubernetes)\b", re.I)
_DEPENDS = re.compile(r"\b(depends on|blocked by|after (story|us-\d+)|requires (story|us-\d+)|prerequisite)\b", re.I)
_VALUE = re.compile(r"\b(so that|in order to)\b", re.I)
_ASA = re.compile(r"^\s*as an? ", re.I)
_KEYS = {"points": "points", "estimate": "points", "sp": "points", "priority": "priority", "tags": "tags", "type": "type",
         "value": "value", "time": "time_criticality", "risk": "risk_reduction"}
_ACC = re.compile(r"^\s*acceptance( criteria)?\s*:\s*(.*)$", re.I)


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _num(text: str) -> float | int | None:
    try:
        v = float(text.strip())
    except ValueError:
        return None
    return int(v) if v == int(v) else v


def parse_markdown(text: str, id_pattern: str) -> list[dict[str, Any]]:
    head = re.compile(r"^\s*#{1,6}\s*(" + id_pattern + r")\s*[:.\-–—]?\s*(.*?)\s*#*\s*$")
    stories: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    in_acc = False
    for n, line in enumerate(text.splitlines(), 1):
        m = head.match(line)
        if m:
            cur = {"id": m.group(1), "title": m.group(2), "description": [], "acceptance_criteria": [], "points": None, "priority": None,
                   "tags": [], "type": None, "value": None, "time_criticality": None, "risk_reduction": None, "line": n, "source": "markdown"}
            stories.append(cur)
            in_acc = False
            continue
        if cur is None:
            continue
        acc = _ACC.match(line)
        if acc:
            in_acc = True
            if acc.group(2).strip():
                cur["acceptance_criteria"].append(acc.group(2).strip())
            continue
        kv = re.match(r"^\s*([A-Za-z ]+?)\s*:\s*(.+?)\s*$", line)
        if kv and kv.group(1).strip().lower() in _KEYS and not in_acc:
            key, val = _KEYS[kv.group(1).strip().lower()], kv.group(2)
            if key == "tags":
                cur["tags"] = [t.strip() for t in val.split(",") if t.strip()]
            elif key == "type":
                cur["type"] = val
            else:
                cur[key] = _num(val)
            continue
        bullet = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$", line)
        if in_acc and bullet:
            cur["acceptance_criteria"].append(bullet.group(1))
        elif line.strip() and not line.lstrip().startswith("#"):
            if in_acc and not bullet:
                in_acc = False
            cur["description"].append(line.strip())
    for s in stories:
        s["description"] = " ".join(s["description"])
    return stories


def from_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for it in items:
        crit = it.get("acceptance_criteria") or ""
        lines = crit if isinstance(crit, list) else [re.sub(r"^\s*(?:[-*+]|\d+[.)])\s*", "", ln).strip() for ln in str(crit).splitlines() if ln.strip()]
        out.append({"id": str(it.get("id")), "title": str(it.get("title") or ""), "description": str(it.get("description") or ""),
                    "acceptance_criteria": lines, "points": it.get("points"), "priority": it.get("priority"), "tags": it.get("tags") or [],
                    "type": it.get("type"), "value": it.get("business_value", it.get("value")), "time_criticality": it.get("time_criticality"),
                    "risk_reduction": it.get("risk_reduction"), "line": None, "source": "ado", "url": it.get("url")})
    return out


def lint_story(s: dict[str, Any], max_points: float) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []

    def add(sev: str, rule: str, detail: str) -> None:
        out.append({"severity": sev, "rule": rule, "detail": detail})

    text = f"{s['title']} {s['description']}"
    if not s["title"].strip():
        add("high", "no-title", "The story has no title.")
    if not s["acceptance_criteria"]:
        add("high", "no-acceptance-criteria", "No acceptance criteria, so it cannot be tested or accepted.")
    for i, c in enumerate(s["acceptance_criteria"], 1):
        if len(re.findall(r"\w+", c)) < 4:
            add("warn", "short-criterion", f"Acceptance criterion {i} is very short; say what is observable.")
        v = sorted({m.group(0).lower() for m in _VAGUE.finditer(c)})
        if v:
            add("warn", "vague-criterion", f"Acceptance criterion {i} uses vague wording: {', '.join(v)}.")
    if s["description"] or s["source"] == "markdown":
        if not _VALUE.search(text):
            add("warn", "no-value-statement", "No 'so that' or 'in order to': the value to the user is not stated.")
        if not _ASA.search(s["description"]):
            add("info", "not-user-story-form", "Not written as 'As a <role>, I want <goal> so that <benefit>'.")
    if s["points"] is None:
        add("warn", "not-estimated", "No estimate, so the story cannot be planned.")
    elif isinstance(s["points"], (int, float)) and s["points"] > max_points:
        add("warn", "too-big", f"{s['points']} points is more than {max_points}; consider splitting.")
    if _SOLUTION.search(s["description"]):
        add("info", "solution-prescribed", "The text names a technology or UI element; check that it is a need, not a solution.")
    if _DEPENDS.search(text):
        add("info", "dependency-mentioned", "A dependency is mentioned; the story may not be independent.")
    if len(s["title"]) > 100:
        add("info", "long-title", "The title is longer than 100 characters.")
    return out


class StoryLintStep(StepBase):
    """Lint user stories."""

    type_key = "story-lint"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"story-lint step {config.get('id', '?')!r}"
        if not config.get("file") and not config.get("items"):
            errors.append(f"{label}: give 'file' (Markdown stories) or 'items' (ado-query output).")
        if config.get("file") and config.get("items"):
            errors.append(f"{label}: use either 'file' or 'items', not both.")
        if "file" in config and not isinstance(config["file"], str):
            errors.append(f"{label}: 'file' must be a path string.")
        mp = config.get("max_points", 8)
        if isinstance(mp, bool) or not isinstance(mp, (int, float)) or mp <= 0:
            errors.append(f"{label}: 'max_points' must be a positive number.")
        if config.get("fail_on", "high") not in ("none", "high", "warn"):
            errors.append(f"{label}: 'fail_on' must be none, high or warn.")
        if "id_pattern" in config:
            try:
                re.compile(str(config["id_pattern"]))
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
            if config.get("file"):
                path = Path(_render(config["file"], context))
                path = path if path.is_absolute() else root / path
                if not path.is_file():
                    raise ValueError(f"Stories file not found: {path}")
                stories = parse_markdown(path.read_text(encoding="utf-8", errors="replace"), config.get("id_pattern", _ID))
                if not stories:
                    raise ValueError(f"No stories found in {path} (expected headings like '### US-1: Title').")
            else:
                raw = _render(config["items"], context)
                items = raw.get("items") if isinstance(raw, dict) else raw
                if not isinstance(items, list) or not items:
                    raise ValueError("'items' must be a non-empty list (or an ado-query output with items).")
                stories = from_items([i for i in items if isinstance(i, dict)])

            seen_id: dict[str, int] = {}
            seen_title: dict[str, int] = {}
            for s in stories:
                seen_id[s["id"]] = seen_id.get(s["id"], 0) + 1
                seen_title[s["title"].strip().lower()] = seen_title.get(s["title"].strip().lower(), 0) + 1
            max_points = config.get("max_points", 8)
            results = []
            for s in stories:
                f = lint_story(s, max_points)
                if seen_id[s["id"]] > 1:
                    f.insert(0, {"severity": "high", "rule": "duplicate-id", "detail": f"{s['id']} is used more than once."})
                if s["title"].strip() and seen_title[s["title"].strip().lower()] > 1:
                    f.insert(0, {"severity": "high", "rule": "duplicate-title", "detail": "Another story has the same title."})
                results.append({"id": s["id"], "title": s["title"], "line": s["line"], "findings": f})
            allf = [x for r in results for x in r["findings"]]
            counts = {sev: sum(1 for x in allf if x["severity"] == sev) for sev in ("high", "warn", "info")}
            ready = [r["id"] for r in results if not any(x["severity"] == "high" for x in r["findings"])]
            clean = [r["id"] for r in results if not r["findings"]]
            summary = f"{len(stories)} stories: {len(ready)} without high findings, {len(clean)} clean; {counts['high']} high, {counts['warn']} warn, {counts['info']} info"
            output = {"stories": stories, "results": results, "counts": counts, "total": len(stories), "ready_ids": ready, "clean_ids": clean,
                      "summary": summary, "note": "Wording and completeness only. A clean story can still be the wrong story."}
            fail_on = config.get("fail_on", "high")
            if (fail_on == "high" and counts["high"]) or (fail_on == "warn" and (counts["high"] or counts["warn"])):
                return StepResult(status=StepStatus.FAILED, output=output, error=f"story-lint step {step_id!r}: {summary}.")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"story-lint step {step_id!r} failed: {exc}")
