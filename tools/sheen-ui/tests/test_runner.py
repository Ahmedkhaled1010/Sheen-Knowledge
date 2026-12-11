"""Runner tests against the REAL specify engine, in a throwaway project. Skipped if specify is not installed."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from fakes import REPO

from sheen_ui.detect import Env, refresh_path
from sheen_ui.registry import Registry
from sheen_ui.workflow_runner import Run, RunError, RunManager, _extract_json

WORKFLOWS = {
    "t-ok": """schema_version: "1.0"
workflow: {id: t-ok, name: T ok, version: "0.1.0"}
inputs:
  name: {type: string, required: true}
  msg: {type: string, default: "plain"}
steps:
  - {id: hello, type: shell, run: "echo hello {{ inputs.name }}"}
  - {id: said, type: shell, run: "echo got={{ inputs.msg }}"}
""",
    "t-fail": """schema_version: "1.0"
workflow: {id: t-fail, name: T fail, version: "0.1.0"}
steps:
  - {id: first, type: shell, run: "echo fine"}
  - {id: boom, type: shell, run: "exit 3"}
""",
    "t-gate": """schema_version: "1.0"
workflow: {id: t-gate, name: T gate, version: "0.1.0"}
inputs:
  verdict: {type: string, enum: [approve, reject]}
steps:
  - {id: before, type: shell, run: "echo before"}
  - id: ask
    type: gate
    message: "Proceed with the release?"
    show_file: "report.md"
    options: [approve, reject]
    verdict_input: verdict
    on_reject: abort
  - {id: after, type: shell, run: "echo after"}
""",
    "t-gate-old": """schema_version: "1.0"
workflow: {id: t-gate-old, name: T gate old, version: "0.1.0"}
steps:
  - {id: ask, type: gate, message: "Old style gate", options: [approve, reject], on_reject: abort}
""",
    "t-secret": """schema_version: "1.0"
workflow: {id: t-secret, name: T secret, version: "0.1.0"}
steps:
  - {id: check, type: shell, run: "if defined SHEEN_TEST_SECRET (echo secret-present) else (echo secret-absent)"}
""",
    "t-slow": """schema_version: "1.0"
workflow: {id: t-slow, name: T slow, version: "0.1.0"}
steps:
  - {id: wait, type: shell, run: "ping -n 25 127.0.0.1 > nul"}
""",
}


@unittest.skipUnless(shutil.which("specify"), "needs the real specify CLI")
class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        # a mini repository (registry + workflows) so gate metadata can be looked up
        cls.repo = root / "repo"
        (cls.repo / "registry").mkdir(parents=True)
        (cls.repo / "bundles").mkdir()
        (cls.repo / "registry/tools.yml").write_text("tools: {}\n", encoding="utf-8")
        (cls.repo / "registry/steps.yml").write_text("steps: {}\nbuiltin: [gate, shell]\n", encoding="utf-8")
        for wid, text in WORKFLOWS.items():
            (cls.repo / "workflows" / wid).mkdir(parents=True)
            (cls.repo / "workflows" / wid / "workflow.yml").write_text(text, encoding="utf-8")
        cls.reg = Registry.load(cls.repo)
        cls.env = Env(cls.repo); refresh_path(cls.env)
        # a Spec Kit project with those workflows installed
        cls.project = root / "project"; cls.project.mkdir()
        run = lambda *a: subprocess.run(["specify", *a], cwd=cls.project, capture_output=True, text=True, timeout=120)
        r = run("init", "--here", "--force", "--non-interactive", "--integration", "claude"); assert r.returncode == 0, r.stderr
        for wid in WORKFLOWS:
            r = run("workflow", "add", str(cls.repo / "workflows" / wid / "workflow.yml")); assert r.returncode == 0, r.stderr + r.stdout
        (cls.project / "report.md").write_text("# Release report\nAll good.\n", encoding="utf-8")
        cls.mgr = RunManager(cls.reg, cls.env)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.tmp.cleanup()
        except OSError:
            shutil.rmtree(cls.tmp.name, ignore_errors=True)

    def go(self, wid, inputs=None, secrets=None, timeout=120):
        key, run = self.mgr.start(wid, self.project, inputs or {}, secrets)
        self.assertTrue(run.wait(timeout), "the run did not finish in time")
        return run

    def types(self, run):
        return [e["type"] for e in run.events_since(0)]

    # ------------------------------------------------------------------ plain runs
    def test_a_run_completes_with_progress_events_and_typed_inputs(self):
        run = self.go("t-ok", {"name": "world", "msg": "hello there = ok"})
        self.assertEqual(run.status, "completed", run.error)
        t = self.types(run)
        self.assertEqual(t[0], "starting")
        self.assertIn("run_started", t)
        self.assertEqual(t.count("step_started"), 2); self.assertEqual(t.count("step_completed"), 2)
        self.assertEqual(t[-1], "finished")
        order = [(e["type"], e.get("step")) for e in run.events_since(0) if e["type"].startswith("step")]
        self.assertEqual(order[0], ("step_started", "hello"))
        state = json.loads((self.project / ".specify/workflows/runs" / run.run_id / "state.json").read_text(encoding="utf-8"))
        self.assertIn("got=hello there = ok", json.dumps(state), "an input with spaces and an equals sign arrived intact")

    def test_a_missing_required_input_is_reported_not_hidden(self):
        run = self.go("t-ok", {})
        self.assertIn(run.status, ("failed", "error"))
        self.assertTrue(run.error and "name" in run.error)

    def test_a_failing_step_ends_as_failed_with_the_error(self):
        run = self.go("t-fail")
        self.assertEqual(run.status, "failed")
        events = run.events_since(0)
        self.assertTrue(any(e["type"] == "step_failed" and e["step"] == "boom" for e in events))
        self.assertEqual(events[-1]["type"], "finished"); self.assertEqual(events[-1]["status"], "failed")
        self.assertTrue(run.snapshot()["finished"])

    # ------------------------------------------------------------------ gates
    def test_a_gate_pauses_shows_its_file_and_can_be_approved_from_outside_the_terminal(self):
        key, run = self.mgr.start("t-gate", self.project, {})
        self.assertTrue(run.wait(120))
        self.assertEqual(run.status, "paused", run.error)
        self.assertEqual(run.gate["message"], "Proceed with the release?")
        self.assertEqual(run.gate["options"], ["approve", "reject"])
        self.assertTrue(run.gate["supported"])
        self.assertIn("All good.", run.gate["file"] or "", "the file the gate asks you to read is shown")
        self.assertEqual(run.gate["file_name"], "report.md")
        self.assertNotIn("finished", self.types(run), "not finished while waiting for a person")
        with self.assertRaises(RunError):
            run.answer("maybe")                                  # not one of the options
        run.answer("approve")
        self.assertTrue(run.wait(120))
        self.assertEqual(run.status, "completed", run.error)
        t = self.types(run)
        self.assertIn("gate_answered", t)
        steps = [e["step"] for e in run.events_since(0) if e["type"] == "step_completed"]
        self.assertEqual(steps[-1], "after", "the step after the gate ran once approved")

    def test_rejecting_a_gate_aborts_the_run(self):
        key, run = self.mgr.start("t-gate", self.project, {})
        run.wait(120)
        run.answer("reject")
        self.assertTrue(run.wait(120))
        self.assertEqual(run.status, "aborted")
        steps = [e["step"] for e in run.events_since(0) if e["type"] == "step_completed"]
        self.assertNotIn("after", steps)

    def test_the_verdict_can_be_given_up_front_so_nothing_pauses(self):
        run = self.go("t-gate", {"verdict": "approve"})
        self.assertEqual(run.status, "completed", run.error)
        self.assertNotIn("gate", self.types(run))

    def test_an_old_style_gate_pauses_and_says_it_cannot_be_answered_here(self):
        key, run = self.mgr.start("t-gate-old", self.project, {})
        self.assertTrue(run.wait(120))
        self.assertEqual(run.status, "paused")
        self.assertFalse(run.gate["supported"])
        with self.assertRaises(RunError) as cm:
            run.answer("approve")
        self.assertIn("terminal", str(cm.exception))
        self.assertEqual(run.status, "paused", "the run is left alone, not guessed at")

    def test_gate_support_is_read_from_the_workflow_definition(self):
        self.assertEqual(self.mgr.workflow_gates("t-gate"), [{"step": "ask", "supported": True}])
        self.assertEqual(self.mgr.workflow_gates("t-gate-old"), [{"step": "ask", "supported": False}])
        self.assertEqual(self.mgr.workflow_gates("t-ok"), [])

    def test_answering_when_nothing_is_waiting_is_an_error(self):
        run = self.go("t-ok", {"name": "x"})
        with self.assertRaises(RunError):
            run.answer("approve")

    # ------------------------------------------------------------------ secrets
    def test_a_secret_reaches_the_step_but_never_the_saved_run_state(self):
        secret = "pat-" + "zq81x9-very-secret"
        run = self.go("t-secret", {}, {"SHEEN_TEST_SECRET": secret})
        self.assertEqual(run.status, "completed", run.error)
        state = (self.project / ".specify/workflows/runs" / run.run_id / "state.json").read_text(encoding="utf-8")
        self.assertIn("secret-present", state, "the step saw the variable")
        for f in (self.project / ".specify/workflows/runs" / run.run_id).rglob("*"):
            if f.is_file():
                self.assertNotIn(secret, f.read_text(encoding="utf-8", errors="replace"), f"{f.name} must not contain the secret")
        self.assertNotIn(secret, json.dumps(run.events_since(0)))
        run2 = self.go("t-secret", {})
        self.assertIn("secret-absent", (self.project / ".specify/workflows/runs" / run2.run_id / "state.json").read_text(encoding="utf-8"), "no secret given, none visible")

    def test_secrets_are_redacted_from_anything_shown(self):
        self.assertEqual(self.mgr.redact("token=abc123 and abc123", {"X": "abc123", "Y": ""}), "token=*** and ***")

    def test_bad_secret_names_are_refused(self):
        with self.assertRaises(RunError):
            self.mgr.start("t-ok", self.project, {"name": "x"}, {"BAD NAME": "v"})
        with self.assertRaises(RunError):
            self.mgr.start("t-ok", self.project, {"name": "x"}, {"A=B": "v"})

    def test_unknown_workflow_is_refused(self):
        with self.assertRaises(Exception):
            self.mgr.start("nope", self.project, {})

    # ------------------------------------------------------------------ cancel
    def test_a_run_can_be_cancelled(self):
        key, run = self.mgr.start("t-slow", self.project, {})
        time.sleep(2.5)
        started = time.time()
        run.cancel()
        self.assertTrue(run.wait(30))
        self.assertEqual(run.status, "cancelled")
        self.assertLess(time.time() - started, 15, "cancelling does not wait for the step to finish")
        time.sleep(1)
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq PING.EXE"], capture_output=True, text=True).stdout
        self.assertNotIn("PING.EXE", out, "the step the run started is stopped too, not left running")


class HelperTests(unittest.TestCase):
    def test_json_is_found_after_noise(self):
        self.assertEqual(_extract_json('warning: x\n{"status": "completed", "n": 1}\n'), {"status": "completed", "n": 1})
        self.assertIsNone(_extract_json("no json here"))
        self.assertIsNone(_extract_json("{broken"))
        self.assertIsNone(_extract_json("[1, 2]"))


if __name__ == "__main__":
    unittest.main()
