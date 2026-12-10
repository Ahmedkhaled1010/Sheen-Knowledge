"""Spec Kit workflow step: incident timeline.

Reads timeline events from a post-incident report and computes how long the
incident took to detect, acknowledge, mitigate and resolve.

Event format (one per line)::

    - 2026-12-01T10:05Z [start] Checkout error rate began to rise
    - 2026-12-01 10:20 UTC [detected] Alert fired
    - 2026-12-01T10:25:00+04:00 [acknowledged] On-call acknowledged
    - 2026-12-01T11:10Z [mitigated] Traffic moved to the standby region
    - 2026-12-01T12:00Z [resolved] Fix deployed
    - 2026-12-01T11:30Z [note] Any other kind is allowed

Kinds with a meaning: ``start`` (impact began), ``detected``, ``acknowledged``,
``mitigated``, ``resolved``. Any other kind is kept as a note.

A time zone (Z, UTC or an offset) is REQUIRED on every event. Without one the
step does not guess: events with no zone are reported, and no durations are
computed. Durations use the FIRST event of each kind.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_EVENT = re.compile(
    r"^\s*[-*+]\s*(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)\s*(Z|UTC|[+-]\d{2}:?\d{2})?\s*\[([A-Za-z_ -]+)\]\s*(.*?)\s*$"
)
_KINDS = ("start", "detected", "acknowledged", "mitigated", "resolved")


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _tz(token: str | None) -> timezone | None:
    if not token:
        return None
    if token in ("Z", "UTC"):
        return timezone.utc
    sign = 1 if token[0] == "+" else -1
    digits = token[1:].replace(":", "")
    return timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:])))


def parse_events(text: str) -> list[dict[str, Any]]:
    events = []
    for n, line in enumerate(text.splitlines(), 1):
        m = _EVENT.match(line)
        if not m:
            continue
        day, clock, tz_token, kind, desc = m.groups()
        kind = kind.strip().lower().replace(" ", "_").replace("-", "_")
        tz = _tz(tz_token)
        try:
            naive = datetime.fromisoformat(f"{day}T{clock if clock.count(':') == 2 else clock + ':00'}")
        except ValueError:
            events.append({"line": n, "kind": kind, "text": desc, "time": None, "raw": f"{day} {clock}", "has_zone": bool(tz), "valid": False})
            continue
        when = naive.replace(tzinfo=tz) if tz else None
        events.append({"line": n, "kind": kind, "text": desc, "time": when, "raw": f"{day} {clock}{(' ' + tz_token) if tz_token else ''}",
                       "has_zone": tz is not None, "valid": True, "naive": naive})
    return events


def minutes(a: datetime | None, b: datetime | None) -> float | None:
    return round((b - a).total_seconds() / 60, 1) if a and b else None


def analyse(events: list[dict[str, Any]], max_gap: float, targets: dict[str, float], required: list[str]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    def add(sev: str, rule: str, detail: str, line: int | None = None) -> None:
        findings.append({"severity": sev, "rule": rule, "line": line, "detail": detail})

    if not events:
        add("high", "no-events", "No timeline events found (expected lines like '- 2026-12-01T10:05Z [start] ...').")
    bad = [e for e in events if not e["valid"]]
    for e in bad:
        add("high", "invalid-time", f"'{e['raw']}' is not a valid date and time.", e["line"])
    nozone = [e for e in events if e["valid"] and not e["has_zone"]]
    for e in nozone:
        add("high", "no-timezone", f"'{e['raw']}' has no time zone (use Z, UTC or an offset such as +04:00). Local times are not guessed.", e["line"])

    usable = [e for e in events if e["time"] is not None]
    for prev, cur in zip(usable, usable[1:]):
        if cur["time"] < prev["time"]:
            add("warn", "out-of-order", f"Line {cur['line']} is earlier than line {prev['line']}; keep the timeline in time order.", cur["line"])
        else:
            gap = minutes(prev["time"], cur["time"])
            if gap is not None and gap > max_gap:
                add("info", "gap", f"{gap:g} minutes pass between line {prev['line']} and line {cur['line']} with nothing recorded.", cur["line"])

    first: dict[str, dict[str, Any]] = {}
    for e in sorted(usable, key=lambda x: x["time"]):
        first.setdefault(e["kind"], e)
    missing = [k for k in required if k not in first]
    for k in missing:
        add("high", "missing-event", f"No '{k}' event in the timeline, so the related durations cannot be computed.")

    t = {k: first[k]["time"] if k in first else None for k in _KINDS}
    computable = not nozone and not bad
    metrics: dict[str, Any] = {"time_to_detect_min": None, "time_to_acknowledge_min": None, "time_to_mitigate_min": None, "time_to_resolve_min": None}
    if computable:
        metrics = {"time_to_detect_min": minutes(t["start"], t["detected"]), "time_to_acknowledge_min": minutes(t["detected"], t["acknowledged"]),
                   "time_to_mitigate_min": minutes(t["start"], t["mitigated"]), "time_to_resolve_min": minutes(t["start"], t["resolved"])}
        for name, val in metrics.items():
            if val is not None and val < 0:
                add("high", "impossible-order", f"{name} is negative ({val:g}): an event is recorded before the one it should follow.")
                metrics[name] = None
        for key, limit in targets.items():
            val = metrics.get(f"time_to_{key}_min")
            if val is not None and val > limit:
                add("warn", "over-target", f"time to {key} was {val:g} minutes, over the {limit:g} minute target.")
    else:
        add("warn", "durations-not-computed", "Durations were not computed because some events have no time zone or an invalid time.")

    return {"events": [{k: (v.isoformat() if k == "time" and v else v) for k, v in e.items() if k != "naive"} for e in events],
            "metrics": metrics, "missing_events": missing, "findings": findings,
            "first": {k: v.isoformat() for k, v in t.items() if v}, "computed": computable}


class IncidentTimelineStep(StepBase):
    """Compute incident durations from a timeline."""

    type_key = "incident-timeline"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"incident-timeline step {config.get('id', '?')!r}"
        if not isinstance(config.get("report"), str) or not config.get("report"):
            errors.append(f"{label}: 'report' (path to the incident report) is required.")
        mg = config.get("max_gap_minutes", 60)
        if isinstance(mg, bool) or not isinstance(mg, (int, float)) or mg <= 0:
            errors.append(f"{label}: 'max_gap_minutes' must be a positive number.")
        tg = config.get("targets", {})
        if not isinstance(tg, dict) or not all(k in ("detect", "acknowledge", "mitigate", "resolve") and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for k, v in tg.items()):
            errors.append(f"{label}: 'targets' must map detect, acknowledge, mitigate or resolve to a positive number of minutes.")
        rq = config.get("required_events", ["start", "detected", "resolved"])
        if not isinstance(rq, list) or not all(k in _KINDS for k in rq):
            errors.append(f"{label}: 'required_events' must be a list from {list(_KINDS)}.")
        if config.get("fail_on", "high") not in ("none", "high", "warn"):
            errors.append(f"{label}: 'fail_on' must be none, high or warn.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            root = Path(_render(config.get("target"), context) or context.project_root or ".").resolve()
            path = Path(_render(config["report"], context))
            path = path if path.is_absolute() else root / path
            if not path.is_file():
                raise ValueError(f"Report not found: {path}")
            res = analyse(parse_events(path.read_text(encoding="utf-8", errors="replace")), config.get("max_gap_minutes", 60),
                          dict(config.get("targets", {})), list(config.get("required_events", ["start", "detected", "resolved"])))
            counts = {s: sum(1 for f in res["findings"] if f["severity"] == s) for s in ("high", "warn", "info")}
            m = res["metrics"]
            fmt = lambda v: f"{v:g} min" if v is not None else "n/a"
            res.update({"report": str(path), "counts": counts, "events_found": len(res["events"]),
                        "summary": (f"{len(res['events'])} events; detect {fmt(m['time_to_detect_min'])}, mitigate {fmt(m['time_to_mitigate_min'])}, "
                                    f"resolve {fmt(m['time_to_resolve_min'])}; {counts['high']} high, {counts['warn']} warn"),
                        "note": "Durations use the first event of each kind and only when every event has a time zone. Nothing is guessed."})
            fail_on = config.get("fail_on", "high")
            if (fail_on == "high" and counts["high"]) or (fail_on == "warn" and (counts["high"] or counts["warn"])):
                return StepResult(status=StepStatus.FAILED, output=res, error=f"incident-timeline step {step_id!r}: {res['summary']}.")
            return StepResult(status=StepStatus.COMPLETED, output=res)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"incident-timeline step {step_id!r} failed: {exc}")
