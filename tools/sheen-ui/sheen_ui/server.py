"""The local web UI server.

Security model (the page is just a front end for things that install software and run workflows, so it is locked down):
* listens on 127.0.0.1 only, on a random port;
* every /api call needs the per-session token (given to the browser in the URL fragment, which is never sent over the network);
* the Host and Origin headers must be this server, which stops other web pages (and DNS rebinding) from driving it;
* no CORS headers; POST bodies must be JSON; bodies are size-limited;
* secrets are accepted, kept in memory only, never returned by any endpoint, never written to disk, and redacted from output;
* nothing is installed without the confirmation list the browser sends, which the user ticked item by item;
* it stops itself after a period of inactivity.
"""

from __future__ import annotations

import fnmatch
import hmac
import json
import os
import re
import secrets as _secrets
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import feedback
from .detect import CachingEnv, Env
from .installer import Installer
from .registry import Registry, RegistryError
from .resolver import resolve
from .workflow_runner import RunError, RunManager

STATIC = Path(__file__).parent / "static"
MAX_BODY = 1_000_000
MAX_VALUE = 50_000
IDLE_SECONDS = 30 * 60
_SKIP_DIRS = {".git", ".specify", "node_modules", "bin", "obj", "__pycache__", ".venv", "dist"}
_CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}


class ApiError(Exception):
    """Safe to show to the browser."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


class Job:
    """An install job: events appended by a worker thread, polled by the browser."""

    def __init__(self, workflow_id: str) -> None:
        self.workflow_id = workflow_id
        self.events: list[dict[str, Any]] = []
        self.status = "running"                       # running | done | failed
        self.result: dict[str, Any] | None = None
        self.lock = threading.Lock()
        self.decision = threading.Event()
        self.answer: str | None = None

    def emit(self, e: dict[str, Any]) -> None:
        with self.lock:
            self.events.append(e)

    def since(self, n: int) -> list[dict[str, Any]]:
        with self.lock:
            return list(self.events[n:])


class App:
    """All state and logic of the UI, independent of HTTP so it can be tested directly."""

    def __init__(self, reg: Registry, env: Env, project: Path) -> None:
        self.reg, self.env, self.project = reg, env, Path(project).resolve()
        self.secrets: dict[str, str] = {}              # env var name or tool id -> value (memory only)
        self.runs = RunManager(reg, env)
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()
        self.feedback_given: set[str] = set()          # run keys already answered (one answer per run)
        self.busy = 0                                  # running installs/workflows (keeps the idle timer from stopping the server)

    # ------------------------------------------------------------------ catalog
    def _bundle_workflows(self, bid: str, seen: tuple[str, ...] = ()) -> list[str]:
        b = self.reg.bundles.get(bid)
        if not b or bid in seen:
            return []
        out = [w for w in b.workflows if w in self.reg.workflows]
        for inc in b.includes:
            out += [w for w in self._bundle_workflows(inc, seen + (bid,)) if w not in out]
        return out

    def _workflow_summary(self, w: Any) -> dict[str, Any]:
        m = w.meta
        return {"id": w.id, "title": w.title, "version": w.version, "category": w.category, "summary": str(m.get("summary") or w.description),
                "solves": str(m.get("solves") or ""), "benefits": [str(x) for x in (m.get("benefits") or [])], "bundles": w.bundles,
                "inputs": len(w.inputs), "documented": bool(m)}

    def state(self) -> dict[str, Any]:
        bundles = []
        for b in self.reg.bundles.values():
            wids = self._bundle_workflows(b.id)
            bundles.append({"id": b.id, "name": b.name, "version": b.version, "description": b.description, "role": b.role,
                            "workflows": wids, "includes": b.includes})
        cats: dict[str, int] = {}
        for w in self.reg.workflows.values():
            cats[w.category] = cats.get(w.category, 0) + 1
        stats = {"bundles": len(bundles), "workflows": len(self.reg.workflows), "steps": len(self.reg.steps), "tools": len(self.reg.tools),
                 "categories": [{"name": k, "count": v} for k, v in sorted(cats.items())]}
        return {"project": str(self.project), "bundles": bundles, "workflows": [self._workflow_summary(w) for w in self.reg.workflows.values()],
                "secrets": sorted(self.secrets), "stats": stats}

    def bundle_needs(self, bid: str) -> dict[str, Any]:
        """The dependencies of a whole bundle, shared ones listed once, with what is already installed."""
        if bid not in self.reg.bundles:
            raise ApiError(404, "unknown bundle")
        seen: dict[str, dict[str, Any]] = {}
        env = CachingEnv(self.env)
        for wid in self._bundle_workflows(bid):
            for i in resolve(self.reg, wid, self.project, env)["items"]:       # type: ignore[arg-type]
                if i["kind"] == "component":
                    continue
                e = seen.setdefault(i["id"], {"id": i["id"], "title": i["title"], "kind": i["kind"], "status": i["status"], "version": i.get("version"),
                                              "optional": i.get("optional"), "workflows": []})
                e["workflows"].append(wid)
        return {"bundle": bid, "dependencies": list(seen.values())}

    # ------------------------------------------------------------------ inputs
    def _ui(self, spec: dict[str, Any]) -> dict[str, Any]:
        ui = spec.get("ui") or {}
        widget = ui.get("widget")
        if not widget:
            widget = "dropdown" if spec.get("enum") else "checkbox" if spec.get("type") == "boolean" else "number" if spec.get("type") == "number" else "text"
        return {"widget": widget, "label": ui.get("label"), "help": ui.get("help") or spec.get("description") or spec.get("prompt") or "", "placeholder": ui.get("placeholder") or "",
                "detect": ui.get("detect"), "must_exist": ui.get("must_exist", True), "glob": ui.get("glob")}

    def workflow_detail(self, wid: str) -> dict[str, Any]:
        w = self._workflow(wid)
        inputs = []
        for name, spec in w.inputs.items():
            spec = spec if isinstance(spec, dict) else {}
            inputs.append({"name": name, "type": spec.get("type", "string"), "required": bool(spec.get("required")), "default": spec.get("default"),
                           "enum": spec.get("enum"), "ui": self._ui(spec),
                           "internal": name in {g_in for g_in in self._verdict_inputs(wid)}})
        return {**self._workflow_summary(w), "description": w.description, "inputs": inputs, "gates": self.runs.workflow_gates(wid),
                "run_secrets": self._run_secret_names(wid)}

    def _verdict_inputs(self, wid: str) -> list[str]:
        out = []
        for s in self._workflow(wid).data.get("steps") or []:
            if isinstance(s, dict) and s.get("type") == "gate" and s.get("verdict_input"):
                out.append(s["verdict_input"])
        return out

    def validate(self, wid: str, values: dict[str, Any]) -> dict[str, str]:
        """{input: message} for every problem; empty when the values can be used."""
        w = self._workflow(wid)
        errors: dict[str, str] = {}
        for name, v in values.items():
            if name not in w.inputs:
                errors[name] = "this workflow has no such input"
        verdicts = set(self._verdict_inputs(wid))
        for name, spec in w.inputs.items():
            spec = spec if isinstance(spec, dict) else {}
            if name in verdicts:
                continue                                  # answered at the approval step, not up front
            raw = values.get(name)
            text = "" if raw is None else str(raw)
            typ = spec.get("type", "string")
            if typ == "boolean":
                if text.lower() not in ("", "true", "false"):
                    errors[name] = "must be yes or no"
                continue
            if not text.strip():
                if spec.get("required") and spec.get("default") in (None, ""):
                    errors[name] = "this is required"
                continue
            if len(text) > MAX_VALUE or "\x00" in text:
                errors[name] = "this value is not allowed"
            elif typ == "number":
                try:
                    float(text)
                except ValueError:
                    errors[name] = "must be a number"
            elif spec.get("enum") and text not in [str(x) for x in spec["enum"]]:
                errors[name] = "choose one of: " + ", ".join(str(x) for x in spec["enum"])
            elif (self._ui(spec)["widget"] in ("file", "folder")) and self._ui(spec)["must_exist"]:
                p = self._inside_project(text)
                if p is None:
                    errors[name] = "must be inside the project folder"
                elif self._ui(spec)["widget"] == "file" and not p.is_file():
                    errors[name] = "that file does not exist"
                elif self._ui(spec)["widget"] == "folder" and not p.is_dir():
                    errors[name] = "that folder does not exist"
        return errors

    def _inside_project(self, text: str) -> Path | None:
        try:
            p = Path(text)
            p = (p if p.is_absolute() else self.project / p).resolve()
            p.relative_to(self.project)
            return p
        except (ValueError, OSError):
            return None

    def autodetect(self, wid: str) -> dict[str, Any]:
        """Defaults that can be found without asking (the person can still change them)."""
        w = self._workflow(wid)
        found: dict[str, str] = {}
        for name, spec in w.inputs.items():
            hint = self._ui(spec if isinstance(spec, dict) else {})["detect"]
            if not hint:
                continue
            value = self._detect_one(str(hint))
            if value:
                found[name] = value
        return {"values": found}

    def _detect_one(self, hint: str) -> str:
        if hint == "project-name":
            return self.project.name
        if hint == "project-path":
            return str(self.project)
        if hint == "git-branch":
            rc, out, _ = self.env.run(["git", "-C", str(self.project), "rev-parse", "--abbrev-ref", "HEAD"], timeout=10)
            return out.strip() if rc == 0 else ""
        if hint.startswith("latest-file:"):
            files = self.files(hint.split(":", 1)[1])
            return files[0] if files else ""
        return ""

    def files(self, pattern: str | None) -> list[str]:
        """Project-relative files matching a glob (e.g. specs/*/spec.md), newest first. Never leaves the project."""
        pat = (pattern or "*").replace("\\", "/")
        if pat.startswith("/") or ".." in pat.split("/") or ":" in pat:
            return []
        hits: list[tuple[float, str]] = []
        for root, dirs, names in os.walk(self.project):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            for n in names:
                rel = os.path.relpath(os.path.join(root, n), self.project).replace("\\", "/")
                if fnmatch.fnmatch(rel, pat) or (("/" not in pat) and fnmatch.fnmatch(n, pat)):
                    try:
                        hits.append((os.path.getmtime(os.path.join(root, n)), rel))
                    except OSError:
                        pass
            if len(hits) > 5000:
                break
        return [r for _, r in sorted(hits, reverse=True)[:200]]

    # ------------------------------------------------------------------ secrets
    def _secret_tools(self) -> dict[str, str]:
        """env var name -> tool id, for secrets a run needs."""
        return {(t.get("detect") or {}).get("env"): tid for tid, t in self.reg.tools.items() if t.get("kind") == "secret" and (t.get("detect") or {}).get("env")}

    def _install_secret_names(self) -> set[str]:
        return {s for t in self.reg.tools.values() for s in t.get("secret_inputs") or []}

    def set_secret(self, name: str, value: str) -> None:
        if name not in self._secret_tools() and name not in self._install_secret_names():
            raise ApiError(400, "unknown secret")
        if not value or len(value) > 4096 or "\x00" in value:
            raise ApiError(400, "that value is not allowed")
        self.secrets[name] = value

    def clear_secrets(self) -> None:
        self.secrets.clear()

    def _run_secret_names(self, wid: str) -> list[dict[str, Any]]:
        plan = resolve(self.reg, wid, self.project, self.env)
        return [{"name": i["env_var"], "title": i["title"], "optional": bool(i.get("optional")), "given": i["env_var"] in self.secrets or i["status"] == "present",
                 "from_environment": i["status"] == "present" and i["env_var"] not in self.secrets}
                for i in plan["items"] if i["kind"] == "secret" and i.get("env_var")]

    def _run_secret_env(self) -> dict[str, str]:
        names = self._secret_tools()
        return {k: v for k, v in self.secrets.items() if k in names}

    # ------------------------------------------------------------------ plans
    def _workflow(self, wid: str) -> Any:
        try:
            return self.reg.workflow(wid)
        except RegistryError:
            raise ApiError(404, "unknown workflow") from None

    def _plan(self, wid: str, with_steps: bool = True) -> dict[str, Any]:
        self._workflow(wid)
        inst = Installer(self.reg, self.env, self.project, {k: v for k, v in self.secrets.items() if k in self._install_secret_names()})
        plan = inst.plan(wid) if with_steps else resolve(self.reg, wid, self.project, self.env)
        # a secret the person has typed in this session counts as provided
        for i in plan["items"]:
            if i["kind"] == "secret" and i["status"] != "present" and i.get("env_var") in self.secrets:
                i["status"], i["detail"] = "present", "provided for this session"
        plan["needs_input"] = [i["id"] for i in plan["items"] if i["kind"] == "secret" and i["status"] != "present"]
        need = [i for i in plan["items"] if i["status"] in ("missing", "outdated") and not i["optional"] and i["kind"] != "secret"]
        plan["ready"] = not need and not plan["needs_input"]
        return plan

    def plan(self, wid: str) -> dict[str, Any]:
        return self._plan(wid)

    # ------------------------------------------------------------------ install
    def start_install(self, wid: str, confirmed: list[str], machine_scope: list[str], persist_path: list[str]) -> str:
        plan = self._plan(wid)
        if plan["blockers"]:
            raise ApiError(409, "; ".join(plan["blockers"]))
        if plan["install_secrets"]:
            raise ApiError(409, "a passphrase is needed before installing: " + ", ".join(plan["install_secrets"]))
        for c in confirmed:
            if c not in plan["to_install"]:
                raise ApiError(400, f"{c} is not something this workflow needs to install")
        inst = Installer(self.reg, self.env, self.project, {k: v for k, v in self.secrets.items() if k in self._install_secret_names()})
        job = Job(wid)
        key = "j" + _secrets.token_hex(4)
        self.jobs[key] = job
        confirmed_set = set(confirmed)

        def on_failure(item: str, outcome: Any) -> str:
            job.decision.clear(); job.answer = None
            options = ["retry", "skip", "stop"] + (["allow_machine"] if outcome.needs == "machine-scope" else [])
            job.emit({"type": "needs_decision", "item": item, "message": outcome.message, "needs": outcome.needs, "options": options})
            job.decision.wait(900)
            choice = job.answer or "stop"
            if choice == "allow_machine" and item in confirmed_set:
                inst.ctx.allow_machine_scope.add(item)
                return "retry"
            return choice if choice in ("retry", "skip", "stop") else "stop"

        def work() -> None:
            self.busy += 1
            try:
                job.result = inst.run(wid, confirmed, job.emit, machine_scope, persist_path, on_failure)
                job.status = "done" if job.result["ok"] or job.result["ready"] else "failed"
            except Exception as exc:  # noqa: BLE001
                job.result = {"ok": False, "ready": False, "error": type(exc).__name__}
                job.status = "failed"
                job.emit({"type": "summary", "ok": False, "ready": False, "message": "The installation stopped unexpectedly."})
            finally:
                self.busy -= 1

        threading.Thread(target=work, daemon=True).start()
        return key

    def job(self, key: str, since: int) -> dict[str, Any]:
        j = self.jobs.get(key)
        if not j:
            raise ApiError(404, "unknown job")
        return {"status": j.status, "result": j.result, "events": j.since(since), "offset": since}

    def job_answer(self, key: str, choice: str) -> None:
        j = self.jobs.get(key)
        if not j:
            raise ApiError(404, "unknown job")
        if choice not in ("retry", "skip", "stop", "allow_machine"):
            raise ApiError(400, "unknown choice")
        j.answer = choice
        j.decision.set()

    # ------------------------------------------------------------------ run
    def start_run(self, wid: str, values: dict[str, Any]) -> str:
        errors = self.validate(wid, values)
        if errors:
            raise ApiError(422, "fix the highlighted inputs first")
        plan = self._plan(wid, with_steps=False)
        if not plan["ready"]:
            raise ApiError(409, "this workflow is not ready yet: install what is missing first")
        w = self._workflow(wid)
        verdicts = set(self._verdict_inputs(wid))
        inputs = {}
        for k, v in values.items():
            if k in verdicts or v is None or str(v).strip() == "":
                continue
            inputs[k] = "true" if v is True else "false" if v is False else str(v)
        try:
            key, run = self.runs.start(wid, self.project, inputs, self._run_secret_env())
        except RunError as exc:
            raise ApiError(400, str(exc)) from None
        self.busy += 1
        threading.Thread(target=self._watch_run, args=(run,), daemon=True).start()
        return key

    def _watch_run(self, run: Any) -> None:
        try:
            while not run.snapshot()["finished"]:
                time.sleep(1)
        finally:
            self.busy -= 1

    def _run(self, key: str) -> Any:
        r = self.runs.runs.get(key)
        if not r:
            raise ApiError(404, "unknown run")
        return r

    def run_status(self, key: str, since: int) -> dict[str, Any]:
        r = self._run(key)
        return {**r.snapshot(), "events_list": r.events_since(since)}

    def run_answer(self, key: str, choice: str) -> None:
        try:
            self._run(key).answer(choice)
        except RunError as exc:
            raise ApiError(409, str(exc)) from None

    def submit_feedback(self, key: str, helped: str, problem: str, note: str) -> dict[str, Any]:
        """Optional, after a run. Workflow and status come from the run itself, never from the browser. Inputs are never stored."""
        snap = self._run(key).snapshot()
        if not snap["finished"] or snap["status"] not in feedback.FINAL_STATUSES:
            raise ApiError(409, "feedback is only collected once a run has finished")
        with self.lock:
            if key in self.feedback_given:
                raise ApiError(409, "feedback for this run was already saved")
            try:
                entry, changed = feedback.make_entry(snap["workflow"], snap["status"], helped, problem, note, self.secrets.values())
                feedback.append(self.project, entry)
            except feedback.FeedbackError as exc:
                raise ApiError(400, str(exc)) from None
            self.feedback_given.add(key)
        return {"ok": True, "file": feedback.FILE_REL, "note_changed": changed}

    def run_cancel(self, key: str) -> None:
        self._run(key).cancel()

    def shutdown_all(self) -> None:
        for r in list(self.runs.runs.values()):
            if not r.snapshot()["finished"]:
                r.cancel()


# ---------------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "SheenUI"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    app: App
    token: str
    port: int
    touch: Any

    def log_message(self, *_a: Any) -> None:            # no request logging (URLs can carry names)
        pass

    # -- checks
    def _hosts_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        if host not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin.lower() in (f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}")

    def _token_ok(self) -> bool:
        return hmac.compare_digest(self.headers.get("X-Sheen-Token", ""), self.token)

    # -- output
    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj: Any) -> None:
        self._send(status, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8")

    def _fail(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    # -- routing
    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def do_PUT(self) -> None:
        self._fail(405, "not allowed")

    do_DELETE = do_PATCH = do_PUT

    def _handle(self, method: str) -> None:
        try:
            if not self._hosts_ok():
                return self._fail(403, "forbidden")
            self.touch()
            url = urlparse(self.path)
            if not url.path.startswith("/api/"):
                return self._static(url.path) if method == "GET" else self._fail(405, "not allowed")
            if not self._token_ok():
                return self._fail(401, "missing or wrong session token")
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            body: dict[str, Any] = {}
            if method == "POST":
                if not (self.headers.get("Content-Type") or "").lower().startswith("application/json"):
                    return self._fail(415, "JSON required")
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
                    return self._fail(413, "too large")
                try:
                    body = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    return self._fail(400, "invalid JSON")
                if not isinstance(body, dict):
                    return self._fail(400, "invalid JSON")
            self._json(200, self._route(method, url.path, query, body))
        except ApiError as exc:
            self._fail(exc.status, exc.message)
        except Exception:  # noqa: BLE001  (details stay on this machine's console, never in the response)
            self._fail(500, "something went wrong in the local server")

    def _static(self, path: str) -> None:
        name = {"/": "index.html", "/app.js": "app.js", "/app.css": "app.css"}.get(path)
        f = STATIC / name if name else None
        if not f or not f.is_file():
            return self._fail(404, "not found")
        self._send(200, f.read_bytes(), _CONTENT_TYPES[f.suffix])

    def _route(self, method: str, path: str, q: dict[str, str], b: dict[str, Any]) -> Any:
        a = self.app
        s = lambda v: v if isinstance(v, str) else ""            # noqa: E731
        lst = lambda v: [x for x in v if isinstance(x, str)] if isinstance(v, list) else []   # noqa: E731
        if method == "GET":
            if path == "/api/state":
                return a.state()
            if path == "/api/bundle":
                return a.bundle_needs(q.get("id", ""))
            if path == "/api/workflow":
                return a.workflow_detail(q.get("id", ""))
            if path == "/api/plan":
                return a.plan(q.get("id", ""))
            if path == "/api/detect":
                return a.autodetect(q.get("id", ""))
            if path == "/api/files":
                return {"files": a.files(q.get("glob"))}
            if path == "/api/job":
                return a.job(q.get("id", ""), int(q.get("since", "0") or 0))
            if path == "/api/run":
                return a.run_status(q.get("id", ""), int(q.get("since", "0") or 0))
        else:
            if path == "/api/validate":
                return {"errors": a.validate(s(b.get("id")), b.get("values") if isinstance(b.get("values"), dict) else {})}
            if path == "/api/secret":
                a.set_secret(s(b.get("name")), s(b.get("value")))
                return {"ok": True, "secrets": sorted(a.secrets)}
            if path == "/api/secret/clear":
                a.clear_secrets()
                return {"ok": True}
            if path == "/api/install":
                return {"job": a.start_install(s(b.get("id")), lst(b.get("confirmed")), lst(b.get("machine_scope")), lst(b.get("persist_path")))}
            if path == "/api/job/answer":
                a.job_answer(s(b.get("id")), s(b.get("choice")))
                return {"ok": True}
            if path == "/api/run":
                return {"run": a.start_run(s(b.get("id")), b.get("values") if isinstance(b.get("values"), dict) else {})}
            if path == "/api/run/answer":
                a.run_answer(s(b.get("id")), s(b.get("choice")))
                return {"ok": True}
            if path == "/api/feedback":
                return a.submit_feedback(s(b.get("id")), s(b.get("helped")), s(b.get("problem")), s(b.get("note")))
            if path == "/api/run/cancel":
                a.run_cancel(s(b.get("id")))
                return {"ok": True}
            if path == "/api/shutdown":
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return {"ok": True}
        raise ApiError(404, "unknown endpoint")


def make_server(reg: Registry, env: Env, project: Path, port: int = 0, idle_seconds: float = IDLE_SECONDS) -> tuple[ThreadingHTTPServer, App, str]:
    """Build (not start) the server. Returns (server, app, token)."""
    app = App(reg, env, project)
    token = _secrets.token_urlsafe(24)
    last = {"t": time.time()}

    class H(Handler):
        pass

    class Quiet(ThreadingHTTPServer):
        def handle_error(self, request: Any, client_address: Any) -> None:     # a browser that hangs up is not worth a stack trace
            pass

    httpd = Quiet(("127.0.0.1", port), H)
    H.app, H.token, H.port = app, token, httpd.server_address[1]
    H.touch = staticmethod(lambda: last.__setitem__("t", time.time()))

    def watchdog() -> None:
        while True:
            time.sleep(min(5.0, max(0.05, idle_seconds / 4)))
            if app.busy == 0 and time.time() - last["t"] > idle_seconds:
                httpd.shutdown()
                return

    threading.Thread(target=watchdog, daemon=True).start()
    httpd.daemon_threads = True
    return httpd, app, token


def serve(reg: Registry, env: Env, project: Path, port: int = 0, open_browser: bool = True) -> int:
    httpd, app, token = make_server(reg, env, project, port)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/#t={token}"
    print(f"Sheen UI for {project}\n  {url}\n  Local only. It closes itself after {IDLE_SECONDS // 60} idle minutes, or press Ctrl+C.", flush=True)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            print("  (open the address above in your browser)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown_all()
        httpd.server_close()
    return 0
