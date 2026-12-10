"""Spec Kit workflow step: backlog prioritization with a transparent score.

Methods
* ``wsjf``             score = (value + time_criticality + risk_reduction) / points
* ``value_per_effort`` score = value / points

Inputs come from each item: ``points`` (or ``effort``), ``business_value`` (or
``value``), ``time_criticality``, ``risk_reduction``. An item missing an input
is listed as ``unscored`` with the missing names. Nothing is guessed or defaulted
(unless ``allow_missing_components`` treats a missing time_criticality or
risk_reduction as 0, which is stated in the output). Ties are ranked by id.

The score ranks the numbers you give it. It does not know your strategy; a
person decides the order.
"""

from __future__ import annotations

from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_METHODS = {
    "wsjf": ("(business_value + time_criticality + risk_reduction) / points", ("value", "time_criticality", "risk_reduction"), "points"),
    "value_per_effort": ("business_value / points", ("value",), "points"),
}


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _number(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _get(item: dict[str, Any], key: str) -> float | None:
    aliases = {"value": ("business_value", "value"), "points": ("points", "effort")}.get(key, (key,))
    for a in aliases:
        n = _number(item.get(a))
        if n is not None:
            return n
    return None


def score_items(items: list[dict[str, Any]], method: str, allow_missing: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    _, comps, size_key = _METHODS[method]
    scored: list[dict[str, Any]] = []
    unscored: list[dict[str, Any]] = []
    for it in items:
        ident = {"id": it.get("id"), "title": it.get("title")}
        values: dict[str, float] = {}
        missing: list[str] = []
        assumed: list[str] = []
        for c in comps:
            n = _get(it, c)
            if n is None:
                if allow_missing and c in ("time_criticality", "risk_reduction"):
                    values[c] = 0.0
                    assumed.append(c)
                else:
                    missing.append(c)
            else:
                values[c] = n
        size = _get(it, size_key)
        if size is None:
            missing.append("points")
        elif size <= 0:
            missing.append("points (must be above 0)")
        if missing:
            unscored.append({**ident, "missing": missing, "reason": "missing or invalid input: " + ", ".join(missing)})
            continue
        score = sum(values.values()) / size
        scored.append({**ident, "score": round(score, 4), "inputs": {**values, "points": size}, "assumed_zero": assumed})
    scored.sort(key=lambda r: (-r["score"], str(r["id"])))
    for i, r in enumerate(scored, 1):
        r["rank"] = i
    return scored, unscored


class BacklogPrioritizeStep(StepBase):
    """Rank backlog items with a transparent score."""

    type_key = "backlog-prioritize"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"backlog-prioritize step {config.get('id', '?')!r}"
        if not config.get("items"):
            errors.append(f"{label}: 'items' is required (ado-query output or story-lint stories).")
        if config.get("method", "wsjf") not in _METHODS:
            errors.append(f"{label}: 'method' must be one of {sorted(_METHODS)}.")
        for key in ("allow_missing_components", "fail_if_unscored"):
            if not isinstance(config.get(key, False), bool):
                errors.append(f"{label}: '{key}' must be true or false.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            raw = _render(config["items"], context)
            items = raw.get("items") if isinstance(raw, dict) and "items" in raw else raw.get("stories") if isinstance(raw, dict) else raw
            if not isinstance(items, list) or not items:
                raise ValueError("'items' must be a non-empty list, or an output holding 'items' or 'stories'.")
            method = config.get("method", "wsjf")
            allow = config.get("allow_missing_components", False)
            scored, unscored = score_items([i for i in items if isinstance(i, dict)], method, allow)
            lines = ["| Rank | Item | Score |", "|---|---|---|"] + [f"| {r['rank']} | {r['id']}: {r['title']} | {r['score']} |" for r in scored]
            output = {"method": method, "formula": _METHODS[method][0], "ranked": scored, "unscored": unscored,
                      "scored_count": len(scored), "unscored_count": len(unscored), "markdown": "\n".join(lines),
                      "assumptions": ("time_criticality and risk_reduction were treated as 0 where missing." if allow else "none: nothing was defaulted"),
                      "note": "The score ranks the numbers provided. It does not know strategy; a person decides the order."}
            if unscored and config.get("fail_if_unscored", False):
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"backlog-prioritize step {step_id!r}: {len(unscored)} item(s) could not be scored (missing inputs).")
            if not scored:
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"backlog-prioritize step {step_id!r}: no item had all the inputs, so nothing was ranked.")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"backlog-prioritize step {step_id!r} failed: {exc}")
