"""Sheen doctor: one read-only report on whether this computer is ready for Sheen workflows.

Reuses the registry, detection and resolver; it adds no registry of its own. It never installs, updates, deletes or writes anything,
never asks for a secret and never prints a secret value: credentials are only reported as "set" or "not set" by variable name.

Groups: Spec Kit, Tools, Project, Credentials, Databases, Services.
A check has a status: pass | warn | fail | info (nothing to do, or optional) | unknown (could not be verified).
Overall: fail if any check fails, else warn if any check warns (or is unknown and relevant), else pass.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
from pathlib import Path
from typing import Any

import yaml

from . import versions
from .detect import CachingEnv, Env, detect
from .registry import Registry, RegistryError
from .resolver import ProjectState, resolve

SCHEMA = 1
BASELINE = ("uv", "specify")                       # Sheen cannot start without these
TOOL_KINDS = ("tool", "package", "manual")
GROUPS = ("Spec Kit", "Tools", "Project", "Credentials", "Databases", "Services")
MAX_READ = 1_000_000                               # never read more than this from any local file
ECOSYSTEMS = ("NuGet", "npm")                      # directory names used by the signed vulnerability store


def _utcnow() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _read_json(path: Path) -> Any:
    if path.stat().st_size > MAX_READ:
        raise ValueError("file too large")
    return json.loads(path.read_text(encoding="utf-8"))


def _read_yaml(path: Path) -> Any:
    if path.stat().st_size > MAX_READ:
        raise ValueError("file too large")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


class Report:
    def __init__(self, project: Path, workflow: str | None) -> None:
        self.project, self.workflow = project, workflow
        self.checks: list[dict[str, Any]] = []

    def add(self, group: str, cid: str, title: str, status: str, detail: str = "", remedy: list[str] | None = None,
            relevant: bool = True, missing: bool = False) -> None:
        self.checks.append({"id": cid, "group": group, "title": title, "status": status, "detail": detail,
                            "remedy": [r for r in (remedy or []) if r], "relevant": relevant, "missing": missing})

    # ---------------------------------------------------------------- results
    def overall(self) -> str:
        st = [(c["status"], c["relevant"]) for c in self.checks]
        if any(s == "fail" for s, _ in st):
            return "fail"
        if any(s == "warn" or (s == "unknown" and rel) for s, rel in st):
            return "warn"
        return "pass"

    def as_dict(self, generated_at: _dt.datetime) -> dict[str, Any]:
        counts = {k: sum(1 for c in self.checks if c["status"] == k) for k in ("pass", "warn", "fail", "info", "unknown")}
        remedies: list[str] = []
        for c in self.checks:
            if c["status"] in ("fail", "warn") or (c["status"] == "unknown" and c["relevant"]):
                for r in c["remedy"]:
                    if r not in remedies:
                        remedies.append(r)
        missing = [c["title"] for c in self.checks if c["status"] in ("fail", "warn") and c.get("missing")]
        return {"schema": SCHEMA, "generated_at": generated_at.strftime("%Y-%m-%dT%H:%M:%SZ"), "project": str(self.project),
                "workflow": self.workflow, "overall": self.overall(), "counts": counts,
                "checks": [{k: v for k, v in c.items() if k != "relevant"} for c in self.checks],
                "missing": missing, "remediation": remedies}


# ------------------------------------------------------------------------------------------- helpers
def install_hint(tool: dict[str, Any], tid: str, workflow: str | None) -> str:
    """The command a person would run to get this tool. Taken from the registry; the doctor runs nothing."""
    inst = tool.get("install") or {}
    prov = inst.get("provider")
    if prov == "winget" and inst.get("id"):
        return f"winget install --id {inst['id']} -e --scope user"
    if prov == "command" and inst.get("commands"):
        return " ".join(str(x) for x in inst["commands"][0])
    if prov == "manual":
        return str(inst.get("instructions") or "")
    if workflow:
        return f"scripts\\sheen.ps1 install --workflow {workflow}"
    return f"scripts\\sheen.ps1 install --workflow <workflow that needs {tid}>"


def _needed_by(reg: Registry, env: Any, project: Path) -> dict[str, list[str]]:
    """tool id -> workflows that need it. Uses the resolver, so the answer always matches what the UI would plan."""
    out: dict[str, list[str]] = {}
    for wid in reg.workflows:
        try:
            plan = resolve(reg, wid, project, env)
        except RegistryError:
            continue
        for item in plan["items"]:
            out.setdefault(item["id"], []).append(wid)
    return out


def _bundle_requirements(reg: Registry) -> dict[str, str]:
    out: dict[str, str] = {}
    for b in reg.bundles.values():
        try:
            doc = _read_yaml(b.path / "bundle.yml") or {}
        except (OSError, ValueError, yaml.YAMLError):
            continue
        req = str(((doc.get("requires") or {}).get("speckit_version")) or "")
        m = re.match(r"^>=\s*([0-9][0-9.]*)$", req.strip())
        if m:
            out[b.id] = m.group(1)
    return out


# --------------------------------------------------------------------------------------------- sections
def check_speckit(rep: Report, reg: Registry, env: Any) -> None:
    tool = reg.tools.get("specify", {})
    det = detect(tool, env)
    if det.status == "missing":
        rep.add("Spec Kit", "specify", "Spec Kit CLI (specify)", "fail", det.detail or "not found on PATH",
                [install_hint(tool, "specify", None)], missing=True)
        return
    if det.status == "outdated":
        rep.add("Spec Kit", "specify", f"Spec Kit CLI (specify) {det.version}", "fail", det.detail,
                ["uv tool upgrade specify-cli"])
    else:
        rep.add("Spec Kit", "specify", f"Spec Kit CLI (specify) {det.version}", "pass", "installed")
    needs = _bundle_requirements(reg)
    too_old = sorted(b for b, v in needs.items() if not versions.at_least(det.version, v))
    if not det.version:
        rep.add("Spec Kit", "speckit-compat", "Compatible with the Sheen bundles", "unknown", "the Spec Kit version could not be read")
    elif too_old:
        need = max((needs[b] for b in too_old), key=lambda v: versions.parse(v))
        rep.add("Spec Kit", "speckit-compat", "Compatible with the Sheen bundles", "fail",
                f"{', '.join(too_old)} need Spec Kit {need} or newer; found {det.version}", ["uv tool upgrade specify-cli"])
    elif needs:
        newest = max(needs.values(), key=lambda v: versions.parse(v))
        rep.add("Spec Kit", "speckit-compat", "Compatible with the Sheen bundles", "pass",
                f"found {det.version}; the {len(needs)} bundles need at least {newest}")


def check_tools(rep: Report, reg: Registry, env: Any, needed: dict[str, list[str]], plan: dict[str, Any] | None) -> None:
    required_for_wf = {i["id"] for i in (plan or {}).get("items", []) if not i.get("optional")}
    for tid, tool in reg.tools.items():
        if tool.get("kind") not in TOOL_KINDS or tid in ("specify", "winget", "claude-signin"):
            continue
        det = detect(tool, env)
        title = tool.get("title", tid)
        by = needed.get(tid, [])
        use = f"needed by {len(by)} workflow{'s' if len(by) != 1 else ''}: {', '.join(by[:4])}{' …' if len(by) > 4 else ''}" if by else "not needed by any workflow"
        if det.status == "present":
            rep.add("Tools", tid, f"{title}{' ' + det.version if det.version else ''}", "pass", "installed")
            continue
        required = tid in BASELINE or tid in required_for_wf
        status = "fail" if required else ("warn" if by else "info")
        what = "needs an update" if det.status == "outdated" else "not installed"
        rep.add("Tools", tid, title, status, f"{what}; {use}" + (f" ({det.detail})" if det.detail else ""),
                [install_hint(tool, tid, rep.workflow or (by[0] if by else None))], missing=True)
    claude = reg.tools.get("claude")
    if claude and detect(claude, env).status == "present":
        rep.add("Tools", "claude-signin", "Claude Code sign-in", "unknown", "installed, but whether you are signed in cannot be checked from here",
                ["claude   (sign in with your own account)"], relevant=False)


def check_project(rep: Report, project: Path, plan: dict[str, Any] | None) -> None:
    if not project.is_dir():
        rep.add("Project", "project", "Project folder", "fail", f"not found: {project}", ["cd <your project folder>   (or pass --project <folder>)"])
        return
    state = ProjectState(project)
    if not state.initialized:
        rep.add("Project", "project", "Spec Kit project (.specify folder)", "info" if not plan else "fail",
                "this folder is not a Spec Kit project yet; installing a workflow from the Sheen UI creates it",
                ["scripts\\sheen.ps1 install --workflow <id>"])
        return
    steps, workflows = state.steps(), state.workflows()
    ext_dir = project / ".specify" / "extensions"
    exts = sorted(p.name for p in ext_dir.iterdir() if p.is_dir() and not p.name.startswith(".")) if ext_dir.is_dir() else []
    rep.add("Project", "project", "Spec Kit project (.specify folder)", "pass",
            f"{len(steps)} custom step{'s' if len(steps) != 1 else ''}, {len(workflows)} workflow{'s' if len(workflows) != 1 else ''}, "
            f"extensions: {', '.join(exts) if exts else 'none'}")
    if plan:
        for item in plan["items"]:
            if item.get("kind") == "component" and item["status"] != "present":
                rep.add("Project", item["id"], item["title"], "fail" if not item.get("optional") else "warn", f"{item['status']}",
                        [f"scripts\\sheen.ps1 install --workflow {rep.workflow}"], missing=True)


def check_credentials(rep: Report, reg: Registry, env: Any, needed: dict[str, list[str]], plan: dict[str, Any] | None) -> None:
    """Names only. A value is never read into the report."""
    required_for_wf = {i["id"] for i in (plan or {}).get("items", []) if not i.get("optional")}
    by_var: dict[str, list[str]] = {}
    for tid, tool in reg.tools.items():
        var = (tool.get("detect") or {}).get("env")
        if tool.get("kind") == "secret" and var:
            by_var.setdefault(var, []).append(tid)
    for var, tids in sorted(by_var.items()):
        title = " / ".join(reg.tools[t].get("title", t) for t in tids)
        wfs = sorted({w for t in tids for w in needed.get(t, [])})
        if env.getenv(var):
            rep.add("Credentials", var, f"{var}", "pass", "set (the value is not shown)")
            continue
        required = any(t in required_for_wf for t in tids)
        use = f"; used by {len(wfs)} workflow{'s' if len(wfs) != 1 else ''}: {', '.join(wfs[:4])}{' …' if len(wfs) > 4 else ''}" if wfs else ""
        if required:
            rep.add("Credentials", var, f"{var}", "fail", f"required by {rep.workflow} and not set. {title}",
                    [f'$env:{var} = "<your token>"   (or type it into the Sheen UI when asked)'], missing=True)
        else:
            rep.add("Credentials", var, f"{var}", "info", f"optional, not set{use}. The UI asks for it when a workflow needs it")


def _parse_ts(value: Any) -> _dt.datetime | None:
    try:
        return _dt.datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
    except ValueError:
        return None


def check_databases(rep: Report, root: Path, project: Path, env: Any, now: _dt.datetime) -> None:
    """Vulnerability database freshness, from the store's own timestamps. Never claims 'fresh' without evidence."""
    pkg = root / "tools" / "security-review"
    if not pkg.is_dir():
        return
    relevant = rep.workflow == "security-review" or (project / ".specify" / "workflows" / "security-review").exists() \
        or "security-review" in ProjectState(project).workflows()
    title = "Vulnerability database (security-review)"
    warn_days, stale_days = 14, 30
    try:
        cfg = _read_json(pkg / "config" / "combined.json")
        warn_days = int((cfg.get("freshness") or {}).get("warn_days", warn_days))
        stale_days = int((cfg.get("freshness") or {}).get("stale_days", stale_days))
    except (OSError, ValueError, TypeError):
        pass
    store_cfg = Path(env.getenv("SR_STORE_CONFIG") or (pkg / "config" / "snapshot-store.json"))
    remedy = ["scripts\\setup.ps1   (creates your signing key and downloads the database; asks for a passphrase)"]
    if not store_cfg.is_file():
        rep.add("Databases", "vuln-db", title, "unknown", "no signed database is set up on this computer, so its age cannot be known; "
                "the security-review workflow reports NOT_ASSESSED until it is", remedy, relevant=relevant)
        return
    try:
        root_dir = Path(str(_read_json(store_cfg).get("root") or ""))
        if not str(root_dir) or not root_dir.is_absolute():
            root_dir = (store_cfg.parent / root_dir).resolve()
    except (OSError, ValueError, AttributeError):
        rep.add("Databases", "vuln-db", title, "unknown", "the database settings could not be read", remedy, relevant=relevant)
        return
    lines, worst, seen = [], "pass", 0
    for eco in ECOSYSTEMS:
        try:
            ts = _parse_ts(_read_json(root_dir / eco / "status.json").get("last_successful_update_at"))
        except (OSError, ValueError, AttributeError):
            ts = None
        if ts is None:
            lines.append(f"{eco}: no recorded update")
            worst = "unknown" if worst == "pass" else worst
            continue
        seen += 1
        age = (now - ts).total_seconds() / 86400
        label = "within" if age <= warn_days else ("past the warning age of" if age <= stale_days else "past the stale age of")
        lines.append(f"{eco}: last update {ts.strftime('%Y-%m-%d')} ({age:.0f} days ago, {label} {warn_days if age <= stale_days else stale_days} days)")
        if age > stale_days:
            worst = "fail" if relevant else "warn"
        elif age > warn_days and worst in ("pass", "unknown"):
            worst = "warn"
    note = "based on update timestamps only; signatures are verified when the security-review workflow runs"
    if seen == 0:
        rep.add("Databases", "vuln-db", title, "unknown", "freshness cannot be verified: " + "; ".join(lines), remedy, relevant=relevant)
    else:
        rep.add("Databases", "vuln-db", title, worst, "; ".join(lines) + ". " + note, remedy if worst != "pass" else [], relevant=relevant)


def laya_endpoint(root: Path, project: Path) -> tuple[str | None, str]:
    """(endpoint, adapter) from the decision step's config: the project's, else this repository's; local.yml overrides."""
    merged: dict[str, Any] = {}
    for base in (project, root):
        cfg = base / ".specify" / "decision" / "config.yml"
        if cfg.is_file():
            try:
                merged = dict((_read_yaml(cfg) or {}).get("backend") or {})
            except (OSError, ValueError, yaml.YAMLError, AttributeError):
                merged = {}
            local = base / ".specify" / "decision" / "local.yml"
            if local.is_file():
                try:
                    merged.update((_read_yaml(local) or {}).get("backend") or {})
                except (OSError, ValueError, yaml.YAMLError, AttributeError):
                    pass
            break
    return (str(merged["endpoint"]) if merged.get("endpoint") else None), str(merged.get("adapter") or "")


def _decision_used(reg: Registry) -> bool:
    return any(s.get("type") == "decision" for w in reg.workflows.values() for s in (w.data.get("steps") or []) if isinstance(s, dict))


def check_laya(rep: Report, reg: Registry, project: Path, env: Any) -> None:
    root = reg.repo_root
    used = _decision_used(reg)
    title = "Laya server (decision step)"
    endpoint, adapter = laya_endpoint(root, project)
    if not endpoint or adapter != "laya":
        rep.add("Services", "laya", title, "info", "not configured (no Laya endpoint in .specify/decision/config.yml)")
        return
    if not re.match(r"^https?://", endpoint):
        rep.add("Services", "laya", title, "warn", "the configured endpoint is not an http(s) address and was not contacted")
        return
    code = env.http_status(endpoint.rstrip("/") + "/health")
    remedy = ["scripts\\start-laya.ps1   (start it yourself in its own window; the doctor never starts it)"]
    if code is None:
        rep.add("Services", "laya", title, "warn" if used else "info",
                f"unavailable: nothing answers at {endpoint}. " + ("" if used else "No Sheen workflow uses the decision step, so this only matters if you add one"), remedy)
    elif 200 <= code < 300:
        rep.add("Services", "laya", title, "pass", f"healthy: {endpoint}/health answered {code}")
    else:
        rep.add("Services", "laya", title, "warn", f"{endpoint}/health answered {code}, so it is not confirmed healthy", remedy)


# ---------------------------------------------------------------------------------------------- entry
def build_report(reg: Registry, env: Env, project: Path, workflow: str | None = None, now: _dt.datetime | None = None) -> dict[str, Any]:
    now = now or _utcnow()
    project = Path(project).resolve()
    rep = Report(project, workflow)
    cenv = CachingEnv(env)
    plan = None
    if workflow:
        plan = resolve(reg, workflow, project, cenv)          # raises RegistryError for an unknown workflow
    needed = _needed_by(reg, cenv, project)
    check_speckit(rep, reg, cenv)
    check_tools(rep, reg, cenv, needed, plan)
    check_project(rep, project, plan)
    check_credentials(rep, reg, cenv, needed, plan)
    check_databases(rep, reg.repo_root, project, cenv, now)
    check_laya(rep, reg, project, cenv)
    return rep.as_dict(now)


def render_text(report: dict[str, Any]) -> str:
    icon = {"pass": "[ok]  ", "warn": "[WARN]", "fail": "[FAIL]", "info": "[info]", "unknown": "[?]   "}
    c = report["counts"]
    lines = [f"Sheen doctor    project: {report['project']}" + (f"    workflow: {report['workflow']}" if report["workflow"] else ""),
             f"Overall: {report['overall'].upper()}   ({c['pass']} passed, {c['warn']} warnings, {c['fail']} failed, {c['unknown']} unknown, {c['info']} info)", ""]
    for g in GROUPS:
        rows = [x for x in report["checks"] if x["group"] == g]
        if not rows:
            continue
        lines.append(g)
        for x in rows:
            lines.append(f"  {icon[x['status']]} {x['title']}" + (f" - {x['detail']}" if x["detail"] and x["detail"] != "installed" else ""))
        lines.append("")
    if report["missing"]:
        lines.append("Missing: " + ", ".join(report["missing"]))
    if report["remediation"]:
        lines.append("Recommended next steps (nothing was changed):")
        lines += [f"  {i}. {r}" for i, r in enumerate(report["remediation"], 1)]
    else:
        lines.append("Nothing to fix.")
    return "\n".join(lines)
