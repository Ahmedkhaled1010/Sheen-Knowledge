"""Spec Kit workflow step: Security Review + CVE (pilot, release candidate package).

Runs the packaged tool in ``tools/security-review`` (or the folder named by the
``SR_HOME`` environment variable). The target project is never modified; all
output goes to a separate folder outside the project.

Two modes:
- default (``source_review: false``): runs ``sr.py run`` directly. This is the
  offline dependency CVE scan. The source component is reported NOT_ASSESSED.
- ``source_review: true``: runs ``claude -p /security-review`` from the package
  folder, so the package's skill performs the AI source review and then the CVE
  scan. The package documents this path as not exercised in a live session.

Requirements on the machine: Python 3.10+, ``cryptography``, the package's
config written by ``install.py``, and for the CVE part a signed database store
(``scripts/setup.ps1`` creates both). ``source_review: true`` also needs the
``claude`` CLI signed in.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_DEFAULT_TIMEOUT = 3600
_EXIT_STATUS = {0: "CLEAN", 1: "FINDINGS", 2: "NOT_ASSESSED", 3: "SCAN_ERROR", 64: "USAGE_ERROR"}
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class SecurityReviewError(RuntimeError):
    """A failure that is safe to show as the step error."""


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _find_home(root: Path) -> Path:
    env = os.environ.get("SR_HOME")
    home = Path(env) if env else root / "tools" / "security-review"
    if not (home / "tools" / "sr.py").is_file():
        raise SecurityReviewError(
            f"Security Review package not found at {home}. "
            "Run scripts\\setup.ps1, or set SR_HOME to the package folder."
        )
    if not (home / "config" / "engine.combined.json").is_file():
        raise SecurityReviewError(
            f"Package is not configured ({home}). Run scripts\\setup.ps1 "
            f"(or: python install.py in that folder)."
        )
    return home


def _default_out(target: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    name = _SAFE_NAME.sub("_", target.name) or "project"
    return Path.home() / "Documents" / "Security-Review-Output" / f"{name}-{stamp}"


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


class SecurityReviewStep(StepBase):
    """Run the Security Review + CVE package against a project, read only."""

    type_key = "security-review"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"security-review step {config.get('id', '?')!r}"
        timeout = config.get("timeout", _DEFAULT_TIMEOUT)
        if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
            errors.append(f"{label}: 'timeout' must be a positive integer (seconds).")
        for key in ("source_review", "no_cve", "fail_on_findings"):
            if not isinstance(config.get(key, False), bool):
                errors.append(f"{label}: '{key}' must be true or false.")
        for key in ("target", "out", "model"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise SecurityReviewError("\n".join(errors))

            root = Path(context.project_root or ".").resolve()
            home = _find_home(root)
            target = Path(_render(config.get("target"), context) or root).resolve()
            if not target.is_dir():
                raise SecurityReviewError(f"Target is not a directory: {target}")
            out_cfg = _render(config.get("out"), context)
            out = Path(out_cfg).resolve() if out_cfg else _default_out(target)
            if _inside(out, target) or _inside(target, out):
                raise SecurityReviewError("Output folder must be outside the target project.")
            timeout = config.get("timeout", _DEFAULT_TIMEOUT)
            no_cve = bool(config.get("no_cve", False))

            if config.get("source_review", False):
                claude = shutil.which("claude")
                if not claude:
                    raise SecurityReviewError(
                        "claude CLI not found (needed for source_review: true)."
                    )
                prompt = f'/security-review "{target}" --out "{out}"' + (" --no-cve" if no_cve else "")
                args = [claude, "-p", prompt, "--output-format", "text",
                        "--allowedTools", "Read,Grep,Glob,Agent,Write,Bash(python -B -I *)"]
                model = _render(config.get("model"), context)
                if model:
                    args += ["--model", str(model)]
                cwd = home
            else:
                args = [sys.executable if sys.executable else "python", "-B", "-I",
                        str(home / "tools" / "sr.py"), "run",
                        "--root", str(target), "--out", str(out)]
                if no_cve:
                    args.append("--no-cve")
                cwd = home

            try:
                proc = subprocess.run(
                    args, cwd=cwd, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                raise SecurityReviewError(f"Timed out after {timeout} seconds.") from None
            except OSError as exc:
                raise SecurityReviewError(f"Could not start the review: {exc}") from None

            tail = (proc.stdout or "")[-4000:]
            output = {
                "mode": "source+cve (claude)" if config.get("source_review", False) else "cve-only",
                "exit_code": proc.returncode,
                "status": _EXIT_STATUS.get(proc.returncode, "UNKNOWN"),
                "out": str(out),
                "report": str(out / "SECURITY-REPORT.md"),
                "tasks": str(out / "SECURITY-TASKS.md"),
                "console": tail,
            }

            # sr.py exits 0/1/2 as normal outcomes. Only 3 (scan error), 64 (usage)
            # and anything unknown are step failures. A claude run reports 0 on success.
            if config.get("source_review", False):
                if proc.returncode != 0:
                    raise SecurityReviewError(f"claude exited {proc.returncode}: {tail[-800:]}")
                output["status"] = "SEE_REPORT"
            elif proc.returncode not in (0, 1, 2):
                return StepResult(
                    status=StepStatus.FAILED, output=output,
                    error=f"security-review step {step_id!r}: {output['status']} "
                          f"(exit {proc.returncode}): {(proc.stderr or tail)[-800:]}",
                )

            if config.get("fail_on_findings", False) and output["status"] in ("FINDINGS", "NOT_ASSESSED"):
                return StepResult(
                    status=StepStatus.FAILED, output=output,
                    error=f"security-review step {step_id!r}: result is {output['status']}.",
                )
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(
                status=StepStatus.FAILED,
                error=f"security-review step {step_id!r} failed: {exc}",
            )
