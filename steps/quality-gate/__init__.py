"""Spec Kit workflow step: quality gate.

Reads the outputs of earlier steps and fails the workflow when a rule is
broken. It never passes on missing evidence: a rule that is switched on but
whose input is absent is ``not_evaluated`` and counts as a failure, unless
``allow_missing: true`` is set.

Inputs (each is the ``output`` of an earlier step, passed as a template):
  tests     build-test output   -> test, coverage and lint rules
  secrets   secrets-scan output -> High findings rule (every secret counts as High)
  review    code-review output  -> High findings rule (summary.high)
  security  security-review output -> High findings rule (reads combined-results.json
            in its output folder; CRITICAL and HIGH rows count)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_DEFAULT_RULES: dict[str, Any] = {
    "fail_on_test_failure": True,
    "fail_on_no_tests": True,
    "min_coverage": 70,
    "coverage_unknown": "fail",       # fail | warn
    "fail_on_lint_errors": True,
    "fail_on_lint_not_configured": False,
    "fail_on_high_findings": True,
}
_BOOL_RULES = ("fail_on_test_failure", "fail_on_no_tests", "fail_on_lint_errors",
               "fail_on_lint_not_configured", "fail_on_high_findings")
_INPUTS = ("tests", "secrets", "review", "security")


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


def _dict(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _result(rule: str, status: str, detail: str) -> dict[str, str]:
    return {"rule": rule, "status": status, "detail": detail}


def rule_tests(tests: dict[str, Any] | None, rules: dict[str, Any]) -> dict[str, str]:
    if tests is None or not isinstance(tests.get("summary"), dict):
        return _result("tests", "not_evaluated", "no build-test output was provided")
    bad = []
    for item in tests["summary"].get("projects_not_passed", []):
        status = item.get("status")
        if status == "no_tests" and not rules["fail_on_no_tests"]:
            continue
        bad.append(f"{item.get('stack')}:{item.get('path')}={status}")
    failed = tests["summary"].get("failed") or 0
    if failed and rules["fail_on_test_failure"]:
        bad.insert(0, f"{failed} failing test(s)")
    if bad:
        return _result("tests", "failed", "; ".join(bad))
    return _result("tests", "passed", f"{tests['summary'].get('tests_total', 0)} test(s), none failing")


def rule_coverage(tests: dict[str, Any] | None, rules: dict[str, Any]) -> dict[str, str]:
    limit = rules["min_coverage"]
    if limit is None:
        return _result("coverage", "skipped", "min_coverage is not set")
    if tests is None or not isinstance(tests.get("projects"), list):
        return _result("coverage", "not_evaluated", "no build-test output was provided")
    low, unknown = [], []
    for p in tests["projects"]:
        cov = p.get("coverage")
        name = f"{p.get('stack')}:{p.get('path')}"
        if cov is None:
            unknown.append(name)
        elif cov < limit:
            low.append(f"{name}={cov}%")
    if low:
        return _result("coverage", "failed", f"below {limit}%: " + ", ".join(low))
    if unknown:
        status = "failed" if rules["coverage_unknown"] == "fail" else "warning"
        return _result("coverage", status, "coverage unknown (no coverage report found): " + ", ".join(unknown))
    return _result("coverage", "passed", f"all projects at or above {limit}%")


def rule_lint(tests: dict[str, Any] | None, rules: dict[str, Any]) -> dict[str, str]:
    if tests is None or not isinstance(tests.get("projects"), list):
        return _result("lint", "not_evaluated", "no build-test output was provided")
    if not any(isinstance(p.get("lint"), dict) for p in tests["projects"]):
        return _result("lint", "not_evaluated", "lint was not requested in build-test (add 'lint' to checks)")
    failed, notcfg = [], []
    for p in tests["projects"]:
        lint = p.get("lint")
        name = f"{p.get('stack')}:{p.get('path')}"
        if not isinstance(lint, dict):
            continue
        if lint.get("status") in ("failed", "timeout", "error", "tool_missing"):
            failed.append(f"{name}={lint.get('status')}")
        elif lint.get("status") == "not_configured":
            notcfg.append(name)
    if failed:
        return _result("lint", "failed", "; ".join(failed))
    if notcfg:
        status = "failed" if rules["fail_on_lint_not_configured"] else "warning"
        return _result("lint", status, "lint not configured: " + ", ".join(notcfg))
    return _result("lint", "passed", "no lint errors")


def _security_high(security: dict[str, Any]) -> tuple[int | None, str]:
    out = security.get("out")
    if not isinstance(out, str):
        return None, "security-review output has no 'out' folder"
    path = Path(out) / "combined-results.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, f"could not read {path}"
    rows = data.get("priority")
    if not isinstance(rows, list):
        return None, "combined-results.json has no 'priority' list"
    return sum(1 for r in rows if str(r.get("severity", "")).upper() in ("CRITICAL", "HIGH")), ""


def rule_findings(secrets: Any, review: Any, security: Any) -> dict[str, str]:
    provided = [n for n, v in (("secrets", secrets), ("review", review), ("security", security)) if v is not None]
    if not provided:
        return _result("high_findings", "not_evaluated", "no secrets, review or security output was provided")
    total, parts, missing = 0, [], []
    if secrets is not None:
        n = secrets.get("total")
        if isinstance(n, int):
            total += n
            parts.append(f"secrets={n}")
        else:
            missing.append("secrets (no 'total')")
    if review is not None:
        summary = review.get("summary")
        n = summary.get("high") if isinstance(summary, dict) else None
        if isinstance(n, int):
            total += n
            parts.append(f"code-review high={n}")
        else:
            missing.append("code-review (no OCR summary, High issues could not be counted)")
    if security is not None:
        n, why = _security_high(security)
        if n is not None:
            total += n
            parts.append(f"security-review critical/high={n}")
        else:
            missing.append(f"security-review ({why})")
    if total > 0:
        return _result("high_findings", "failed", f"{total} High-severity finding(s): " + ", ".join(parts))
    if missing:
        return _result("high_findings", "not_evaluated", "could not count: " + "; ".join(missing))
    return _result("high_findings", "passed", "none found: " + ", ".join(parts))


class QualityGateStep(StepBase):
    """Fail the workflow when a quality rule is broken or evidence is missing."""

    type_key = "quality-gate"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"quality-gate step {config.get('id', '?')!r}"
        rules = config.get("rules", {})
        if not isinstance(rules, dict):
            return errors + [f"{label}: 'rules' must be a mapping."]
        for key, value in rules.items():
            if key not in _DEFAULT_RULES:
                errors.append(f"{label}: unknown rule {key!r}. Known: {sorted(_DEFAULT_RULES)}.")
            elif key in _BOOL_RULES and not isinstance(value, bool):
                errors.append(f"{label}: rule {key!r} must be true or false.")
            elif key == "min_coverage" and value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100
            ):
                errors.append(f"{label}: 'min_coverage' must be a number from 0 to 100, or null to switch it off.")
            elif key == "coverage_unknown" and value not in ("fail", "warn"):
                errors.append(f"{label}: 'coverage_unknown' must be 'fail' or 'warn'.")
        if not isinstance(config.get("allow_missing", False), bool):
            errors.append(f"{label}: 'allow_missing' must be true or false.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise ValueError("\n".join(errors))
            rules = {**_DEFAULT_RULES, **config.get("rules", {})}
            inputs = {name: _dict(_render(config.get(name), context)) for name in _INPUTS}

            results: list[dict[str, str]] = []
            if rules["fail_on_test_failure"] or rules["fail_on_no_tests"]:
                results.append(rule_tests(inputs["tests"], rules))
            if rules["min_coverage"] is not None:
                results.append(rule_coverage(inputs["tests"], rules))
            if rules["fail_on_lint_errors"]:
                results.append(rule_lint(inputs["tests"], rules))
            if rules["fail_on_high_findings"]:
                results.append(rule_findings(inputs["secrets"], inputs["review"], inputs["security"]))

            allow_missing = config.get("allow_missing", False)
            failed = [r for r in results if r["status"] == "failed"
                      or (r["status"] == "not_evaluated" and not allow_missing)]
            output = {
                "passed": not failed,
                "results": results,
                "failed_rules": [r["rule"] for r in failed],
                "warnings": [r for r in results if r["status"] == "warning"],
                "rules": rules,
            }
            if failed:
                detail = "; ".join(f"{r['rule']}: {r['detail']}" for r in failed)
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"quality-gate step {step_id!r} FAILED. {detail}")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"quality-gate step {step_id!r} failed: {exc}")
