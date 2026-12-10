"""Spec Kit workflow step: work in progress check.

Counts items in progress and compares them with limits:

* ``wip_total``      for the whole team (default: none),
* ``wip_per_person`` for each person (default 3),
* in-progress items with NO owner are listed.

Too much work in progress slows delivery and hides blockers. These numbers are
a signal for the team to talk about, not a score for individuals: only people
over the limit are named, and nobody is ranked.
"""

from __future__ import annotations

from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_DEFAULT_STATES = ["Active", "In Progress", "Committed", "Doing"]


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def check_wip(items: list[dict[str, Any]], states: list[str], per_person: int | None, total: int | None) -> dict[str, Any]:
    st = {s.lower() for s in states}
    active = [i for i in items if str(i.get("state") or "").lower() in st]
    people: dict[str, list[Any]] = {}
    unowned = []
    for i in active:
        who = i.get("assigned_to")
        if who:
            people.setdefault(str(who), []).append(i.get("id"))
        else:
            unowned.append({"id": i.get("id"), "title": i.get("title")})
    over_people = [{"person": p, "count": len(ids), "items": ids} for p, ids in sorted(people.items()) if per_person is not None and len(ids) > per_person]
    return {
        "in_progress": len(active), "people_with_wip": len(people), "unowned_in_progress": unowned,
        "over_person_limit": over_people,
        "over_team_limit": bool(total is not None and len(active) > total),
        "max_per_person": max((len(v) for v in people.values()), default=0),
    }


class WipCheckStep(StepBase):
    """Check work in progress against limits."""

    type_key = "wip-check"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"wip-check step {config.get('id', '?')!r}"
        if not config.get("items"):
            errors.append(f"{label}: 'items' is required (ado-query output).")
        st = config.get("in_progress_states", _DEFAULT_STATES)
        if not isinstance(st, list) or not st or not all(isinstance(x, str) for x in st):
            errors.append(f"{label}: 'in_progress_states' must be a non-empty list of state names.")
        for key in ("wip_per_person", "wip_total"):
            v = config.get(key)
            if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 1):
                errors.append(f"{label}: '{key}' must be a positive integer.")
        for key in ("fail_on_over_limit", "fail_on_unowned"):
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
            items = raw.get("items") if isinstance(raw, dict) else raw
            if not isinstance(items, list):
                raise ValueError("'items' must be a list (or an ado-query output with items).")
            per = config.get("wip_per_person", 3)
            total = config.get("wip_total")
            res = check_wip([i for i in items if isinstance(i, dict)], list(config.get("in_progress_states", _DEFAULT_STATES)), per, total)
            res["limits"] = {"wip_per_person": per, "wip_total": total}
            res["items_checked"] = len(items)
            res["summary"] = (f"{res['in_progress']} in progress; {len(res['over_person_limit'])} person(s) over {per}; "
                              f"{len(res['unowned_in_progress'])} without an owner" + ("; team limit exceeded" if res["over_team_limit"] else ""))
            res["note"] = "A signal for the team to discuss, not a score for individuals."
            problems = []
            if config.get("fail_on_over_limit", False) and (res["over_person_limit"] or res["over_team_limit"]):
                problems.append("WIP is over a limit")
            if config.get("fail_on_unowned", False) and res["unowned_in_progress"]:
                problems.append(f"{len(res['unowned_in_progress'])} in-progress item(s) have no owner")
            if problems:
                return StepResult(status=StepStatus.FAILED, output=res, error=f"wip-check step {step_id!r}: " + "; ".join(problems) + ".")
            return StepResult(status=StepStatus.COMPLETED, output=res)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"wip-check step {step_id!r} failed: {exc}")
