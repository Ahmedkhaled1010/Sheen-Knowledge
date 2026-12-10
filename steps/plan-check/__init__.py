"""Spec Kit workflow step: sprint plan check.

Compares a sprint commitment (the items in the sprint) with capacity and recent
velocity, and flags problems the team should talk about before committing:

high  committed points above capacity; most items unestimated (the size of the
      commitment is unknown); neither capacity nor velocity given (nothing to
      compare with; switch off with ``allow_no_reference``)
warn  committed points above recent average velocity x ``overcommit_factor``;
      unestimated items; items bigger than ``max_points``; no sprint goal
      (``require_goal``)

It informs the team and never approves a plan. Velocity is a planning aid for
the team that produced it; it must not be used to compare teams or people.
"""

from __future__ import annotations

import re
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression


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


def parse_numbers(value: Any) -> list[float]:
    if value is None or value == "":
        return []
    parts = re.split(r"[,\s;]+", value.strip()) if isinstance(value, str) else list(value)
    out = []
    for p in parts:
        if isinstance(p, str) and not p:
            continue
        if isinstance(p, bool):
            raise ValueError("velocity values must be numbers")
        try:
            n = float(p)
        except (TypeError, ValueError):
            raise ValueError(f"velocity value {p!r} is not a number") from None
        if n < 0:
            raise ValueError("velocity values cannot be negative")
        out.append(n)
    return out


def evaluate(items: list[dict[str, Any]], capacity: float | None, velocities: list[float], window: int, factor: float,
             max_points: float, goal: str, require_goal: bool, allow_no_reference: bool) -> dict[str, Any]:
    est = [(i, _pts(i)) for i in items]
    committed = sum(p for _, p in est if p is not None)
    unest = [{"id": i.get("id"), "title": i.get("title")} for i, p in est if p is None]
    big = [{"id": i.get("id"), "title": i.get("title"), "points": p} for i, p in est if p is not None and p > max_points]
    recent = velocities[-window:] if velocities else []
    avg = sum(recent) / len(recent) if recent else None
    flags: list[dict[str, str]] = []

    def add(sev: str, rule: str, detail: str) -> None:
        flags.append({"severity": sev, "rule": rule, "detail": detail})

    if capacity is not None and committed > capacity:
        add("high", "over-capacity", f"{committed:g} points committed against a capacity of {capacity:g}.")
    if items and len(unest) / len(items) > 0.3:
        add("high", "mostly-unestimated", f"{len(unest)} of {len(items)} items have no estimate, so the size of the commitment is unknown.")
    if capacity is None and avg is None and not allow_no_reference:
        add("high", "no-reference", "No capacity and no velocity history were given, so there is nothing to compare the commitment with.")
    if avg is not None and committed > avg * factor:
        add("warn", "over-velocity", f"{committed:g} points committed against an average velocity of {avg:.1f} (limit {avg * factor:.1f}).")
    if unest and not any(f["rule"] == "mostly-unestimated" for f in flags):
        add("warn", "unestimated-items", f"{len(unest)} item(s) have no estimate.")
    if big:
        add("warn", "too-big", f"{len(big)} item(s) are bigger than {max_points:g} points; consider splitting.")
    if require_goal and not goal.strip():
        add("warn", "no-sprint-goal", "No sprint goal was given.")
    return {
        "items": len(items), "committed_points": committed, "unestimated": unest, "too_big": big,
        "capacity_points": capacity, "average_velocity": round(avg, 2) if avg is not None else None, "velocity_used": recent,
        "ratio_to_capacity": round(committed / capacity, 2) if capacity else None,
        "ratio_to_velocity": round(committed / avg, 2) if avg else None, "flags": flags,
    }


class PlanCheckStep(StepBase):
    """Compare a sprint commitment with capacity and velocity."""

    type_key = "plan-check"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"plan-check step {config.get('id', '?')!r}"
        if not config.get("items"):
            errors.append(f"{label}: 'items' is required (ado-query output for the sprint).")
        for key in ("overcommit_factor", "max_points"):
            v = config.get(key)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0):
                errors.append(f"{label}: '{key}' must be a positive number.")
        cap = config.get("capacity_points")
        if cap is not None and not isinstance(cap, str) and (isinstance(cap, bool) or not isinstance(cap, (int, float)) or cap <= 0):
            errors.append(f"{label}: 'capacity_points' must be a positive number (or a workflow input holding one).")
        vw = config.get("velocity_window", 3)
        if isinstance(vw, bool) or not isinstance(vw, int) or vw < 1:
            errors.append(f"{label}: 'velocity_window' must be a positive integer.")
        if config.get("fail_on", "high") not in ("none", "high", "warn"):
            errors.append(f"{label}: 'fail_on' must be none, high or warn.")
        for key in ("require_goal", "allow_no_reference"):
            if not isinstance(config.get(key, True if key == "require_goal" else False), bool):
                errors.append(f"{label}: '{key}' must be true or false.")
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
                raise ValueError("'items' must be a non-empty list (or an ado-query output with items); there is no commitment to check.")
            capacity = _render(config.get("capacity_points"), context)
            if isinstance(capacity, str):
                try:
                    capacity = float(capacity) if capacity.strip() else None
                except ValueError:
                    raise ValueError(f"capacity_points {capacity!r} is not a number.") from None
            if capacity is not None and (isinstance(capacity, bool) or not isinstance(capacity, (int, float)) or capacity <= 0):
                raise ValueError("capacity_points must be a positive number.")
            velocities = parse_numbers(_render(config.get("velocity_history"), context))
            res = evaluate([i for i in items if isinstance(i, dict)], capacity, velocities, config.get("velocity_window", 3),
                           config.get("overcommit_factor", 1.2), config.get("max_points", 8),
                           str(_render(config.get("sprint_goal"), context) or ""), config.get("require_goal", True),
                           config.get("allow_no_reference", False))
            counts = {s: sum(1 for f in res["flags"] if f["severity"] == s) for s in ("high", "warn")}
            res["counts"] = counts
            res["summary"] = (f"{res['committed_points']:g} points in {res['items']} items"
                              + (f"; capacity {capacity:g}" if capacity else "") + (f"; average velocity {res['average_velocity']}" if res["average_velocity"] is not None else "")
                              + f"; {counts['high']} high and {counts['warn']} warning flag(s)")
            res["note"] = "Informs the team; it does not approve a plan. Velocity is for the team that produced it, not for comparing teams or people."
            fail_on = config.get("fail_on", "high")
            if (fail_on == "high" and counts["high"]) or (fail_on == "warn" and (counts["high"] or counts["warn"])):
                return StepResult(status=StepStatus.FAILED, output=res, error=f"plan-check step {step_id!r}: {res['summary']}.")
            return StepResult(status=StepStatus.COMPLETED, output=res)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"plan-check step {step_id!r} failed: {exc}")
