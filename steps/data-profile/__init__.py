"""Spec Kit workflow step: CSV data profile.

Profiles one CSV file with the standard library only: row count, per-column
type, nulls, distinct count, numeric range/mean/median, outliers (IQR),
duplicate rows, whitespace problems, and a list of data-quality issues.

Privacy: the output holds aggregates only. Example values are included only
with ``include_values: true`` (and never for columns whose name looks personal).
"""

from __future__ import annotations

import csv
import hashlib
import re
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_NULLS = {"", "null", "none", "nan", "n/a", "na", "-", "#n/a"}
_BOOLS = {"true", "false", "yes", "no", "y", "n", "0", "1", "t", "f"}
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?")
_PERSONAL_NAME = re.compile(r"name|email|e-mail|phone|mobile|address|birth|dob|ssn|passport|national|iban|card|salary|gender", re.I)
_MAX_ROWS = 2_000_000
_DISTINCT_CAP = 100_000
_MAX_BYTES = 500 * 1024 * 1024


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _kind(value: str) -> str:
    v = value.strip()
    if re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+|[+-]?\d+", v):
        return "int"
    if re.fullmatch(r"[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?", v):
        return "float"
    if _DATE.match(v):
        try:
            datetime.fromisoformat(v[:19].replace("Z", ""))
            return "date"
        except ValueError:
            return "string"
    if v.lower() in _BOOLS and not re.fullmatch(r"[01]", v):
        return "bool"
    return "string"


def _num(value: str) -> float:
    return float(value.strip().replace(",", ""))


def profile_csv(path: Path, delimiter: str = ",", max_rows: int = _MAX_ROWS, include_values: bool = False) -> dict[str, Any]:
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.reader(f, delimiter=delimiter)
        try:
            header = next(reader)
        except StopIteration:
            return {"rows": 0, "columns": [], "issues": [{"severity": "high", "column": None, "issue": "file is empty"}], "truncated": False,
                    "duplicate_rows": 0}
        n = len(header)
        kinds: list[dict[str, int]] = [dict() for _ in range(n)]
        nulls = [0] * n
        distinct: list[set[str] | None] = [set() for _ in range(n)]
        numbers: list[list[float]] = [[] for _ in range(n)]
        dates: list[list[str]] = [[] for _ in range(n)]
        spaces = [0] * n
        counters: list[Counter | None] = [Counter() if include_values and not _PERSONAL_NAME.search(h) else None for h in header]
        ragged = 0
        rows = 0
        seen: set[bytes] = set()
        dupes = 0
        truncated = False
        for row in reader:
            if rows >= max_rows:
                truncated = True
                break
            rows += 1
            if len(row) != n:
                ragged += 1
                row = (row + [""] * n)[:n]
            digest = hashlib.sha1("\x1f".join(row).encode("utf-8", "replace")).digest()
            if digest in seen:
                dupes += 1
            else:
                seen.add(digest)
            for i, cell in enumerate(row):
                if cell != cell.strip():
                    spaces[i] += 1
                if cell.strip().lower() in _NULLS:
                    nulls[i] += 1
                    continue
                k = _kind(cell)
                kinds[i][k] = kinds[i].get(k, 0) + 1
                if counters[i] is not None and len(counters[i]) <= 1000:
                    counters[i][cell.strip()] += 1
                d = distinct[i]
                if d is not None:
                    d.add(cell.strip())
                    if len(d) > _DISTINCT_CAP:
                        distinct[i] = None
                if k in ("int", "float"):
                    numbers[i].append(_num(cell))
                elif k == "date":
                    dates[i].append(cell.strip()[:19])

    columns: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    for i, name in enumerate(header):
        non_null = rows - nulls[i]
        ks = kinds[i]
        total_k = sum(ks.values())
        if total_k == 0:
            ctype, mixed = "empty", 0.0
        else:
            top, cnt = max(ks.items(), key=lambda kv: kv[1])
            if top == "int" and ks.get("float", 0):
                top, cnt = "float", ks["int"] + ks["float"]
            mixed = round(1 - cnt / total_k, 4)
            ctype = top if mixed <= 0.05 else "mixed"
        col: dict[str, Any] = {
            "name": name, "type": ctype, "nulls": nulls[i],
            "null_rate": round(nulls[i] / rows, 4) if rows else 0.0,
            "distinct": len(distinct[i]) if distinct[i] is not None else f">{_DISTINCT_CAP}",
            "leading_trailing_space": spaces[i],
        }
        if ctype == "mixed":
            col["type_counts"] = dict(ks)
        nums = numbers[i]
        if ctype in ("int", "float") and nums:
            nums_sorted = sorted(nums)
            q1, q3 = statistics.quantiles(nums_sorted, n=4)[0::2] if len(nums_sorted) >= 4 else (nums_sorted[0], nums_sorted[-1])
            iqr = q3 - q1
            out = sum(1 for x in nums if x < q1 - 1.5 * iqr or x > q3 + 1.5 * iqr) if iqr > 0 else 0
            col.update({"min": nums_sorted[0], "max": nums_sorted[-1], "mean": round(statistics.fmean(nums), 6),
                        "median": statistics.median(nums_sorted), "outliers_iqr": out})
            if out and out / len(nums) > 0.05:
                issues.append({"severity": "info", "column": name, "issue": f"{out} outlier(s) by the IQR rule ({out / len(nums):.1%} of values)"})
        if ctype == "date" and dates[i]:
            col.update({"min": min(dates[i]), "max": max(dates[i])})
        if counters[i]:
            col["top_values"] = [{"value": v, "count": c} for v, c in counters[i].most_common(5)]
        columns.append(col)

        if rows and col["null_rate"] > 0.5:
            issues.append({"severity": "high", "column": name, "issue": f"{col['null_rate']:.0%} of values are empty or null"})
        elif rows and col["null_rate"] > 0.2:
            issues.append({"severity": "warn", "column": name, "issue": f"{col['null_rate']:.0%} of values are empty or null"})
        if ctype == "mixed":
            issues.append({"severity": "warn", "column": name, "issue": f"mixed types ({mixed:.0%} do not match the main type)"})
        if rows > 1 and non_null and isinstance(col["distinct"], int) and col["distinct"] == 1:
            issues.append({"severity": "info", "column": name, "issue": "constant column (one distinct value)"})
        if spaces[i]:
            issues.append({"severity": "warn", "column": name, "issue": f"{spaces[i]} value(s) with leading or trailing spaces"})
        if re.search(r"(^|_)id$", name, re.I) and isinstance(col["distinct"], int) and non_null and col["distinct"] < non_null:
            issues.append({"severity": "warn", "column": name, "issue": "looks like an id but values repeat"})
    if dupes:
        issues.append({"severity": "warn", "column": None, "issue": f"{dupes} duplicate row(s)"})
    if ragged:
        issues.append({"severity": "high", "column": None, "issue": f"{ragged} row(s) have a different number of fields than the header"})
    if len(set(header)) != len(header):
        issues.append({"severity": "high", "column": None, "issue": "duplicate column names in the header"})
    if rows == 0:
        issues.append({"severity": "high", "column": None, "issue": "no data rows"})
    if truncated:
        issues.append({"severity": "warn", "column": None, "issue": f"only the first {max_rows} rows were profiled"})
    return {"rows": rows, "columns": columns, "duplicate_rows": dupes, "issues": issues, "truncated": truncated}


class DataProfileStep(StepBase):
    """Profile a CSV file and list data-quality issues."""

    type_key = "data-profile"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"data-profile step {config.get('id', '?')!r}"
        if not isinstance(config.get("file"), str) or not config.get("file"):
            errors.append(f"{label}: 'file' (path to a CSV file) is required.")
        if config.get("fail_on", "none") not in ("none", "high", "warn"):
            errors.append(f"{label}: 'fail_on' must be none, high or warn.")
        d = config.get("delimiter", ",")
        if not isinstance(d, str) or len(d) != 1:
            errors.append(f"{label}: 'delimiter' must be a single character.")
        if not isinstance(config.get("include_values", False), bool):
            errors.append(f"{label}: 'include_values' must be true or false.")
        mr = config.get("max_rows", _MAX_ROWS)
        if isinstance(mr, bool) or not isinstance(mr, int) or mr <= 0:
            errors.append(f"{label}: 'max_rows' must be a positive integer.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            root = Path(_render(config.get("target"), context) or context.project_root or ".").resolve()
            path = Path(_render(config["file"], context))
            path = path if path.is_absolute() else root / path
            if not path.is_file():
                raise ValueError(f"File not found: {path}")
            if path.stat().st_size > _MAX_BYTES:
                raise ValueError("File is larger than 500 MB; profile a sample instead.")
            prof = profile_csv(path, config.get("delimiter", ","), config.get("max_rows", _MAX_ROWS), config.get("include_values", False))
            sev = {s: sum(1 for i in prof["issues"] if i["severity"] == s) for s in ("high", "warn", "info")}
            output = {"file": str(path), **prof, "issue_counts": sev,
                      "note": "Aggregates only. A clean profile does not prove the data is correct, complete or unbiased."}
            fail_on = config.get("fail_on", "none")
            blocked = (fail_on == "high" and sev["high"]) or (fail_on == "warn" and (sev["high"] or sev["warn"]))
            if blocked:
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"data-profile step {step_id!r}: {sev['high']} high and {sev['warn']} warning issue(s) in {path.name}.")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"data-profile step {step_id!r} failed: {exc}")
