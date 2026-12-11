"""Registry loader: tools, steps, workflows (with their x-sheen metadata) and bundles.

Everything is read from files in the repository, so adding a workflow or a tool never needs a change here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class RegistryError(RuntimeError):
    """The registry files are inconsistent. The message says what to fix."""


@dataclass
class Workflow:
    id: str
    name: str
    version: str
    description: str
    path: Path
    data: dict[str, Any]
    meta: dict[str, Any]                       # the x-sheen block ({} if the workflow has none)
    inputs: dict[str, dict[str, Any]]
    bundles: list[str] = field(default_factory=list)

    @property
    def title(self) -> str:
        return str(self.meta.get("title") or self.name or self.id)

    @property
    def category(self) -> str:
        return str(self.meta.get("category") or "General")


@dataclass
class Bundle:
    id: str
    name: str
    version: str
    description: str
    role: str
    workflows: list[str]
    includes: list[str]
    path: Path


def _load_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise RegistryError(f"cannot read {path}: {exc}") from None


def _first_paragraph(readme: Path) -> str:
    try:
        text = readme.read_text(encoding="utf-8")
    except OSError:
        return ""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip() and not p.strip().startswith("#")]
    return " ".join(paras[0].split()) if paras else ""


class Registry:
    def __init__(self, repo_root: Path, tools: dict[str, dict[str, Any]], steps: dict[str, list[Any]],
                 builtin: set[str], workflows: dict[str, Workflow], bundles: dict[str, Bundle]) -> None:
        self.repo_root = repo_root
        self.tools = tools
        self.steps = steps
        self.builtin = builtin
        self.workflows = workflows
        self.bundles = bundles

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, repo_root: Path | str) -> "Registry":
        root = Path(repo_root).resolve()
        tools_file, steps_file = root / "registry" / "tools.yml", root / "registry" / "steps.yml"
        if not tools_file.is_file() or not steps_file.is_file():
            raise RegistryError(f"registry files not found under {root / 'registry'}")
        tools = (_load_yaml(tools_file) or {}).get("tools") or {}
        steps_doc = _load_yaml(steps_file) or {}
        steps = {k: list(v or []) for k, v in (steps_doc.get("steps") or {}).items()}
        builtin = set(steps_doc.get("builtin") or [])

        workflows: dict[str, Workflow] = {}
        for p in sorted((root / "workflows").glob("*/workflow.yml")):
            if p.stat().st_size == 0:
                continue                      # empty placeholder
            data = _load_yaml(p) or {}
            wf = data.get("workflow") or {}
            wid = wf.get("id")
            if not wid:
                continue
            inputs = data.get("inputs") or {}
            desc = str(wf.get("description") or "") or _first_paragraph(p.parent / "README.md")
            workflows[wid] = Workflow(wid, str(wf.get("name") or wid), str(wf.get("version") or ""), desc, p, data,
                                      data.get("x-sheen") or {}, inputs if isinstance(inputs, dict) else {})

        bundles: dict[str, Bundle] = {}
        for p in sorted((root / "bundles").glob("*/bundle.yml")):
            data = _load_yaml(p) or {}
            b = data.get("bundle") or {}
            if not b.get("id"):
                continue
            prov = data.get("provides") or {}
            bundles[b["id"]] = Bundle(b["id"], str(b.get("name") or b["id"]), str(b.get("version") or ""), str(b.get("description") or ""),
                                      str(b.get("role") or ""), [w["id"] for w in (prov.get("workflows") or []) if isinstance(w, dict) and "id" in w],
                                      [x["id"] for x in (prov.get("bundles") or []) if isinstance(x, dict) and "id" in x], p.parent)
        for b in bundles.values():
            for wid in b.workflows:
                if wid in workflows and b.id not in workflows[wid].bundles:
                    workflows[wid].bundles.append(b.id)
        return cls(root, tools, steps, builtin, workflows, bundles)

    # ------------------------------------------------------------------ queries
    def workflow(self, wid: str) -> Workflow:
        if wid not in self.workflows:
            raise RegistryError(f"unknown workflow {wid!r}")
        return self.workflows[wid]

    def step_types(self, wid: str, _seen: tuple[str, ...] = ()) -> tuple[set[str], set[str]]:
        """(custom step types used, workflows called), following workflow calls recursively."""
        types: set[str] = set()
        called: set[str] = set()
        for s in self.workflow(wid).data.get("steps") or []:
            if not isinstance(s, dict):
                continue
            t = s.get("type", "command")
            if t == "workflow":
                target = s.get("workflow")
                if isinstance(target, str) and target not in _seen and target in self.workflows:
                    called.add(target)
                    t2, c2 = self.step_types(target, _seen + (wid,))
                    types |= t2
                    called |= c2
            elif t not in self.builtin:
                types.add(t)
        return types, called

    def step_source(self, step_type: str) -> Path | None:
        p = self.repo_root / "steps" / step_type
        return p if (p / "step.yml").is_file() and (p / "step.yml").stat().st_size else None

    def check(self) -> list[str]:
        """Consistency problems, empty when the registry is sound."""
        issues: list[str] = []
        for tid, t in self.tools.items():
            for n in t.get("needs") or []:
                if n not in self.tools:
                    issues.append(f"tool {tid!r} needs unknown tool {n!r}")
            if "detect" not in t:
                issues.append(f"tool {tid!r} has no detect rule")
        for stype, reqs in self.steps.items():
            for r in reqs:
                if isinstance(r, str) and r not in self.tools:
                    issues.append(f"step {stype!r} requires unknown tool {r!r}")
        for wid in self.workflows:
            types, _ = self.step_types(wid)
            for t in sorted(types):
                if t not in self.steps:
                    issues.append(f"workflow {wid!r} uses step type {t!r} that is not listed in registry/steps.yml")
                elif self.step_source(t) is None:
                    issues.append(f"workflow {wid!r} uses step type {t!r} but steps/{t}/step.yml is missing or empty")
            for r in (self.workflows[wid].meta.get("requires") or {}).get("extra", []) or []:
                if r not in self.tools:
                    issues.append(f"workflow {wid!r} x-sheen.requires.extra names unknown tool {r!r}")
        # cycles in needs
        def visit(tid: str, stack: tuple[str, ...]) -> None:
            if tid in stack:
                issues.append("dependency cycle: " + " -> ".join(stack + (tid,)))
                return
            for n in (self.tools.get(tid) or {}).get("needs") or []:
                if n in self.tools:
                    visit(n, stack + (tid,))
        for tid in self.tools:
            visit(tid, ())
        return issues
