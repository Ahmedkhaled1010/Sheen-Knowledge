"""Spec Kit workflow step: blocked work.

Finds blocked work items and reports how long they have been blocked.

Blocked means: the item carries a blocked tag (default ``blocked``) or is in a
blocked state (default ``Blocked``). Age is days since the item's
``state_changed`` date (for a blocked state) or ``changed`` date (for a tag).
Those fields are not fetched by default; add them with ``field_map`` on
``ado-query``, for example::

    field_map: {state_changed: Microsoft.VSTS.Common.StateChangeDate, changed: System.ChangedDate}

Without a date the age is ``None`` and the output says so; nothing is guessed.
The age of a tag-blocked item is the time since it last changed at all, which
can be shorter than the time it was blocked.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def find_blocked(items: list[dict[str, Any]], tags: list[str], states: list[str], max_days: float, now: datetime) -> list[dict[str, Any]]:
    tagset, stateset = {t.lower() for t in tags}, {s.lower() for s in states}
    out = []
    for it in items:
        item_tags = {str(t).lower() for t in (it.get("tags") or [])}
        state = str(it.get("state") or "")
        by_state, by_tag = state.lower() in stateset, bool(tagset & item_tags)
        if not (by_state or by_tag):
            continue
        basis, when = ("state change", parse_dt(it.get("state_changed"))) if by_state else ("last change", parse_dt(it.get("changed")))
        if when is None:
            alt = parse_dt(it.get("state_changed")) or parse_dt(it.get("changed"))
            when, basis = (alt, "state change or last change") if alt else (None, "unknown")
        age = round((now - when).total_seconds() / 86400, 1) if when else None
        out.append({
            "id": it.get("id"), "title": it.get("title"), "state": state,
            "assigned_to": it.get("assigned_to"), "unowned": not it.get("assigned_to"),
            "blocked_by": "state" if by_state else "tag", "age_days": age, "age_basis": basis,
            "over_limit": (age is not None and age > max_days), "url": it.get("url"),
        })
    out.sort(key=lambda b: (-(b["age_days"] if b["age_days"] is not None else -1), str(b["id"])))
    return out


class BlockedWorkStep(StepBase):
    """List blocked work items and their age."""

    type_key = "blocked-work"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"blocked-work step {config.get('id', '?')!r}"
        if not config.get("items"):
            errors.append(f"{label}: 'items' is required (ado-query output).")
        for key in ("blocked_tags", "blocked_states"):
            v = config.get(key, [])
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                errors.append(f"{label}: '{key}' must be a list of strings.")
        md = config.get("max_days", 2)
        if isinstance(md, bool) or not isinstance(md, (int, float)) or md < 0:
            errors.append(f"{label}: 'max_days' must be a non-negative number.")
        for key in ("fail_on_over_limit", "fail_on_unowned", "fail_on_any"):
            if not isinstance(config.get(key, False), bool):
                errors.append(f"{label}: '{key}' must be true or false.")
        if "now" in config and not isinstance(config["now"], str):
            errors.append(f"{label}: 'now' must be an ISO date-time string (for tests).")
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
            now = parse_dt(config.get("now")) or datetime.now(timezone.utc)
            max_days = config.get("max_days", 2)
            blocked = find_blocked([i for i in items if isinstance(i, dict)], config.get("blocked_tags", ["blocked"]),
                                   config.get("blocked_states", ["Blocked"]), max_days, now)
            unknown_age = [b["id"] for b in blocked if b["age_days"] is None]
            over = [b for b in blocked if b["over_limit"]]
            unowned = [b for b in blocked if b["unowned"]]
            summary = f"{len(blocked)} blocked of {len(items)} items; {len(over)} over {max_days:g} days; {len(unowned)} without an owner"
            output = {"blocked": blocked, "count": len(blocked), "over_limit": [b["id"] for b in over], "unowned": [b["id"] for b in unowned],
                      "age_unknown": unknown_age, "items_checked": len(items), "summary": summary,
                      "note": ("Age needs state_changed / changed dates (add them with field_map on ado-query); "
                               "items with an unknown age are never counted as over the limit." if unknown_age else "")}
            problems = []
            if config.get("fail_on_any", False) and blocked:
                problems.append(f"{len(blocked)} blocked item(s)")
            if config.get("fail_on_over_limit", False) and over:
                problems.append(f"{len(over)} blocked longer than {max_days:g} days")
            if config.get("fail_on_unowned", False) and unowned:
                problems.append(f"{len(unowned)} blocked item(s) with no owner")
            if problems:
                return StepResult(status=StepStatus.FAILED, output=output, error=f"blocked-work step {step_id!r}: " + "; ".join(problems) + ".")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"blocked-work step {step_id!r} failed: {exc}")
