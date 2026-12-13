"""Run a workflow through the real `specify` CLI, without a terminal.

* The process gets a PIPE (not NUL) for stdin: with a pipe Spec Kit pauses at a human gate and reports it as JSON,
  instead of waiting at a prompt or treating "no answer" as a rejection.
* Progress is read from the run's own log (.specify/workflows/runs/<id>/log.jsonl).
* A paused gate is answered with `specify workflow resume <id> --input <verdict_input>=<choice>`. That needs the
  gate to declare `verdict_input` (and the workflow to declare that input); `gate_supported` tells you.
* Secrets reach the process only through its environment. They are never passed as workflow inputs, because Spec Kit
  saves inputs in plain text (.specify/workflows/runs/<id>/inputs.json). They are also removed from everything shown.
"""

from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .detect import Env
from .registry import Registry

_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MAX_FILE_BYTES = 200_000


class RunError(RuntimeError):
    """Safe to show to the user."""


def _extract_json(text: str) -> dict[str, Any] | None:
    start = text.find("{")
    if start < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
        return obj if isinstance(obj, dict) else None
    except ValueError:
        return None


class Run:
    """One workflow run. Thread-safe event list; poll `events_since(n)`."""

    def __init__(self, manager: "RunManager", workflow_id: str, project: Path, inputs: dict[str, str], secret_env: dict[str, str]) -> None:
        self.manager, self.workflow_id, self.project = manager, workflow_id, project
        self.inputs, self.secret_env = inputs, secret_env
        self.status = "starting"              # starting | running | paused | completed | failed | aborted | cancelled | error
        self.run_id: str | None = None
        self.error: str | None = None
        self.gate: dict[str, Any] | None = None
        self.result: dict[str, Any] | None = None
        self._events: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._cancelled = False
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ events
    def _emit(self, **event: Any) -> None:
        event["time"] = time.time()
        with self._lock:
            self._events.append(event)

    def events_since(self, n: int) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._events[n:])

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            count = len(self._events)
        return {"status": self.status, "run_id": self.run_id, "error": self.error, "gate": self.gate, "events": count,
                "workflow": self.workflow_id, "finished": self.status in ("completed", "failed", "aborted", "cancelled", "error")}

    # ------------------------------------------------------------------ process
    def _redact(self, text: str) -> str:
        return self.manager.redact(text, self.secret_env)

    def _spawn(self, args: list[str]) -> tuple[int, str, str]:
        env = dict(self.manager.env.environ)
        env.update(self.secret_env)
        exe = self.manager.env.which("specify") or "specify"
        try:
            self._proc = subprocess.Popen([exe, *args], cwd=str(self.project), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        except OSError as exc:
            raise RunError(f"could not start specify: {type(exc).__name__}") from None
        assert self._proc.stdin is not None
        try:
            self._proc.stdin.close()             # a pipe that is closed: not a terminal, so gates pause instead of prompting
        except OSError:
            pass
        stop = threading.Event()
        tail = threading.Thread(target=self._tail_log, args=(stop,), daemon=True)
        tail.start()
        out, err = self._proc.communicate()
        stop.set(); tail.join(timeout=3)
        self._drain_log()
        return self._proc.returncode, out or "", err or ""

    # ------------------------------------------------------------------ progress from the run log
    def _runs_dir(self) -> Path:
        return self.project / ".specify" / "workflows" / "runs"

    def _tail_log(self, stop: threading.Event) -> None:
        known = self._known_runs
        while not stop.is_set():
            self._poll_log(known)
            stop.wait(0.25)

    def _poll_log(self, known: set[str]) -> None:
        d = self._runs_dir()
        if self.run_id is None and d.is_dir():
            new = [p for p in d.iterdir() if p.is_dir() and p.name not in known]
            if len(new) == 1:
                self._log_dir = new[0]
                self._log_pos = 0
                self.run_id = new[0].name
                self._emit(type="run_started", run_id=self.run_id)
        if self._log_dir is not None:
            self._read_new_log_lines()

    def _read_new_log_lines(self) -> None:
        log = self._log_dir / "log.jsonl"          # type: ignore[union-attr]
        try:
            with open(log, "rb") as f:
                f.seek(self._log_pos)
                data = f.read()
        except OSError:
            return
        # only complete lines
        cut = data.rfind(b"\n")
        if cut < 0:
            return
        self._log_pos += cut + 1
        for raw in data[:cut + 1].decode("utf-8", "replace").splitlines():
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            kind = e.get("event")
            if kind == "step_started":
                self._emit(type="step_started", step=e.get("step_id"), step_type=e.get("type"))
            elif kind == "step_completed":
                self._emit(type="step_completed", step=e.get("step_id"), status=e.get("status"))
            elif kind == "step_failed":
                self._emit(type="step_failed", step=e.get("step_id"), message=self._redact(str(e.get("error", ""))))

    def _drain_log(self) -> None:
        if self.run_id is None:
            self._poll_log(self._known_runs)
        if self._log_dir is not None:
            self._read_new_log_lines()

    _log_dir: Path | None = None
    _log_pos = 0
    _known_runs: set[str] = set()

    # ------------------------------------------------------------------ lifecycle
    def _args_run(self) -> list[str]:
        args = ["workflow", "run", self.workflow_id, "--json"]
        for k, v in self.inputs.items():
            args += ["--input", f"{k}={v}"]
        return args

    def _finish(self, rc: int, out: str, err: str) -> None:
        data = _extract_json(out)
        if data is None:
            self.status = "error"
            self.error = self._redact((err.strip() or out.strip() or f"specify exited with {rc}")[-600:])
            self._emit(type="finished", status="error", message=self.error)
            return
        self.result = data
        self.run_id = self.run_id or data.get("run_id")
        status = str(data.get("status", "error"))
        if status == "paused" and data.get("gate"):
            self.gate = self._gate_info(data)
            self.status = "paused"
            self._emit(type="gate", **self.gate)
            return
        self.status = status if status in ("completed", "failed", "aborted") else "error"
        self.error = self._redact(str(data["error"])) if data.get("error") else None
        self._emit(type="finished", status=self.status, message=self.error or "")

    def _gate_info(self, data: dict[str, Any]) -> dict[str, Any]:
        g = data["gate"]
        info: dict[str, Any] = {"step": g.get("step_id"), "message": self._redact(str(g.get("message", ""))), "options": list(g.get("options") or []),
                                "supported": self.manager.gate_supported(self.workflow_id, g.get("step_id")), "file": None, "file_name": None}
        shown = self._gate_file(g.get("step_id"))
        if shown:
            info["file"], info["file_name"] = shown
        return info

    def _gate_file(self, step_id: str | None) -> tuple[str, str] | None:
        """The file a gate asks the person to look at (rendered by Spec Kit into the run state), if it is a small text file."""
        try:
            state = json.loads((self._runs_dir() / str(self.run_id) / "state.json").read_text(encoding="utf-8"))
            path = ((state.get("step_results") or {}).get(step_id) or {}).get("output", {}).get("show_file")
            if not path:
                return None
            p = Path(path)
            p = p if p.is_absolute() else self.project / p
            if not p.is_file() or p.stat().st_size > _MAX_FILE_BYTES:
                return None
            return self._redact(p.read_text(encoding="utf-8", errors="replace")), p.name
        except (OSError, ValueError, AttributeError):
            return None

    def _run_thread(self, args: list[str]) -> None:
        try:
            self.status = "running"
            rc, out, err = self._spawn(args)
            if self._cancelled:
                self.status = "cancelled"
                self._emit(type="finished", status="cancelled", message="Cancelled.")
                return
            self._finish(rc, out, err)
        except RunError as exc:
            self.status, self.error = "error", str(exc)
            self._emit(type="finished", status="error", message=self.error)
        except Exception as exc:  # noqa: BLE001
            self.status, self.error = "error", f"{type(exc).__name__}"
            self._emit(type="finished", status="error", message=self.error)

    def start(self) -> None:
        d = self._runs_dir()
        self._known_runs = {p.name for p in d.iterdir() if p.is_dir()} if d.is_dir() else set()
        self._emit(type="starting", workflow=self.workflow_id)
        self._thread = threading.Thread(target=self._run_thread, args=(self._args_run(),), daemon=True)
        self._thread.start()

    def answer(self, choice: str) -> None:
        """Answer the paused gate. Raises RunError when that cannot be done from here."""
        if self.status != "paused" or not self.gate:
            raise RunError("there is no approval waiting for an answer")
        if choice not in self.gate["options"]:
            raise RunError(f"choose one of: {', '.join(self.gate['options'])}")
        verdict = self.manager.verdict_input(self.workflow_id, self.gate["step"])
        if not verdict:
            raise RunError("this workflow's approval step cannot be answered from the UI yet. Run it in a terminal instead: "
                           f"specify workflow resume {self.run_id}")
        self._emit(type="gate_answered", step=self.gate["step"], choice=choice)
        self.gate = None
        self.status = "running"
        self._known_runs = {self.run_id} if self.run_id else self._known_runs
        self._thread = threading.Thread(target=self._run_thread, args=(["workflow", "resume", str(self.run_id), "--input", f"{verdict}={choice}", "--json"],), daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._cancelled = True
        if self.status == "paused":
            # waiting at an approval there is no process to stop: end the run here, or the Cancel button would do nothing
            self.gate = None
            self.status = "cancelled"
            self._emit(type="finished", status="cancelled", message="Cancelled.")
            return
        proc = self._proc
        if proc and proc.poll() is None:
            # kill the whole tree: a running step is a child of specify and would otherwise be left behind
            try:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                               capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
            except Exception:
                pass
            if proc.poll() is None:
                proc.terminate()

    def wait(self, timeout: float = 120) -> bool:
        t = self._thread
        if t:
            t.join(timeout)
        return not (t and t.is_alive())


class RunManager:
    def __init__(self, reg: Registry, env: Env) -> None:
        self.reg, self.env = reg, env
        self.runs: dict[str, Run] = {}
        self._counter = 0

    def redact(self, text: str, secret_env: dict[str, str]) -> str:
        for v in secret_env.values():
            if v:
                text = text.replace(v, "***")
        return text

    # ------------------------------------------------------------------ gate support (read from the workflow definition)
    def _gate(self, workflow_id: str, step_id: str | None) -> dict[str, Any] | None:
        try:
            wf = self.reg.workflow(workflow_id)
        except Exception:  # noqa: BLE001
            return None
        steps = list(wf.data.get("steps") or [])
        for s in steps:
            if isinstance(s, dict) and s.get("id") == step_id and s.get("type") == "gate":
                return s
        # a gate inside a called workflow: look there too
        for s in steps:
            if isinstance(s, dict) and s.get("type") == "workflow" and isinstance(s.get("workflow"), str):
                found = self._gate(s["workflow"], step_id)
                if found:
                    return found
        return None

    def verdict_input(self, workflow_id: str, step_id: str | None) -> str | None:
        g = self._gate(workflow_id, step_id)
        v = g.get("verdict_input") if g else None
        if v and v in (self.reg.workflow(workflow_id).inputs or {}):
            return v
        return None

    def gate_supported(self, workflow_id: str, step_id: str | None) -> bool:
        return self.verdict_input(workflow_id, step_id) is not None

    def workflow_gates(self, workflow_id: str) -> list[dict[str, Any]]:
        """Every gate of a workflow (including called workflows) and whether the UI can answer it."""
        out = []
        for s in self.reg.workflow(workflow_id).data.get("steps") or []:
            if isinstance(s, dict) and s.get("type") == "gate":
                out.append({"step": s.get("id"), "supported": self.gate_supported(workflow_id, s.get("id"))})
        return out

    # ------------------------------------------------------------------ runs
    def start(self, workflow_id: str, project: Path, inputs: dict[str, str], secret_env: dict[str, str] | None = None) -> tuple[str, Run]:
        secret_env = dict(secret_env or {})
        for name in secret_env:
            if not _ENV_NAME.match(name):
                raise RunError(f"{name!r} is not a valid environment variable name")
        self.reg.workflow(workflow_id)                                   # raises for an unknown workflow
        self._counter += 1
        key = f"r{self._counter}"
        run = Run(self, workflow_id, Path(project), {str(k): str(v) for k, v in inputs.items()}, secret_env)
        self.runs[key] = run
        run.start()
        return key, run
