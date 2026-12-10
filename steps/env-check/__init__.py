"""Spec Kit workflow step: report-only environment check.

Checks that command-line tools are on PATH and reports their versions. It
installs nothing and changes nothing. Used by the onboarding workflow.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus

_DEFAULT_REQUIRED = ["git", "python", "claude", "specify"]
_DEFAULT_OPTIONAL = ["node", "npm", "ocr", "uv", "dotnet", "java", "mvn", "gradle", "ng"]


def _version(path: str) -> str | None:
    try:
        proc = subprocess.run(
            [path, "--version"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (proc.stdout or proc.stderr or "").strip()
    return text.splitlines()[0][:120] if text else None


def check_tools(names: list[str]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for name in names:
        path = shutil.which(name)
        result[name] = {"found": bool(path), "path": path, "version": _version(path) if path else None}
    return result


class EnvCheckStep(StepBase):
    """Report which required and optional tools are installed."""

    type_key = "env-check"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"env-check step {config.get('id', '?')!r}"
        for key in ("required", "optional"):
            value = config.get(key, [])
            if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
                errors.append(f"{label}: '{key}' must be a list of command names.")
        if not isinstance(config.get("fail_on_missing", True), bool):
            errors.append(f"{label}: 'fail_on_missing' must be true or false.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            required = list(config.get("required", _DEFAULT_REQUIRED))
            optional = [o for o in config.get("optional", _DEFAULT_OPTIONAL) if o not in required]

            required_result = check_tools(required)
            optional_result = check_tools(optional)
            missing = [n for n, r in required_result.items() if not r["found"]]
            output = {
                "required": required_result,
                "optional": optional_result,
                "missing_required": missing,
                "missing_optional": [n for n, r in optional_result.items() if not r["found"]],
            }
            if missing and config.get("fail_on_missing", True):
                return StepResult(
                    status=StepStatus.FAILED, output=output,
                    error=f"env-check step {step_id!r}: missing required tool(s): {', '.join(missing)}. "
                          "Run scripts\\setup.ps1.",
                )
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(
                status=StepStatus.FAILED,
                error=f"env-check step {step_id!r} failed: {exc}",
            )
