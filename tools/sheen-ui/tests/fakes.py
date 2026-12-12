"""Test helpers: a fake machine (Env) and a throwaway repo/project builder."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[3]                       # tools/sheen-ui/tests/fakes.py -> repo root
sys.path.insert(0, str(HERE.parents[1]))      # tools/sheen-ui

from sheen_ui.detect import Env  # noqa: E402


class FakeEnv(Env):
    """Pretends to be a machine. `commands` maps a command name to (path, {args-tuple: (rc, out, err)})."""

    def __init__(self, repo_root: Path | str = REPO, commands: dict | None = None, files: set | None = None,
                 environ: dict | None = None, http: set | None = None) -> None:
        super().__init__(Path(repo_root))
        self.commands = commands or {}
        self.files = files or set()
        self.environ = environ or {}
        self.http = http or set()
        self.http_codes: dict[str, int] = {}
        self.status_calls: list[str] = []
        self.calls: list[list[str]] = []
        self.extra_paths: dict[str, list[str]] = {}

    def which(self, command: str) -> str | None:
        entry = self.commands.get(command)
        return entry[0] if entry else None

    def which_all(self, command: str) -> list[str]:
        if command in self.extra_paths:
            return list(self.extra_paths[command])
        p = self.which(command)
        return [p] if p else []

    def run(self, args: list[str], timeout: int = 20) -> tuple[int, str, str]:
        self.calls.append(list(args))
        for name, (path, table) in self.commands.items():
            if args and args[0] == path:
                key = tuple(args[1:])
                if key in table:
                    return table[key]
                # python -c "import X" style: match on the first extra arg
                for k, v in table.items():
                    if k and k[0] == "*" and len(args) > 1:
                        return v
        return 127, "", "not found"

    def exists(self, path: str) -> bool:
        return path in self.files

    def http_ok(self, url: str, timeout: float = 2.0) -> bool:
        return url in self.http

    def http_status(self, url: str, timeout: float = 2.0):
        self.status_calls.append(url)
        return self.http_codes.get(url)


def cmd(path: str, **table):
    """cmd('C:/x/git.exe', version=(0, 'git version 2.47.0', ''))"""
    return path, table


def machine_with(*pairs, **kw) -> FakeEnv:
    commands = {}
    for name, path, table in pairs:
        commands[name] = (path, table)
    return FakeEnv(commands=commands, **kw)


GIT = ("git", "C:/bin/git.exe", {("--version",): (0, "git version 2.47.0.windows.1\n", "")})
NODE = ("node", "C:/bin/node.exe", {("--version",): (0, "v20.17.0\n", "")})
NPM = ("npm", "C:/bin/npm.cmd", {("--version",): (0, "10.8.2\n", "")})
WINGET = ("winget", "C:/bin/winget.exe", {("--version",): (0, "v1.9.25200\n", "")})
SPECIFY = ("specify", "C:/bin/specify.exe", {("--version",): (0, "specify 1.5.1\n", "")})
UV = ("uv", "C:/bin/uv.exe", {("--version",): (0, "uv 0.9.0\n", "")})
PYTHON = ("python", "C:/Python313/python.exe", {("-c", "import sys;print('.'.join(map(str,sys.version_info[:3])))"): (0, "3.13.17\n", "")})


def make_project(root: Path, steps: dict | None = None, workflows: dict | None = None, initialized: bool = True) -> Path:
    """A fake Spec Kit project with the given installed steps/workflows ({id: version})."""
    root.mkdir(parents=True, exist_ok=True)
    if initialized:
        wf = root / ".specify" / "workflows"
        (wf / "steps").mkdir(parents=True, exist_ok=True)
        (wf / "steps" / "step-registry.json").write_text(json.dumps({"steps": {k: {"version": v} for k, v in (steps or {}).items()}}), encoding="utf-8")
        (wf / "workflow-registry.json").write_text(json.dumps({"workflows": {k: {"version": v} for k, v in (workflows or {}).items()}}), encoding="utf-8")
    return root


def tmpdir() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory()
