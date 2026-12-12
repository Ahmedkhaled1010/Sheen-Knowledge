"""Command line: python -m sheen_ui <command>

  list                          bundles and workflows
  check                         registry consistency (exit 1 if there are problems)
  doctor [--project PATH] [--workflow ID] [--json] [--tools]
                                read-only readiness report (Spec Kit, tools, project, credentials, databases, Laya);
                                --tools prints only the flat tool list
  plan  --workflow ID [--project PATH] [--json]
                                what that workflow needs, what is already there, what would be installed
  install --workflow ID [--project PATH] [--yes] [--dry-run]    (see sheen_ui.installer)
  feedback [--project PATH] [--json] [--last N]                  review the optional feedback saved from the UI
  serve [--project PATH] [--port N] [--no-open]                  the local web UI
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .detect import Env, detect, refresh_path
from .registry import Registry, RegistryError
from .resolver import resolve


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]          # tools/sheen-ui/sheen_ui/__main__.py -> repo root


def _plan_text(plan: dict) -> str:
    icon = {"present": "[ok]  ", "missing": "[MISS]", "outdated": "[OLD] ", "needs_input": "[ASK] "}
    lines = [f"Workflow: {plan['workflow']}", f"Project:  {plan['project']}"]
    if plan.get("stacks"):
        lines.append("Stacks:   " + ", ".join(f"{s['stack']}@{s['path']}" for s in plan["stacks"]))
    lines.append("")
    for i in plan["items"]:
        ver = f" {i['version']}" if i.get("version") else ""
        extra = f"  - {i['detail']}" if i.get("detail") and i["status"] != "present" else ""
        opt = " (optional)" if i.get("optional") else ""
        lines.append(f"  {icon.get(i['status'], '[?]   ')} {i['title']}{ver}{opt}{extra}")
    lines.append("")
    if plan["ready"]:
        lines.append("Ready: nothing to install.")
    else:
        if plan["to_install"]:
            lines.append(f"Would install: {', '.join(plan['to_install'])} (about {plan['total_size_mb']} MB)")
        if plan["needs_admin"]:
            lines.append(f"May ask for administrator rights: {', '.join(plan['needs_admin'])}")
        if plan["manual"]:
            lines.append(f"You must do yourself: {', '.join(plan['manual'])}")
        if plan["needs_input"]:
            lines.append(f"Needs a secret from you: {', '.join(plan['needs_input'])}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sheen_ui", description="Sheen UI and on-demand dependency installer")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("check")
    d = sub.add_parser("doctor"); d.add_argument("--json", action="store_true"); d.add_argument("--tools", action="store_true")
    d.add_argument("--project", default="."); d.add_argument("--workflow")
    p = sub.add_parser("plan"); p.add_argument("--workflow", required=True); p.add_argument("--project", default="."); p.add_argument("--json", action="store_true")
    i = sub.add_parser("install"); i.add_argument("--workflow", required=True); i.add_argument("--project", default=".")
    i.add_argument("--yes", action="store_true"); i.add_argument("--dry-run", action="store_true"); i.add_argument("--json", action="store_true")
    f = sub.add_parser("feedback"); f.add_argument("--project", default="."); f.add_argument("--json", action="store_true"); f.add_argument("--last", type=int, default=10)
    s = sub.add_parser("serve"); s.add_argument("--project", default="."); s.add_argument("--port", type=int, default=0); s.add_argument("--no-open", action="store_true")
    a = ap.parse_args(argv)

    root = repo_root()
    try:
        reg = Registry.load(root)
    except RegistryError as exc:
        print(f"Registry problem: {exc}", file=sys.stderr)
        return 2
    env = Env(root)
    refresh_path(env)                       # see tools installed after this terminal was opened

    if a.cmd == "list":
        for b in reg.bundles.values():
            print(f"{b.name} {b.version}: {b.description}")
            for wid in b.workflows:
                if wid in reg.workflows:
                    print(f"  - {wid}: {reg.workflows[wid].title}")
        return 0
    if a.cmd == "check":
        issues = reg.check()
        print("\n".join(issues) if issues else "Registry is consistent.")
        return 1 if issues else 0
    if a.cmd == "doctor":
        if a.tools:
            rows = []
            for tid, t in reg.tools.items():
                det = detect(t, env)
                rows.append({"id": tid, "title": t.get("title", tid), "status": det.status, "version": det.version, "detail": det.detail})
            if a.json:
                print(json.dumps(rows, indent=2))
            else:
                for r in rows:
                    print(f"  {r['status']:11} {r['title']}" + (f" {r['version']}" if r["version"] else "") + (f"  - {r['detail']}" if r["detail"] and r["status"] != "present" else ""))
            return 0
        from .doctor import build_report, render_text
        try:
            report = build_report(reg, env, Path(a.project), a.workflow)
        except RegistryError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(report, indent=2) if a.json else render_text(report))
        return 1 if report["overall"] == "fail" else 0
    if a.cmd == "feedback":
        from . import feedback
        entries = feedback.read_all(Path(a.project).resolve())
        print(json.dumps({"summary": feedback.summarize(entries), "entries": entries[-max(a.last, 0):] if a.last else []}, indent=2, ensure_ascii=False)
              if a.json else feedback.render_text(Path(a.project).resolve(), entries, a.last))
        return 0
    if a.cmd == "plan":
        try:
            plan = resolve(reg, a.workflow, Path(a.project).resolve(), env)
        except RegistryError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(plan, indent=2) if a.json else _plan_text(plan))
        return 0 if plan["ready"] else 1
    if a.cmd == "install":
        from .installer import cli_install
        return cli_install(reg, env, a)
    if a.cmd == "serve":
        from .server import serve
        return serve(reg, env, Path(a.project).resolve(), a.port, not a.no_open)
    return 2


if __name__ == "__main__":
    sys.exit(main())
