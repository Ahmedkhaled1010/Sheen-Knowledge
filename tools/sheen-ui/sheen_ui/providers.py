"""Installer providers: one small class per kind of dependency.

Every provider has two methods:
  plan(item, ctx) -> dict   what it WOULD do (commands, size, admin, notes, blocker). No side effects.
  run(item, ctx, emit) -> Outcome   do it, idempotently. Output lines go to emit() with secrets removed.

Policy (decided with the user): per-user installs first; anything that may need administrator rights
is only attempted after an explicit confirmation (ctx.allow_machine_scope); nothing is installed silently.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .detect import Env, detect, refresh_path

WINGET_ALREADY_INSTALLED = (0x8A15002B, 0x8A15002B - (1 << 32))   # exit code of "already installed" as unsigned and signed
Emit = Callable[[dict[str, Any]], None]


@dataclass
class Outcome:
    ok: bool
    message: str = ""
    needs: str | None = None                  # machine-scope | secret:<id> | manual | restart | disk
    followup: dict[str, Any] | None = None    # for example {"kind": "persist-path", "dir": "..."}


class Runner:
    """Runs a command, streams its output line by line, and removes secret values from everything it shows."""

    def __init__(self, env: Env, secret_values: Callable[[], list[str]] = lambda: []) -> None:
        self.env = env
        self._secrets = secret_values

    def redact(self, text: str) -> str:
        for s in self._secrets():
            if s:
                text = text.replace(s, "***")
        return text

    def run(self, args: list[str], cwd: Path | str | None = None, extra_env: dict[str, str] | None = None,
            emit: Emit | None = None, timeout: int | None = None) -> tuple[int, str]:
        exe = self.env.which(args[0]) or args[0]
        environ = dict(self.env.environ)
        environ.update(extra_env or {})
        lines: list[str] = []
        try:
            proc = subprocess.Popen([exe, *args[1:]], cwd=str(cwd) if cwd else None, env=environ, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        except OSError as exc:
            return 127, str(exc)
        assert proc.stdout is not None
        for line in proc.stdout:
            line = self.redact(line.rstrip("\r\n"))
            lines.append(line)
            if emit and line.strip():
                emit({"type": "output", "message": line})
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            return 124, "\n".join(lines[-200:]) + "\n(timed out)"
        return rc, "\n".join(lines[-400:])


@dataclass
class Ctx:
    repo_root: Path
    env: Env
    reg: Any
    runner: Runner
    project: Path
    secrets: dict[str, str] = field(default_factory=dict)
    tools_home: Path = field(default_factory=lambda: Path.home() / "tools")
    allow_machine_scope: set[str] = field(default_factory=set)
    persist_path: set[str] = field(default_factory=set)
    fetch: Callable[[str], bytes] = lambda url: urllib.request.urlopen(url, timeout=60).read()
    laya_home: Path = field(default_factory=lambda: Path.home() / "laya")

    def python(self) -> str | None:
        from .detect import _python_path
        return _python_path(self.env)

    def verify(self, tool_id: str) -> bool:
        refresh_path(self.env)
        t = self.reg.tools.get(tool_id)
        return bool(t) and detect(t, self.env).status == "present"


def _plan(item: dict[str, Any], commands: list[str], notes: list[str] | None = None, blocker: str | None = None) -> dict[str, Any]:
    return {"item": item["id"], "title": item["title"], "commands": commands, "admin": item.get("admin", "false"),
            "size_mb": item.get("size_mb", 0), "notes": notes or [], "blocker": blocker}


def _check_verify(ctx: Ctx, item: dict[str, Any], message: str = "") -> Outcome:
    if ctx.verify(item["id"]):
        return Outcome(True, message or f"{item['title']} is ready")
    return Outcome(False, f"{item['title']} was installed but this session cannot see it yet. Close and reopen the UI, then try again.", needs="restart")


# ---------------------------------------------------------------------------------- providers
class Winget:
    def cmd(self, item: dict[str, Any], machine: bool) -> list[str]:
        base = ["winget", "install", "--id", item["install"]["id"], "-e", "--accept-package-agreements", "--accept-source-agreements"]
        return base if machine else base + ["--scope", "user"]

    def plan(self, item, ctx):
        notes = ["Installed for your user first. If this package has no per-user installer you are asked before a machine-wide install, which may show a Windows administrator (UAC) prompt."]
        return _plan(item, [" ".join(self.cmd(item, False))], notes)

    def run(self, item, ctx, emit):
        machine = item["id"] in ctx.allow_machine_scope
        rc, out = ctx.runner.run(self.cmd(item, machine), emit=emit)
        if rc not in (0, *WINGET_ALREADY_INSTALLED):
            if not machine and re.search(r"no applicable installer|not applicable|scope", out, re.I):
                return Outcome(False, f"{item['title']} has no per-user installer. A machine-wide install may ask for administrator rights. Allow it?", needs="machine-scope")
            return Outcome(False, f"winget failed (exit {rc}). {out.strip().splitlines()[-1] if out.strip() else ''}")
        return _check_verify(ctx, item)


class NpmGlobal:
    def plan(self, item, ctx):
        return _plan(item, [f"npm install -g {item['install']['package']}"], ["Installed into your user npm folder; no administrator rights needed."])

    def run(self, item, ctx, emit):
        rc, out = ctx.runner.run(["npm", "install", "-g", item["install"]["package"]], emit=emit)
        return _check_verify(ctx, item) if rc == 0 else Outcome(False, f"npm failed (exit {rc}).")


class Pip:
    def plan(self, item, ctx):
        py = ctx.python()
        return _plan(item, [f"{py or 'python'} -m pip install --user {item['install']['package']}"], blocker=None if py else "No usable Python was found.")

    def run(self, item, ctx, emit):
        py = ctx.python()
        if not py:
            return Outcome(False, "No usable Python was found.", needs="manual")
        rc, out = ctx.runner.run([py, "-m", "pip", "install", "--user", item["install"]["package"]], emit=emit)
        return _check_verify(ctx, item) if rc == 0 else Outcome(False, f"pip failed (exit {rc}).")


class ClaudePlugin:
    def plan(self, item, ctx):
        i = item["install"]
        return _plan(item, [f"claude plugin marketplace add {i['marketplace']}", f"claude plugin install {i['plugin']}"])

    def run(self, item, ctx, emit):
        i = item["install"]
        ctx.runner.run(["claude", "plugin", "marketplace", "add", i["marketplace"]], emit=emit)     # may already exist
        rc, out = ctx.runner.run(["claude", "plugin", "install", i["plugin"]], emit=emit)
        return _check_verify(ctx, item) if rc == 0 else Outcome(False, f"claude plugin install failed (exit {rc}).")


class Command:
    def _expand(self, item, ctx):
        py = ctx.python() or "python"
        return [[a.replace("{python}", py) for a in c] for c in item["install"]["commands"]]

    def plan(self, item, ctx):
        i = item["install"]
        return _plan(item, [" ".join(c) for c in self._expand(item, ctx)], [i["summary"]] if i.get("summary") else [])

    def run(self, item, ctx, emit):
        i = item["install"]
        cwd = (ctx.repo_root / i["cwd"]) if i.get("cwd") else None
        for c in self._expand(item, ctx):
            rc, out = ctx.runner.run(c, cwd=cwd, emit=emit)
            if rc != 0:
                return Outcome(False, f"'{' '.join(c[:3])}' failed (exit {rc}).")
        return _check_verify(ctx, item)


class DownloadZip:
    """Maven and Gradle, downloaded from the official site and checked against the published checksum."""

    def source(self, item, ctx) -> tuple[str, str, str, str]:
        """(url, checksum, algorithm, folder name)"""
        kind = item["install"]["source"]
        if kind == "maven":
            v = item["install"].get("version", "3.9.9")
            url = f"https://archive.apache.org/dist/maven/maven-3/{v}/binaries/apache-maven-{v}-bin.zip"
            return url, ctx.fetch(url + ".sha512").decode().split()[0].lower(), "sha512", f"apache-maven-{v}"
        info = json.loads(ctx.fetch("https://services.gradle.org/versions/current"))
        return info["downloadUrl"], ctx.fetch(info["checksumUrl"]).decode().split()[0].lower(), "sha256", f"gradle-{info['version']}"

    def plan(self, item, ctx):
        return _plan(item, [f"download {item['install']['source']} from the official site, verify its checksum, unpack to {ctx.tools_home}"],
                     ["Unpacked into your user folder. Your PATH is changed only if you agree afterwards."])

    def run(self, item, ctx, emit):
        try:
            url, expected, algo, folder = self.source(item, ctx)
            emit({"type": "output", "message": f"downloading {url}"})
            blob = ctx.fetch(url)
        except Exception as exc:  # noqa: BLE001
            return Outcome(False, f"download failed: {type(exc).__name__}")
        actual = hashlib.new(algo, blob).hexdigest()
        if actual != expected:
            return Outcome(False, f"the download failed its {algo} check, so nothing was installed.")
        emit({"type": "output", "message": f"{algo} verified"})
        target = ctx.tools_home / folder
        if not target.exists():
            ctx.tools_home.mkdir(parents=True, exist_ok=True)
            stage = ctx.tools_home / f".stage-{folder}"
            shutil.rmtree(stage, ignore_errors=True)
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                for name in z.namelist():
                    if name.startswith("/") or ".." in Path(name).parts:
                        return Outcome(False, "the archive contains an unsafe path, so nothing was installed.")
                z.extractall(stage)
            inner = next((p for p in stage.iterdir() if p.is_dir()), stage)
            inner.rename(target)
            shutil.rmtree(stage, ignore_errors=True)
        bindir = target / "bin"
        ctx.env.environ["PATH"] = f"{bindir};{ctx.env.environ.get('PATH', '')}"
        out = _check_verify(ctx, item, f"installed at {target}")
        if out.ok:
            out.followup = {"kind": "persist-path", "dir": str(bindir), "message": f"Add {bindir} to your user PATH so it is found in new terminals?"}
            if item["id"] in ctx.persist_path:
                persist_user_path(str(bindir))
                out.followup = None
        return out


def persist_user_path(directory: str) -> bool:
    """Append a folder to the USER PATH (HKCU). Never touches the machine PATH."""
    try:
        import winreg  # type: ignore
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
            try:
                value, kind = winreg.QueryValueEx(k, "Path")
            except OSError:
                value, kind = "", winreg.REG_EXPAND_SZ
            if directory.lower() in [x.lower().rstrip("\\") for x in value.split(";")]:
                return True
            winreg.SetValueEx(k, "Path", 0, kind, (value.rstrip(";") + ";" + directory).lstrip(";"))
        return True
    except (ImportError, OSError):
        return False


class SigningDatabase:
    """Your own signing key and the signed OSV snapshots (ported from scripts/setup.ps1)."""

    def paths(self, ctx):
        pkg = ctx.repo_root / "tools" / "security-review"
        data = pkg / "data"
        return pkg, data, pkg / "vendor" / "cve-engine"

    def plan(self, item, ctx):
        pkg, data, _ = self.paths(ctx)
        cmds = []
        if not (data / "hub.pem").exists():
            cmds.append("python -B -E -s -m snapdist keygen --key-out data/hub.pem --trust-out data/trust.json   (passphrase from the secure field)")
        cmds.append("python -B -E -s -m snapdist hub-update --config data/hub.json   (downloads and signs NuGet and npm advisory data)")
        return _plan(item, cmds, ["Creates YOUR signing key. The passphrase is held in memory for this install only and is never written to disk.",
                                  "Needs internet and a few hundred MB."], None if ctx.python() else "No usable Python was found.")

    def run(self, item, ctx, emit):
        py = ctx.python()
        if not py:
            return Outcome(False, "No usable Python was found.", needs="manual")
        passphrase = ctx.secrets.get("signing-passphrase", "")
        if len(passphrase) < 1:
            return Outcome(False, "A passphrase for your signing key is needed.", needs="secret:signing-passphrase")
        pkg, data, engine = self.paths(ctx)
        data.mkdir(parents=True, exist_ok=True)
        pem, trust, hub, store = data / "hub.pem", data / "trust.json", data / "hub.json", data / "store"
        env = {"SNAPDIST_KEY_PASSPHRASE": passphrase}
        if not pem.exists():
            rc, _ = ctx.runner.run([py, "-B", "-E", "-s", "-m", "snapdist", "keygen", "--key-out", str(pem), "--trust-out", str(trust)], cwd=engine, extra_env=env, emit=emit)
            if rc != 0:
                return Outcome(False, f"creating your signing key failed (exit {rc}).")
        hub.write_text(json.dumps({"root": str(store), "trust": str(trust), "key_provider": {"provider": "passphrase-file", "path": str(pem)},
                                   "hub_id": "local-" + (ctx.env.getenv("COMPUTERNAME") or "pc").lower(), "ecosystems": ["NuGet", "npm"]}, indent=2) + "\n", encoding="utf-8")
        rc, _ = ctx.runner.run([py, "-B", "-E", "-s", "-m", "snapdist", "hub-update", "--config", str(hub)], cwd=engine, extra_env=env, emit=emit)
        if rc != 0:
            return Outcome(False, f"downloading and signing the database failed (exit {rc}). If the passphrase was wrong for an existing key, enter the original one.")
        (pkg / "config").mkdir(parents=True, exist_ok=True)
        (pkg / "config" / "snapshot-store.json").write_text(json.dumps({"root": str(store), "trust": str(trust)}, indent=2) + "\n", encoding="utf-8")
        return _check_verify(ctx, item, "signed database created")


class Laya:
    def plan(self, item, ctx):
        venv = ctx.laya_home / ".venv"
        free = shutil.disk_usage(ctx.laya_home.anchor or ".").free // (1024 * 1024) if ctx.laya_home.anchor else 0
        need = int(item.get("size_mb") or 2300)
        blocker = f"Only {free} MB free on {ctx.laya_home.anchor}; about {need} MB are needed." if free and free < need * 1.2 else None
        return _plan(item, [f"uv venv {venv} --python 3.12", f"uv pip install --python {venv}\\Scripts\\python.exe laya[serve]==0.5.13 --torch-backend=cpu"],
                     [f"Installs into {ctx.laya_home} (about {need} MB incl. the model on first start).", "Needs 8 GB of free memory when the server starts."], blocker)

    def run(self, item, ctx, emit):
        venv = ctx.laya_home / ".venv"
        ctx.laya_home.mkdir(parents=True, exist_ok=True)
        rc, _ = ctx.runner.run(["uv", "venv", str(venv), "--python", "3.12"], emit=emit)
        if rc != 0:
            return Outcome(False, f"creating the Python environment failed (exit {rc}).")
        rc, _ = ctx.runner.run(["uv", "pip", "install", "--python", str(venv / "Scripts" / "python.exe"), "laya[serve]==0.5.13", "--torch-backend=cpu"], emit=emit)
        return _check_verify(ctx, item) if rc == 0 else Outcome(False, f"installing Laya failed (exit {rc}).")


class SpeckitProject:
    def plan(self, item, ctx):
        notes = [f"Adds Spec Kit's .specify and .claude folders to {ctx.project}.", "Existing files in those folders may be overwritten; commit your work first."]
        return _plan(item, [f"specify init --here --force --non-interactive --integration claude   (in {ctx.project})"], notes)

    def run(self, item, ctx, emit):
        rc, out = ctx.runner.run(["specify", "init", "--here", "--force", "--non-interactive", "--integration", "claude"], cwd=ctx.project, emit=emit)
        if rc != 0:
            return Outcome(False, f"specify init failed (exit {rc}).")
        return Outcome(True, "Spec Kit project created") if (ctx.project / ".specify").is_dir() else Outcome(False, "specify init finished but no .specify folder exists.")


class SpeckitComponent:
    def commands(self, item, ctx) -> list[list[str]]:
        i = item["install"]
        src = i.get("source")
        if i["type"] == "step":
            return [["specify", "workflow", "step", "add", i["id"], "--dev", src] + (["--force"] if i["action"] == "update" else [])]
        cmds = []
        if i["action"] == "update":
            cmds.append(["specify", "workflow", "remove", i["id"]])       # workflow add has no --force
        cmds.append(["specify", "workflow", "add", src])
        return cmds

    def plan(self, item, ctx):
        i = item["install"]
        notes = [f"Installed into {ctx.project} from this repository."]
        if i["action"] == "update":
            notes.append("Replaces the version already installed in this project.")
        return _plan(item, [" ".join(c) for c in self.commands(item, ctx)], notes, None if i.get("source") else "The source files were not found in this repository.")

    def run(self, item, ctx, emit):
        for c in self.commands(item, ctx):
            rc, out = ctx.runner.run(c, cwd=ctx.project, emit=emit)
            if rc != 0:
                return Outcome(False, f"'{' '.join(c[:4])}' failed (exit {rc}). {out.strip().splitlines()[-1] if out.strip() else ''}")
        return Outcome(True, f"{item['title']} installed")


class Manual:
    def plan(self, item, ctx):
        return _plan(item, [], [item.get("instructions") or "This has to be done by you."], None)

    def run(self, item, ctx, emit):
        return Outcome(False, item.get("instructions") or "This has to be done by you.", needs="manual")


PROVIDERS: dict[str, Any] = {
    "winget": Winget(), "npm-global": NpmGlobal(), "pip": Pip(), "claude-plugin": ClaudePlugin(), "command": Command(),
    "download-zip": DownloadZip(), "signed-database": SigningDatabase(), "laya": Laya(), "speckit-project": SpeckitProject(),
    "speckit-component": SpeckitComponent(), "manual": Manual(),
}
