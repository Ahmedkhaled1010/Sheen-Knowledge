"""Tests for providers and the installer. Run: python -B -m unittest discover -s tools/sheen-ui/tests"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fakes import GIT, NODE, NPM, PYTHON, SPECIFY, UV, WINGET, REPO, FakeEnv, machine_with, make_project, tmpdir

from sheen_ui import providers
from sheen_ui.detect import Env, refresh_path
from sheen_ui.installer import Installer
from sheen_ui.providers import Ctx, Outcome, Runner
from sheen_ui.registry import Registry


class ScriptedRunner(Runner):
    """Records every command. `script(args, extra_env) -> (rc, output)` may also change the fake machine, like a real install would."""

    def __init__(self, env, script, secrets=lambda: []):
        super().__init__(env, secrets)
        self.script = script
        self.calls: list[dict] = []

    def run(self, args, cwd=None, extra_env=None, emit=None, timeout=None):
        self.calls.append({"args": list(args), "cwd": cwd, "env": dict(extra_env or {})})
        rc, out = self.script(list(args), dict(extra_env or {}))
        out = self.redact(out)
        for line in out.splitlines():
            if emit and line.strip():
                emit({"type": "output", "message": line})
        return rc, out


def add_tool(env: FakeEnv, name: str, path: str, table: dict) -> None:
    env.commands[name] = (path, table)


def events_of(inst: Installer, workflow: str, confirmed, **kw):
    events: list[dict] = []
    result = inst.run(workflow, confirmed, events.append, **kw)
    return result, events


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = Registry.load(REPO)

    def test_plan_lists_commands_sizes_and_secrets(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p")
            env = machine_with(WINGET, SPECIFY, UV, PYTHON)
            inst = Installer(self.reg, env, proj)
            plan = inst.plan("security-review")
            by = {s["item"]: s for s in plan["steps"]}
            self.assertIn("signed-database", by)
            self.assertIn("snapdist hub-update", " ".join(by["signed-database"]["commands"]))
            self.assertEqual(plan["install_secrets"], ["signing-passphrase"])
            self.assertTrue(any("never written to disk" in n for n in by["signed-database"]["notes"]))

    def test_a_ready_workflow_has_an_empty_plan(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"env-check": "0.1.0"}, workflows={"onboarding": "0.1.0"})
            plan = Installer(self.reg, machine_with(WINGET, SPECIFY, UV, GIT, NODE, NPM, PYTHON), proj).plan("onboarding")
            self.assertEqual((plan["to_install"], plan["steps"], plan["blockers"]), ([], [], []))

    def test_manual_items_are_never_in_the_install_plan(self):
        with tmpdir() as d:
            plan = Installer(self.reg, machine_with(WINGET, SPECIFY, UV, GIT, NODE, NPM), make_project(Path(d) / "p")).plan("code-review")
            self.assertIn("claude", plan["manual"])
            self.assertNotIn("claude", [s["item"] for s in plan["steps"]])


class InstallFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = Registry.load(REPO)

    def machine(self):
        env = machine_with(WINGET, SPECIFY, UV, PYTHON)
        return env

    def script(self, env, log=None):
        def run(args, extra_env):
            if args[:2] == ["winget", "install"]:
                pid = args[args.index("--id") + 1]
                if pid == "Git.Git":
                    add_tool(env, "git", "C:/bin/git.exe", GIT[2])
                elif pid == "OpenJS.NodeJS.LTS":
                    add_tool(env, "node", "C:/bin/node.exe", NODE[2]); add_tool(env, "npm", "C:/bin/npm.cmd", NPM[2])
                return 0, "Successfully installed"
            if args[:3] == ["npm", "install", "-g"]:
                add_tool(env, "ocr", "C:/bin/ocr.cmd", {("--version",): (0, "1.14.11\n", "")})
                return 0, "added 1 package"
            return 1, "unexpected: " + " ".join(args)
        return run

    def test_only_confirmed_items_are_installed_and_unconfirmed_are_untouched(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"code-review": "0.1.0"}, workflows={"code-review": "1.0.0"})
            env = self.machine()
            runner = ScriptedRunner(env, self.script(env))
            inst = Installer(self.reg, env, proj, runner=runner)
            result, events = events_of(inst, "code-review", ["git"])
            ran = [c["args"][3] for c in runner.calls if c["args"][:2] == ["winget", "install"]]
            self.assertEqual(ran, ["Git.Git"], "only the confirmed item was installed")
            self.assertEqual(result["installed"], ["git"])
            self.assertEqual(result["skipped"].get("node"), "not confirmed")
            self.assertFalse(result["ok"]); self.assertFalse(result["ready"])

    def test_nothing_is_installed_without_confirmation(self):
        with tmpdir() as d:
            env = self.machine(); runner = ScriptedRunner(env, self.script(env))
            result, _ = events_of(Installer(self.reg, env, make_project(Path(d) / "p"), runner=runner), "code-review", None)
            self.assertEqual(runner.calls, [])
            self.assertEqual(result["installed"], [])

    def test_dependencies_are_installed_in_order_and_shared_ones_once(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"code-review": "0.1.0"}, workflows={"code-review": "1.0.0"})
            env = self.machine(); runner = ScriptedRunner(env, self.script(env))
            inst = Installer(self.reg, env, proj, runner=runner)
            plan = inst.plan("code-review")
            result, events = events_of(inst, "code-review", plan["to_install"])
            order = [e["item"] for e in events if e["type"] == "item_done"]
            self.assertEqual(order, ["git", "node", "ocr"], "dependency order; npm arrives with Node, so it is not installed separately")
            self.assertNotIn("npm", plan["to_install"])
            self.assertNotIn("npm", plan["manual"], "npm comes with Node.js: the user is not told to install it by hand")
            self.assertLess(order.index("node"), order.index("ocr"))
            self.assertEqual(sum(1 for c in runner.calls if c["args"][:2] == ["winget", "install"] and "OpenJS.NodeJS.LTS" in c["args"]), 1)
            self.assertIn("claude", result["remaining"]["manual"], "Claude Code is left for the user")
            self.assertFalse(result["ready"])
            self.assertIn("ocr-plugin", result["skipped"], "the plugin needs Claude Code, which is not installed")

    def test_an_item_that_became_present_meanwhile_is_not_reinstalled(self):
        """Installing Node also provides npm, so the confirmed npm item must be skipped, not installed a second time."""
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"code-review": "0.1.0"}, workflows={"code-review": "1.0.0"})
            env = machine_with(WINGET, SPECIFY, UV, PYTHON, GIT)
            runner = ScriptedRunner(env, self.script(env))
            inst = Installer(self.reg, env, proj, runner=runner)
            plan = inst.plan("code-review")
            result, events = events_of(inst, "code-review", plan["to_install"])
            winget_calls = [c for c in runner.calls if c["args"][:2] == ["winget", "install"]]
            self.assertEqual(len(winget_calls), 1, "one winget call for Node, none for npm")
            self.assertEqual(result["installed"], ["node", "ocr"])
            self.assertEqual(inst.plan("code-review")["items"][[i["id"] for i in inst.plan("code-review")["items"]].index("npm")]["status"], "present")

    def test_an_item_provided_by_an_earlier_install_is_detected_again_and_skipped(self):
        """Just-in-time re-detection: here the Node installer also drops in `ocr`, which is still on the confirmed list."""
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"code-review": "0.1.0"}, workflows={"code-review": "1.0.0"})
            env = machine_with(WINGET, SPECIFY, UV, PYTHON, GIT)
            base = self.script(env)
            def run(args, extra):
                rc, out = base(args, extra)
                if args[:2] == ["winget", "install"] and "OpenJS.NodeJS.LTS" in args:
                    add_tool(env, "ocr", "C:/bin/ocr.cmd", {("--version",): (0, "1.14.11\n", "")})   # a side effect nobody planned for
                return rc, out
            runner = ScriptedRunner(env, run)
            inst = Installer(self.reg, env, proj, runner=runner)
            plan = inst.plan("code-review")
            self.assertIn("ocr", plan["to_install"])                      # it IS on the list when the plan is made
            result, events = events_of(inst, "code-review", plan["to_install"])
            self.assertFalse(any(c["args"][:2] == ["npm", "install"] for c in runner.calls), "never reinstalled")
            self.assertTrue(any(e["type"] == "item_skipped" and e["item"] == "ocr" and "Already installed" in e["message"] for e in events))

    def test_winget_installs_per_user_first_then_asks_before_machine_scope(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"release-record": "0.1.0"}, workflows={"release-status": "0.1.0"})
            env = self.machine()
            def run(args, extra):
                if "--scope" in args:
                    return 1, "No applicable installer found for scope user"
                add_tool(env, "git", "C:/bin/git.exe", GIT[2]); return 0, "ok"
            runner = ScriptedRunner(env, run)
            inst = Installer(self.reg, env, proj, runner=runner)
            result, events = events_of(inst, "release-status", ["git"])
            self.assertIn("--scope", runner.calls[0]["args"])
            self.assertEqual(result["failed"]["needs"], "machine-scope", "it asks instead of silently elevating")
            self.assertEqual(len(runner.calls), 1)
            result2, _ = events_of(inst, "release-status", ["git"], allow_machine_scope=["git"])
            self.assertNotIn("--scope", runner.calls[1]["args"], "after your confirmation the machine-wide install is allowed")
            self.assertEqual(result2["installed"], ["git"])

    def test_winget_already_installed_exit_code_is_success_when_it_verifies(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"release-record": "0.1.0"}, workflows={"release-status": "0.1.0"})
            env = self.machine()
            def run(args, extra):
                add_tool(env, "git", "C:/bin/git.exe", GIT[2]); return -1978335189, "already installed"
            result, _ = events_of(Installer(self.reg, env, proj, runner=ScriptedRunner(env, run)), "release-status", ["git"])
            self.assertEqual(result["installed"], ["git"])

    def test_installed_but_not_visible_asks_for_a_restart(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"release-record": "0.1.0"}, workflows={"release-status": "0.1.0"})
            env = self.machine()
            result, _ = events_of(Installer(self.reg, env, proj, runner=ScriptedRunner(env, lambda a, e: (0, "ok"))), "release-status", ["git"])
            self.assertEqual(result["failed"]["needs"], "restart")
            self.assertFalse(result["ready"], "never claims ready when verification failed")

    def test_failure_stops_by_default_and_dependents_are_skipped(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"code-review": "0.1.0"}, workflows={"code-review": "1.0.0"})
            env = self.machine()
            runner = ScriptedRunner(env, lambda a, e: (1, "network down"))
            result, events = events_of(Installer(self.reg, env, proj, runner=runner), "code-review", ["git", "node", "npm", "ocr"])
            self.assertEqual(result["failed"]["item"], "git")
            self.assertEqual(len([c for c in runner.calls]), 1, "nothing else is attempted after a failure")
            self.assertFalse(result["ok"])

    def test_retry_and_skip_choices(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"release-record": "0.1.0"}, workflows={"release-status": "0.1.0"})
            env = self.machine(); attempts = []
            def run(args, extra):
                attempts.append(1)
                if len(attempts) < 2:
                    return 1, "flaky"
                add_tool(env, "git", "C:/bin/git.exe", GIT[2]); return 0, "ok"
            inst = Installer(self.reg, env, proj, runner=ScriptedRunner(env, run))
            result = inst.run("release-status", ["git"], None, on_failure=lambda i, o: "retry")
            self.assertEqual(result["installed"], ["git"]); self.assertEqual(len(attempts), 2)
            env2 = self.machine()
            inst2 = Installer(self.reg, env2, proj, runner=ScriptedRunner(env2, lambda a, e: (1, "nope")))
            result2 = inst2.run("release-status", ["git"], None, on_failure=lambda i, o: "skip")
            self.assertIsNone(result2["failed"]); self.assertIn("git", result2["skipped"]); self.assertFalse(result2["ready"])

    def test_exceptions_in_a_provider_become_failures(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"release-record": "0.1.0"}, workflows={"release-status": "0.1.0"})
            env = self.machine()
            def boom(args, extra):
                raise RuntimeError("disk exploded")
            result, _ = events_of(Installer(self.reg, env, proj, runner=ScriptedRunner(env, boom)), "release-status", ["git"])
            self.assertIn("RuntimeError", result["failed"]["message"])


class SecretTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = Registry.load(REPO)

    def ctx(self, root, secrets, runner_script):
        env = machine_with(WINGET, SPECIFY, UV, PYTHON)
        runner = ScriptedRunner(env, runner_script, secrets=lambda: list(secrets.values()))
        return Ctx(Path(root), env, self.reg, runner, Path(root) / "proj", secrets), runner

    def test_signing_database_uses_the_passphrase_only_through_the_environment(self):
        with tmpdir() as d:
            root = Path(d)
            (root / "tools/security-review/vendor/cve-engine").mkdir(parents=True)
            secret = "hunter2-very-secret"
            def script(args, extra):
                self.assertNotIn(secret, " ".join(args), "the passphrase is never on a command line")
                if "keygen" in args:
                    Path(args[args.index("--key-out") + 1]).write_text("key", encoding="utf-8")
                    return 0, f"key created with {secret}"
                return 0, f"updated using {secret}"
            ctx, runner = self.ctx(root, {"signing-passphrase": secret}, script)
            events = []
            with mock.patch.object(providers, "_check_verify", lambda c, i, m="": Outcome(True, m)):
                out = providers.SigningDatabase().run({"id": "signed-database", "title": "DB"}, ctx, events.append)
            self.assertTrue(out.ok)
            self.assertTrue(all(c["env"].get("SNAPDIST_KEY_PASSPHRASE") == secret for c in runner.calls))
            self.assertNotIn(secret, json.dumps(events), "output lines are redacted")
            self.assertTrue(any("***" in e.get("message", "") for e in events))
            hub = (root / "tools/security-review/data/hub.json").read_bytes()
            self.assertFalse(hub.startswith(b"\xef\xbb\xbf"), "no byte-order mark (Python could not read it)")
            self.assertNotIn(secret.encode(), hub)
            self.assertEqual(json.loads(hub)["ecosystems"], ["NuGet", "npm"])
            store_cfg = json.loads((root / "tools/security-review/config/snapshot-store.json").read_bytes())
            self.assertIn("trust", store_cfg)
            for f in (root / "tools/security-review").rglob("*"):
                if f.is_file():
                    self.assertNotIn(secret.encode(), f.read_bytes())

    def test_signing_database_asks_for_the_passphrase_when_missing(self):
        with tmpdir() as d:
            ctx, runner = self.ctx(Path(d), {}, lambda a, e: (0, ""))
            out = providers.SigningDatabase().run({"id": "signed-database", "title": "DB"}, ctx, lambda e: None)
            self.assertEqual((out.ok, out.needs), (False, "secret:signing-passphrase"))
            self.assertEqual(runner.calls, [])

    def test_existing_key_is_reused(self):
        with tmpdir() as d:
            root = Path(d)
            (root / "tools/security-review/vendor/cve-engine").mkdir(parents=True)
            (root / "tools/security-review/data").mkdir(parents=True); (root / "tools/security-review/data/hub.pem").write_text("old", encoding="utf-8")
            ctx, runner = self.ctx(root, {"signing-passphrase": "pw"}, lambda a, e: (0, ""))
            with mock.patch.object(providers, "_check_verify", lambda c, i, m="": Outcome(True, m)):
                providers.SigningDatabase().run({"id": "signed-database", "title": "DB"}, ctx, lambda e: None)
            self.assertFalse(any("keygen" in c["args"] for c in runner.calls), "an existing key is never replaced")

    def test_runner_redaction(self):
        r = Runner(FakeEnv(), lambda: ["s3cr3t", ""])
        self.assertEqual(r.redact("token=s3cr3t and s3cr3t"), "token=*** and ***")


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = Registry.load(REPO)

    def zip_bytes(self, names):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n in names:
                z.writestr(n, "x")
        return buf.getvalue()

    def ctx(self, root, blob, checksum=None, win=False):
        env = machine_with(WINGET)
        algo = "sha512"
        good = hashlib.sha512(blob).hexdigest()
        def fetch(url):
            return (checksum or good).encode() + b"  file.zip" if url.endswith(".sha512") else blob
        runner = ScriptedRunner(env, lambda a, e: (0, ""))
        return Ctx(Path(root), env, self.reg, runner, Path(root) / "p", {}, tools_home=Path(root) / "tools", fetch=fetch), env

    def test_verified_download_is_unpacked_and_offers_to_persist_the_path(self):
        with tmpdir() as d:
            blob = self.zip_bytes(["apache-maven-3.9.9/bin/mvn.cmd", "apache-maven-3.9.9/lib/a.jar"])
            ctx, env = self.ctx(d, blob)
            add_tool(env, "mvn", "C:/mvn.cmd", {("-v",): (0, "Apache Maven 3.9.9", "")})
            item = {"id": "maven", "title": "Maven", "install": {"provider": "download-zip", "source": "maven", "version": "3.9.9"}}
            with mock.patch.object(providers, "persist_user_path") as persist:
                out = providers.DownloadZip().run(item, ctx, lambda e: None)
                self.assertTrue(out.ok, out.message)
                self.assertTrue((Path(d) / "tools/apache-maven-3.9.9/bin/mvn.cmd").exists())
                self.assertEqual(out.followup["kind"], "persist-path")
                persist.assert_not_called()                       # the user's PATH is NOT changed without agreement
                ctx.persist_path.add("maven")
                providers.DownloadZip().run({**item}, ctx, lambda e: None)
                persist.assert_called_once()

    def test_a_download_that_fails_its_checksum_installs_nothing(self):
        with tmpdir() as d:
            blob = self.zip_bytes(["apache-maven-3.9.9/bin/mvn.cmd"])
            ctx, env = self.ctx(d, blob, checksum="0" * 128)
            out = providers.DownloadZip().run({"id": "maven", "title": "Maven", "install": {"provider": "download-zip", "source": "maven"}}, ctx, lambda e: None)
            self.assertFalse(out.ok)
            self.assertIn("check", out.message)
            self.assertFalse((Path(d) / "tools").exists(), "nothing was unpacked")

    def test_an_archive_with_an_unsafe_path_is_refused(self):
        with tmpdir() as d:
            blob = self.zip_bytes(["apache-maven-3.9.9/../../evil.txt"])
            ctx, env = self.ctx(d, blob)
            out = providers.DownloadZip().run({"id": "maven", "title": "Maven", "install": {"provider": "download-zip", "source": "maven"}}, ctx, lambda e: None)
            self.assertFalse(out.ok)
            self.assertIn("unsafe path", out.message, "refused for the right reason, not by accident")
            self.assertFalse((Path(d) / "evil.txt").exists())
            self.assertFalse((Path(d) / "tools" / "apache-maven-3.9.9").exists(), "nothing was installed")

    def test_download_errors_are_reported_without_details_that_could_leak(self):
        with tmpdir() as d:
            ctx, env = self.ctx(d, b"")
            def boom(url): raise OSError("secret-host unreachable")
            ctx.fetch = boom
            out = providers.DownloadZip().run({"id": "maven", "title": "Maven", "install": {"provider": "download-zip", "source": "maven"}}, ctx, lambda e: None)
            self.assertFalse(out.ok)
            self.assertNotIn("secret-host", out.message)


class MiscProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = Registry.load(REPO)

    def ctx(self, root):
        env = machine_with(WINGET, SPECIFY)
        return Ctx(Path(root), env, self.reg, ScriptedRunner(env, lambda a, e: (0, "")), Path(root) / "p", {}, laya_home=Path(root) / "laya"), env

    def test_speckit_component_commands(self):
        with tmpdir() as d:
            ctx, _ = self.ctx(d)
            comp = providers.SpeckitComponent()
            step = {"id": "step:x", "title": "x", "install": {"type": "step", "id": "x", "source": "S", "action": "install"}}
            self.assertEqual(comp.commands(step, ctx), [["specify", "workflow", "step", "add", "x", "--dev", "S"]])
            step["install"]["action"] = "update"
            self.assertEqual(comp.commands(step, ctx), [["specify", "workflow", "step", "add", "x", "--dev", "S", "--force"]])
            wf = {"id": "workflow:w", "title": "w", "install": {"type": "workflow", "id": "w", "source": "W", "action": "update"}}
            self.assertEqual(comp.commands(wf, ctx), [["specify", "workflow", "remove", "w"], ["specify", "workflow", "add", "W"]], "workflow add has no --force, so an update is remove then add")

    def test_manual_items_are_never_run(self):
        with tmpdir() as d:
            ctx, _ = self.ctx(d)
            out = providers.Manual().run({"id": "claude", "title": "Claude Code", "instructions": "Install it"}, ctx, lambda e: None)
            self.assertEqual((out.ok, out.needs, out.message), (False, "manual", "Install it"))

    def test_laya_plan_blocks_when_the_disk_is_too_small(self):
        with tmpdir() as d:
            ctx, _ = self.ctx(d)
            fake = mock.Mock(free=500 * 1024 * 1024)
            with mock.patch.object(providers.shutil, "disk_usage", return_value=fake):
                plan = providers.Laya().plan({"id": "laya", "title": "Laya", "size_mb": 2300}, ctx)
            self.assertIn("MB free", plan["blocker"])
            ok = mock.Mock(free=50 * 1024 * 1024 * 1024)
            with mock.patch.object(providers.shutil, "disk_usage", return_value=ok):
                self.assertIsNone(providers.Laya().plan({"id": "laya", "title": "Laya", "size_mb": 2300}, ctx)["blocker"])

    def test_every_registry_install_provider_exists(self):
        for tid, t in self.reg.tools.items():
            prov = (t.get("install") or {}).get("provider")
            if prov:
                self.assertIn(prov, providers.PROVIDERS, f"{tid} uses an unknown provider {prov!r}")


@unittest.skipUnless(shutil.which("specify"), "needs the real specify CLI")
class RealSpecKitInstallTest(unittest.TestCase):
    """Installs real Spec Kit components into a throwaway project, end to end, with the real runner."""

    def test_install_a_workflow_into_a_new_project_then_nothing_more_to_do(self):
        reg = Registry.load(REPO)
        env = Env(REPO); refresh_path(env)
        with tmpdir() as d:
            proj = Path(d) / "project"; proj.mkdir()
            inst = Installer(reg, env, proj)
            plan = inst.plan("onboarding")
            self.assertEqual(plan["to_install"][0], "speckit-project")
            result, events = events_of(inst, "onboarding", plan["to_install"])
            self.assertTrue(result["ready"], json.dumps(result)[:600])
            self.assertTrue((proj / ".specify").is_dir())
            names = [e["item"] for e in events if e["type"] == "item_done"]
            self.assertEqual(names, ["speckit-project", "step:env-check", "workflow:onboarding"])
            again = inst.plan("onboarding")
            self.assertTrue(again["ready"]); self.assertEqual(again["to_install"], [], "idempotent: a second plan has nothing to install")
            result2, events2 = events_of(inst, "onboarding", [])
            self.assertEqual(result2["installed"], [])


if __name__ == "__main__":
    unittest.main()
