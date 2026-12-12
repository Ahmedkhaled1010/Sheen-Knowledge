"""Dependency detection. Every check goes through an injectable Env, so tests never touch the machine."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import versions


class Env:
    """The machine, behind a small interface. Replace the callables in tests."""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = Path(repo_root)
        self.environ: dict[str, str] = dict(os.environ)

    def which(self, command: str) -> str | None:
        return shutil.which(command, path=self.environ.get("PATH"))

    def which_all(self, command: str) -> list[str]:
        """Every match on PATH, in order (shutil.which returns only the first, which can be a Store shim)."""
        # Windows runs the PATHEXT variants (npm.cmd); an extension-less file next to them (npm, a shell script) cannot be run, so it goes last.
        exts = [""] if Path(command).suffix else [e for e in self.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if e] + [""]
        found: list[str] = []
        for folder in self.environ.get("PATH", "").split(";"):
            if not folder:
                continue
            for ext in exts:
                cand = os.path.join(folder, command + ext)
                if os.path.isfile(cand) and cand not in found:
                    found.append(cand)
        return found

    def run(self, args: list[str], timeout: int = 20) -> tuple[int, str, str]:
        try:
            p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout, stdin=subprocess.DEVNULL, env=self.environ)
            return p.returncode, p.stdout or "", p.stderr or ""
        except (OSError, subprocess.TimeoutExpired) as exc:
            return 127, "", str(exc)

    def exists(self, path: str) -> bool:
        return Path(os.path.expandvars(path)).exists()

    def http_ok(self, url: str, timeout: float = 2.0) -> bool:
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return 200 <= r.status < 400
        except Exception:  # noqa: BLE001
            return False

    def http_status(self, url: str, timeout: float = 2.0) -> int | None:
        """HTTP status of a GET (an error status counts), or None when nothing answers. Reads at most 1 KB; sends nothing."""
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                r.read(1024)
                return int(r.status)
        except urllib.error.HTTPError as exc:
            return int(exc.code)
        except Exception:  # noqa: BLE001
            return None

    def getenv(self, name: str) -> str:        return self.environ.get(name, "")


@dataclass
class Detection:
    status: str                      # present | missing | outdated | needs_input
    version: str | None = None
    detail: str = ""

    def ok(self) -> bool:
        return self.status == "present"


def refresh_path(env: Env) -> None:
    """Re-read PATH from the Windows registry so tools installed during this session are found (winget changes it for new processes only)."""
    try:
        import winreg  # type: ignore
    except ImportError:
        return
    parts: list[str] = []
    for hive, sub in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(hive, sub) as k:
                value, _ = winreg.QueryValueEx(k, "Path")
                parts.append(os.path.expandvars(value))
        except OSError:
            continue
    # Merge: keep what this process already has, add registry entries it does not know yet (newly installed tools).
    current = [x for x in env.environ.get("PATH", "").split(";") if x]
    known = {x.lower().rstrip("\\") for x in current}
    for chunk in parts:
        for entry in chunk.split(";"):
            if entry and entry.lower().rstrip("\\") not in known:
                current.append(entry)
                known.add(entry.lower().rstrip("\\"))
    env.environ["PATH"] = ";".join(current)


def _first_allowed(env: Env, command: str, reject: str | None) -> str | None:
    """First match on PATH that is not rejected (for example the Windows Store 'python.exe' shim)."""
    for p in env.which_all(command):
        if not reject or reject.lower() not in p.lower():
            return p
    return None


def _python_path(env: Env, reject: str = "WindowsApps") -> str | None:
    for name in ("python", "python3"):
        p = _first_allowed(env, name, reject)
        if p:
            return p
    return None


def detect(tool: dict[str, Any], env: Env) -> Detection:
    d = tool.get("detect") or {}
    minimum = tool.get("min_version")
    if "env" in d:
        return Detection("present", detail=f"{d['env']} is set") if env.getenv(d["env"]) else Detection("needs_input", detail=f"{d['env']} is not set")
    if "file_exists" in d:
        return Detection("present") if (env.repo_root / d["file_exists"]).exists() else Detection("missing", detail=f"{d['file_exists']} not found")
    if "file" in d:
        hit = next((f for f in d["file"] if env.exists(f)), None)
        return Detection("present", detail=hit or "") if hit else Detection("missing", detail="not found in the usual places")
    if "http" in d:
        return Detection("present") if env.http_ok(d["http"]) else Detection("missing", detail=f"nothing answers at {d['http']}")
    if "python_import" in d:
        py = _python_path(env)
        if not py:
            return Detection("missing", detail="no usable Python to test with")
        rc, _, err = env.run([py, "-c", f"import {d['python_import']}"])
        return Detection("present") if rc == 0 else Detection("missing", detail=f"cannot import {d['python_import']}")

    cmd = d.get("command")
    if not cmd:
        return Detection("missing", detail="no detect rule")
    path = _python_path(env, d.get("reject_path", "WindowsApps")) if cmd == "python" else _first_allowed(env, cmd, d.get("reject_path"))
    if not path:
        return Detection("missing", detail=f"'{cmd}' was not found on PATH")
    rc, out, err = env.run([path, *d.get("args", [])])
    text = (out + "\n" + err) if d.get("stream") == "both" else out
    if rc != 0 and not text.strip():
        return Detection("missing", detail=f"'{cmd}' did not run (exit {rc})")
    if d.get("contains"):
        return Detection("present") if d["contains"] in text else Detection("missing", detail=f"{d['contains']} not found")
    m = re.search(d["pattern"], text) if d.get("pattern") else None
    ver = m.group(1) if m else None
    if d.get("pattern") and not m:
        return Detection("missing", detail=f"could not read the version of '{cmd}'")
    if not versions.at_least(ver, minimum):
        return Detection("outdated", ver, f"version {ver} found, {minimum} or newer needed")
    return Detection("present", ver)


class CachingEnv:
    """Wraps an Env for ONE computation, so a tool shared by many workflows is probed once, not once per workflow."""

    def __init__(self, env: Env) -> None:
        self._env, self._cache = env, {}

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._env, name)
        if name not in ("run", "which", "which_all", "exists", "http_ok", "http_status") or not callable(attr):
            return attr

        def cached(*args: Any, **kw: Any) -> Any:
            key = (name, repr(args), repr(sorted(kw.items())))
            if key not in self._cache:
                self._cache[key] = attr(*args, **kw)
            return self._cache[key]
        return cached
