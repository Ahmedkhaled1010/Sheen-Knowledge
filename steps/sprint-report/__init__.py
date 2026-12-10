"""Spec Kit workflow step: sprint report.

Summarizes a sprint from work items (``ado-query`` output or a list):
points and items by state, points done, completion rate, items not done
(carry-over candidates), unestimated items and unassigned items.

It shows the state AT QUERY TIME. It has no history, so it cannot show a
burndown, scope added mid-sprint or when items changed state. Use
``snapshot-backlog`` at sprint start and ``scope-change`` for scope changes.

Totals are by state and type. It deliberately does not rank people: output
meant to inspire a team must not be used to judge individuals.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")
_DEFAULT_DONE = ["Done", "Closed"]


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _pts(it: dict[str, Any]) -> float | None:
    for k in ("points", "effort"):
        v = it.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def summarize(items: list[dict[str, Any]], done_states: list[str]) -> dict[str, Any]:
    done = {s.lower() for s in done_states}
    by_state: dict[str, dict[str, float]] = {}
    by_type: dict[str, int] = {}
    total_pts = done_pts = 0.0
    done_items = 0
    not_done: list[dict[str, Any]] = []
    unestimated: list[dict[str, Any]] = []
    unassigned: list[dict[str, Any]] = []
    for it in items:
        state = str(it.get("state") or "Unknown")
        pts = _pts(it)
        row = by_state.setdefault(state, {"items": 0, "points": 0.0})
        row["items"] += 1
        row["points"] += pts or 0.0
        by_type[str(it.get("type") or "Unknown")] = by_type.get(str(it.get("type") or "Unknown"), 0) + 1
        ref = {"id": it.get("id"), "title": it.get("title"), "state": state, "points": pts}
        if pts is None:
            unestimated.append(ref)
        else:
            total_pts += pts
        is_done = state.lower() in done
        if is_done:
            done_items += 1
            done_pts += pts or 0.0
        else:
            not_done.append(ref)
            if not it.get("assigned_to"):
                unassigned.append(ref)
    n = len(items)
    return {
        "items": n, "items_done": done_items, "points_total": total_pts, "points_done": done_pts,
        "completion_items": round(done_items / n * 100, 1) if n else None,
        "completion_points": round(done_pts / total_pts * 100, 1) if total_pts > 0 else None,
        "by_state": by_state, "by_type": by_type, "not_done": not_done,
        "unestimated": unestimated, "unassigned_not_done": unassigned,
    }


def render_markdown(name: str, dates: str, s: dict[str, Any], done_states: list[str]) -> str:
    cp = f"{s['completion_points']}%" if s["completion_points"] is not None else "n/a (no points)"
    lines = [f"# Sprint report: {name}", ""]
    if dates:
        lines += [dates, ""]
    lines += ["| Measure | Value |", "|---|---|",
              f"| Items | {s['items']} ({s['items_done']} done) |",
              f"| Points | {s['points_total']:g} total, {s['points_done']:g} done |",
              f"| Completion | {s['completion_items']}% of items, {cp} of points |" if s["completion_items"] is not None else "| Completion | n/a |",
              f"| Unestimated items | {len(s['unestimated'])} |", "", "## By state", "", "| State | Items | Points |", "|---|---|---|"]
    lines += [f"| {k} | {int(v['items'])} | {v['points']:g} |" for k, v in sorted(s["by_state"].items())]
    lines += ["", f"## Not done ({len(s['not_done'])})", ""]
    lines += [f"- #{i['id']} {i['title']} ({i['state']}, {i['points'] if i['points'] is not None else 'no estimate'})" for i in s["not_done"]] or ["None."]
    lines += ["", "---",
              f"Done states: {', '.join(done_states)}. This shows the state when the query ran, not the sprint's history. "
              "Points are summed only where estimated; unestimated items are listed, not counted as 0."]
    return "\n".join(lines) + "\n"


class SprintReportStep(StepBase):
    """Summarize a sprint."""

    type_key = "sprint-report"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"sprint-report step {config.get('id', '?')!r}"
        if not config.get("items"):
            errors.append(f"{label}: 'items' is required (ado-query output).")
        ds = config.get("done_states", _DEFAULT_DONE)
        if not isinstance(ds, list) or not ds or not all(isinstance(x, str) for x in ds):
            errors.append(f"{label}: 'done_states' must be a non-empty list of state names.")
        for key in ("name", "start", "end", "out"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
        mc = config.get("min_completion")
        if mc is not None and (isinstance(mc, bool) or not isinstance(mc, (int, float)) or not 0 <= mc <= 100):
            errors.append(f"{label}: 'min_completion' must be a number from 0 to 100.")
        if not isinstance(config.get("write_report", False), bool):
            errors.append(f"{label}: 'write_report' must be true or false.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            raw = _render(config["items"], context)
            items = raw.get("items") if isinstance(raw, dict) else raw
            if not isinstance(items, list) or not items:
                raise ValueError("'items' must be a non-empty list (or an ado-query output with items); an empty sprint has nothing to report.")
            done_states = list(config.get("done_states", _DEFAULT_DONE))
            name = str(_render(config.get("name"), context) or "sprint")
            dates = " to ".join(x for x in (str(_render(config.get("start"), context) or ""), str(_render(config.get("end"), context) or "")) if x)
            s = summarize([i for i in items if isinstance(i, dict)], done_states)
            md = render_markdown(name, dates, s, done_states)
            path = None
            if config.get("write_report", False):
                root = Path(context.project_root or ".").resolve()
                out_cfg = _render(config.get("out"), context)
                now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
                out = Path(out_cfg).resolve() if out_cfg else Path.home() / "Documents" / "Sheen-Sprint-Reports" / f"{_SAFE.sub('_', name)}-{now}"
                if _inside(out, root) or _inside(root, out):
                    raise ValueError("The report folder must be outside the project.")
                out.mkdir(parents=True, exist_ok=True)
                path = out / f"SPRINT-REPORT-{_SAFE.sub('_', name)}.md"
                if path.exists():
                    raise ValueError(f"{path} already exists and will not be overwritten.")
                path.write_text(md, encoding="utf-8")
            output = {**s, "name": name, "markdown": md, "path": str(path) if path else None,
                      "note": "State at query time, not history. No burndown, no mid-sprint scope, no per-person ranking."}
            mc = config.get("min_completion")
            if mc is not None:
                cp = s["completion_points"]
                if cp is None:
                    return StepResult(status=StepStatus.FAILED, output=output,
                                      error=f"sprint-report step {step_id!r}: completion cannot be computed (no estimated points).")
                if cp < mc:
                    return StepResult(status=StepStatus.FAILED, output=output,
                                      error=f"sprint-report step {step_id!r}: {cp}% of points done, below the {mc}% minimum.")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"sprint-report step {step_id!r} failed: {exc}")
