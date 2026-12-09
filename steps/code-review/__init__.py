"""Spec Kit workflow step: report-only code review with Open Code Review (OCR).

OCR runs in delegation mode: it picks the files to review and supplies the
review rules, and Claude Code performs the review with the member's own
account. No OCR API key is needed.

Requirements on the machine running the workflow:
- ``ocr`` CLI on PATH (``npm install -g @alibaba-group/open-code-review``)
- ``claude`` CLI on PATH, signed in
- Claude Code plugin ``open-code-review@open-code-review`` installed
- Project ``.claude/settings.json`` allowing the read-only ``ocr delegate``
  and ``git --no-pager`` commands, because ``claude -p`` cannot ask.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_REF = re.compile(r"^[A-Za-z0-9._/@^~-]+$")
_SUMMARY = re.compile(r"OCR_SUMMARY:\s*(\{[^\n]*\})")
_SUMMARY_KEYS = ("high", "medium", "total_files", "reviewed_files", "skipped_files")
_DEFAULT_TIMEOUT = 1800


class CodeReviewError(RuntimeError):
    """A failure that is safe to show as the step error."""


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _ref(name: str, value: Any) -> str:
    if not isinstance(value, str) or not _REF.fullmatch(value.strip()):
        raise CodeReviewError(f"'{name}' must be a Git ref or commit, got {value!r}.")
    return value.strip()


def _build_prompt(config: dict[str, Any], context: StepContext) -> str:
    commit = _render(config.get("commit"), context)
    if commit:
        target = f"--commit {_ref('commit', commit)}"
    else:
        base = _ref("base", _render(config.get("base", "master"), context))
        to = _ref("to", _render(config.get("to", "HEAD"), context))
        target = f"--from {base} --to {to}"

    # Background goes in as plain context, not as `ocr --background "..."`:
    # quoted arguments do not match the project's `ocr delegate` allow rules,
    # so headless Claude was denied that call.
    background = _render(config.get("background"), context)
    context_text = ""
    if background:
        context_text = "Context for the reviewer: " + " ".join(str(background).split()) + ". "

    keys = ", ".join(f'"{key}": <int>' for key in _SUMMARY_KEYS)
    return (
        f"/open-code-review:delegate-review {target} "
        "- report only, do not modify any files. "
        f"{context_text}"
        "After the report, print one final line exactly in this form: "
        f"OCR_SUMMARY: {{{keys}}}"
    )


def _parse_summary(report: str) -> dict[str, int] | None:
    matches = _SUMMARY.findall(report)
    if not matches:
        return None
    try:
        data = json.loads(matches[-1])
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    summary: dict[str, int] = {}
    for key in _SUMMARY_KEYS:
        value = data.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        summary[key] = value
    return summary


class CodeReviewStep(StepBase):
    """Review a branch range or a commit with OCR delegation mode, report only."""

    type_key = "code-review"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        step_id = config.get("id", "?")
        label = f"code-review step {step_id!r}"
        if config.get("commit") and ("base" in config or "to" in config):
            errors.append(f"{label}: use either 'commit' or 'base'/'to', not both.")
        timeout = config.get("timeout", _DEFAULT_TIMEOUT)
        if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
            errors.append(f"{label}: 'timeout' must be a positive integer (seconds).")
        if not isinstance(config.get("fail_on_high", False), bool):
            errors.append(f"{label}: 'fail_on_high' must be true or false.")
        for key in ("base", "to", "commit", "background", "model"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise CodeReviewError("\n".join(errors))
            if not shutil.which("ocr"):
                raise CodeReviewError(
                    "ocr CLI not found. Install it: npm install -g @alibaba-group/open-code-review"
                )
            claude = shutil.which("claude")
            if not claude:
                raise CodeReviewError("claude CLI not found. Install and sign in to Claude Code.")

            root = Path(context.project_root or ".").resolve()
            prompt = _build_prompt(config, context)
            args = [claude, "-p", prompt, "--output-format", "json"]
            model = _render(config.get("model"), context)
            if model:
                args += ["--model", str(model)]
            timeout = config.get("timeout", _DEFAULT_TIMEOUT)

            try:
                proc = subprocess.run(
                    args, cwd=root, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                raise CodeReviewError(f"Review timed out after {timeout} seconds.") from None
            except OSError as exc:
                raise CodeReviewError(f"Could not start claude: {exc}") from None

            try:
                payload = json.loads(proc.stdout)
            except ValueError:
                payload = None
            if not isinstance(payload, dict):
                detail = (proc.stderr or proc.stdout or "").strip()[-800:]
                raise CodeReviewError(
                    f"claude returned no JSON result (exit {proc.returncode}): {detail}"
                )

            report = str(payload.get("result") or "")
            if proc.returncode != 0 or payload.get("is_error"):
                raise CodeReviewError(
                    f"claude reported an error (exit {proc.returncode}): {report[-800:]}"
                )

            summary = _parse_summary(report)
            denials = payload.get("permission_denials") or []
            output = {
                "report": _SUMMARY.sub("", report).rstrip(),
                "summary": summary,
                "permission_denials": [
                    str(item.get("tool_input", item)) if isinstance(item, dict) else str(item)
                    for item in denials
                ],
                "cost_usd": payload.get("total_cost_usd"),
                "num_turns": payload.get("num_turns"),
                "prompt": prompt,
            }

            if config.get("fail_on_high", False):
                if summary is None:
                    return StepResult(
                        status=StepStatus.FAILED, output=output,
                        error=f"code-review step {step_id!r}: no OCR_SUMMARY line, "
                              "so High issues could not be counted.",
                    )
                if summary["high"] > 0:
                    return StepResult(
                        status=StepStatus.FAILED, output=output,
                        error=f"code-review step {step_id!r}: {summary['high']} High issue(s) found.",
                    )
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(
                status=StepStatus.FAILED,
                error=f"code-review step {step_id!r} failed: {exc}",
            )
