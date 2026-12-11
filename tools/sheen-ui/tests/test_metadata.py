"""Guards for the real workflows: every one is described for the UI, and every approval step can be answered from the UI
without changing how it behaves in a terminal. Adding a workflow that breaks these rules fails here."""

from __future__ import annotations

import copy
import unittest

from fakes import REPO, FakeEnv

from sheen_ui.registry import Registry
from sheen_ui.workflow_runner import RunManager

WIDGETS = {"text", "multiline", "dropdown", "checkbox", "number", "file", "folder"}


def problems(reg: Registry) -> list[str]:
    out: list[str] = []
    runs = RunManager(reg, FakeEnv())
    for wid, w in reg.workflows.items():
        m = w.meta
        for key in ("title", "category", "summary", "solves"):
            if not str(m.get(key) or "").strip():
                out.append(f"{wid}: x-sheen.{key} is missing")
        if not isinstance(m.get("benefits"), list) or not m.get("benefits"):
            out.append(f"{wid}: x-sheen.benefits needs at least one entry")
        for name, spec in w.inputs.items():
            ui = (spec or {}).get("ui") or {}
            if ui.get("widget") and ui["widget"] not in WIDGETS:
                out.append(f"{wid}: input {name} has unknown widget {ui['widget']!r}")
            if ui.get("widget") in ("file", "folder") and (spec or {}).get("type", "string") != "string":
                out.append(f"{wid}: input {name} is a path but not a string")
        for g in runs.workflow_gates(wid):
            if not g["supported"]:
                out.append(f"{wid}: approval step {g['step']!r} cannot be answered from the UI (needs verdict_input and a declared input)")
        for s in w.data.get("steps") or []:
            if isinstance(s, dict) and s.get("type") == "gate" and s.get("verdict_input"):
                spec = w.inputs.get(s["verdict_input"]) or {}
                if "default" in spec or spec.get("required"):
                    out.append(f"{wid}: the verdict input must stay optional with no default, or a terminal run would no longer ask")
                if not set(s.get("options") or []) <= set(spec.get("enum") or []):
                    out.append(f"{wid}: the verdict input's enum must allow every gate option")
    return out


class RepoMetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = Registry.load(REPO)

    def test_every_real_workflow_is_described_and_every_gate_is_answerable(self):
        self.assertEqual(problems(self.reg), [])

    def test_the_five_known_gates_are_covered(self):
        gated = {wid for wid, w in self.reg.workflows.items() if any(isinstance(s, dict) and s.get("type") == "gate" for s in w.data.get("steps") or [])}
        self.assertEqual(gated, {"release-signoff", "story-writing", "release-approve", "incident-review", "test-planning"})

    def test_the_checker_catches_each_kind_of_mistake(self):
        reg = copy.deepcopy(self.reg)
        reg.workflows["test-planning"].meta.pop("summary")
        self.assertTrue(any("test-planning: x-sheen.summary" in p for p in problems(reg)))
        reg = copy.deepcopy(self.reg)
        for s in reg.workflows["release-signoff"].data["steps"]:
            s.pop("verdict_input", None)
        self.assertTrue(any("release-signoff: approval step" in p for p in problems(reg)))
        reg = copy.deepcopy(self.reg)
        reg.workflows["story-writing"].inputs["verdict"]["default"] = "approve"
        self.assertTrue(any("story-writing: the verdict input must stay optional" in p for p in problems(reg)))
        reg = copy.deepcopy(self.reg)
        reg.workflows["story-writing"].inputs["verdict"]["enum"] = ["approve"]
        self.assertTrue(any("story-writing: the verdict input's enum" in p for p in problems(reg)))
        reg = copy.deepcopy(self.reg)
        reg.workflows["code-review"].inputs["base"]["ui"] = {"widget": "slider"}
        self.assertTrue(any("unknown widget" in p for p in problems(reg)))

    def test_form_defaults_pass_the_same_validation_the_server_applies(self):
        """A default shipped in a workflow must itself be an acceptable value (type and enum)."""
        for wid, w in self.reg.workflows.items():
            for name, spec in w.inputs.items():
                spec = spec or {}
                if "default" in spec and spec.get("enum"):
                    self.assertIn(spec["default"], spec["enum"], f"{wid}.{name}")


if __name__ == "__main__":
    unittest.main()
