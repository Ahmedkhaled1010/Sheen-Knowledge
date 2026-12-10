"""Spec Kit workflow step: PII scan (report only).

Looks for personal-data patterns in CSV cells and in text files, and for
sensitive column names in CSV headers. It reports the file, the column (or
line) and the TYPE only. It never outputs, logs or stores a matched value.

This is a pattern scan, not a privacy review. It misses free-text names,
addresses and anything that matches no pattern, and it can flag harmless
numbers. A clean result does not mean the data holds no personal data.
"""

from __future__ import annotations

import csv
import fnmatch
import os
import re
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_SKIP_DIRS = {".git", "node_modules", "bin", "obj", "target", "dist", ".gradle", ".idea", ".vs", "__pycache__", ".venv", "venv", ".angular"}
_MAX_BYTES = 50 * 1024 * 1024
_TEXT_EXT = {".txt", ".md", ".json", ".log", ".yml", ".yaml", ".xml", ".tsv", ".sql"}

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_INTL = re.compile(r"(?<![\w+])(?:\+|00)\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){2,4}(?!\d)")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
_EMIRATES_ID = re.compile(r"\b784-?\d{4}-?\d{7}-?\d\b")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
_HINTS = re.compile(
    r"(first|last|full|sur)?_?name|e-?mail|phone|mobile|tel(ephone)?|address|street|postcode|zip|birth|dob|ssn|passport|"
    r"national_?id|emirates|iban|card|salary|gender|religion|ethnic|health|diagnos|ip_?addr", re.I)
_NAME_ONLY_OK = re.compile(r"^(file|user|host|table|column|product|company|brand|project|app|service|file_)?name$", re.I)


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    if isinstance(value, list):
        return [_render(v, context) for v in value]
    return value


def luhn(digits: str) -> bool:
    nums = [int(c) for c in digits if c.isdigit()]
    if not 13 <= len(nums) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(nums)):
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def iban_ok(value: str) -> bool:
    s = value.replace(" ", "").upper()
    if not 15 <= len(s) <= 34:
        return False
    rearranged = s[4:] + s[:4]
    try:
        return int("".join(str(int(c, 36)) for c in rearranged)) % 97 == 1
    except ValueError:
        return False


def detect_types(text: str) -> set[str]:
    """Return the PII types found in text. Never returns the matches."""
    found: set[str] = set()
    if _EMAIL.search(text):
        found.add("email")
    if _PHONE_INTL.search(text):
        found.add("phone")
    if any(luhn(m.group(0)) for m in _CARD.finditer(text)):
        found.add("payment-card")
    if any(iban_ok(m.group(0)) for m in _IBAN.finditer(text)):
        found.add("iban")
    if _EMIRATES_ID.search(text):
        found.add("emirates-id")
    if _SSN.search(text):
        found.add("us-ssn")
    if _IPV4.search(text):
        found.add("ipv4")
    return found


def find_files(root: Path, patterns: list[str]) -> list[Path]:
    found: list[Path] = []
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for name in files:
            full = Path(base) / name
            rel = full.relative_to(root).as_posix()
            if any(fnmatch.fnmatch(rel, p) or (p.startswith("**/") and fnmatch.fnmatch(rel, p[3:])) for p in patterns):
                found.append(full)
    return sorted(found)


def scan_csv(path: Path, delimiter: str) -> tuple[dict[tuple[str, str], list[int]], list[dict[str, str]], int]:
    hits: dict[tuple[str, str], list[int]] = {}
    hints: list[dict[str, str]] = []
    rows = 0
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.reader(f, delimiter=delimiter)
        try:
            header = next(reader)
        except StopIteration:
            return hits, hints, 0
        for h in header:
            if _HINTS.search(h) and not _NAME_ONLY_OK.match(h.strip()):
                hints.append({"column": h, "reason": "column name suggests personal or sensitive data"})
        for rows, row in enumerate(reader, start=1):
            for i, cell in enumerate(row):
                if not cell or len(cell) > 500:
                    continue
                for t in detect_types(cell):
                    col = header[i] if i < len(header) else f"column {i + 1}"
                    hits.setdefault((col, t), []).append(rows + 1)
    return hits, hints, rows


def scan_text(path: Path) -> dict[tuple[str, str], list[int]]:
    hits: dict[tuple[str, str], list[int]] = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f, start=1):
            for t in detect_types(line[:2000]):
                hits.setdefault(("line", t), []).append(n)
    return hits


class PiiScanStep(StepBase):
    """Find personal-data patterns without ever outputting the data."""

    type_key = "pii-scan"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"pii-scan step {config.get('id', '?')!r}"
        inc = config.get("include", ["**/*.csv"])
        if not isinstance(inc, list) or not inc or not all(isinstance(i, str) for i in inc):
            errors.append(f"{label}: 'include' must be a non-empty list of glob strings.")
        if not isinstance(config.get("fail_on_findings", True), bool):
            errors.append(f"{label}: 'fail_on_findings' must be true or false.")
        if not isinstance(config.get("fail_on_column_hints", False), bool):
            errors.append(f"{label}: 'fail_on_column_hints' must be true or false.")
        d = config.get("delimiter", ",")
        if not isinstance(d, str) or len(d) != 1:
            errors.append(f"{label}: 'delimiter' must be a single character.")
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
            patterns = list(_render(config.get("include", ["**/*.csv"]), context))
            files = find_files(root, patterns)
            if not files:
                raise ValueError(f"No files matched {patterns} under {root}; nothing was scanned.")

            findings: list[dict[str, Any]] = []
            column_hints: list[dict[str, str]] = []
            skipped: list[dict[str, str]] = []
            scanned = 0
            for f in files:
                rel = f.relative_to(root).as_posix()
                if f.stat().st_size > _MAX_BYTES:
                    skipped.append({"file": rel, "reason": "larger than 50 MB"})
                    continue
                ext = f.suffix.lower()
                if ext in (".csv", ".tsv"):
                    hits, hints, _ = scan_csv(f, "\t" if ext == ".tsv" else config.get("delimiter", ","))
                    column_hints += [{"file": rel, **h} for h in hints]
                elif ext in _TEXT_EXT:
                    hits = scan_text(f)
                else:
                    skipped.append({"file": rel, "reason": f"unsupported file type {ext or '(none)'}"})
                    continue
                scanned += 1
                for (where, typ), rows in sorted(hits.items()):
                    findings.append({"file": rel, "where": where, "type": typ, "count": len(rows), "first_rows_or_lines": rows[:3]})

            by_type: dict[str, int] = {}
            for fnd in findings:
                by_type[fnd["type"]] = by_type.get(fnd["type"], 0) + fnd["count"]
            output = {
                "files_scanned": scanned, "findings": findings, "total": sum(by_type.values()), "by_type": by_type,
                "column_hints": column_hints, "skipped": skipped,
                "note": "Pattern scan only: a clean result does not mean there is no personal data. Values are never reported.",
            }
            blocked = (findings and config.get("fail_on_findings", True)) or (column_hints and config.get("fail_on_column_hints", False))
            if blocked:
                return StepResult(
                    status=StepStatus.FAILED, output=output,
                    error=f"pii-scan step {step_id!r}: {len(findings)} finding group(s) and {len(column_hints)} sensitive column name(s) "
                          f"in {scanned} file(s). Values are not shown. Minimize the data first (pii-minimize).",
                )
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"pii-scan step {step_id!r} failed: {exc}")
