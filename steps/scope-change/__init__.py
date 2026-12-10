"""Spec Kit workflow step: scope change between two backlog snapshots.

Compares a "before" and an "after" list of items (``ado-query`` outputs, lists,
or JSON files holding either) by id and reports:

* added and removed items,
* changed items (title, state, type, iteration, points),
* the effort delta (sum of points) and its percentage of the "before" total,
* added items with no estimate, which hide scope.

Only numeric points are summed; items without points are listed, never counted as 0.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_TRACKED = ("title", "state", "type", "iteration", "points")


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _points(it: dict[str, Any]) -> float | None:
    for k in ("points", "effort"):
        v = it.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None


def compare(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> dict[str, Any]:
    b = {str(i.get("id")): i for i in before}
    a = {str(i.get("id")): i for i in after}
    added = [a[k] for k in sorted(a.keys() - b.keys(), key=lambda x: (len(x), x))]
    removed = [b[k] for k in sorted(b.keys() - a.keys(), key=lambda x: (len(x), x))]
    changed = []
    for k in sorted(a.keys() & b.keys(), key=lambda x: (len(x), x)):
        diffs = {f: {"before": b[k].get(f), "after": a[k].get(f)} for f in _TRACKED
                 if (_points(b[k]) if f == "points" else b[k].get(f)) != (_points(a[k]) if f == "points" else a[k].get(f))}
        if diffs:
            changed.append({"id": k, "title": a[k].get("title"), "changes": diffs})

    def total(items: list[dict[str, Any]]) -> float:
        return sum(p for p in (_points(i) for i in items) if p is not None)

    tb, ta = total(list(b.values())), total(list(a.values()))
    pct = round((ta - tb) / tb * 100, 2) if tb > 0 else None
    return {
        "added": [{"id": i.get("id"), "title": i.get("title"), "points": _points(i)} for i in added],
        "removed": [{"id": i.get("id"), "title": i.get("title"), "points": _points(i)} for i in removed],
        "changed": changed,
        "points_before": tb, "points_after": ta, "points_delta": ta - tb, "percent_change": pct,
        "unestimated_added": [{"id": i.get("id"), "title": i.get("title")} for i in added if _points(i) is None],
        "unestimated_before": sum(1 for i in b.values() if _points(i) is None),
        "unestimated_after": sum(1 for i in a.values() if _points(i) is None),
    }


def _load(value: Any, root: Path) -> list[dict[str, Any]]:
    if isinstance(value, str):
        p = Path(value)
        p = p if p.is_absolute() else root / p
        if not p.is_file():
            raise ValueError(f"snapshot file not found: {p}")
        try:
            value = json.loads(p.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ValueError(f"snapshot file is not valid JSON: {exc}") from None
    if isinstance(value, dict):
        value = value.get("items")
    if not isinstance(value, list):
        raise ValueError("a snapshot must be a list of items, an output with 'items', or a JSON file holding either.")
    return [i for i in value if isinstance(i, dict)]


class ScopeChangeStep(StepBase):
    """Compare two backlog snapshots."""

    type_key = "scope-change"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"scope-change step {config.get('id', '?')!r}"
        for key in ("before", "after"):
            if not config.get(key):
                errors.append(f"{label}: '{key}' is required.")
        t = config.get("threshold_percent")
        if t is not None and (isinstance(t, bool) or not isinstance(t, (int, float)) or t < 0):
            errors.append(f"{label}: 'threshold_percent' must be a non-negative number.")
        if not isinstance(config.get("fail_on_unestimated_added", False), bool):
            errors.append(f"{label}: 'fail_on_unestimated_added' must be true or false.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            root = Path(_render(config.get("target"), context) or context.project_root or ".").resolve()
            before = _load(_render(config["before"], context), root)
            after = _load(_render(config["after"], context), root)
            if not before and not after:
                raise ValueError("Both snapshots are empty; there is nothing to compare.")
            out = compare(before, after)
            out["summary"] = (f"{len(out['added'])} added, {len(out['removed'])} removed, {len(out['changed'])} changed; "
                              f"points {out['points_before']:g} -> {out['points_after']:g} ({out['points_delta']:+g}"
                              + (f", {out['percent_change']:+.1f}%" if out["percent_change"] is not None else "") + ")")
            out["note"] = "Points are summed only where numeric; unestimated items are listed, not counted as 0."
            problems = []
            thr = config.get("threshold_percent")
            if thr is not None:
                if out["percent_change"] is None:
                    problems.append("the percentage cannot be computed (no points before)")
                elif abs(out["percent_change"]) > thr:
                    problems.append(f"scope changed by {out['percent_change']:+.1f}%, over the {thr}% threshold")
            if config.get("fail_on_unestimated_added", False) and out["unestimated_added"]:
                problems.append(f"{len(out['unestimated_added'])} added item(s) have no estimate")
            if problems:
                return StepResult(status=StepStatus.FAILED, output=out, error=f"scope-change step {step_id!r}: " + "; ".join(problems) + ".")
            return StepResult(status=StepStatus.COMPLETED, output=out)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"scope-change step {step_id!r} failed: {exc}")
