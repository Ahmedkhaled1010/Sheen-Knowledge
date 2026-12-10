"""Spec Kit workflow step: report-only stack detection.

Finds .NET, Maven, Gradle and Angular projects under a folder by their marker
files. It runs nothing and changes nothing.

NOTE: ``detect_projects`` is intentionally identical to the copy in
``steps/build-test`` (each step is installed on its own and cannot import the
other). ``tests`` compare the two, so keep them in sync.
"""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_SKIP_DIRS = {
    ".git", "node_modules", "bin", "obj", "target", "build", "dist", ".gradle",
    ".idea", ".vs", "__pycache__", ".venv", "venv", ".angular", "coverage",
}
_SUPPORTED = {"dotnet", "maven", "gradle", "angular"}
_DEFAULT_DEPTH = 4


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def detect_projects(root: Path, exclude: list[str] | None = None, max_depth: int = _DEFAULT_DEPTH) -> list[dict[str, Any]]:
    """Return projects found under ``root``: [{stack, path, marker, supported}]. ``path`` is relative, '.' for root."""
    exclude = exclude or []
    root = root.resolve()
    found: list[dict[str, Any]] = []
    covered: dict[str, list[str]] = {"dotnet": [], "maven": [], "gradle": [], "angular": [], "node": []}

    def inside_same_stack(stack: str, rel: str) -> bool:
        for parent in covered[stack]:
            if parent == "." or rel == parent or rel.startswith(parent + "/"):
                return True
        return False

    for base, dirs, files in os.walk(root):
        rel_base = Path(base).relative_to(root).as_posix()
        depth = 0 if rel_base == "." else rel_base.count("/") + 1
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and depth < max_depth)
        if rel_base != "." and any(fnmatch.fnmatch(rel_base, p) for p in exclude):
            dirs[:] = []
            continue
        names = set(files)
        lower = {n.lower(): n for n in files}

        def add(stack: str, marker: str) -> None:
            if inside_same_stack(stack, rel_base):
                return
            covered[stack].append(rel_base)
            found.append({
                "stack": stack, "path": rel_base, "marker": marker,
                "supported": stack in _SUPPORTED,
            })

        slns = sorted(n for n in files if n.lower().endswith(".sln") or n.lower().endswith(".slnx"))
        if slns:
            add("dotnet", slns[0])
        else:
            projs = sorted(n for n in files if n.lower().endswith((".csproj", ".fsproj", ".vbproj")))
            if projs:
                add("dotnet", projs[0])
        if "pom.xml" in names:
            add("maven", "pom.xml")
        for g in ("settings.gradle", "settings.gradle.kts", "build.gradle", "build.gradle.kts"):
            if g in names:
                add("gradle", g)
                break
        if "angular.json" in lower and "package.json" in lower:
            add("angular", lower["angular.json"])
        elif "package.json" in lower and "angular.json" not in lower:
            add("node", lower["package.json"])
    return sorted(found, key=lambda p: (p["path"], p["stack"]))


class DetectStackStep(StepBase):
    """Report which stacks are present."""

    type_key = "detect-stack"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"detect-stack step {config.get('id', '?')!r}"
        if "target" in config and not isinstance(config["target"], str):
            errors.append(f"{label}: 'target' must be a string.")
        exclude = config.get("exclude", [])
        if not isinstance(exclude, list) or not all(isinstance(e, str) for e in exclude):
            errors.append(f"{label}: 'exclude' must be a list of glob strings.")
        depth = config.get("max_depth", _DEFAULT_DEPTH)
        if isinstance(depth, bool) or not isinstance(depth, int) or depth < 0:
            errors.append(f"{label}: 'max_depth' must be a non-negative integer.")
        if not isinstance(config.get("fail_if_none", False), bool):
            errors.append(f"{label}: 'fail_if_none' must be true or false.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            root = Path(_render(config.get("target"), context) or context.project_root or ".").resolve()
            if not root.is_dir():
                raise ValueError(f"Target is not a directory: {root}")
            projects = detect_projects(root, list(config.get("exclude", [])), config.get("max_depth", _DEFAULT_DEPTH))
            stacks = sorted({p["stack"] for p in projects if p["supported"]})
            unsupported = [p for p in projects if not p["supported"]]
            output = {
                "root": str(root),
                "projects": projects,
                "stacks": stacks,
                "unsupported": unsupported,
                "count": len(projects),
            }
            if not [p for p in projects if p["supported"]] and config.get("fail_if_none", False):
                return StepResult(
                    status=StepStatus.FAILED, output=output,
                    error=f"detect-stack step {step_id!r}: no supported project found under {root}.",
                )
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"detect-stack step {step_id!r} failed: {exc}")
