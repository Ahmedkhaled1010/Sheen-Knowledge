"""Spec Kit workflow step: retrospective action tracker.

Reads action items from a Markdown list and reports what is open, done,
overdue, due soon, without an owner or without a due date, and which actions
are still open from the previous retrospective (``previous`` file).

Format (one action per line)::

    - [ ] A-1: Fix the flaky build | owner: Sam | due: 2026-12-20
    - [x] A-2: Add a working agreement for reviews | owner: Priya | due: 2026-12-05

``owner`` may also be written as ``@name``. Dates are YYYY-MM-DD. An action
that appears open in both files (same id, or the same wording)
is ``stale``: the team said it would act and did not.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_LINE = re.compile(r"^\s*[-*+]\s*\[( |x|X)\]\s*(.*?)\s*$")
_DUE_SOON_DAYS = 3


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def parse_actions(text: str, id_pattern: str) -> list[dict[str, Any]]:
    id_rx = re.compile(r"^(" + id_pattern + r")\s*[:.\-]?\s*(.*)$")
    actions: list[dict[str, Any]] = []
    for n, line in enumerate(text.splitlines(), 1):
        m = _LINE.match(line)
        if not m:
            continue
        done, body = m.group(1).lower() == "x", m.group(2)
        parts = [p.strip() for p in body.split("|")]
        head, rest = parts[0], parts[1:]
        owner = due = None
        bad_date = False
        for seg in rest:
            kv = re.match(r"^(owner|due)\s*:\s*(.*)$", seg, re.I)
            if not kv:
                continue
            if kv.group(1).lower() == "owner":
                owner = kv.group(2).strip() or None
            else:
                try:
                    due = datetime.strptime(kv.group(2).strip(), "%Y-%m-%d").date()
                except ValueError:
                    bad_date = True
        mention = re.search(r"(?<!\w)@([A-Za-z][\w.-]*)", head)
        if owner is None and mention:
            owner = mention.group(1)
        idm = id_rx.match(head)
        aid, text_only = (idm.group(1), idm.group(2).strip()) if idm else (None, head)
        actions.append({"id": aid, "text": text_only, "done": done, "owner": owner, "due": due, "bad_date": bad_date, "line": n})
    return actions


def classify(actions: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    out = []
    for a in actions:
        if a["done"]:
            status = "done"
        elif a["due"] and a["due"] < today:
            status = "overdue"
        elif a["due"] and a["due"] <= today + timedelta(days=_DUE_SOON_DAYS):
            status = "due_soon"
        else:
            status = "open"
        out.append({**a, "due": a["due"].isoformat() if a["due"] else None, "status": status,
                    "days_overdue": (today - a["due"]).days if status == "overdue" else None})
    return out


def _norm(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


class RetroActionsStep(StepBase):
    """Track retrospective action items."""

    type_key = "retro-actions"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"retro-actions step {config.get('id', '?')!r}"
        if not isinstance(config.get("file"), str) or not config.get("file"):
            errors.append(f"{label}: 'file' (the actions Markdown) is required.")
        for key in ("previous", "id_pattern", "today", "target"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
        for key in ("fail_on_overdue", "fail_on_unowned", "fail_on_undated", "fail_on_stale", "require_actions"):
            if not isinstance(config.get(key, False), bool):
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

            def load(rel: str) -> list[dict[str, Any]]:
                p = Path(rel)
                p = p if p.is_absolute() else root / p
                if not p.is_file():
                    raise ValueError(f"File not found: {p}")
                return parse_actions(p.read_text(encoding="utf-8", errors="replace"), config.get("id_pattern", r"A-\d+"))

            actions = load(_render(config["file"], context))
            today_cfg = _render(config.get("today"), context)
            today = datetime.strptime(today_cfg, "%Y-%m-%d").date() if today_cfg else datetime.now(timezone.utc).date()
            seen: set[str] = set()
            for a in actions:
                if a["id"]:
                    if a["id"] in seen:
                        raise ValueError(f"Duplicate action id {a['id']}.")
                    seen.add(a["id"])
            rows = classify(actions, today)

            stale: list[dict[str, Any]] = []
            previous = _render(config.get("previous"), context)   # render first: an empty workflow input means "none"
            if previous:
                prev = [a for a in load(previous) if not a["done"]]
                prev_ids = {a["id"] for a in prev if a["id"]}
                prev_texts = {_norm(a["text"]) for a in prev if a["text"]}
                # the same action if the id matches, or the wording matches (ids may have been added or changed)
                stale = [r for r in rows if r["status"] != "done" and ((r["id"] and r["id"] in prev_ids) or _norm(r["text"]) in prev_texts)]

            open_rows = [r for r in rows if r["status"] != "done"]
            overdue = [r for r in rows if r["status"] == "overdue"]
            unowned = [r for r in open_rows if not r["owner"]]
            undated = [r for r in open_rows if not r["due"]]
            bad = [r for r in rows if r["bad_date"]]
            counts = {"total": len(rows), "done": len(rows) - len(open_rows), "open": len(open_rows), "overdue": len(overdue),
                      "due_soon": sum(1 for r in rows if r["status"] == "due_soon"), "unowned": len(unowned),
                      "undated": len(undated), "stale": len(stale), "bad_date": len(bad)}
            output = {"actions": rows, "counts": counts, "overdue": overdue, "unowned": unowned, "undated": undated, "stale": stale,
                      "today": today.isoformat(), "no_actions": not rows,
                      "summary": f"{counts['total']} actions: {counts['open']} open, {counts['overdue']} overdue, {counts['unowned']} without an owner, "
                                 f"{counts['undated']} without a due date, {counts['stale']} still open from the previous retro",
                      "note": "An action is overdue only when it has a valid due date in the past. Bad dates are listed, never guessed."}
            problems = []
            if config.get("require_actions", False) and not rows:
                problems.append("no actions found")
            for flag, key, text in (("fail_on_overdue", "overdue", "overdue"), ("fail_on_unowned", "unowned", "without an owner"),
                                    ("fail_on_undated", "undated", "without a due date"), ("fail_on_stale", "stale", "still open from the previous retro")):
                if config.get(flag, False) and counts[key]:
                    problems.append(f"{counts[key]} action(s) {text}")
            if problems:
                return StepResult(status=StepStatus.FAILED, output=output, error=f"retro-actions step {step_id!r}: " + "; ".join(problems) + ".")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"retro-actions step {step_id!r} failed: {exc}")
