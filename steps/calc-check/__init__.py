"""Spec Kit workflow step: calculation check.

Recomputes figures that a report states (count, sum, mean, median, min, max,
distinct) from the CSV data and compares them with the stated values.

* A check passes only when it was recomputed from data and matches.
* Comparison uses the decimals of the stated value: a stated 12.35 matches a
  computed 12.3456, but a stated 12.4 does not. Give ``tolerance`` to compare
  with an absolute tolerance instead.
* Non-numeric cells in a numeric column are an ERROR, not silently skipped.
  Empty and null cells are ignored and counted (``nulls_ignored``).

Checks come from ``checks`` (a list) or ``checks_file`` (JSON list), each:
``{name, file, op, column, where, expected, tolerance}``.
"""

from __future__ import annotations

import csv
import json
import statistics
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_NULLS = {"", "null", "none", "nan", "n/a", "na", "-", "#n/a"}
_OPS = ("count", "sum", "mean", "median", "min", "max", "distinct")
_NEEDS_COLUMN = {"sum", "mean", "median", "min", "max", "distinct"}


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def decimals_of(expected: Any) -> int:
    try:
        exp = Decimal(str(expected)).as_tuple().exponent
    except InvalidOperation:
        raise ValueError(f"expected value {expected!r} is not a number") from None
    return max(-int(exp), 0) if isinstance(exp, int) else 0


def compute(check: dict[str, Any], root: Path) -> tuple[float | int, int, int]:
    """Return (value, rows_used, nulls_ignored). Raises ValueError for bad input."""
    file = Path(check["file"])
    file = file if file.is_absolute() else root / file
    if not file.is_file():
        raise ValueError(f"file not found: {file}")
    op, col = check["op"], check.get("column")
    where = check.get("where") or {}
    with open(file, newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.DictReader(f, delimiter=check.get("delimiter", ","))
        fields = reader.fieldnames or []
        for needed in ([col] if col else []) + list(where):
            if needed not in fields:
                raise ValueError(f"column {needed!r} not in {file.name} (has: {', '.join(fields)})")
        used = nulls = 0
        values: list[float] = []
        raw: set[str] = set()
        for row in reader:
            if any((row.get(k) or "").strip() != str(v) for k, v in where.items()):
                continue
            used += 1
            if op == "count":
                continue
            cell = (row.get(col) or "").strip()
            if cell.lower() in _NULLS:
                nulls += 1
                continue
            if op == "distinct":
                raw.add(cell)
                continue
            try:
                values.append(float(cell.replace(",", "")))
            except ValueError:
                raise ValueError(f"non-numeric value in column {col!r} (row {used + 1}); the column cannot be summed or averaged as is") from None
    if op == "count":
        return used, used, 0
    if op == "distinct":
        return len(raw), used, nulls
    if not values:
        raise ValueError(f"no numeric values in column {col!r} after filtering; {op} is undefined")
    fn = {"sum": sum, "mean": statistics.fmean, "median": statistics.median, "min": min, "max": max}[op]
    return fn(values), used, nulls


def compare(computed: float | int, expected: Any, tolerance: Any) -> tuple[bool, float]:
    exp = float(Decimal(str(expected)))
    diff = abs(float(computed) - exp)
    if tolerance is not None:
        return diff <= float(tolerance), diff
    dec = decimals_of(expected)
    return round(float(computed), dec) == round(exp, dec), diff


class CalcCheckStep(StepBase):
    """Recompute stated figures from data and compare."""

    type_key = "calc-check"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"calc-check step {config.get('id', '?')!r}"
        if not config.get("checks") and not config.get("checks_file"):
            errors.append(f"{label}: give 'checks' (a list) or 'checks_file' (a JSON file).")
        if "checks" in config and not isinstance(config["checks"], list):
            errors.append(f"{label}: 'checks' must be a list.")
        if "checks_file" in config and not isinstance(config["checks_file"], str):
            errors.append(f"{label}: 'checks_file' must be a path string.")
        if not isinstance(config.get("fail_on_mismatch", True), bool):
            errors.append(f"{label}: 'fail_on_mismatch' must be true or false.")
        return errors

    @staticmethod
    def _check_errors(c: Any, idx: int) -> list[str]:
        if not isinstance(c, dict):
            return [f"check #{idx} must be a mapping"]
        errs = []
        name = c.get("name", f"#{idx}")
        for k in ("file", "op", "expected"):
            if k not in c:
                errs.append(f"check {name}: missing '{k}'")
        if c.get("op") not in _OPS and "op" in c:
            errs.append(f"check {name}: 'op' must be one of {list(_OPS)}")
        if c.get("op") in _NEEDS_COLUMN and not c.get("column"):
            errs.append(f"check {name}: 'column' is required for {c.get('op')}")
        if "where" in c and not isinstance(c["where"], dict):
            errs.append(f"check {name}: 'where' must map column names to values")
        return errs

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            root = Path(_render(config.get("target"), context) or context.project_root or ".").resolve()
            checks = list(config.get("checks") or [])
            if config.get("checks_file"):
                cf = Path(_render(config["checks_file"], context))
                cf = cf if cf.is_absolute() else root / cf
                if not cf.is_file():
                    raise ValueError(f"checks_file not found: {cf}")
                try:
                    loaded = json.loads(cf.read_text(encoding="utf-8"))
                except ValueError as exc:
                    raise ValueError(f"checks_file is not valid JSON: {exc}") from None
                if not isinstance(loaded, list):
                    raise ValueError("checks_file must hold a JSON list of checks.")
                checks += loaded
            if not checks:
                raise ValueError("No checks to run; refusing to report anything verified.")
            bad = [e for i, c in enumerate(checks, 1) for e in self._check_errors(c, i)]
            if bad:
                raise ValueError("; ".join(bad))

            results: list[dict[str, Any]] = []
            for i, c in enumerate(checks, 1):
                name = c.get("name", f"check {i}")
                row: dict[str, Any] = {"name": name, "op": c["op"], "column": c.get("column"), "expected": c["expected"]}
                try:
                    value, used, nulls = compute(c, root)
                    ok, diff = compare(value, c["expected"], c.get("tolerance"))
                    row.update({"status": "match" if ok else "mismatch", "computed": round(float(value), 10) if c["op"] not in ("count", "distinct") else int(value),
                                "difference": round(diff, 10), "rows_used": used, "nulls_ignored": nulls})
                except ValueError as exc:
                    row.update({"status": "error", "detail": str(exc)})
                results.append(row)

            counts = {s: sum(1 for r in results if r["status"] == s) for s in ("match", "mismatch", "error")}
            output = {"results": results, "counts": counts, "total": len(results), "all_match": counts["match"] == len(results),
                      "note": "A match means the stated figure equals a recomputation from this file with this filter. "
                              "It does not show the data, the filter or the method are right."}
            if (counts["mismatch"] or counts["error"]) and config.get("fail_on_mismatch", True):
                names = ", ".join(r["name"] for r in results if r["status"] != "match")
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"calc-check step {step_id!r}: {counts['mismatch']} mismatch(es), {counts['error']} error(s): {names}")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"calc-check step {step_id!r} failed: {exc}")
