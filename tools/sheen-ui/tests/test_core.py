"""Tests for versions, registry, detection and the resolver. Run: python -B -m unittest discover -s tools/sheen-ui/tests"""

from __future__ import annotations

import unittest
from pathlib import Path

from fakes import GIT, NODE, NPM, PYTHON, SPECIFY, UV, WINGET, FakeEnv, REPO, machine_with, make_project, tmpdir

from sheen_ui import versions
from sheen_ui.detect import detect
from sheen_ui.registry import Registry
from sheen_ui.resolver import resolve, toolchains_for_project


def status_of(plan, item_id):
    return next(i for i in plan["items"] if i["id"] == item_id)["status"]


def ids(plan):
    return [i["id"] for i in plan["items"]]


class VersionTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(versions.parse("2.47.0.windows.1"), (2, 47, 0))
        self.assertEqual(versions.parse("v20.17.0"), (20, 17, 0))
        self.assertEqual(versions.parse("17"), (17,))
        self.assertEqual(versions.parse(""), ())
        self.assertEqual(versions.parse(None), ())
        self.assertEqual(versions.parse("abc"), ())

    def test_at_least(self):
        self.assertTrue(versions.at_least("2.47.0.windows.1", "2.41"))
        self.assertTrue(versions.at_least("2.41", "2.41"))
        self.assertFalse(versions.at_least("2.40.9", "2.41"))
        self.assertTrue(versions.at_least("17.0.2", "17"))
        self.assertFalse(versions.at_least("11", "17"))
        self.assertTrue(versions.at_least("1.0", "1"), "missing trailing parts count as zero")
        self.assertTrue(versions.at_least(None, None), "no minimum means anything is fine")
        self.assertFalse(versions.at_least(None, "1.0"), "an unknown version never satisfies a minimum")
        self.assertTrue(versions.at_least("3.10", "3.9"), "compares numbers, not text")


class RegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = Registry.load(REPO)

    def test_real_registry_is_consistent(self):
        self.assertEqual(self.reg.check(), [])

    def test_loads_workflows_and_bundles(self):
        self.assertGreaterEqual(len(self.reg.workflows), 30)
        self.assertIn("sheen-core", self.reg.bundles)
        self.assertIn("code-review", self.reg.bundles["sheen-core"].workflows)
        self.assertIn("sheen-core", self.reg.workflows["code-review"].bundles)

    def test_step_types_follow_workflow_calls(self):
        types, called = self.reg.step_types("release-stage-verify")
        self.assertIn("acceptance-check", types)          # inside acceptance-verification, called by this workflow
        self.assertIn("build-test", types)                # inside regression-run
        self.assertEqual(called, {"regression-run", "acceptance-verification"})
        self.assertNotIn("gate", types, "built-in steps are not custom step types")

    def test_unknown_workflow(self):
        with self.assertRaises(Exception):
            self.reg.workflow("nope")

    def test_problems_are_reported(self):
        with tmpdir() as d:
            root = Path(d)
            (root / "registry").mkdir()
            (root / "registry/tools.yml").write_text("tools:\n  a: {title: A, detect: {command: a}, needs: [b]}\n  b: {title: B, detect: {command: b}, needs: [a]}\n  c: {title: C, needs: [zzz]}\n", encoding="utf-8")
            (root / "registry/steps.yml").write_text("steps:\n  s1: [nope]\nbuiltin: [gate]\n", encoding="utf-8")
            (root / "workflows/w").mkdir(parents=True); (root / "bundles").mkdir()
            (root / "workflows/w/workflow.yml").write_text("workflow: {id: w, name: W}\nsteps:\n  - {id: x, type: s2}\n  - {id: g, type: gate}\nx-sheen: {requires: {extra: [qqq]}}\n", encoding="utf-8")
            issues = " | ".join(Registry.load(root).check())
            self.assertIn("unknown tool 'zzz'", issues)
            self.assertIn("has no detect rule", issues)
            self.assertIn("requires unknown tool 'nope'", issues)
            self.assertIn("'s2' that is not listed", issues)
            self.assertIn("names unknown tool 'qqq'", issues)
            self.assertIn("dependency cycle", issues)

    def test_summary_falls_back_to_the_readme(self):
        with tmpdir() as d:
            root = Path(d)
            for sub in ("registry", "bundles", "workflows/w"):
                (root / sub).mkdir(parents=True, exist_ok=True)
            (root / "registry/tools.yml").write_text("tools: {}\n", encoding="utf-8")
            (root / "registry/steps.yml").write_text("steps: {}\nbuiltin: []\n", encoding="utf-8")
            (root / "workflows/w/workflow.yml").write_text("workflow: {id: w, name: W}\nsteps: []\n", encoding="utf-8")
            (root / "workflows/w/README.md").write_text("# W\n\nThis workflow does a thing.\nIt spans lines.\n\n## More\nignored\n", encoding="utf-8")
            wf = Registry.load(root).workflow("w")
            self.assertEqual(wf.description, "This workflow does a thing. It spans lines.")
            self.assertEqual(wf.title, "W")
            self.assertEqual(wf.category, "General")

    def test_empty_placeholder_workflows_are_skipped(self):
        self.assertNotIn("bug-fix", self.reg.workflows)


class DetectTests(unittest.TestCase):
    def tool(self, **detect_rule):
        return {"detect": detect_rule}

    def test_command_with_version(self):
        env = machine_with(GIT)
        d = detect({"detect": {"command": "git", "args": ["--version"], "pattern": r"git version (\d+\.\d+(?:\.\d+)?)"}, "min_version": "2.41"}, env)
        self.assertEqual((d.status, d.version), ("present", "2.47.0"))

    def test_outdated(self):
        env = machine_with(("git", "C:/bin/git.exe", {("--version",): (0, "git version 2.30.1", "")}))
        d = detect({"detect": {"command": "git", "args": ["--version"], "pattern": r"git version (\d+\.\d+(?:\.\d+)?)"}, "min_version": "2.41"}, env)
        self.assertEqual(d.status, "outdated")
        self.assertIn("2.41", d.detail)

    def test_missing_command(self):
        d = detect({"detect": {"command": "git", "args": ["--version"], "pattern": "(.*)"}}, machine_with())
        self.assertEqual(d.status, "missing")

    def test_windows_store_python_shim_does_not_count(self):
        env = machine_with(("python", "C:/Users/x/AppData/Local/Microsoft/WindowsApps/python.exe", {("-c", "x"): (0, "3.13.0", "")}))
        d = detect({"detect": {"command": "python", "args": ["-c", "x"], "pattern": r"(\d+\.\d+\.\d+)", "reject_path": "WindowsApps"}}, env)
        self.assertEqual(d.status, "missing")

    def test_real_python_after_the_store_shim_is_found(self):
        """Found on the real machine: the Store shim is first on PATH and the real python.exe comes later."""
        shim, real = "C:/Users/x/AppData/Local/Microsoft/WindowsApps/python.exe", "C:/Python313/python.exe"
        ver = ("-c", "import sys;print('.'.join(map(str,sys.version_info[:3])))")
        env = FakeEnv(commands={"python": (real, {ver: (0, "3.13.17\n", "")})})
        env.extra_paths["python"] = [shim, real]
        d = detect({"detect": {"command": "python", "args": list(ver), "pattern": r"(\d+\.\d+\.\d+)", "reject_path": "WindowsApps"}, "min_version": "3.10"}, env)
        self.assertEqual((d.status, d.version), ("present", "3.13.17"))
        env2 = FakeEnv(commands={}); env2.extra_paths["python"] = [shim]
        self.assertEqual(detect({"detect": {"command": "python", "args": list(ver), "pattern": r"(\d+\.\d+\.\d+)", "reject_path": "WindowsApps"}}, env2).status, "missing")

    def test_java_prints_its_version_on_stderr(self):
        env = machine_with(("java", "C:/jdk/java.exe", {("-version",): (0, "", 'openjdk version "21.0.5" 2024-10-15')}))
        d = detect({"detect": {"command": "java", "args": ["-version"], "pattern": r'version "(\d+(?:\.\d+)*)', "stream": "both"}, "min_version": "17"}, env)
        self.assertEqual((d.status, d.version), ("present", "21.0.5"))
        env = machine_with(("java", "C:/jdk/java.exe", {("-version",): (0, "", 'java version "11.0.2"')}))
        self.assertEqual(detect({"detect": {"command": "java", "args": ["-version"], "pattern": r'version "(\d+(?:\.\d+)*)', "stream": "both"}, "min_version": "17"}, env).status, "outdated")

    def test_unreadable_version_is_not_present(self):
        env = machine_with(("node", "C:/n.exe", {("--version",): (0, "weird output", "")}))
        self.assertEqual(detect({"detect": {"command": "node", "args": ["--version"], "pattern": r"v(\d+\.\d+\.\d+)"}}, env).status, "missing")

    def test_contains(self):
        env = machine_with(("claude", "C:/c.exe", {("plugin", "list"): (0, "open-code-review@open-code-review enabled", "")}))
        self.assertEqual(detect({"detect": {"command": "claude", "args": ["plugin", "list"], "contains": "open-code-review@open-code-review"}}, env).status, "present")
        env = machine_with(("claude", "C:/c.exe", {("plugin", "list"): (0, "postman", "")}))
        self.assertEqual(detect({"detect": {"command": "claude", "args": ["plugin", "list"], "contains": "open-code-review@open-code-review"}}, env).status, "missing")

    def test_python_import(self):
        env = FakeEnv(commands={"python": ("C:/Python313/python.exe", {("*",): (0, "", "")})})
        self.assertEqual(detect({"detect": {"python_import": "cryptography"}}, env).status, "present")
        self.assertEqual(detect({"detect": {"python_import": "cryptography"}}, FakeEnv()).status, "missing")

    def test_file_env_http_and_repo_file(self):
        env = FakeEnv(files={"C:/Chrome/chrome.exe"}, environ={"TOKEN": "x"}, http={"http://127.0.0.1:8000/health"})
        self.assertEqual(detect({"detect": {"file": ["C:/nope.exe", "C:/Chrome/chrome.exe"]}}, env).status, "present")
        self.assertEqual(detect({"detect": {"file": ["C:/nope.exe"]}}, env).status, "missing")
        self.assertEqual(detect({"detect": {"env": "TOKEN"}}, env).status, "present")
        self.assertEqual(detect({"detect": {"env": "OTHER"}}, env).status, "needs_input")
        self.assertEqual(detect({"detect": {"http": "http://127.0.0.1:8000/health"}}, env).status, "present")
        self.assertEqual(detect({"detect": {"http": "http://127.0.0.1:9/"}}, env).status, "missing")
        self.assertEqual(detect({"detect": {"file_exists": "registry/tools.yml"}}, env).status, "present")
        self.assertEqual(detect({"detect": {"file_exists": "registry/nothing.yml"}}, env).status, "missing")

    def test_no_rule(self):
        self.assertEqual(detect({}, FakeEnv()).status, "missing")


class ToolchainTests(unittest.TestCase):
    def test_dotnet(self):
        with tmpdir() as d:
            (Path(d) / "api").mkdir(); (Path(d) / "api/App.csproj").write_text("", encoding="utf-8")
            ids_, stacks = toolchains_for_project(Path(d))
            self.assertEqual(ids_, ["dotnet"])
            self.assertEqual(stacks[0]["stack"], "dotnet")

    def test_maven_with_and_without_wrapper(self):
        with tmpdir() as d:
            (Path(d) / "pom.xml").write_text("", encoding="utf-8")
            self.assertEqual(toolchains_for_project(Path(d))[0], ["java", "maven"])
            (Path(d) / "mvnw.cmd").write_text("", encoding="utf-8")
            self.assertEqual(toolchains_for_project(Path(d))[0], ["java"], "a wrapper replaces the global Maven")

    def test_gradle_wrapper(self):
        with tmpdir() as d:
            (Path(d) / "build.gradle.kts").write_text("", encoding="utf-8")
            self.assertEqual(toolchains_for_project(Path(d))[0], ["java", "gradle"])
            (Path(d) / "gradlew").write_text("", encoding="utf-8")
            self.assertEqual(toolchains_for_project(Path(d))[0], ["java"])

    def test_angular_with_karma_suggests_chrome(self):
        with tmpdir() as d:
            (Path(d) / "angular.json").write_text("{}", encoding="utf-8")
            (Path(d) / "package.json").write_text('{"devDependencies": {"karma": "x"}}', encoding="utf-8")
            self.assertEqual(toolchains_for_project(Path(d))[0], ["node", "npm", "chrome"])
            (Path(d) / "package.json").write_text("{}", encoding="utf-8")
            self.assertEqual(toolchains_for_project(Path(d))[0], ["node", "npm"])

    def test_nested_and_skipped_folders(self):
        with tmpdir() as d:
            (Path(d) / "node_modules/x").mkdir(parents=True); (Path(d) / "node_modules/x/pom.xml").write_text("", encoding="utf-8")
            (Path(d) / "svc").mkdir(); (Path(d) / "svc/pom.xml").write_text("", encoding="utf-8")
            (Path(d) / "svc/module").mkdir(); (Path(d) / "svc/module/pom.xml").write_text("", encoding="utf-8")
            ids_, stacks = toolchains_for_project(Path(d))
            self.assertEqual([s["path"] for s in stacks], ["svc"], "node_modules skipped, child modules covered by their parent")

    def test_empty_or_missing_folder(self):
        self.assertEqual(toolchains_for_project(Path("Z:/does/not/exist")), ([], []))


class ResolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = Registry.load(REPO)

    def healthy(self, **kw):
        return machine_with(WINGET, GIT, NODE, NPM, PYTHON, SPECIFY, UV, **kw)

    def test_a_workflow_with_no_extra_needs_asks_for_nothing_else(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"env-check": {"version": "0.1.0"}.get("version")}, workflows={"onboarding": "0.1.0"})
            plan = resolve(self.reg, "onboarding", proj, self.healthy())
            self.assertTrue(plan["ready"], plan["items"])
            self.assertEqual(plan["to_install"], [])
            self.assertNotIn("ocr", ids(plan), "dependencies of workflows that were not selected never appear")
            self.assertNotIn("laya", ids(plan))

    def test_code_review_needs_its_tools_in_dependency_order(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p")
            plan = resolve(self.reg, "code-review", proj, machine_with(WINGET, SPECIFY, UV))
            order = ids(plan)
            for tool in ("git", "node", "npm", "ocr", "claude", "ocr-plugin"):
                self.assertIn(tool, order)
            self.assertLess(order.index("winget"), order.index("git"))
            self.assertLess(order.index("node"), order.index("npm"))
            self.assertLess(order.index("npm"), order.index("ocr"))
            self.assertLess(order.index("claude"), order.index("ocr-plugin"))
            self.assertIn("claude", plan["manual"], "Claude Code cannot be installed automatically")
            self.assertNotIn("claude", plan["to_install"])
            self.assertFalse(plan["ready"])

    def test_present_tools_are_not_reinstalled(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", workflows={"release-status": "0.1.0"}, steps={"release-record": "0.1.0"})
            plan = resolve(self.reg, "release-status", proj, self.healthy())
            self.assertEqual(status_of(plan, "git"), "present")
            self.assertNotIn("git", plan["to_install"])
            self.assertTrue(plan["ready"])

    def test_shared_dependencies_appear_once_with_every_reason(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p")
            plan = resolve(self.reg, "release-stage-define", proj, machine_with(WINGET, SPECIFY))
            self.assertEqual(ids(plan).count("git"), 1)
            git = next(i for i in plan["items"] if i["id"] == "git")
            self.assertIn("step release-record", git["why"])

    def test_an_install_prerequisite_does_not_block_when_nothing_needs_installing(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p")
            env = machine_with(SPECIFY, UV)                   # winget is broken or absent, but specify and uv are installed
            plan = resolve(self.reg, "onboarding", proj, env)
            winget = next(i for i in plan["items"] if i["id"] == "winget")
            self.assertNotEqual(winget["status"], "present")
            self.assertTrue(winget["optional"], "shown, but not required")
            self.assertNotIn("winget", plan["manual"])
            self.assertNotIn("winget", plan["to_install"])

    def test_an_install_prerequisite_is_still_required_when_something_must_be_installed_with_it(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p")
            plan = resolve(self.reg, "onboarding", proj, machine_with())      # nothing installed: uv and specify are needed, and winget installs uv
            winget = next(i for i in plan["items"] if i["id"] == "winget")
            self.assertFalse(winget["optional"])
            self.assertIn("winget", plan["manual"] + plan["to_install"])
            plan = resolve(self.reg, "onboarding", proj, machine_with(SPECIFY))  # specify present: uv (only needed to install it) and, through it, winget are not required
            by = {i["id"]: i for i in plan["items"]}
            self.assertTrue(by["uv"]["optional"] and by["winget"]["optional"])

    def test_secret_requirements_ask_for_input(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p")
            plan = resolve(self.reg, "backlog-refinement", proj, self.healthy())
            self.assertEqual(plan["needs_input"], ["azure-devops-pat-read"])
            self.assertFalse(plan["ready"])
            env = self.healthy(); env.environ["AZURE_DEVOPS_PAT"] = "x"
            self.assertEqual(resolve(self.reg, "backlog-refinement", proj, env)["needs_input"], [])

    def test_toolchains_come_from_the_project(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p"); (proj / "pom.xml").write_text("", encoding="utf-8")
            plan = resolve(self.reg, "pr-gate", proj, self.healthy())
            self.assertIn("java", ids(plan)); self.assertIn("maven", ids(plan))
            self.assertNotIn("dotnet", ids(plan), "only the stacks that are really in the project")
            self.assertEqual(plan["stacks"][0]["stack"], "maven")
            (proj / "mvnw.cmd").write_text("", encoding="utf-8")
            self.assertNotIn("maven", ids(resolve(self.reg, "pr-gate", proj, self.healthy())))

    def test_uninitialized_project_installs_spec_kit_first(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", initialized=False)
            plan = resolve(self.reg, "onboarding", proj, self.healthy())
            self.assertEqual(status_of(plan, "speckit-project"), "missing")
            order = plan["to_install"]
            self.assertEqual(order[0], "speckit-project")
            self.assertIn("step:env-check", order); self.assertIn("workflow:onboarding", order)
            self.assertLess(order.index("step:env-check"), order.index("workflow:onboarding"))

    def test_outdated_components_are_updated_not_skipped(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p", steps={"env-check": "0.0.1"}, workflows={"onboarding": "0.1.0"})
            plan = resolve(self.reg, "onboarding", proj, self.healthy())
            item = next(i for i in plan["items"] if i["id"] == "step:env-check")
            self.assertEqual(item["status"], "outdated")
            self.assertEqual(item["install"]["action"], "update")
            self.assertIn("step:env-check", plan["to_install"])

    def test_called_workflows_are_installed_too(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p")
            plan = resolve(self.reg, "release-stage-secure", proj, self.healthy())
            self.assertIn("workflow:secrets-scan", plan["to_install"])
            self.assertIn("workflow:release-stage-secure", plan["to_install"])

    def test_size_and_admin_only_count_what_will_be_installed(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p")
            plan = resolve(self.reg, "code-review", proj, machine_with(WINGET, SPECIFY, UV))
            self.assertGreater(plan["total_size_mb"], 0)
            self.assertIn("git", plan["needs_admin"], "winget installs may ask for administrator rights (unknown), so the plan says so")
            full = resolve(self.reg, "code-review", proj, self.healthy())
            self.assertNotIn("git", full["needs_admin"])

    def test_optional_tools_never_block(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p"); (proj / "angular.json").write_text("{}", encoding="utf-8")
            (proj / "package.json").write_text('{"devDependencies": {"karma": "1"}}', encoding="utf-8")
            plan = resolve(self.reg, "pr-gate", proj, self.healthy())
            self.assertIn("chrome", plan["missing_optional"])
            self.assertNotIn("chrome", plan["to_install"])

    def test_missing_specify_is_reported(self):
        with tmpdir() as d:
            proj = make_project(Path(d) / "p")
            plan = resolve(self.reg, "onboarding", proj, machine_with(WINGET, UV))
            self.assertEqual(status_of(plan, "specify"), "missing")
            self.assertFalse(plan["ready"])


if __name__ == "__main__":
    unittest.main()
