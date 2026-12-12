"""The Sheen doctor: read-only, secret-safe, honest about what it could not verify."""
import contextlib
import datetime as dt
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakes import GIT, NODE, NPM, PYTHON, REPO, SPECIFY, UV, WINGET, FakeEnv, machine_with, make_project

from sheen_ui import doctor
from sheen_ui.registry import Registry, RegistryError

NOW = dt.datetime(2026, 12, 12, 12, 0, 0, tzinfo=dt.timezone.utc)
TOKEN = "SUPER-SECRET-TOKEN-VALUE-12345"
GOOD = (WINGET, SPECIFY, UV, GIT, NODE, NPM, PYTHON)


def check(report, cid):
    return next(c for c in report["checks"] if c["id"] == cid)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = Registry.load(REPO)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.project = make_project(self.tmp / "project")
        # a throwaway "repository" for the files the doctor reads (database config, Laya config)
        self.repo = self.tmp / "repo"
        (self.repo / "tools" / "security-review" / "config").mkdir(parents=True)
        (self.repo / "tools" / "security-review" / "config" / "combined.json").write_text(json.dumps({"freshness": {"warn_days": 14, "stale_days": 30}}), encoding="utf-8")
        self.reg = Registry.load(REPO)
        self.reg.repo_root = self.repo

    def report(self, *pairs, workflow=None, env=None, **kw):
        env = env or machine_with(*(pairs or GOOD), **kw)
        return doctor.build_report(self.reg, env, self.project, workflow, now=NOW), env

    def write_store(self, days_ago, eco="NuGet", store_name="store"):
        store = self.tmp / store_name
        (store / eco).mkdir(parents=True, exist_ok=True)
        ts = (NOW - dt.timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
        (store / eco / "status.json").write_text(json.dumps({"last_successful_update_at": ts}), encoding="utf-8")
        (self.repo / "tools" / "security-review" / "config" / "snapshot-store.json").write_text(json.dumps({"root": str(store)}), encoding="utf-8")


class SpecKitAndTools(Base):
    def test_everything_present_is_not_a_failure(self):
        r, _ = self.report()
        self.assertNotEqual(r["overall"], "fail")
        self.assertEqual(check(r, "specify")["status"], "pass")
        self.assertEqual(check(r, "speckit-compat")["status"], "pass")

    def test_missing_spec_kit_fails_with_a_remedy(self):
        r, _ = self.report(WINGET, UV, GIT)
        self.assertEqual(r["overall"], "fail")
        self.assertEqual(check(r, "specify")["status"], "fail")
        self.assertTrue(any("uv tool install specify-cli" in x for x in r["remediation"]))
        self.assertIn("Spec Kit CLI (specify)", r["missing"])

    def test_spec_kit_too_old_for_the_bundles(self):
        old = ("specify", "C:/bin/specify.exe", {("--version",): (0, "specify 1.0.0\n", "")})
        r, _ = self.report(WINGET, old, UV, GIT)
        c = check(r, "speckit-compat")
        self.assertEqual(c["status"], "fail")
        self.assertIn("1.0.0", c["detail"])

    def test_unreadable_spec_kit_version_is_never_reported_compatible(self):
        odd = ("specify", "C:/bin/specify.exe", {("--version",): (0, "specify dev\n", "")})
        r, _ = self.report(WINGET, odd, UV)
        self.assertEqual(check(r, "specify")["status"], "fail")
        self.assertFalse(any(c["id"] == "speckit-compat" and c["status"] == "pass" for c in r["checks"]))

    def test_tool_for_the_chosen_workflow_is_required_others_only_warn(self):
        r, _ = self.report(WINGET, SPECIFY, UV, PYTHON)           # no git/node/npm
        self.assertIn(check(r, "git")["status"], ("warn", "info"))   # not required without a workflow
        r2, _ = self.report(WINGET, SPECIFY, UV, PYTHON, workflow="release-init")
        self.assertEqual(check(r2, "git")["status"], "fail")       # release-init needs git
        self.assertEqual(r2["overall"], "fail")

    def test_unknown_workflow_is_an_error(self):
        with self.assertRaises(RegistryError):
            self.report(workflow="no-such-workflow")


class Project(Base):
    def test_not_a_spec_kit_project_is_information_only(self):
        self.project = make_project(self.tmp / "plain", initialized=False)
        r, _ = self.report()
        self.assertEqual(check(r, "project")["status"], "info")

    def test_a_project_folder_that_does_not_exist_fails(self):
        self.project = self.tmp / "nowhere"
        r, _ = self.report()
        self.assertEqual(check(r, "project")["status"], "fail")
        self.assertEqual(r["overall"], "fail")

    def test_installed_steps_workflows_and_extensions_are_listed(self):
        self.project = make_project(self.tmp / "p2", steps={"secrets-scan": "0.1.0"}, workflows={"secrets-scan": "0.1.0"})
        (self.project / ".specify" / "extensions" / "security-review").mkdir(parents=True)
        (self.project / ".specify" / "extensions" / ".cache").mkdir(parents=True)
        r, _ = self.report()
        d = check(r, "project")["detail"]
        self.assertIn("1 custom step,", d)
        self.assertIn("security-review", d)
        self.assertNotIn(".cache", d)

    def test_missing_workflow_component_fails_for_that_workflow(self):
        r, _ = self.report(workflow="secrets-scan")
        self.assertEqual(r["overall"], "fail")
        self.assertTrue(any("sheen.ps1 install --workflow secrets-scan" in x for x in r["remediation"]))


class Credentials(Base):
    def test_a_secret_value_never_appears_in_any_output(self):
        r, _ = self.report(environ={"AZURE_DEVOPS_PAT": TOKEN, "SNAPDIST_KEY_PASSPHRASE": TOKEN + "x"})
        self.assertEqual(check(r, "AZURE_DEVOPS_PAT")["status"], "pass")
        self.assertNotIn(TOKEN, json.dumps(r))
        self.assertNotIn(TOKEN, doctor.render_text(r))

    def test_optional_missing_is_info_required_missing_is_fail(self):
        r, _ = self.report()
        self.assertEqual(check(r, "AZURE_DEVOPS_PAT")["status"], "info")
        self.assertIn("optional", check(r, "AZURE_DEVOPS_PAT")["detail"])
        r2, _ = self.report(workflow="backlog-refinement")
        c = check(r2, "AZURE_DEVOPS_PAT")
        self.assertEqual(c["status"], "fail")
        self.assertIn("required", c["detail"])
        self.assertNotIn(TOKEN, json.dumps(r2))


class Databases(Base):
    def test_no_database_is_unknown_never_fresh(self):
        r, _ = self.report()
        c = check(r, "vuln-db")
        self.assertEqual(c["status"], "unknown")
        self.assertNotIn("fresh", c["detail"].lower().replace("freshness cannot", ""))
        self.assertNotEqual(r["overall"], "fail")

    def test_unknown_counts_toward_the_overall_status_only_when_relevant(self):
        rep = doctor.Report(Path("."), None)
        rep.add("Databases", "x", "t", "unknown", relevant=False)
        self.assertEqual(rep.overall(), "pass")
        rep.add("Databases", "y", "t", "unknown", relevant=True)
        self.assertEqual(rep.overall(), "warn")
        r, _ = self.report(workflow="security-review")
        self.assertEqual(check(r, "vuln-db")["status"], "unknown")
        self.assertIn(r["overall"], ("warn", "fail"))

    def test_recent_database_passes_with_its_evidence(self):
        self.write_store(5, "NuGet")
        self.write_store(5, "npm")
        c = check(self.report()[0], "vuln-db")
        self.assertEqual(c["status"], "pass")
        self.assertIn("5 days ago", c["detail"])
        self.assertIn("timestamps only", c["detail"])        # says what it did not verify

    def test_one_ecosystem_without_a_recorded_update_is_unknown(self):
        self.write_store(5, "NuGet")
        c = check(self.report()[0], "vuln-db")
        self.assertEqual(c["status"], "unknown")
        self.assertIn("npm: no recorded update", c["detail"])

    def test_age_thresholds(self):
        self.write_store(5, "NuGet")
        self.write_store(5, "npm")
        self.assertEqual(check(self.report()[0], "vuln-db")["status"], "pass")
        self.write_store(20, "NuGet")
        self.assertEqual(check(self.report()[0], "vuln-db")["status"], "warn")
        self.write_store(45, "NuGet")
        self.assertEqual(check(self.report()[0], "vuln-db")["status"], "warn")                   # stale, not the target
        self.assertEqual(check(self.report(workflow="security-review")[0], "vuln-db")["status"], "fail")   # stale, and it is the target

    def test_unreadable_status_is_unknown(self):
        self.write_store(5)
        store = self.tmp / "store"
        (store / "NuGet" / "status.json").write_text("{ not json", encoding="utf-8")
        c = check(self.report()[0], "vuln-db")
        self.assertEqual(c["status"], "unknown")
        self.assertIn("cannot be verified", c["detail"])


class Laya(Base):
    def config(self, endpoint="http://127.0.0.1:8000", adapter="laya", local=None):
        d = self.repo / ".specify" / "decision"
        d.mkdir(parents=True, exist_ok=True)
        (d / "config.yml").write_text(f"backend:\n  adapter: {adapter}\n  mode: http\n  endpoint: {endpoint}\n", encoding="utf-8")
        if local:
            (d / "local.yml").write_text(f"backend:\n  endpoint: {local}\n", encoding="utf-8")

    def test_not_configured(self):
        c = check(self.report()[0], "laya")
        self.assertEqual(c["status"], "info")
        self.assertIn("not configured", c["detail"])

    def test_healthy(self):
        self.config()
        env = machine_with(*GOOD)
        env.http_codes["http://127.0.0.1:8000/health"] = 200
        c = check(self.report(env=env)[0], "laya")
        self.assertEqual(c["status"], "pass")
        self.assertIn("healthy", c["detail"])

    def test_unavailable_is_reported_and_never_started(self):
        self.config()
        r, env = self.report()
        c = check(r, "laya")
        self.assertIn("unavailable", c["detail"])
        self.assertTrue(any("start-laya.ps1" in x for x in c["remedy"]))
        self.assertFalse(any("laya" in " ".join(call).lower() for call in env.calls))     # nothing was launched

    def test_unexpected_status_is_not_healthy(self):
        self.config()
        env = machine_with(*GOOD)
        env.http_codes["http://127.0.0.1:8000/health"] = 404
        c = check(self.report(env=env)[0], "laya")
        self.assertEqual(c["status"], "warn")

    def test_uses_the_configured_endpoint_and_local_override(self):
        self.config(endpoint="http://127.0.0.1:8000", local="http://127.0.0.1:8123")
        env = machine_with(*GOOD)
        env.http_codes["http://127.0.0.1:8123/health"] = 200
        c = check(self.report(env=env)[0], "laya")
        self.assertEqual(c["status"], "pass")
        self.assertIn("8123", c["detail"])
        self.assertEqual(env.status_calls, ["http://127.0.0.1:8123/health"])

    def test_non_http_endpoint_is_not_contacted(self):
        self.config(endpoint="file:///c:/secret")
        r, env = self.report()
        self.assertEqual(check(r, "laya")["status"], "warn")
        self.assertEqual(env.status_calls, [])

    def test_other_adapter_counts_as_not_configured(self):
        self.config(adapter="other")
        self.assertIn("not configured", check(self.report()[0], "laya")["detail"])


class ReadOnly(Base):
    def snapshot(self):
        return {str(p.relative_to(self.tmp)): (p.stat().st_size, p.stat().st_mtime_ns) for p in self.tmp.rglob("*") if p.is_file()}

    def test_the_doctor_changes_nothing_and_installs_nothing(self):
        self.write_store(5)
        Laya.config(self, local="http://127.0.0.1:8123")
        before = self.snapshot()
        r, env = self.report(WINGET, SPECIFY, UV, workflow="code-review")        # lots missing: would be tempting to install
        self.assertEqual(before, self.snapshot())
        for call in env.calls:
            joined = " ".join(call).lower()
            self.assertNotIn(" install", joined)
            self.assertNotIn("upgrade", joined)
            self.assertNotIn("uninstall", joined)
        self.assertTrue(r["remediation"])                                          # it only tells you what to run


class Report(Base):
    def test_json_shape_and_text(self):
        r, _ = self.report()
        self.assertEqual({"schema", "generated_at", "project", "workflow", "overall", "counts", "checks", "missing", "remediation"}, set(r))
        self.assertEqual(sum(r["counts"].values()), len(r["checks"]))
        json.dumps(r)
        text = doctor.render_text(r)
        self.assertIn("Overall:", text)
        for g in ("Spec Kit", "Tools", "Project", "Credentials", "Databases", "Services"):
            self.assertIn(g, text)

    def test_overall_is_the_worst_status(self):
        r, _ = self.report(WINGET, UV)
        self.assertEqual(r["overall"], "fail")


class Cli(Base):
    def run_cli(self, *argv, env=None):
        from sheen_ui import __main__ as m
        env = env or machine_with(*GOOD)
        out = io.StringIO()
        with mock.patch.object(m, "Env", lambda root: env), mock.patch.object(m, "refresh_path", lambda e: None), \
                mock.patch.object(m, "Registry") as R, contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            R.load.return_value = self.reg
            code = m.main(list(argv))
        return code, out.getvalue()

    def test_json_output_and_exit_code(self):
        code, out = self.run_cli("doctor", "--json", "--project", str(self.project))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["schema"], 1)
        env = machine_with(WINGET, UV)
        code, out = self.run_cli("doctor", "--json", "--project", str(self.project), env=env)
        self.assertEqual(code, 1)

    def test_tools_flag_keeps_the_old_flat_list(self):
        code, out = self.run_cli("doctor", "--tools", "--json")
        rows = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(all({"id", "status"} <= set(r) for r in rows))

    def test_unknown_workflow_exits_2(self):
        code, _ = self.run_cli("doctor", "--workflow", "nope", "--project", str(self.project))
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
