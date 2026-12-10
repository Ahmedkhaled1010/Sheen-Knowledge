"""Spec Kit workflow step: PII minimizer.

Writes a minimized COPY of a CSV: chosen columns are dropped, and chosen
columns are replaced by a salted SHA-256 token (first 16 hex characters).

Hashing is pseudonymization, NOT anonymization: whoever holds the salt, or can
guess the values, can re-identify them. The salt is read from an environment
variable (never from the workflow file) and is never written anywhere.
The input is never modified and an existing output file is never overwritten.
"""

from __future__ import annotations

import csv
import hashlib
import os
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_MIN_SALT = 8


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    if isinstance(value, list):
        return [_render(v, context) for v in value]
    return value


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def token(salt: str, value: str) -> str:
    return hashlib.sha256((salt + "\x1f" + value).encode("utf-8")).hexdigest()[:16]


def detected_columns(scan: Any) -> set[str]:
    """Columns named by a pii-scan output: findings (where != 'line') and column hints."""
    cols: set[str] = set()
    if isinstance(scan, dict):
        for f in scan.get("findings", []):
            if isinstance(f, dict) and f.get("where") not in (None, "line"):
                cols.add(str(f["where"]))
        for h in scan.get("column_hints", []):
            if isinstance(h, dict) and h.get("column"):
                cols.add(str(h["column"]))
    return cols


class PiiMinimizeStep(StepBase):
    """Write a copy of a CSV with personal columns dropped or hashed."""

    type_key = "pii-minimize"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"pii-minimize step {config.get('id', '?')!r}"
        for key in ("input", "out"):
            if not isinstance(config.get(key), str) or not config.get(key):
                errors.append(f"{label}: '{key}' is required (a file path).")
        for key in ("drop", "hash"):
            v = config.get(key, [])
            if not isinstance(v, list) or not all(isinstance(c, str) and c for c in v):
                errors.append(f"{label}: '{key}' must be a list of column names.")
        if config.get("hash") and not isinstance(config.get("salt_env"), str):
            errors.append(f"{label}: 'salt_env' (name of an environment variable holding the salt) is required with 'hash'.")
        if not isinstance(config.get("drop_detected", False), bool):
            errors.append(f"{label}: 'drop_detected' must be true or false.")
        d = config.get("delimiter", ",")
        if not isinstance(d, str) or len(d) != 1:
            errors.append(f"{label}: 'delimiter' must be a single character.")
        if not (config.get("drop") or config.get("hash") or config.get("drop_detected")):
            errors.append(f"{label}: give 'drop', 'hash' or 'drop_detected'; with none of them the copy would not be minimized.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            root = Path(_render(config.get("target"), context) or context.project_root or ".").resolve()
            src = Path(_render(config["input"], context))
            src = src if src.is_absolute() else root / src
            out = Path(_render(config["out"], context)).resolve()
            if not src.is_file():
                raise ValueError(f"Input file not found: {src}")
            if out == src.resolve():
                raise ValueError("Output must be a different file from the input.")
            if _inside(out, root):
                raise ValueError("Output must be outside the project so minimized data is not committed by accident.")
            if out.exists():
                raise ValueError(f"Output file already exists and will not be overwritten: {out}")

            salt = ""
            hash_cols = list(config.get("hash", []))
            if hash_cols:
                salt = os.environ.get(config["salt_env"], "")
                if len(salt) < _MIN_SALT:
                    raise ValueError(f"Environment variable {config['salt_env']!r} must hold a salt of at least {_MIN_SALT} characters.")

            delim = config.get("delimiter", ",")
            with open(src, newline="", encoding="utf-8-sig", errors="replace") as f:
                reader = csv.reader(f, delimiter=delim)
                try:
                    header = next(reader)
                except StopIteration:
                    raise ValueError("Input file is empty.") from None
                drop = set(config.get("drop", []))
                if config.get("drop_detected", False):
                    drop |= detected_columns(_render(config.get("scan"), context))
                missing = [c for c in list(drop) + hash_cols if c not in header]
                if missing and not config.get("drop_detected", False):
                    raise ValueError(f"Column(s) not in the file: {', '.join(sorted(set(missing)))}.")
                drop = {c for c in drop if c in header}
                overlap = drop & set(hash_cols)
                if overlap:
                    raise ValueError(f"Column(s) cannot be both dropped and hashed: {', '.join(sorted(overlap))}.")
                if len(drop) == len(header):
                    raise ValueError("Every column would be dropped; nothing would be left.")
                keep_idx = [i for i, h in enumerate(header) if h not in drop]
                hash_idx = {i for i, h in enumerate(header) if h in hash_cols}
                out.parent.mkdir(parents=True, exist_ok=True)
                rows = 0
                with open(out, "x", newline="", encoding="utf-8") as g:
                    writer = csv.writer(g, delimiter=delim)
                    writer.writerow([header[i] for i in keep_idx])
                    for row in reader:
                        row = (row + [""] * len(header))[:len(header)]
                        writer.writerow([token(salt, row[i]) if (i in hash_idx and row[i] != "") else row[i] for i in keep_idx])
                        rows += 1

            output = {
                "out": str(out), "rows": rows, "columns_kept": [header[i] for i in keep_idx],
                "columns_dropped": sorted(drop), "columns_hashed": sorted(hash_cols),
                "note": "Hashing pseudonymizes; it does not anonymize. Other columns may still identify a person in combination. "
                        "Keep the salt secret and do not store the output with the original.",
            }
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"pii-minimize step {step_id!r} failed: {exc}")
