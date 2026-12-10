"""Spec Kit workflow step: release notes from work items.

Groups items into "New features and improvements", "Fixes" and "Other changes",
leaves out items tagged internal, and writes a Markdown file OUTSIDE the project.

Item titles are used exactly as written; there is no rewriting. Titles written
for engineers are rarely customer-ready, so a person must review the file before
publishing. Items without a title are skipped and reported.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_FEATURE_TYPES = ["User Story", "Product Backlog Item", "Feature"]
_FIX_TYPES = ["Bug"]
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _sort_key(it: dict[str, Any]) -> tuple[int, str]:
    try:
        return (int(it.get("id")), "")
    except (TypeError, ValueError):
        return (10**12, str(it.get("id")))


def build(items: list[dict[str, Any]], version: str, include_types: list[str], exclude_tags: list[str], date: str) -> dict[str, Any]:
    ex = {t.lower() for t in exclude_tags}
    groups: dict[str, list[dict[str, Any]]] = {"features": [], "fixes": [], "other": []}
    skipped: list[dict[str, Any]] = []
    for it in sorted(items, key=_sort_key):
        title = str(it.get("title") or "").strip()
        ident = {"id": it.get("id"), "title": title}
        if not title:
            skipped.append({**ident, "reason": "no title"})
            continue
        tags = [str(t).lower() for t in (it.get("tags") or [])]
        if ex & set(tags):
            skipped.append({**ident, "reason": "internal tag"})
            continue
        wtype = str(it.get("type") or "")
        if wtype not in include_types:
            skipped.append({**ident, "reason": f"type {wtype or 'unknown'} not included"})
            continue
        key = "features" if wtype in _FEATURE_TYPES else "fixes" if wtype in _FIX_TYPES else "other"
        groups[key].append({**ident, "url": it.get("url"), "type": wtype})

    def line(g: dict[str, Any]) -> str:
        ref = f" ([#{g['id']}]({g['url']}))" if g.get("url") else f" (#{g['id']})"
        return f"- {g['title']}{ref}"

    md = [f"# Release notes {version}", "", f"Date: {date} (UTC)", ""]
    for key, heading in (("features", "New features and improvements"), ("fixes", "Fixes"), ("other", "Other changes")):
        if groups[key]:
            md += [f"## {heading}", ""] + [line(g) for g in groups[key]] + [""]
    md += ["---", "Generated from work items. Titles are shown as written: review them before publishing."]
    return {"groups": groups, "skipped": skipped, "markdown": "\n".join(md) + "\n",
            "included": sum(len(v) for v in groups.values())}


class ReleaseNotesStep(StepBase):
    """Build release notes from work items."""

    type_key = "release-notes"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"release-notes step {config.get('id', '?')!r}"
        if not config.get("items"):
            errors.append(f"{label}: 'items' is required (ado-query output).")
        if not isinstance(config.get("version"), (str, int, float)) or not str(config.get("version")).strip():
            errors.append(f"{label}: 'version' is required.")
        for key in ("include_types", "exclude_tags"):
            v = config.get(key, [])
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                errors.append(f"{label}: '{key}' must be a list of strings.")
        if not isinstance(config.get("write_report", True), bool):
            errors.append(f"{label}: 'write_report' must be true or false.")
        if "out" in config and not isinstance(config["out"], str):
            errors.append(f"{label}: 'out' must be a path string.")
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
                raise ValueError("'items' must be a non-empty list (or an ado-query output with items).")
            version = str(_render(config["version"], context)).strip()
            now = datetime.now(timezone.utc)
            built = build([i for i in items if isinstance(i, dict)], version,
                          list(config.get("include_types", _FEATURE_TYPES + _FIX_TYPES)),
                          list(config.get("exclude_tags", ["internal", "no-release-notes"])), now.strftime("%Y-%m-%d"))
            if built["included"] == 0:
                raise ValueError("No item qualified for the release notes (all were skipped), so no notes were written. See 'skipped'.")
            path = None
            if config.get("write_report", True):
                root = Path(context.project_root or ".").resolve()
                out_cfg = _render(config.get("out"), context)
                out = Path(out_cfg).resolve() if out_cfg else Path.home() / "Documents" / "Sheen-Release-Notes" / f"{_SAFE.sub('_', version)}-{now.strftime('%Y%m%dT%H%M%S')}"
                if _inside(out, root) or _inside(root, out):
                    raise ValueError("The release notes folder must be outside the project.")
                out.mkdir(parents=True, exist_ok=True)
                path = out / f"RELEASE-NOTES-{_SAFE.sub('_', version)}.md"
                if path.exists():
                    raise ValueError(f"{path} already exists and will not be overwritten.")
                path.write_text(built["markdown"], encoding="utf-8")
            output = {"version": version, "included": built["included"], "skipped": built["skipped"],
                      "counts": {k: len(v) for k, v in built["groups"].items()}, "markdown": built["markdown"],
                      "path": str(path) if path else None,
                      "note": "Titles are used as written. Review before publishing."}
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"release-notes step {step_id!r} failed: {exc}")
