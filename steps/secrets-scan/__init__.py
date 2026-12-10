"""Spec Kit workflow step: report-only secrets scan.

Scans the files tracked by git (or, outside a repo, a directory walk) for
patterns that look like exposed secrets. It never prints or stores a secret
value: findings carry only the file, line number and type.

This is a pattern scan, not proof. It misses secrets that match no pattern
and can flag harmless strings. Treat a clean result as "nothing matched",
never as "no secrets". Put ``secrets-scan:ignore`` on a line to skip it.
"""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_MAX_BYTES = 1_000_000
_IGNORE_MARK = "secrets-scan:ignore"
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "bin", "obj", "dist"}

# (type, regex). Order does not matter; one finding per type per line.
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY")),
    ("aws-access-key-id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("azure-storage-key", re.compile(r"AccountKey=[A-Za-z0-9+/=]{30,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    (
        "hardcoded-credential",
        re.compile(
            r"""(?ix)
            \b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret)\b
            ["']?\s*[:=]\s*["'][^"'\s${}<>]{8,}["']
            """
        ),
    ),
]


class SecretsScanError(RuntimeError):
    """A failure that is safe to show as the step error."""


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _tracked_files(root: Path) -> list[Path]:
    git = shutil.which("git")
    if git:
        try:
            proc = subprocess.run(
                [git, "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                capture_output=True, timeout=60,
            )
            if proc.returncode == 0:
                names = [n for n in proc.stdout.decode("utf-8", "replace").split("\0") if n]
                return [root / n for n in names]
        except (OSError, subprocess.TimeoutExpired):
            pass
    found: list[Path] = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        found.extend(Path(base) / f for f in files)
    return found


def _excluded(rel: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, p) for p in patterns)


def scan_text(text: str) -> list[tuple[int, str]]:
    """Return (line_number, type) pairs. Never returns the matched text."""
    hits: list[tuple[int, str]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if _IGNORE_MARK in line:
            continue
        seen: set[str] = set()
        for kind, pattern in _PATTERNS:
            if kind not in seen and pattern.search(line):
                seen.add(kind)
                hits.append((number, kind))
    return hits


def scan_tree(root: Path, exclude: list[str]) -> tuple[list[dict[str, Any]], int]:
    findings: list[dict[str, Any]] = []
    scanned = 0
    for path in _tracked_files(root):
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            continue
        if _excluded(rel, exclude) or not path.is_file():
            continue
        try:
            if path.stat().st_size > _MAX_BYTES:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:4096]:
            continue  # binary
        scanned += 1
        for line, kind in scan_text(data.decode("utf-8", "replace")):
            findings.append({"file": rel, "line": line, "type": kind})
    return findings, scanned


class SecretsScanStep(StepBase):
    """Scan tracked files for exposed secrets. Reports locations, never values."""

    type_key = "secrets-scan"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"secrets-scan step {config.get('id', '?')!r}"
        if not isinstance(config.get("fail_on_findings", True), bool):
            errors.append(f"{label}: 'fail_on_findings' must be true or false.")
        if "target" in config and not isinstance(config["target"], str):
            errors.append(f"{label}: 'target' must be a string.")
        exclude = config.get("exclude", [])
        if not isinstance(exclude, list) or not all(isinstance(e, str) for e in exclude):
            errors.append(f"{label}: 'exclude' must be a list of glob strings.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise SecretsScanError("\n".join(errors))
            root = Path(_render(config.get("target"), context) or context.project_root or ".").resolve()
            if not root.is_dir():
                raise SecretsScanError(f"Target is not a directory: {root}")

            findings, scanned = scan_tree(root, list(config.get("exclude", [])))
            by_type: dict[str, int] = {}
            for item in findings:
                by_type[item["type"]] = by_type.get(item["type"], 0) + 1
            output = {
                "scanned_files": scanned,
                "total": len(findings),
                "by_type": by_type,
                "findings": findings,  # file, line, type only
                "note": "Pattern scan only: a clean result means nothing matched, not that no secrets exist. "
                        "Values are never reported; rotate anything found.",
            }
            if findings and config.get("fail_on_findings", True):
                return StepResult(
                    status=StepStatus.FAILED, output=output,
                    error=f"secrets-scan step {step_id!r}: {len(findings)} possible secret(s) found "
                          f"in {len({f['file'] for f in findings})} file(s). Values are not shown.",
                )
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(
                status=StepStatus.FAILED,
                error=f"secrets-scan step {step_id!r} failed: {exc}",
            )
