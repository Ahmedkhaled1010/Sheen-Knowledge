"""Product-level regression tests for blockers R2 and R3 (milestone 2). The engine-level defects have their own regression tests in the vendored
engine (vendor/cve-engine/tests/test_remediation.py and test_engine.py). These tests prove the PRODUCT keeps the engine's decisions:
  R3: advisories reported by the engine under SCAN_ERROR (PARTIAL_FINDINGS) reach the report, the priority list and the tasks; the project stays SCAN_ERROR.
  R2: a project the engine could not verify (restore evidence unverified -> NOT_ASSESSED) never becomes CLEAN, and a CLEAN claim without evidence is rejected.
"""
import unittest

from helpers import Env, finding, project, report, snapshot  # noqa: F401
from srcombined.model import CLEAN, FINDINGS, NOT_ASSESSED, SCAN_ERROR


class TestR3PartialFindingsSurvive(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.addCleanup(self.e.cleanup)
        self.e.csproj("src/App/App.csproj")
        self.e.csproj("src/Other/Other.csproj")

    def test_findings_under_scan_error_are_reported_and_tasked_not_dropped(self):
        p1 = project("src/App", SCAN_ERROR, [finding()], reasons=[{"code": "NETWORK_ATTEMPT_DETECTED", "detail": "1 network-error line(s) in an offline scan"}])
        p1["limitations"] = ["PARTIAL_FINDINGS: the scan failed (NETWORK_ATTEMPT_DETECTED) but 1 advisory match(es) were produced; the list may be INCOMPLETE"]
        self.e.stub({"snapshot": snapshot(), "report": report([p1, project("src/Other", CLEAN)])})
        code, res = self.e.run()
        d = res["components"]["dependency"]
        st = {p["id"]: p for p in d["projects"]}
        self.assertEqual(st["src/App"]["status"], SCAN_ERROR)            # never upgraded to FINDINGS or CLEAN
        self.assertEqual(st["src/App"]["finding_count"], 1)
        self.assertTrue(any(l.startswith("PARTIAL_FINDINGS") for l in st["src/App"]["limitations"]))
        self.assertEqual(len(d["findings"]), 1)
        self.assertEqual(len(d["unique"]), 1)
        self.assertTrue(any(t["kind"] == "dependency-upgrade" and "GHSA-aaaa-bbbb-cccc" in t["items"] for t in res["tasks"]))
        self.assertTrue(any(r["track"] == "dependency" for r in res["priority"]))
        self.assertEqual(res["overall"], SCAN_ERROR)
        self.assertFalse(d["complete"])
        self.assertNotEqual(code, 0)

    def test_findings_status_with_no_records_is_rejected(self):
        self.e.stub({"snapshot": snapshot(), "report": report([project("src/App", FINDINGS, [])])})
        _c, res = self.e.run()
        p = res["components"]["dependency"]["projects"][0]
        self.assertEqual(p["status"], SCAN_ERROR)
        self.assertEqual(p["reasons"][-1]["code"], "COMBINER_GUARD_EMPTY_FINDINGS")


class TestR2UnverifiedNeverClean(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.addCleanup(self.e.cleanup)
        self.e.csproj("src/App/App.csproj")

    def test_not_assessed_from_unverified_restore_stays_not_assessed(self):
        p = project("src/App", NOT_ASSESSED, reasons=[{"code": "RESTORE_FAILED", "detail": "obj/project.assets.json 'libraries' is malformed and cannot be checked against packages.lock.json"}])
        self.e.stub({"snapshot": snapshot(), "report": report([p])})
        code, res = self.e.run()
        d = res["components"]["dependency"]
        self.assertEqual(d["projects"][0]["status"], NOT_ASSESSED)
        self.assertNotEqual(res["overall"], CLEAN)
        self.assertFalse(d["complete"])
        self.assertTrue(any(r["code"] == "RESTORE_FAILED" for r in d["reasons"]))

    def test_engine_clean_with_reasons_is_rejected(self):
        p = project("src/App", CLEAN, reasons=[{"code": "RESTORE_FAILED", "detail": "x"}])
        self.e.stub({"snapshot": snapshot(), "report": report([p])})
        _c, res = self.e.run()
        d = res["components"]["dependency"]
        self.assertEqual(d["projects"][0]["status"], SCAN_ERROR)
        self.assertNotEqual(res["overall"], CLEAN)


if __name__ == "__main__":
    unittest.main(verbosity=2)
