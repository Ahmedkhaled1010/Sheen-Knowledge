"""Dependency resolver: workflow -> steps -> tools, de-duplicated, ordered, with detection status.

A requirement is one of:
  tool/package/data/service/secret/manual   an entry of registry/tools.yml
  component                                  a Spec Kit piece in the TARGET project: the project itself, a step, a workflow
Shared requirements appear once, with every reason listed.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import versions
from .detect import Detection, Env, detect
from .registry import Registry

_SKIP_DIRS = {".git", "node_modules", "bin", "obj", "target", "dist", ".gradle", ".idea", ".vs", "__pycache__", ".venv", "venv", ".angular", "coverage"}


# ---------------------------------------------------------------------- project inspection
def toolchains_for_project(project: Path, max_depth: int = 4) -> tuple[list[str], list[dict[str, str]]]:
    """Tool ids the project's stacks need, and the stacks found. Wrapper scripts (mvnw, gradlew) replace the global tool."""
    stacks: list[dict[str, str]] = []
    needed: list[str] = []

    def need(*ids: str) -> None:
        for i in ids:
            if i not in needed:
                needed.append(i)

    root = Path(project)
    if not root.is_dir():
        return needed, stacks
    covered: dict[str, list[str]] = {"dotnet": [], "maven": [], "gradle": [], "angular": []}
    for base, dirs, files in os.walk(root):
        rel = Path(base).relative_to(root).as_posix()
        depth = 0 if rel == "." else rel.count("/") + 1
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and depth < max_depth)
        names = set(files)

        def inside(stack: str) -> bool:
            return any(p == "." or rel == p or rel.startswith(p + "/") for p in covered[stack])

        if (any(f.lower().endswith((".sln", ".slnx")) for f in files) or any(f.lower().endswith((".csproj", ".fsproj", ".vbproj")) for f in files)) and not inside("dotnet"):
            covered["dotnet"].append(rel); stacks.append({"stack": "dotnet", "path": rel}); need("dotnet")
        if "pom.xml" in names and not inside("maven"):
            covered["maven"].append(rel); wrapper = bool(names & {"mvnw", "mvnw.cmd"})
            stacks.append({"stack": "maven", "path": rel, "wrapper": str(wrapper).lower()}); need("java")
            if not wrapper:
                need("maven")
        if names & {"build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"} and not inside("gradle"):
            covered["gradle"].append(rel); wrapper = bool(names & {"gradlew", "gradlew.bat"})
            stacks.append({"stack": "gradle", "path": rel, "wrapper": str(wrapper).lower()}); need("java")
            if not wrapper:
                need("gradle")
        if "angular.json" in names and "package.json" in names and not inside("angular"):
            covered["angular"].append(rel); stacks.append({"stack": "angular", "path": rel}); need("node", "npm")
            try:
                karma = "karma" in (Path(base) / "package.json").read_text(encoding="utf-8", errors="replace") or "karma.conf.js" in names
            except OSError:
                karma = False
            if karma:
                need("chrome")
    return needed, stacks


class ProjectState:
    """What Spec Kit has installed in the target project."""

    def __init__(self, project: Path) -> None:
        self.project = Path(project)

    @property
    def initialized(self) -> bool:
        return (self.project / ".specify").is_dir()

    def _registry(self, rel: str, key: str) -> dict[str, Any]:
        try:
            return (json.loads((self.project / rel).read_text(encoding="utf-8")).get(key) or {})
        except (OSError, ValueError):
            return {}

    def steps(self) -> dict[str, Any]:
        return self._registry(".specify/workflows/steps/step-registry.json", "steps")

    def workflows(self) -> dict[str, Any]:
        return self._registry(".specify/workflows/workflow-registry.json", "workflows")


# ---------------------------------------------------------------------- plan
@dataclass
class Item:
    id: str
    title: str
    kind: str
    status: str
    version: str | None = None
    detail: str = ""
    min_version: str | None = None
    why: list[str] = None  # type: ignore[assignment]
    needs: list[str] = None  # type: ignore[assignment]
    provider: str | None = None
    install: dict[str, Any] | None = None
    size_mb: int = 0
    admin: str = "false"
    optional: bool = False
    env_var: str | None = None
    instructions: str | None = None
    description: str = ""
    provided_by: str | None = None            # installed automatically by installing this other tool (npm comes with Node.js)

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items()}

    @property
    def satisfied(self) -> bool:
        return self.status == "present"


def _yaml_version(path: Path) -> str | None:
    try:
        import yaml
        d = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return None
    block = d.get("step") or d.get("workflow") or {}
    v = block.get("version")
    return str(v) if v is not None else None


def resolve(reg: Registry, workflow_id: str, project: Path | str, env: Env) -> dict[str, Any]:
    project = Path(project)
    wf = reg.workflow(workflow_id)
    state = ProjectState(project)
    types, called = reg.step_types(workflow_id)
    reasons: dict[str, list[str]] = {}
    order: list[str] = []

    direct: set[str] = set()                 # wanted by the workflow itself, not only as an install prerequisite

    def want(tid: str, why: str, via_needs: bool = False) -> None:
        reasons.setdefault(tid, [])
        if why not in reasons[tid]:
            reasons[tid].append(why)
        if tid not in order:
            order.append(tid)
        if not via_needs:
            direct.add(tid)

    want("specify", "running any workflow")
    stacks: list[dict[str, str]] = []
    for stype in sorted(types):
        for r in reg.steps.get(stype, []):
            if isinstance(r, dict) and r.get("dynamic") == "project-toolchains":
                ids, stacks = toolchains_for_project(project)
                for i in ids:
                    want(i, f"your project's stacks (used by step {stype})")
            elif isinstance(r, str):
                want(r, f"step {stype}")
    for r in (wf.meta.get("requires") or {}).get("extra", []) or []:
        want(r, "this workflow")

    def close(tid: str, seen: set[str]) -> None:
        for n in (reg.tools.get(tid) or {}).get("needs") or []:
            if n in seen:
                continue
            seen.add(n)
            want(n, f"{(reg.tools.get(tid) or {}).get('title', tid)}", via_needs=True)
            close(n, seen)
    for tid in list(order):
        close(tid, {tid})

    items: dict[str, Item] = {}
    for tid in order:
        t = reg.tools.get(tid)
        if t is None:
            items[tid] = Item(tid, tid, "tool", "missing", detail="not described in registry/tools.yml", why=reasons[tid], needs=[])
            continue
        det: Detection = detect(t, env)
        inst = t.get("install") or {}
        items[tid] = Item(tid, t.get("title", tid), t.get("kind", "tool"), det.status, det.version, det.detail, t.get("min_version"),
                          reasons[tid], list(t.get("needs") or []), inst.get("provider"), inst or None, int(t.get("size_mb") or 0),
                          str(t.get("admin", "false")).lower(), bool(t.get("optional")), (t.get("detect") or {}).get("env"),
                          inst.get("instructions"), t.get("description", ""), t.get("provided_by"))

    # A tool that is only an install prerequisite (winget is needed to install uv) does not block anything once everything that
    # needs it is already in place: it is shown, but not counted as missing.
    for tid in order:
        it = items[tid]
        if tid not in direct and it.status != "present" and not it.optional:
            dependents = [o for o in items.values() if tid in (o.needs or [])]
            if dependents and all(o.status == "present" or o.optional for o in dependents):      # a dependent that is itself not required counts as in place
                it.optional = True
                it.detail = ("only needed to install other tools, and nothing needs installing" + (f" ({it.detail})" if it.detail else ""))

    # Spec Kit components in the TARGET project
    items["speckit-project"] = Item("speckit-project", "Spec Kit project (.specify folder)", "component",
                                    "present" if state.initialized else "missing",
                                    detail=str(project) if state.initialized else "this folder is not a Spec Kit project yet",
                                    why=["running any workflow"], needs=["specify"], provider="speckit-project",
                                    install={"provider": "speckit-project", "project": str(project)})
    installed_steps, installed_wfs = state.steps(), state.workflows()
    comp_order = ["speckit-project"]
    for stype in sorted(types):
        src = reg.step_source(stype)
        have = installed_steps.get(stype)
        want_v = _yaml_version(src / "step.yml") if src else None
        status = "missing" if not have else ("present" if (not want_v or str(have.get("version")) == want_v) else "outdated")
        if not state.initialized:
            status = "missing"
        cid = f"step:{stype}"
        items[cid] = Item(cid, f"Workflow step '{stype}'", "component", status, str(have.get("version")) if have else None,
                          "" if status == "present" else (f"installed {have.get('version')}, repository has {want_v}" if have else "not installed in this project"),
                          None, [f"step {stype}"], ["speckit-project"], "speckit-component",
                          {"provider": "speckit-component", "type": "step", "id": stype, "source": str(src) if src else None, "project": str(project),
                           "action": "update" if status == "outdated" else "install"})
        comp_order.append(cid)
    for wid in sorted({workflow_id} | called):
        w = reg.workflow(wid)
        have = installed_wfs.get(wid)
        status = "missing" if not have else ("present" if (not w.version or str(have.get("version")) == str(w.version)) else "outdated")
        if not state.initialized:
            status = "missing"
        cid = f"workflow:{wid}"
        items[cid] = Item(cid, f"Workflow '{w.title}'", "component", status, str(have.get("version")) if have else None,
                          "" if status == "present" else (f"installed {have.get('version')}, repository has {w.version}" if have else "not installed in this project"),
                          None, ["the selected workflow" if wid == workflow_id else f"called by {workflow_id}"],
                          ["speckit-project"] + [f"step:{s}" for s in sorted(reg.step_types(wid)[0])], "speckit-component",
                          {"provider": "speckit-component", "type": "workflow", "id": wid, "source": str(w.path), "project": str(project),
                           "action": "update" if status == "outdated" else "install"})
        comp_order.append(cid)
    # topological order: tools (by need), then components
    final: list[str] = []
    def place(i: str, stack: tuple[str, ...] = ()) -> None:
        if i in final or i in stack or i not in items:
            return
        for n in items[i].needs or []:
            place(n, stack + (i,))
        final.append(i)
    for i in list(order) + comp_order:
        place(i)

    out = [items[i] for i in final]
    need_work = [i for i in out if i.status in ("missing", "outdated") and not i.optional and i.kind != "secret"]
    secrets = [i for i in out if i.kind == "secret" and i.status != "present"]
    installing = {i.id for i in need_work if i.provider not in (None, "manual")}
    # an item that arrives together with another one we are installing (npm with Node.js) is not left to the user
    manual = [i for i in need_work if i.provider in (None, "manual") and not (i.provided_by and i.provided_by in installing)]
    return {
        "workflow": workflow_id, "project": str(project), "stacks": stacks, "items": [i.as_dict() for i in out],
        "ready": not need_work and not secrets,
        "to_install": [i.id for i in need_work if i.provider not in (None, "manual")],
        "manual": [i.id for i in manual], "needs_input": [i.id for i in secrets],
        "missing_optional": [i.id for i in out if i.optional and i.status != "present"],
        "total_size_mb": sum(i.size_mb for i in need_work if i.provider not in (None, "manual")),
        "needs_admin": [i.id for i in need_work if i.admin in ("true", "unknown") and i.provider not in (None, "manual")],
    }
