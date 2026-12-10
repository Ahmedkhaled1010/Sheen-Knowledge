"""Spec Kit workflow step: flaky test check.

Runs a test command several times and compares per-test outcomes between the
runs (read from JUnit XML / TRX files written by each run):

* ``flaky``                tests that pass in some runs and fail in others
* ``consistent_failures``  tests that fail in every run (a reproduced failure)
* ``inconsistent_presence`` tests missing from some runs

A run that produces no readable results is an error: nothing is reported
stable without evidence. The command is a list (no shell) and runs with the
target folder as its working directory. It can run project code, so only use
it on code you trust.
"""

from __future__ import annotations

import fnmatch
import os
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_SKIP_DIRS = {".git", "node_modules", "bin", "obj", "target", "dist", ".gradle", ".idea", ".vs", "__pycache__", ".venv", "venv", ".angular"}
_TRX_NS = "{http://microsoft.com/schemas/VisualStudio/TeamTest/2010}"
_DEFAULT_RUNS = 3
_DEFAULT_TIMEOUT = 1800


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    if isinstance(value, list):
        return [_render(v, context) for v in value]
    return value


def find_fresh_files(root: Path, patterns: list[str], since: float) -> list[Path]:
    found: list[Path] = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for name in files:
            full = Path(base) / name
            rel = full.relative_to(root).as_posix()
            if any(fnmatch.fnmatch(rel, p) or (p.startswith("**/") and fnmatch.fnmatch(rel, p[3:])) for p in patterns):
                try:
                    if full.stat().st_mtime >= since - 2:
                        found.append(full)
                except OSError:
                    continue
    return sorted(found)


def parse_outcomes(files: list[Path]) -> dict[str, str]:
    """{test id: outcome}. A test seen twice in one run keeps the worst outcome."""
    rank = {"passed": 0, "skipped": 1, "failed": 2}
    out: dict[str, str] = {}

    def put(tid: str, outcome: str) -> None:
        if tid not in out or rank[outcome] > rank[out[tid]]:
            out[tid] = outcome

    for f in files:
        try:
            tree = ET.parse(f).getroot()
        except (ET.ParseError, OSError):
            continue
        for tc in tree.iter("testcase"):
            outcome = "failed" if (tc.find("failure") is not None or tc.find("error") is not None) else \
                      "skipped" if tc.find("skipped") is not None else "passed"
            put(f"{tc.get('classname', '')}::{tc.get('name', '')}".strip(":"), outcome)
        for r in tree.iter(f"{_TRX_NS}UnitTestResult"):
            raw = (r.get("outcome") or "").lower()
            put(r.get("testName", ""), "passed" if raw == "passed" else "skipped" if raw in ("notexecuted", "pending", "inconclusive") else "failed")
    return out


def analyse(runs: list[dict[str, str]]) -> dict[str, Any]:
    ids = sorted({t for r in runs for t in r})
    flaky, consistent, partial, stable = [], [], [], 0
    for tid in ids:
        seen = [r[tid] for r in runs if tid in r]
        if len(seen) < len(runs):
            partial.append({"test": tid, "seen_in_runs": len(seen), "of": len(runs)})
        if "passed" in seen and "failed" in seen:
            flaky.append({"test": tid, "outcomes": [r.get(tid, "missing") for r in runs]})
        elif seen and all(s == "failed" for s in seen) and len(seen) == len(runs):
            consistent.append({"test": tid, "runs": len(runs)})
        elif all(s == "passed" for s in seen) and len(seen) == len(runs):
            stable += 1
    return {"tests": len(ids), "flaky": flaky, "consistent_failures": consistent,
            "inconsistent_presence": partial, "stable_passing": stable}


class FlakyCheckStep(StepBase):
    """Run a test command repeatedly and report unstable tests."""

    type_key = "flaky-check"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"flaky-check step {config.get('id', '?')!r}"
        cmd = config.get("command")
        if not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) and c for c in cmd):
            errors.append(f"{label}: 'command' must be a non-empty list of strings, e.g. [dotnet, test].")
        results = config.get("results")
        if not isinstance(results, list) or not results or not all(isinstance(r, str) for r in results):
            errors.append(f"{label}: 'results' must be a non-empty list of globs for the result files each run writes.")
        runs = config.get("runs", _DEFAULT_RUNS)
        if isinstance(runs, bool) or not isinstance(runs, int) or not 2 <= runs <= 20:
            errors.append(f"{label}: 'runs' must be an integer from 2 to 20.")
        timeout = config.get("timeout", _DEFAULT_TIMEOUT)
        if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
            errors.append(f"{label}: 'timeout' must be a positive integer (seconds, per run).")
        if not isinstance(config.get("fail_on_flaky", True), bool):
            errors.append(f"{label}: 'fail_on_flaky' must be true or false.")
        if "target" in config and not isinstance(config["target"], str):
            errors.append(f"{label}: 'target' must be a string.")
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
            command = list(config["command"])
            patterns = list(_render(config["results"], context))
            n = config.get("runs", _DEFAULT_RUNS)
            timeout = config.get("timeout", _DEFAULT_TIMEOUT)

            runs: list[dict[str, str]] = []
            summaries: list[dict[str, Any]] = []
            for i in range(1, n + 1):
                start = time.time()
                try:
                    proc = subprocess.run(command, cwd=str(root), capture_output=True, text=True,
                                          encoding="utf-8", errors="replace", timeout=timeout)
                except subprocess.TimeoutExpired:
                    raise ValueError(f"Run {i} timed out after {timeout} seconds.") from None
                except OSError as exc:
                    raise ValueError(f"Could not start the test command: {exc}") from None
                outcomes = parse_outcomes(find_fresh_files(root, patterns, start))
                summaries.append({"run": i, "exit_code": proc.returncode, "tests": len(outcomes),
                                  "failed": sum(1 for o in outcomes.values() if o == "failed")})
                if not outcomes:
                    raise ValueError(f"Run {i} produced no readable test results matching {patterns}; "
                                     "refusing to report anything stable without evidence.")
                runs.append(outcomes)

            result = analyse(runs)
            output = {"runs": summaries, **result, "command": " ".join(command)}
            if result["flaky"] and config.get("fail_on_flaky", True):
                names = ", ".join(f["test"] for f in result["flaky"][:5])
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"flaky-check step {step_id!r}: {len(result['flaky'])} flaky test(s): {names}")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"flaky-check step {step_id!r} failed: {exc}")
