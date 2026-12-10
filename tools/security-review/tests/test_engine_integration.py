"""Integration test against the REAL vendored CVE engine, the pinned scanner and the shared offline database.

Needs the lab scanner and database to exist (read-only use). Skipped otherwise. Uses three fixtures that ship inside
the vendored engine copy: one vulnerable, one clean, one without a lockfile. Result expectations depend on the
snapshot contents (2026-11-20 snapshot); a newer snapshot may legitimately change the 'clean' fixture.
"""
import json
import os
import shutil
import tempfile
import unittest

from helpers import PRODUCT, sha, tree_hash

from srcombined import cli
from srcombined.model import CLEAN, FINDINGS, NOT_ASSESSED

FIX = os.path.join(PRODUCT, "vendor", "cve-engine", "fixtures", "nuget-projects")


def _engine_cfg():
    return json.load(open(os.path.join(PRODUCT, "config", "engine.combined.json"), encoding="utf-8"))


class TestRealEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = _engine_cfg()
        cls.exe, cls.db = cfg["osv_exe"], cfg["db_root"]
        if not (os.path.isfile(cls.exe) and os.path.isdir(cls.db) and os.path.isdir(FIX)):
            raise unittest.SkipTest("lab scanner/database not present")
        cls.tmp = tempfile.mkdtemp(prefix="srreal_")
        cls.proj = os.path.join(cls.tmp, "proj")
        for name in ("stj-8.0.3", "stj-8.0.5", "e-float-nolock"):
            shutil.copytree(os.path.join(FIX, name), os.path.join(cls.proj, name))
        cls.out = os.path.join(cls.tmp, "out")
        cls.shared_before = cls._shared_hashes()
        cls.vendor_before = tree_hash(os.path.join(PRODUCT, "vendor", "cve-engine"))
        cls.proj_before = tree_hash(cls.proj)
        cls.code = cli.main(["run", "--root", cls.proj, "--out", cls.out])
        cls.res = json.load(open(os.path.join(cls.out, "combined-results.json"), encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def _shared_hashes(cls):
        out = {cls.exe: sha(cls.exe)}
        for dp, _dn, fns in os.walk(cls.db):
            for fn in fns:
                p = os.path.join(dp, fn)
                out[p] = (sha(p), os.path.getsize(p), os.path.getmtime(p))
        return out

    def test_statuses_match_fixtures(self):
        d = self.res["components"]["dependency"]
        st = {p["id"]: p["status"] for p in d["projects"]}
        self.assertEqual(st["stj-8.0.3"], FINDINGS)
        # This class runs the explicit legacy mode (unsigned lab snapshot, snapshot.require_signed=false): findings are reported, but the
        # would-be CLEAN project must be downgraded because the database is not signature-verified. CLEAN with a signed store is covered by
        # tests/test_signed_store.py.
        self.assertEqual(st["stj-8.0.5"], NOT_ASSESSED)
        stj5 = next(p for p in d["projects"] if p["id"] == "stj-8.0.5")
        self.assertEqual(stj5["reasons"][-1]["code"], "COMBINER_GUARD_UNVERIFIED_DB")
        self.assertNotIn(CLEAN, st.values())
        self.assertEqual(st["e-float-nolock"], NOT_ASSESSED)
        nolock = next(p for p in d["projects"] if p["id"] == "e-float-nolock")
        self.assertTrue(nolock["reasons"])
        self.assertEqual(d["status"], FINDINGS)
        self.assertFalse(d["complete"])  # one project not assessed
        self.assertEqual(self.code, 1)

    def test_findings_carry_provenance(self):
        d = self.res["components"]["dependency"]
        self.assertTrue(d["unique"])
        u = d["unique"][0]
        self.assertEqual(u["package"], "System.Text.Json")
        for k in ("advisory_id", "aliases", "fixed_versions", "severity", "snapshot", "published"):
            self.assertTrue(u[k], k)
        self.assertEqual(d["tool"]["ok"], True)
        self.assertEqual(d["engine"]["version"], "0.3.0-rc1")
        self.assertFalse(d["engine"]["provenance_verified"])
        self.assertTrue(d["snapshots"]["NuGet"]["ok"])
        self.assertIn(d["snapshots"]["NuGet"]["freshness"], ("ok", "warn"))

    def test_offline_and_no_network(self):
        d = self.res["components"]["dependency"]
        for p in d["projects"]:
            if p["scanner"]:
                self.assertEqual(p["scanner"]["network_attempts"], 0)
        self.assertTrue(d["engine"]["offline"])

    def test_nothing_modified(self):
        self.assertEqual(self._shared_hashes(), self.shared_before, "shared scanner/database changed")
        self.assertEqual(tree_hash(os.path.join(PRODUCT, "vendor", "cve-engine")), self.vendor_before, "vendored engine changed (incl. bytecode)")
        self.assertEqual(tree_hash(self.proj), self.proj_before, "target project changed")
        self.assertFalse(any(d == "__pycache__" for _dp, dn, _f in os.walk(os.path.join(PRODUCT, "vendor", "cve-engine")) for d in dn),
                         "bytecode caches were created inside the vendored engine")

    def test_deliverables_written(self):
        for name in ("SECURITY-REPORT.md", "SECURITY-TASKS.md", "combined-results.json", "RUN-MANIFEST.json"):
            self.assertTrue(os.path.isfile(os.path.join(self.out, name)), name)
        self.assertTrue(os.path.isdir(os.path.join(self.out, "tasks")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "evidence", "cve", "engine-report.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
