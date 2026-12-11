"""Install only what a chosen workflow is missing, after explicit confirmation, then verify.

Flow: resolve -> show the plan -> (confirmation) -> for each missing item in dependency order:
re-check it, install it, verify it -> resolve again. Nothing is installed that was not confirmed.
Failures never continue silently: the caller decides retry, skip or stop.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

from .detect import Env, detect, refresh_path
from .providers import PROVIDERS, Ctx, Outcome, Runner, persist_user_path
from .registry import Registry
from .resolver import resolve

Emit = Callable[[dict[str, Any]], None]


class Installer:
    def __init__(self, reg: Registry, env: Env, project: Path | str, secrets: dict[str, str] | None = None,
                 runner: Runner | None = None, fetch: Callable[[str], bytes] | None = None, tools_home: Path | None = None,
                 laya_home: Path | None = None) -> None:
        self.reg, self.env, self.project = reg, env, Path(project).resolve()
        self.secrets = dict(secrets or {})
        self.runner = runner or Runner(env, lambda: list(self.secrets.values()))
        kw: dict[str, Any] = {}
        if fetch:
            kw["fetch"] = fetch
        if tools_home:
            kw["tools_home"] = tools_home
        if laya_home:
            kw["laya_home"] = laya_home
        self.ctx = Ctx(reg.repo_root, env, reg, self.runner, self.project, self.secrets, **kw)

    # ------------------------------------------------------------------ plan
    def plan(self, workflow_id: str) -> dict[str, Any]:
        plan = resolve(self.reg, workflow_id, self.project, self.env)
        by_id = {i["id"]: i for i in plan["items"]}
        steps = []
        for iid in plan["to_install"]:
            item = by_id[iid]
            provider = PROVIDERS.get(item.get("provider") or "")
            steps.append(provider.plan(item, self.ctx) if provider else {"item": iid, "title": item["title"], "commands": [], "admin": "false", "size_mb": 0,
                                                                      "notes": [], "blocker": f"No installer is defined for {iid}."})
        plan["steps"] = steps
        plan["blockers"] = [s["blocker"] for s in steps if s.get("blocker")]
        # secrets an INSTALL needs (the signing passphrase), as opposed to secrets a RUN needs
        plan["install_secrets"] = sorted({s for iid in plan["to_install"] for s in (self.reg.tools.get(iid) or {}).get("secret_inputs", []) if not self.secrets.get(s)})
        return plan

    def _unmet_need(self, item: dict[str, Any], by_id: dict[str, Any], installed: list[str], skipped: dict[str, str], failed: dict[str, Any] | None) -> str | None:
        """The first dependency of this item that is not available RIGHT NOW (tools are re-detected, so one installed a moment ago counts)."""
        for n in item.get("needs") or []:
            tool = self.reg.tools.get(n)
            if tool is not None:
                if detect(tool, self.env).status != "present":
                    return n
            elif n in skipped or (failed and failed["item"] == n) or ((by_id.get(n) or {}).get("status") != "present" and n not in installed):
                return n
        return None

    # ------------------------------------------------------------------ run
    def run(self, workflow_id: str, confirmed: list[str] | None, emit: Emit | None = None,
            allow_machine_scope: list[str] | None = None, persist_path: list[str] | None = None,
            on_failure: Callable[[str, Outcome], str] | None = None) -> dict[str, Any]:
        """Install the confirmed, missing items. on_failure(item_id, outcome) returns 'retry', 'skip' or 'stop' (default 'stop')."""
        emit = emit or (lambda e: None)
        self.ctx.allow_machine_scope |= set(allow_machine_scope or [])
        self.ctx.persist_path |= set(persist_path or [])
        refresh_path(self.env)
        plan = resolve(self.reg, workflow_id, self.project, self.env)
        by_id = {i["id"]: i for i in plan["items"]}
        allowed = set(confirmed) if confirmed is not None else set()
        installed: list[str] = []
        skipped: dict[str, str] = {}
        failed: dict[str, Any] | None = None
        followups: list[dict[str, Any]] = []
        stopped = False

        for iid in plan["to_install"]:
            item = by_id[iid]
            if stopped:
                skipped[iid] = "an earlier step did not finish"
                continue
            if iid not in allowed:
                skipped[iid] = "not confirmed"
                emit({"type": "item_skipped", "item": iid, "message": "Not confirmed, so nothing was done."})
                continue
            unmet = self._unmet_need(item, by_id, installed, skipped, failed)
            if unmet:
                title = (by_id.get(unmet) or {}).get("title", unmet)
                skipped[iid] = f"needs {unmet}"
                emit({"type": "item_skipped", "item": iid, "message": f"Skipped: it needs {title}, which is not available yet."})
                continue
            # just-in-time check: another step may already have provided it (shared dependencies are never reinstalled)
            t = self.reg.tools.get(iid)
            if t is not None and detect(t, self.env).status == "present":
                emit({"type": "item_skipped", "item": iid, "message": "Already installed."})
                continue
            provider = PROVIDERS.get(item.get("provider") or "")
            if provider is None:
                failed = {"item": iid, "message": f"No installer is defined for {iid}."}
                emit({"type": "item_failed", **failed})
                stopped = True
                continue
            attempt = 0
            while True:
                attempt += 1
                emit({"type": "item_started", "item": iid, "title": item["title"], "message": f"Installing {item['title']}..."})
                try:
                    outcome = provider.run(item, self.ctx, emit)
                except Exception as exc:  # noqa: BLE001
                    outcome = Outcome(False, f"{type(exc).__name__}: {str(exc)[:200]}")
                if outcome.ok:
                    installed.append(iid)
                    emit({"type": "item_done", "item": iid, "message": outcome.message})
                    if outcome.followup:
                        followups.append({"item": iid, **outcome.followup})
                    break
                emit({"type": "item_failed", "item": iid, "message": outcome.message, "needs": outcome.needs})
                choice = on_failure(iid, outcome) if on_failure else "stop"
                if choice == "retry" and attempt < 3:
                    continue
                if choice == "skip":
                    skipped[iid] = outcome.message
                else:
                    failed = {"item": iid, "message": outcome.message, "needs": outcome.needs}
                    stopped = True
                break

        refresh_path(self.env)
        after = resolve(self.reg, workflow_id, self.project, self.env)
        result = {"ok": failed is None and not [i for i in skipped if skipped[i] != "not confirmed"] and not after["to_install"] and not after["manual"],
                  "installed": installed, "skipped": skipped, "failed": failed, "followups": followups,
                  "ready": after["ready"], "remaining": {"to_install": after["to_install"], "manual": after["manual"], "needs_input": after["needs_input"]}}
        emit({"type": "summary", **{k: result[k] for k in ("ok", "ready")}, "message": "All requirements are in place." if after["ready"] else "Some requirements are still missing."})
        return result


# ---------------------------------------------------------------------- command line
def cli_install(reg: Registry, env: Env, args: Any) -> int:
    import json
    inst = Installer(reg, env, Path(args.project).resolve())
    plan = inst.plan(args.workflow)
    if args.json and args.dry_run:
        print(json.dumps(plan, indent=2))
        return 0
    print(f"Workflow: {args.workflow}\nProject:  {plan['project']}\n")
    if not plan["to_install"] and not plan["manual"] and not plan["needs_input"]:
        print("Nothing to install: every requirement is already in place.")
        return 0
    for s in plan["steps"]:
        print(f"  Install {s['title']}" + (f"  (~{s['size_mb']} MB)" if s["size_mb"] else "") + (f"  [may ask for administrator rights]" if s["admin"] in ("true", "unknown") else ""))
        for c in s["commands"]:
            print(f"      $ {c}")
        for n in s["notes"]:
            print(f"      - {n}")
        if s.get("blocker"):
            print(f"      ! BLOCKED: {s['blocker']}")
    for m in plan["manual"]:
        item = next(i for i in plan["items"] if i["id"] == m)
        print(f"  You must do yourself: {item['title']}: {item.get('instructions') or ''}")
    if plan["needs_input"]:
        print(f"  Needs a secret from you at run time: {', '.join(plan['needs_input'])}")
    if args.dry_run:
        print("\nDry run: nothing was installed.")
        return 0
    if plan["blockers"]:
        print("\nResolve the blockers above first.")
        return 1
    if not plan["to_install"]:
        return 1
    if not args.yes:
        if not sys.stdin.isatty():
            print("\nNot confirmed (no --yes and no terminal). Nothing was installed.")
            return 1
        if input("\nInstall the items above? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing was installed.")
            return 1
    result = inst.run(args.workflow, plan["to_install"], emit=lambda e: print(("  " + e.get("message", "")) if e["type"] in ("output",) else f"[{e['type']}] {e.get('item', '')} {e.get('message', '')}".rstrip()))
    print("\n" + ("Ready." if result["ready"] else "Not ready yet: " + json.dumps(result["remaining"])))
    return 0 if result["ready"] else 1
