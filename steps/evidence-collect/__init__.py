"""Spec Kit workflow step: evidence collector.

Copies result files (test results, coverage, logs) into a dated evidence
folder OUTSIDE the project, with a manifest (SHA-256 per file, git commit and
dirty flag, sizes). The project is never modified. Step outputs can be saved
too, as JSON, with ``data``.

Evidence can contain sensitive text (logs, stack traces). Review it before
sharing, and never include files that hold secrets.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_SKIP_DIRS = {".git", "node_modules", "bin", "obj", "target", "dist", ".gradle", ".idea", ".vs", "__pycache__", ".venv", "venv", ".angular"}
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")
_DEFAULT_MAX_MB = 50


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    if isinstance(value, list):
        return [_render(v, context) for v in value]
    if isinstance(value, dict):
        return {k: _render(v, context) for k, v in value.items()}
    return value


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def find_files(root: Path, patterns: list[str]) -> list[Path]:
    found: list[Path] = []
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for name in files:
            full = Path(base) / name
            if full.is_symlink():
                continue
            rel = full.relative_to(root).as_posix()
            if any(fnmatch.fnmatch(rel, p) or (p.startswith("**/") and fnmatch.fnmatch(rel, p[3:])) for p in patterns):
                found.append(full)
    return sorted(found)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_info(root: Path) -> dict[str, Any]:
    def run(*args: str) -> str | None:
        try:
            p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30)
            return p.stdout.strip() if p.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None
    commit = run("rev-parse", "HEAD")
    if commit is None:
        return {"available": False}
    status = run("status", "--porcelain")
    return {"available": True, "commit": commit, "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
            "dirty": bool(status), "dirty_files": len(status.splitlines()) if status else 0}


def _default_out(root: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    return Path.home() / "Documents" / "Sheen-QC-Evidence" / f"{_SAFE.sub('_', root.name) or 'project'}-{stamp}"


class EvidenceCollectStep(StepBase):
    """Collect result files and step data into an evidence folder with a hash manifest."""

    type_key = "evidence-collect"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"evidence-collect step {config.get('id', '?')!r}"
        include = config.get("include", [])
        if not isinstance(include, list) or not all(isinstance(i, str) for i in include):
            errors.append(f"{label}: 'include' must be a list of glob strings.")
        data = config.get("data", {})
        if not isinstance(data, dict) or not all(isinstance(k, str) and _SAFE.sub("", k) == k and k for k in data):
            errors.append(f"{label}: 'data' must map file names (letters, digits, . _ -) to values.")
        if not include and not data:
            errors.append(f"{label}: give at least one of 'include' or 'data'.")
        mb = config.get("max_total_mb", _DEFAULT_MAX_MB)
        if isinstance(mb, bool) or not isinstance(mb, (int, float)) or mb <= 0:
            errors.append(f"{label}: 'max_total_mb' must be a positive number.")
        for key in ("target", "out"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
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
            out_cfg = _render(config.get("out"), context)
            out = Path(out_cfg).resolve() if out_cfg else _default_out(root)
            if _inside(out, root) or _inside(root, out):
                raise ValueError("Evidence folder must be outside the project (neither inside the other).")
            if out.exists() and any(out.iterdir()):
                raise ValueError(f"Evidence folder already exists and is not empty: {out}")
            limit = int(float(config.get("max_total_mb", _DEFAULT_MAX_MB)) * 1024 * 1024)

            copied: list[dict[str, Any]] = []
            skipped: list[dict[str, str]] = []
            total = 0
            files_dir = out / "files"
            for src in find_files(root, list(config.get("include", []))):
                rel = src.relative_to(root).as_posix()
                size = src.stat().st_size
                if total + size > limit:
                    skipped.append({"path": rel, "reason": "size limit reached"})
                    continue
                dest = files_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
                total += size
                copied.append({"path": f"files/{rel}", "source": rel, "bytes": size, "sha256": sha256(dest)})

            data_files: list[dict[str, Any]] = []
            for name, value in _render(config.get("data", {}), context).items():
                try:
                    blob = json.dumps(value, indent=2, default=str).encode("utf-8")
                except (TypeError, ValueError):
                    skipped.append({"path": name, "reason": "value is not JSON serializable"})
                    continue
                if total + len(blob) > limit:
                    skipped.append({"path": name, "reason": "size limit reached"})
                    continue
                out.mkdir(parents=True, exist_ok=True)
                dest = out / f"{name}.json"
                dest.write_bytes(blob)
                total += len(blob)
                data_files.append({"path": dest.name, "bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()})

            out.mkdir(parents=True, exist_ok=True)
            manifest = {
                "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "project": str(root),
                "git": git_info(root),
                "files": copied, "data": data_files, "skipped": skipped,
                "total_bytes": total,
                "note": "Evidence may contain sensitive text (logs, stack traces). Review before sharing.",
            }
            (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            output = {"out": str(out), "manifest": str(out / "manifest.json"), "copied": len(copied),
                      "data_files": len(data_files), "skipped": skipped, "total_bytes": total, "git": manifest["git"]}
            if not copied and not data_files:
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"evidence-collect step {step_id!r}: nothing matched, so there is no evidence to keep.")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"evidence-collect step {step_id!r} failed: {exc}")
