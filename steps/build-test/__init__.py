"""Spec Kit workflow step: build, test and lint .NET, Maven, Gradle and Angular projects.

One output contract for every stack. It never reports tests as passed unless
they ran: a missing tool is ``tool_missing``, zero tests is ``no_tests``, and a
check that was not requested is simply absent.

Results are read from the files each tool writes (TRX, JUnit XML, Cobertura,
JaCoCo, LCOV), and only files newer than the start of the run are used, so
stale reports cannot make a failing run look green. Angular test counts come
from console output and are best effort (counts may be ``None``; the exit
code decides pass or fail).
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_SKIP_DIRS = {
    ".git", "node_modules", "bin", "obj", "target", "build", "dist", ".gradle",
    ".idea", ".vs", "__pycache__", ".venv", "venv", ".angular", "coverage",
}
_SUPPORTED = ("dotnet", "maven", "gradle", "angular")
_CHECKS = ("build", "test", "lint")
_DEFAULT_TIMEOUT = 1800
_DEFAULT_DEPTH = 4
_TAIL = 3000
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_TRX_NS = "{http://microsoft.com/schemas/VisualStudio/TeamTest/2010}"
_WIN = os.name == "nt"


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


# --------------------------------------------------------------------------- detection
# Keep identical to steps/detect-stack (each step installs on its own).
def detect_projects(root: Path, exclude: list[str] | None = None, max_depth: int = _DEFAULT_DEPTH) -> list[dict[str, Any]]:
    exclude = exclude or []
    root = root.resolve()
    found: list[dict[str, Any]] = []
    covered: dict[str, list[str]] = {"dotnet": [], "maven": [], "gradle": [], "angular": [], "node": []}

    def inside_same_stack(stack: str, rel: str) -> bool:
        for parent in covered[stack]:
            if parent == "." or rel == parent or rel.startswith(parent + "/"):
                return True
        return False

    for base, dirs, files in os.walk(root):
        rel_base = Path(base).relative_to(root).as_posix()
        depth = 0 if rel_base == "." else rel_base.count("/") + 1
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and depth < max_depth)
        if rel_base != "." and any(fnmatch.fnmatch(rel_base, p) for p in exclude):
            dirs[:] = []
            continue
        names = set(files)
        lower = {n.lower(): n for n in files}

        def add(stack: str, marker: str) -> None:
            if inside_same_stack(stack, rel_base):
                return
            covered[stack].append(rel_base)
            found.append({"stack": stack, "path": rel_base, "marker": marker, "supported": stack in _SUPPORTED})

        slns = sorted(n for n in files if n.lower().endswith(".sln") or n.lower().endswith(".slnx"))
        if slns:
            add("dotnet", slns[0])
        else:
            projs = sorted(n for n in files if n.lower().endswith((".csproj", ".fsproj", ".vbproj")))
            if projs:
                add("dotnet", projs[0])
        if "pom.xml" in names:
            add("maven", "pom.xml")
        for g in ("settings.gradle", "settings.gradle.kts", "build.gradle", "build.gradle.kts"):
            if g in names:
                add("gradle", g)
                break
        if "angular.json" in lower and "package.json" in lower:
            add("angular", lower["angular.json"])
        elif "package.json" in lower and "angular.json" not in lower:
            add("node", lower["package.json"])
    return sorted(found, key=lambda p: (p["path"], p["stack"]))


# --------------------------------------------------------------------------- process helpers
def _which(name: str) -> str | None:
    return shutil.which(name)


def _run(args: list[str], cwd: Path, timeout: int) -> dict[str, Any]:
    """Run a command. Replaced by tests."""
    start = time.monotonic()
    try:
        proc = subprocess.run(
            args, cwd=str(cwd), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        return {"exit_code": proc.returncode, "out": (proc.stdout or "") + (proc.stderr or ""),
                "seconds": round(time.monotonic() - start, 1), "timed_out": False}
    except subprocess.TimeoutExpired:
        return {"exit_code": None, "out": "", "seconds": round(time.monotonic() - start, 1), "timed_out": True}
    except OSError as exc:
        return {"exit_code": None, "out": f"could not start: {exc}", "seconds": 0.0, "timed_out": False, "os_error": True}


def _check(name: str, args: list[str], cwd: Path, timeout: int) -> tuple[dict[str, Any], str]:
    """Run one command and return (check dict without final status, cleaned output)."""
    res = _run(args, cwd, timeout)
    out = _ANSI.sub("", res.get("out") or "")
    info = {
        "check": name, "command": " ".join(args), "exit_code": res["exit_code"],
        "seconds": res["seconds"], "tail": out[-_TAIL:],
    }
    if res.get("timed_out"):
        info["status"] = "timeout"
    elif res.get("os_error"):
        info["status"] = "error"
    else:
        info["status"] = "passed" if res["exit_code"] == 0 else "failed"
    return info, out


def _missing(name: str, hint: str) -> dict[str, Any]:
    return {"check": name, "status": "tool_missing", "hint": hint}


def _wrapper(project: Path, kind: str) -> str | None:
    names = ("mvnw.cmd", "mvnw") if kind == "maven" else ("gradlew.bat", "gradlew")
    ordered = names if _WIN else tuple(reversed(names))
    for n in ordered:
        p = project / n
        if p.is_file():
            return str(p)
    return _which("mvn" if kind == "maven" else "gradle")


# --------------------------------------------------------------------------- result parsers
def _fresh(paths: list[Path], since: float) -> list[Path]:
    out = []
    for p in paths:
        try:
            if p.stat().st_mtime >= since - 2:
                out.append(p)
        except OSError:
            continue
    return out


def parse_junit(files: list[Path]) -> dict[str, int] | None:
    total = failed = skipped = 0
    seen = False
    for f in files:
        try:
            root = ET.parse(f).getroot()
        except (ET.ParseError, OSError):
            continue
        suites = root.findall("testsuite") if root.tag == "testsuites" else [root]
        for s in suites:
            if s.tag != "testsuite":
                continue
            seen = True
            total += int(s.get("tests", 0) or 0)
            failed += int(s.get("failures", 0) or 0) + int(s.get("errors", 0) or 0)
            skipped += int(s.get("skipped", 0) or 0)
    if not seen:
        return None
    return {"total": total, "failed": failed, "skipped": skipped, "passed": max(total - failed - skipped, 0)}


def parse_trx(files: list[Path]) -> dict[str, int] | None:
    total = passed = failed = 0
    seen = False
    for f in files:
        try:
            root = ET.parse(f).getroot()
        except (ET.ParseError, OSError):
            continue
        counters = root.find(f".//{_TRX_NS}Counters")
        if counters is None:
            continue
        seen = True
        total += int(counters.get("total", 0) or 0)
        passed += int(counters.get("passed", 0) or 0)
        failed += sum(int(counters.get(k, 0) or 0) for k in ("failed", "error", "timeout", "aborted"))
    if not seen:
        return None
    return {"total": total, "failed": failed, "passed": passed, "skipped": max(total - passed - failed, 0)}


def _pct(covered: int, valid: int) -> float | None:
    return round(100.0 * covered / valid, 2) if valid > 0 else None


def coverage_cobertura(files: list[Path]) -> float | None:
    cov = val = 0
    for f in files:
        try:
            root = ET.parse(f).getroot()
        except (ET.ParseError, OSError):
            continue
        cov += int(root.get("lines-covered", 0) or 0)
        val += int(root.get("lines-valid", 0) or 0)
    return _pct(cov, val)


def coverage_jacoco(files: list[Path]) -> float | None:
    cov = val = 0
    for f in files:
        try:
            root = ET.parse(f).getroot()
        except (ET.ParseError, OSError):
            continue
        for c in root.findall("counter"):
            if c.get("type") == "LINE":
                covered = int(c.get("covered", 0) or 0)
                cov += covered
                val += covered + int(c.get("missed", 0) or 0)
    return _pct(cov, val)


def coverage_js(files: list[Path]) -> float | None:
    """Istanbul coverage-summary.json or lcov.info."""
    cov = val = 0
    for f in files:
        try:
            if f.name == "coverage-summary.json":
                lines = json.loads(f.read_text(encoding="utf-8"))["total"]["lines"]
                cov += int(lines["covered"])
                val += int(lines["total"])
            else:
                lf = lh = 0
                for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.startswith("LF:"):
                        lf += int(line[3:])
                    elif line.startswith("LH:"):
                        lh += int(line[3:])
                cov += lh
                val += lf
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return _pct(cov, val)


def parse_js_console(out: str) -> dict[str, int] | None:
    """Best effort: Karma ('Executed N of M ... (K FAILED)') or Vitest ('Tests  1 failed | 2 passed (3)')."""
    karma = re.findall(r"Executed (\d+) of (\d+)(?: \(([^)]*)\))?", out)
    if karma:
        executed, total, detail = karma[-1]
        failed_m = re.search(r"(\d+) FAILED", detail or "")
        skipped_m = re.search(r"skipped (\d+)", detail or "")
        failed = int(failed_m.group(1)) if failed_m else 0
        skipped = int(skipped_m.group(1)) if skipped_m else 0
        total_i = int(total)
        return {"total": total_i, "failed": failed, "skipped": skipped, "passed": max(total_i - failed - skipped, 0)}
    vitest = re.findall(r"^\s*Tests\s+(.*?)\((\d+)\)\s*$", out, flags=re.MULTILINE)
    if vitest:
        body, total = vitest[-1]
        def pick(word: str) -> int:
            m = re.search(rf"(\d+) {word}", body)
            return int(m.group(1)) if m else 0
        return {"total": int(total), "failed": pick("failed"), "skipped": pick("skipped"), "passed": pick("passed")}
    return None


# --------------------------------------------------------------------------- per-stack runners
def _tests_verdict(check: dict[str, Any], counts: dict[str, int] | None) -> None:
    """Fill status/counts on a test check. Never 'passed' without evidence tests ran."""
    if counts is not None:
        check.update({k: counts[k] for k in ("total", "passed", "failed", "skipped")})
    if check["status"] in ("timeout", "error"):
        return
    if counts is not None:
        if counts["failed"] > 0 or check["exit_code"] not in (0, None):
            check["status"] = "failed"
        elif counts["total"] == 0:
            check["status"] = "no_tests"
        else:
            check["status"] = "passed"
    elif check["exit_code"] != 0:
        check["status"] = "failed"
        check["note"] = "no test results could be read"
    else:
        check["status"] = "no_tests"
        check["note"] = "tool exited 0 but produced no readable test results"


def run_dotnet(path: Path, marker: str, checks: list[str], timeout: int, cfg: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not _which("dotnet"):
        for c in checks:
            result[c] = _missing(c, "Install the .NET SDK (scripts\\setup-dev.ps1).")
        return result
    target = str(path / marker)
    since = time.time()
    resdir = Path(tempfile.mkdtemp(prefix="sheen-bt-dotnet-"))
    if "test" in checks:
        args = ["dotnet", "test", target, "--nologo", "--logger", "trx;LogFileName=sheen.trx",
                "--results-directory", str(resdir), "--collect:XPlat Code Coverage"]
        check, _ = _check("test", args, path, timeout)
        trx = _fresh(sorted(resdir.rglob("*.trx")), since)
        _tests_verdict(check, parse_trx(trx))
        check["coverage"] = coverage_cobertura(_fresh(sorted(resdir.rglob("coverage.cobertura.xml")), since))
        check["report_dir"] = str(resdir)
        result["test"] = check
    elif "build" in checks:
        result["build"], _ = _check("build", ["dotnet", "build", target, "--nologo", "-v", "q"], path, timeout)
    if "lint" in checks:
        override = cfg.get("lint_commands", {}).get("dotnet")
        args = list(override) if override else ["dotnet", "format", target, "--verify-no-changes", "--no-restore"]
        result["lint"], _ = _check("lint", args, path, timeout)
    return result


def run_maven(path: Path, marker: str, checks: list[str], timeout: int, cfg: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    exe = _wrapper(path, "maven")
    if not exe:
        for c in checks:
            result[c] = _missing(c, "No mvnw wrapper in the project and no 'mvn' on PATH. Add the Maven wrapper or run scripts\\setup-dev.ps1.")
        return result
    since = time.time()
    if "test" in checks:
        check, _ = _check("test", [exe, "-B", "-ntp", "test"], path, timeout)
        reports = _fresh([p for p in path.rglob("TEST-*.xml") if "surefire-reports" in p.parts or "failsafe-reports" in p.parts], since)
        _tests_verdict(check, parse_junit(reports))
        check["coverage"] = coverage_jacoco(_fresh([p for p in path.rglob("jacoco.xml")], since))
        result["test"] = check
    elif "build" in checks:
        result["build"], _ = _check("build", [exe, "-B", "-ntp", "-DskipTests", "package"], path, timeout)
    if "lint" in checks:
        override = cfg.get("lint_commands", {}).get("maven")
        if override:
            result["lint"], _ = _check("lint", list(override), path, timeout)
        else:
            result["lint"] = {"check": "lint", "status": "not_configured",
                              "hint": "Set lint_commands.maven (for example the checkstyle:check goal) in the step config."}
    return result


def run_gradle(path: Path, marker: str, checks: list[str], timeout: int, cfg: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    exe = _wrapper(path, "gradle")
    if not exe:
        for c in checks:
            result[c] = _missing(c, "No gradlew wrapper in the project and no 'gradle' on PATH. Add the Gradle wrapper or run scripts\\setup-dev.ps1.")
        return result
    since = time.time()
    if "test" in checks:
        check, _ = _check("test", [exe, "test", "--console=plain"], path, timeout)
        reports = _fresh([p for p in path.rglob("TEST-*.xml") if "test-results" in p.parts], since)
        _tests_verdict(check, parse_junit(reports))
        check["coverage"] = coverage_jacoco(_fresh([p for p in path.rglob("jacocoTestReport.xml")], since))
        result["test"] = check
    elif "build" in checks:
        result["build"], _ = _check("build", [exe, "assemble", "--console=plain"], path, timeout)
    if "lint" in checks:
        override = cfg.get("lint_commands", {}).get("gradle")
        if override:
            result["lint"], _ = _check("lint", list(override), path, timeout)
        else:
            result["lint"] = {"check": "lint", "status": "not_configured",
                              "hint": "Set lint_commands.gradle (for example checkstyleMain) in the step config."}
    return result


def run_angular(path: Path, marker: str, checks: list[str], timeout: int, cfg: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    npm, npx = _which("npm"), _which("npx")
    if not npm or not npx:
        for c in checks:
            result[c] = _missing(c, "Install Node.js (scripts\\setup.ps1).")
        return result
    if cfg.get("install", True) and not (path / "node_modules").is_dir():
        cmd = [npm, "ci"] if (path / "package-lock.json").is_file() else [npm, "install"]
        inst, _ = _check("install", cmd, path, timeout)
        result["install"] = inst
        if inst["status"] != "passed":
            return result
    since = time.time()
    if "build" in checks:
        result["build"], _ = _check("build", [npx, "ng", "build"], path, timeout)
    if "test" in checks:
        pkg = ""
        try:
            pkg = (path / "package.json").read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
        karma = (path / "karma.conf.js").is_file() or '"karma"' in pkg
        args = [npx, "ng", "test", "--watch=false", "--code-coverage"] + (["--browsers=ChromeHeadless"] if karma else [])
        check, out = _check("test", args, path, timeout)
        _tests_verdict(check, parse_js_console(out))
        if check["status"] == "no_tests" and check["exit_code"] == 0 and check.get("total") is None:
            # Exit 0 from `ng test` means the runner ran; counts just were not printed in a known format.
            check["status"] = "passed"
            check["note"] = "exit code 0; test counts could not be read from the console output"
        cov_files = _fresh(sorted(path.glob("coverage/**/coverage-summary.json")) + sorted(path.glob("coverage/**/lcov.info")), since)
        check["coverage"] = coverage_js(cov_files)
        check["runner"] = "karma" if karma else "other"
        result["test"] = check
    if "lint" in checks:
        override = cfg.get("lint_commands", {}).get("angular")
        check, out = _check("lint", list(override) if override else [npx, "ng", "lint"], path, timeout)
        if check["status"] == "failed" and re.search(r'Cannot find "lint" target|lint.*not.*configured', out, re.IGNORECASE):
            check = {"check": "lint", "status": "not_configured", "hint": "Run `ng add angular-eslint` or set lint_commands.angular."}
        result["lint"] = check
    return result


_RUNNERS = {"dotnet": run_dotnet, "maven": run_maven, "gradle": run_gradle, "angular": run_angular}


# --------------------------------------------------------------------------- aggregation
def project_status(res: dict[str, Any]) -> str:
    states = [c["status"] for k, c in res.items() if k != "lint" and isinstance(c, dict)]
    lint = res.get("lint", {}).get("status")
    if any(s in ("failed", "timeout", "error") for s in states) or lint in ("failed", "timeout", "error"):
        return "failed"
    if "tool_missing" in states or lint == "tool_missing":
        return "tool_missing"
    if "no_tests" in states:
        return "no_tests"
    return "passed" if states else "not_run"


def summarize(projects: list[dict[str, Any]]) -> dict[str, Any]:
    total = passed = failed = skipped = 0
    coverage: dict[str, float] = {}
    lint_failed = 0
    bad: list[dict[str, str]] = []
    for p in projects:
        t = p.get("test") or {}
        if t.get("total") is not None:
            total += t["total"]; passed += t["passed"]; failed += t["failed"]; skipped += t["skipped"]
        if t.get("coverage") is not None:
            coverage[f"{p['stack']}:{p['path']}"] = t["coverage"]
        if (p.get("lint") or {}).get("status") in ("failed", "timeout", "error"):
            lint_failed += 1
        if p["status"] != "passed":
            bad.append({"stack": p["stack"], "path": p["path"], "status": p["status"]})
    return {
        "projects": len(projects), "tests_total": total, "passed": passed, "failed": failed, "skipped": skipped,
        "coverage_by_project": coverage,
        "coverage_min": min(coverage.values()) if coverage else None,
        "lint_failed": lint_failed,
        "projects_not_passed": bad,
        "all_passed": bool(projects) and not bad,
    }


class BuildTestStep(StepBase):
    """Build, test and optionally lint every detected project with one output contract."""

    type_key = "build-test"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"build-test step {config.get('id', '?')!r}"
        checks = config.get("checks", ["build", "test"])
        if not isinstance(checks, list) or not checks or not all(c in _CHECKS for c in checks):
            errors.append(f"{label}: 'checks' must be a non-empty list from {list(_CHECKS)}.")
        only = config.get("only", [])
        if not isinstance(only, list) or not all(o in _SUPPORTED for o in only):
            errors.append(f"{label}: 'only' must be a list from {list(_SUPPORTED)}.")
        timeout = config.get("timeout", _DEFAULT_TIMEOUT)
        if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
            errors.append(f"{label}: 'timeout' must be a positive integer (seconds).")
        for key in ("fail_on_failure", "install"):
            if not isinstance(config.get(key, True), bool):
                errors.append(f"{label}: '{key}' must be true or false.")
        lint = config.get("lint_commands", {})
        if not isinstance(lint, dict) or not all(
            k in _SUPPORTED and isinstance(v, list) and v and all(isinstance(a, str) for a in v) for k, v in lint.items()
        ):
            errors.append(f"{label}: 'lint_commands' must map a stack to a command list, e.g. maven: [mvn, -B, checkstyle:check].")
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
            checks = list(config.get("checks", ["build", "test"]))
            only = list(config.get("only", []))
            timeout = config.get("timeout", _DEFAULT_TIMEOUT)

            given = _render(config.get("projects"), context)
            detected = given if isinstance(given, list) else detect_projects(root, list(config.get("exclude", [])))
            todo = [p for p in detected if isinstance(p, dict) and p.get("stack") in _SUPPORTED and (not only or p["stack"] in only)]
            skipped = [p for p in detected if isinstance(p, dict) and p.get("stack") not in _SUPPORTED]

            projects: list[dict[str, Any]] = []
            for proj in todo:
                path = (root / proj["path"]).resolve()
                res = _RUNNERS[proj["stack"]](path, proj.get("marker", ""), checks, timeout, config)
                entry: dict[str, Any] = {"stack": proj["stack"], "path": proj["path"], **res}
                entry["status"] = project_status(res)
                tc = res.get("test") or {}
                entry.update({k: tc.get(k) for k in ("total", "passed", "failed", "skipped", "coverage")})
                projects.append(entry)

            summary = summarize(projects)
            output = {"root": str(root), "checks": checks, "projects": projects, "summary": summary,
                      "unsupported": skipped}
            if not projects:
                return StepResult(
                    status=StepStatus.FAILED, output=output,
                    error=f"build-test step {step_id!r}: no supported project found under {root}; nothing was tested.",
                )
            if config.get("fail_on_failure", True) and not summary["all_passed"]:
                names = ", ".join(f"{b['stack']}:{b['path']}={b['status']}" for b in summary["projects_not_passed"])
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"build-test step {step_id!r}: not passed: {names}")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"build-test step {step_id!r} failed: {exc}")
