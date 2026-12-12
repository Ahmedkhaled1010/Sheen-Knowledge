"""Web server tests: security of the local API, input validation, secrets handling, and a full run through the API."""

from __future__ import annotations

import http.client
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from fakes import REPO, FakeEnv, make_project

from sheen_ui.detect import Env, refresh_path
from sheen_ui.registry import Registry
from sheen_ui.server import App, make_server

WORKFLOWS = {
    "t-form": """schema_version: "1.0"
workflow: {id: t-form, name: T form, version: "0.1.0"}
x-sheen: {title: Form test, summary: A form, category: Testing, benefits: [one, two]}
requires: {}
inputs:
  title: {type: string, required: true}
  mode: {type: string, enum: [fast, slow], default: fast}
  flag: {type: boolean, default: false}
  count: {type: number}
  doc: {type: string, ui: {widget: file, glob: "docs/*.md"}}
  branch: {type: string, ui: {detect: project-name}}
steps:
  - {id: s1, type: shell, run: "echo ok {{ inputs.title }}"}
""",
    "t-gate": """schema_version: "1.0"
workflow: {id: t-gate, name: T gate, version: "0.1.0"}
inputs:
  verdict: {type: string, enum: [approve, reject]}
steps:
  - id: ask
    type: gate
    message: "Proceed?"
    show_file: "report.md"
    options: [approve, reject]
    verdict_input: verdict
    on_reject: abort
  - {id: after, type: shell, run: "echo after"}
""",
    "t-token": """schema_version: "1.0"
workflow: {id: t-token, name: T token, version: "0.1.0"}
x-sheen: {requires: {extra: [tok]}}
steps:
  - {id: show, type: shell, run: "if defined T_TOKEN (echo token-present) else (echo token-absent)"}
""",
}
SECRET = "tok-" + "q9w8e7-do-not-leak"


class Client:
    def __init__(self, port, token):
        self.port, self.token = port, token

    def call(self, method, path, body=None, headers=None, host=None, token=True, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if token:
            h["X-Sheen-Token"] = self.token
        if body is not None:
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        c.request(method, path, body=raw if raw is not None else (json.dumps(body) if body is not None else None), headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        try:
            return r.status, json.loads(data), r
        except ValueError:
            return r.status, data, r

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.call("POST", path, body if body is not None else {}, **kw)


@unittest.skipUnless(shutil.which("specify"), "needs the real specify CLI")
class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.repo = root / "repo"
        for d in ("registry", "bundles/b1"):
            (cls.repo / d).mkdir(parents=True)
        import yaml
        real = yaml.safe_load((REPO / "registry/tools.yml").read_text(encoding="utf-8"))["tools"]
        tools = dict(real)
        tools["tok"] = {"title": "Test token", "kind": "secret", "detect": {"env": "T_TOKEN"}}
        (cls.repo / "registry/tools.yml").write_text(yaml.safe_dump({"tools": tools}), encoding="utf-8")
        (cls.repo / "registry/steps.yml").write_text("steps: {}\nbuiltin: [gate, shell]\n", encoding="utf-8")
        (cls.repo / "bundles/b1/bundle.yml").write_text(
            'schema_version: "1.0"\nbundle: {id: b1, name: Bundle One, version: "1.0.0", description: Test bundle, role: test}\n'
            "provides:\n  workflows:\n    - {id: t-form}\n    - {id: t-gate}\n    - {id: t-token}\n", encoding="utf-8")
        for wid, text in WORKFLOWS.items():
            (cls.repo / "workflows" / wid).mkdir(parents=True)
            (cls.repo / "workflows" / wid / "workflow.yml").write_text(text, encoding="utf-8")
        cls.env = Env(cls.repo); refresh_path(cls.env)
        cls.env.environ.pop("T_TOKEN", None)
        cls.project = root / "my-project"; cls.project.mkdir()
        run = lambda *a: subprocess.run(["specify", *a], cwd=cls.project, capture_output=True, text=True, timeout=120)
        assert run("init", "--here", "--force", "--non-interactive", "--integration", "claude").returncode == 0
        for wid in WORKFLOWS:
            r = run("workflow", "add", str(cls.repo / "workflows" / wid / "workflow.yml")); assert r.returncode == 0, r.stderr + r.stdout
        (cls.project / "report.md").write_text("# Report\nLooks fine.\n", encoding="utf-8")
        (cls.project / "docs").mkdir(); (cls.project / "docs" / "a.md").write_text("a", encoding="utf-8")
        cls.reg = Registry.load(cls.repo)
        cls.httpd, cls.app, token = make_server(cls.reg, cls.env, cls.project, 0, idle_seconds=3600)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.c = Client(cls.httpd.server_address[1], token)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown_all(); cls.httpd.shutdown(); cls.httpd.server_close()
        try:
            cls.tmp.cleanup()
        except OSError:
            shutil.rmtree(cls.tmp.name, ignore_errors=True)

    # ------------------------------------------------------------------ security
    def test_the_api_needs_the_session_token(self):
        self.assertEqual(self.c.get("/api/state", token=False)[0], 401)
        c2 = Client(self.c.port, "wrong-token")
        self.assertEqual(c2.get("/api/state")[0], 401)
        self.assertEqual(c2.post("/api/shutdown")[0], 401)
        self.assertEqual(self.c.get("/api/state")[0], 200)

    def test_requests_for_another_host_are_refused(self):
        self.assertEqual(self.c.get("/api/state", host="evil.example")[0], 403)
        self.assertEqual(self.c.get("/", host=f"evil.example:{self.c.port}")[0], 403, "DNS rebinding: wrong Host, even for the page")

    def test_requests_from_another_origin_are_refused(self):
        self.assertEqual(self.c.get("/api/state", headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.c.post("/api/secret/clear", headers={"Origin": "http://127.0.0.1:1"})[0], 403)
        self.assertEqual(self.c.get("/api/state", headers={"Origin": f"http://127.0.0.1:{self.c.port}"})[0], 200)

    def test_posts_must_be_json_and_small(self):
        st, _, _ = self.c.call("POST", "/api/validate", raw="id=t-form", headers={"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(st, 415)
        st, _, _ = self.c.call("POST", "/api/validate", raw="{not json", headers={"Content-Type": "application/json"})
        self.assertEqual(st, 400)
        st, _, _ = self.c.call("POST", "/api/validate", raw="[1]", headers={"Content-Type": "application/json"})
        self.assertEqual(st, 400)
        try:
            st, _, _ = self.c.call("POST", "/api/validate", raw="x" * 1_100_000, headers={"Content-Type": "application/json"})
            self.assertEqual(st, 413)
        except ConnectionError:
            pass        # the server refused and closed before the client finished sending: also a refusal (timing differs per run)

    def test_other_methods_and_unknown_paths_are_refused(self):
        self.assertEqual(self.c.call("PUT", "/api/state")[0], 405)
        self.assertEqual(self.c.call("DELETE", "/api/state")[0], 405)
        self.assertEqual(self.c.get("/api/nothing")[0], 404)
        self.assertEqual(self.c.get("/..%2f..%2fwindows/win.ini", token=False)[0], 404)
        self.assertEqual(self.c.get("/app.py", token=False)[0], 404, "only the three static files are served")

    def test_the_page_is_served_with_strict_headers_and_no_cors(self):
        st, body, r = self.c.get("/", token=False)
        self.assertEqual(st, 200); self.assertIn(b"<html", body)
        csp = r.getheader("Content-Security-Policy")
        self.assertIn("default-src 'none'", csp); self.assertIn("script-src 'self'", csp); self.assertNotIn("unsafe-inline", csp)
        self.assertEqual(r.getheader("X-Frame-Options"), "DENY")
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        self.assertIsNone(r.getheader("Access-Control-Allow-Origin"))
        for p in ("/app.js", "/app.css"):
            self.assertEqual(self.c.get(p, token=False)[0], 200)

    def test_the_page_never_builds_markup_from_data(self):
        js = (Path(__file__).parents[1] / "sheen_ui/static/app.js").read_text(encoding="utf-8")
        for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(bad, js, f"{bad} could turn data into markup")

    def test_the_first_screens_carry_the_author_signature(self):
        js = (Path(__file__).parents[1] / "sheen_ui/static/app.js").read_text(encoding="utf-8")
        self.assertIn('const AUTHOR = "Ahmed Khaled"', js)
        self.assertIn("const signature = ", js)
        self.assertEqual(js.count("signature(),"), 2, "shown on both the bundle chooser and the bundle welcome screen")
        self.assertIn("signature()),", js, "and in the landing page hero")
        self.assertIn('"Sheen Knowledge"', js)

    def test_the_page_uses_no_inline_styles_which_the_content_policy_would_block(self):
        js = (Path(__file__).parents[1] / "sheen_ui/static/app.js").read_text(encoding="utf-8")
        self.assertNotIn("style:", js)
        self.assertNotIn('"style"', js)
        self.assertNotIn(".style.", js)

    def test_server_errors_do_not_leak_details(self):
        st, body, _ = self.c.get("/api/job?id=nope")
        self.assertEqual(st, 404)
        st, body, _ = self.c.get("/api/run?id=nope&since=abc")
        self.assertEqual(st, 500); self.assertEqual(body, {"error": "something went wrong in the local server"})

    # ------------------------------------------------------------------ catalog + forms
    def test_state_lists_bundles_and_workflows_with_metadata(self):
        st, d, _ = self.c.get("/api/state")
        self.assertEqual(d["project"], str(self.project))
        self.assertEqual(d["bundles"][0]["id"], "b1"); self.assertEqual(sorted(d["bundles"][0]["workflows"]), ["t-form", "t-gate", "t-token"])
        self.assertEqual((d["stats"]["bundles"], d["stats"]["workflows"]), (1, 3), "the landing page counts come from the registry")
        self.assertIn({"name": "Testing", "count": 1}, d["stats"]["categories"])
        w = next(x for x in d["workflows"] if x["id"] == "t-form")
        self.assertEqual((w["title"], w["category"], w["benefits"], w["documented"]), ("Form test", "Testing", ["one", "two"], True))

    def test_workflow_detail_describes_the_form(self):
        _, d, _ = self.c.get("/api/workflow?id=t-form")
        by = {i["name"]: i for i in d["inputs"]}
        self.assertEqual(by["title"]["ui"]["widget"], "text"); self.assertTrue(by["title"]["required"])
        self.assertEqual(by["mode"]["ui"]["widget"], "dropdown"); self.assertEqual(by["flag"]["ui"]["widget"], "checkbox")
        self.assertEqual(by["count"]["ui"]["widget"], "number"); self.assertEqual(by["doc"]["ui"]["widget"], "file")
        _, g, _ = self.c.get("/api/workflow?id=t-gate")
        self.assertTrue(next(i for i in g["inputs"] if i["name"] == "verdict")["internal"], "the approval input is not shown as a form field")
        self.assertEqual(self.c.get("/api/workflow?id=nope")[0], 404)

    def test_validation_messages(self):
        v = lambda **values: self.c.post("/api/validate", {"id": "t-form", "values": values})[1]["errors"]
        self.assertEqual(v(title="x", mode="fast", flag=True, count="3", doc="docs/a.md"), {})
        self.assertEqual(v(), {"title": "this is required"})
        self.assertEqual(v(title="  "), {"title": "this is required"})
        self.assertIn("mode", v(title="x", mode="warp"))
        self.assertIn("count", v(title="x", count="many"))
        self.assertIn("flag", v(title="x", flag="maybe"))
        self.assertIn("doc", v(title="x", doc="docs/missing.md"))
        self.assertIn("doc", v(title="x", doc="../../outside.md"), "file inputs cannot point outside the project")
        self.assertIn("doc", v(title="x", doc="C:/Windows/win.ini"))
        self.assertIn("bogus", v(title="x", bogus="1"))
        self.assertIn("title", v(title="a\x00b"))

    def test_autodetect_and_file_suggestions_stay_in_the_project(self):
        _, d, _ = self.c.get("/api/detect?id=t-form")
        self.assertEqual(d["values"], {"branch": "my-project"})
        self.assertEqual(self.c.get("/api/files?glob=docs/*.md")[1]["files"], ["docs/a.md"])
        for g in ("../*", "/etc/*", "C:/*", "docs/../../*"):
            self.assertEqual(self.c.get("/api/files?glob=" + g.replace("/", "%2F"))[1]["files"], [], g)

    # ------------------------------------------------------------------ secrets
    def test_a_secret_is_accepted_but_never_returned_or_saved(self):
        self.c.post("/api/secret/clear")
        _, before, _ = self.c.get("/api/workflow?id=t-token")
        self.assertEqual(before["run_secrets"][0]["given"], False)
        st, r, _ = self.c.post("/api/secret", {"name": "T_TOKEN", "value": SECRET})
        self.assertEqual(st, 200); self.assertEqual(r["secrets"], ["T_TOKEN"])
        everything = []
        for p in ("/api/state", "/api/workflow?id=t-token", "/api/plan?id=t-token", "/api/bundle?id=b1", "/api/detect?id=t-token"):
            everything.append(json.dumps(self.c.get(p)[1]))
        self.assertNotIn(SECRET, "".join(everything), "no endpoint returns the secret")
        self.assertTrue(self.c.get("/api/workflow?id=t-token")[1]["run_secrets"][0]["given"])
        for f in self.project.rglob("*"):
            if f.is_file():
                self.assertNotIn(SECRET, f.read_text(encoding="utf-8", errors="replace"), f"{f} must not contain the secret")
        self.assertEqual(self.c.post("/api/secret", {"name": "PATH", "value": "x"})[0], 400, "only known secret names are accepted")
        self.assertEqual(self.c.post("/api/secret", {"name": "T_TOKEN", "value": ""})[0], 400)
        self.c.post("/api/secret/clear")
        self.assertFalse(self.c.get("/api/workflow?id=t-token")[1]["run_secrets"][0]["given"])

    def test_a_run_is_refused_until_its_secret_is_given_and_then_the_step_sees_it(self):
        self.c.post("/api/secret/clear")
        st, r, _ = self.c.post("/api/run", {"id": "t-token", "values": {}})
        self.assertEqual(st, 409); self.assertIn("not ready", r["error"])
        self.c.post("/api/secret", {"name": "T_TOKEN", "value": SECRET})
        st, r, _ = self.c.post("/api/run", {"id": "t-token", "values": {}})
        self.assertEqual(st, 200)
        final = self.wait_run(r["run"])
        self.assertEqual(final["status"], "completed", final.get("error"))
        events = json.dumps(final["events_list"])
        self.assertNotIn(SECRET, events)
        run_dir = self.project / ".specify/workflows/runs" / final["run_id"]
        self.assertIn("token-present", (run_dir / "state.json").read_text(encoding="utf-8"))
        for f in run_dir.rglob("*"):
            if f.is_file():
                self.assertNotIn(SECRET, f.read_text(encoding="utf-8", errors="replace"))
        self.c.post("/api/secret/clear")

    # ------------------------------------------------------------------ install safety
    def test_install_refuses_things_that_are_not_part_of_the_plan(self):
        st, r, _ = self.c.post("/api/install", {"id": "t-form", "confirmed": ["python", "rm-everything"]})
        self.assertEqual(st, 400); self.assertIn("not something this workflow needs", r["error"])
        self.assertEqual(self.c.post("/api/install", {"id": "nope", "confirmed": []})[0], 404)

    def test_an_install_with_nothing_confirmed_changes_nothing(self):
        st, r, _ = self.c.post("/api/install", {"id": "t-form", "confirmed": []})
        self.assertEqual(st, 200)
        for _ in range(100):
            _, j, _ = self.c.get(f"/api/job?id={r['job']}&since=0")
            if j["status"] != "running":
                break
            time.sleep(0.2)
        self.assertNotEqual(j["status"], "running")
        self.assertEqual(j["result"]["installed"], [])

    # ------------------------------------------------------------------ runs through the API
    def wait_run(self, key, until=("completed", "failed", "aborted", "cancelled", "error", "paused")):
        events: list = []
        for _ in range(300):
            _, r, _ = self.c.get(f"/api/run?id={key}&since={len(events)}")
            events += r["events_list"]
            if r["status"] in until:
                r["events_list"] = events
                return r
            time.sleep(0.3)
        self.fail("run did not settle")

    def test_a_form_run_with_validation_and_progress(self):
        self.assertEqual(self.c.post("/api/run", {"id": "t-form", "values": {}})[0], 422, "invalid values never start a run")
        st, r, _ = self.c.post("/api/run", {"id": "t-form", "values": {"title": "My Title", "mode": "slow", "flag": True, "count": "2", "doc": "docs/a.md"}})
        self.assertEqual(st, 200)
        final = self.wait_run(r["run"])
        self.assertEqual(final["status"], "completed", final.get("error"))
        self.assertTrue(final["finished"])
        self.assertIn("step_completed", [e["type"] for e in final["events_list"]])
        inputs = json.loads((self.project / ".specify/workflows/runs" / final["run_id"] / "inputs.json").read_text(encoding="utf-8"))
        inputs = inputs.get("inputs", inputs)
        self.assertEqual((inputs.get("title"), inputs.get("mode"), inputs.get("flag"), inputs.get("count")), ("My Title", "slow", True, 2), "typed values reached the engine")

    def test_a_gate_is_answered_through_the_api(self):
        # an approval can never be pre-answered from the form: the server drops it, so the run still stops at the gate
        st, r, _ = self.c.post("/api/run", {"id": "t-gate", "values": {"verdict": "approve"}})
        pre = self.wait_run(r["run"])
        self.assertEqual(pre["status"], "paused", "a verdict sent with the form is ignored")
        self.c.post("/api/run/cancel", {"id": r["run"]})
        self.assertEqual(self.wait_run(r["run"], until=("cancelled", "error", "aborted", "completed", "failed"))["status"], "cancelled", "Cancel works at an approval")
        self.assertEqual(self.c.post("/api/run/answer", {"id": r["run"], "choice": "approve"})[0], 409, "a cancelled run cannot be answered")
        st, r, _ = self.c.post("/api/run", {"id": "t-gate", "values": {}})
        key = r["run"]
        paused = self.wait_run(key, until=("paused", "completed", "failed", "error"))
        self.assertEqual(paused["status"], "paused", paused.get("error"))
        self.assertEqual(paused["gate"]["message"], "Proceed?"); self.assertIn("Looks fine.", paused["gate"]["file"])
        self.assertEqual(self.c.post("/api/run/answer", {"id": key, "choice": "maybe"})[0], 409)
        self.assertEqual(self.c.post("/api/run/answer", {"id": key, "choice": "reject"})[0], 200)
        self.assertEqual(self.wait_run(key, until=("aborted", "completed", "failed", "error"))["status"], "aborted")
        self.assertEqual(self.c.post("/api/run/answer", {"id": key, "choice": "approve"})[0], 409, "nothing is waiting any more")

    # ------------------------------------------------------------------ optional feedback
    def feedback_lines(self):
        f = self.project / ".specify" / "sheen" / "feedback.jsonl"
        return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []

    def finished_run(self, title):
        st, r, _ = self.c.post("/api/run", {"id": "t-form", "values": {"title": title}})
        self.assertEqual(st, 200)
        self.assertEqual(self.wait_run(r["run"])["status"], "completed")
        return r["run"]

    def test_feedback_is_stored_locally_without_inputs_and_only_once_per_run(self):
        key = self.finished_run("My Private Title 4711")
        before = len(self.feedback_lines())
        st, r, _ = self.c.post("/api/feedback", {"id": key, "helped": "partial", "problem": "yes", "note": "The form was slow to load"})
        self.assertEqual((st, r["ok"]), (200, True), r)
        rows = self.feedback_lines()
        self.assertEqual(len(rows), before + 1)
        last = rows[-1]
        self.assertEqual((last["workflow"], last["status"], last["helped"], last["problem"], last["note"]), ("t-form", "completed", "partial", True, "The form was slow to load"))
        raw = (self.project / ".specify" / "sheen" / "feedback.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("4711", raw, "workflow input values are never stored")
        self.assertNotIn(key, raw, "run ids are never stored")
        self.assertEqual(self.c.post("/api/feedback", {"id": key, "helped": "yes", "problem": "no"})[0], 409, "one answer per run")
        self.assertEqual(len(self.feedback_lines()), before + 1)

    def test_feedback_is_refused_before_a_run_finishes_and_for_a_cancelled_run(self):
        st, r, _ = self.c.post("/api/run", {"id": "t-gate", "values": {}})
        key = r["run"]
        self.assertEqual(self.wait_run(key)["status"], "paused")
        before = len(self.feedback_lines())
        self.assertEqual(self.c.post("/api/feedback", {"id": key, "helped": "yes", "problem": "no"})[0], 409)
        self.c.post("/api/run/cancel", {"id": key})
        self.assertEqual(self.wait_run(key, until=("cancelled", "error", "aborted", "completed", "failed"))["status"], "cancelled")
        self.assertEqual(self.c.post("/api/feedback", {"id": key, "helped": "yes", "problem": "no"})[0], 409)
        self.assertEqual(len(self.feedback_lines()), before)

    def test_feedback_validation_secrets_and_security(self):
        key = self.finished_run("Another Title")
        before = len(self.feedback_lines())
        for body in ({"helped": "great", "problem": "no"}, {"helped": "yes", "problem": "maybe"}, {"helped": "", "problem": ""},
                     {"helped": "yes", "problem": "yes", "note": "x" * 5000}):
            self.assertEqual(self.c.post("/api/feedback", {"id": key, **body})[0], 400, body)
        self.assertEqual(self.c.post("/api/feedback", {"id": "nope", "helped": "yes", "problem": "no"})[0], 404)
        self.assertEqual(self.c.post("/api/feedback", {"id": key, "helped": "yes", "problem": "no"}, token=False)[0], 401)
        self.assertEqual(self.c.post("/api/feedback", {"id": key, "helped": "yes", "problem": "no"}, headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(len(self.feedback_lines()), before, "nothing was stored by the refused requests")
        self.c.post("/api/secret", {"name": "T_TOKEN", "value": SECRET})
        try:
            st, r, _ = self.c.post("/api/feedback", {"id": key, "helped": "no", "problem": "yes", "note": f"I pasted {SECRET} and jane@example.com here"})
            self.assertEqual(st, 200)
            self.assertTrue(r["note_changed"])
            raw = (self.project / ".specify" / "sheen" / "feedback.jsonl").read_text(encoding="utf-8")
            self.assertNotIn(SECRET, raw)
            self.assertNotIn("jane@example.com", raw)
            self.assertNotIn(SECRET, json.dumps(r))
        finally:
            self.c.post("/api/secret/clear")

    def test_no_feedback_file_exists_until_someone_sends_feedback(self):
        with tempfile.TemporaryDirectory() as d:
            from sheen_ui import feedback as fb
            self.assertFalse(fb.path_for(d).exists())

    def test_page_offers_a_skippable_card_that_sends_nothing_by_itself(self):
        js = (Path(__file__).resolve().parents[1] / "sheen_ui" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("function feedbackCard", js)
        self.assertEqual(js.count('"/api/feedback"'), 1, "only the Send button calls the endpoint")
        self.assertIn('"Skip"', js)
        self.assertIn('["completed", "failed", "aborted"].includes(r.status)', js, "not shown for cancelled or errored runs")

    def test_unknown_run_and_job_ids(self):
        self.assertEqual(self.c.post("/api/run/cancel", {"id": "zzz"})[0], 404)
        self.assertEqual(self.c.post("/api/job/answer", {"id": "zzz", "choice": "stop"})[0], 404)
        self.assertEqual(self.c.post("/api/job/answer", {"id": "zzz", "choice": "format-disk"})[0], 404)


class RealRepoTests(unittest.TestCase):
    """The real registry, on a pretend machine: nothing is installed, so everything is reported honestly."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = make_project(Path(self.tmp.name) / "p")
        self.app = App(Registry.load(REPO), FakeEnv(), self.project)

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_workflow_has_a_plan_and_a_form_description(self):
        for wid in self.app.reg.workflows:
            plan = self.app.plan(wid)
            self.assertIn("items", plan, wid)
            self.assertIsInstance(self.app.workflow_detail(wid)["inputs"], list, wid)

    def test_bundle_needs_lists_each_shared_dependency_once(self):
        for bid in self.app.reg.bundles:
            ids = [d["id"] for d in self.app.bundle_needs(bid)["dependencies"]]
            self.assertEqual(len(ids), len(set(ids)), bid)

    def test_the_bundle_overview_probes_each_tool_once_and_matches_the_per_workflow_plans(self):
        env = FakeEnv(); app = App(Registry.load(REPO), env, self.project)
        big = max(app.reg.bundles.values(), key=lambda b: len(app._bundle_workflows(b.id))).id
        deps = {d["id"]: d for d in app.bundle_needs(big)["dependencies"]}
        probes = [c for c in env.calls if c[:1] == [c[0]]]
        self.assertEqual(len(probes), len({tuple(c) for c in probes}), "no identical probe is run twice")
        direct = {i["id"] for w in app._bundle_workflows(big) for i in app.plan(w)["items"] if i["kind"] != "component"}
        self.assertEqual(set(deps), direct, "the overview lists exactly what the individual workflows need")

    def test_a_typed_secret_counts_as_provided_only_for_its_own_variable(self):
        wid = next(w for w in self.app.reg.workflows if any(i["kind"] == "secret" and i["status"] != "present" for i in self.app.plan(w)["items"]))
        before = self.app.plan(wid)["needs_input"]
        self.assertTrue(before)
        env_var = next(i["env_var"] for i in self.app.plan(wid)["items"] if i["id"] == before[0])
        self.app.set_secret(env_var, SECRET)
        self.assertNotIn(before[0], self.app.plan(wid)["needs_input"])
        self.assertNotIn(SECRET, json.dumps(self.app.plan(wid)))
        self.app.clear_secrets()
        self.assertIn(before[0], self.app.plan(wid)["needs_input"])


if __name__ == "__main__":
    unittest.main()
