"""Signed snapshot store integration (milestone 1): preflight, scan, report and CLEAN guards, against the REAL vendored engine and snapdist.

All keys are throw-away test keys generated per run; the signed stores are built in temp folders by the vendored Hub from a local fake upstream
(HTTP on 127.0.0.1) that serves a read-only copy of the lab NuGet snapshot bytes. Nothing shared is written. Requires the lab scanner/database
(skipped otherwise). These tests use the UNMODIFIED product configuration (snapshot.require_signed = true).
"""
import copy
import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
import helpers  # noqa: E402  (sets up sys.path for srcombined; also patches cli.load_cfg for stub tests, undone below)
from helpers import PRODUCT, Env, project, report, snapshot, tree_hash, write  # noqa: E402

VENDOR = os.path.join(PRODUCT, "vendor", "cve-engine")
sys.path.insert(0, VENDOR)
sys.path.insert(0, os.path.join(VENDOR, "tests"))
from srcombined import cli, cve as cve_mod  # noqa: E402
from srcombined.model import CLEAN, FINDINGS, NOT_ASSESSED  # noqa: E402

FIX = os.path.join(VENDOR, "fixtures", "nuget-projects")
H = datetime.timedelta(hours=1)
D = datetime.timedelta(days=1)


def _load(path, binary=False):
    with open(path, "rb" if binary else "r", **({} if binary else {"encoding": "utf-8"})) as fh:
        return fh.read() if binary else json.load(fh)


def open_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _real_cfg():
    return _load(os.path.join(PRODUCT, "config", "engine.combined.json"))


def _lab_zip():
    p = os.path.join(_real_cfg()["db_root"], "osv-scalibr", "NuGet", "all.zip")
    return p if os.path.isfile(p) else None


def build_store(tmp, name, body, last_modified, clock_now, trust_name="hub"):
    """Run the vendored Hub once against a fake upstream; returns (store_root, trust_path, priv_path, hub, upstream)."""
    from snapdist_helpers import Upstream, new_keys          # vendored test helpers (fake OSV bucket, key generation)
    from snapdist.common import Clock
    from snapdist.hub import Hub
    up = Upstream()
    up.set("NuGet", body, last_modified, "1", "md5only")
    priv, trust, _kid = new_keys(tmp, trust_name)
    root = os.path.join(tmp, name)
    hub = Hub(root, priv, trust, base_url=up.base, clock=Clock(clock_now))
    res = hub.update("NuGet")
    up.stop()
    assert res["result"] == "updated", res
    return root, trust, priv, hub, res


def store_cfg_file(tmp, root, trust, name="store.json"):
    return write(os.path.join(tmp, name), json.dumps({"root": root, "trust": trust}))


class SignedBase(unittest.TestCase):
    """Per-class signed store (fresh upstream data, hub clock = now) built once from the lab NuGet bytes."""

    @classmethod
    def setUpClass(cls):
        cls.zip = _lab_zip()
        if not cls.zip or not os.path.isdir(FIX):
            raise unittest.SkipTest("lab scanner/database not present")
        cls.tmp = tempfile.mkdtemp(prefix="srsigned_")
        cls.body = _load(cls.zip, True)
        now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        cls.root, cls.trust, cls.priv, cls.hub, cls.first = build_store(cls.tmp, "hubstore", cls.body, now - H, now)
        cls.cfgfile = store_cfg_file(cls.tmp, cls.root, cls.trust)
        cls.vendor_before = tree_hash(VENDOR)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        p = mock.patch.object(cli, "load_cfg", helpers.product_cfg_without_machine_store)     # the unmodified product configuration (require_signed = true)
        p.start(); self.addCleanup(p.stop)
        e = mock.patch.dict(os.environ, {}, clear=False)
        e.start(); self.addCleanup(e.stop)
        os.environ.pop("SR_STORE_CONFIG", None)

    def project_dir(self, *names):
        t = tempfile.mkdtemp(prefix="srproj_", dir=self.tmp)
        for n in names:
            shutil.copytree(os.path.join(FIX, n), os.path.join(t, n))
        return t

    def run_cli(self, proj, out, env_cfg=None):
        if env_cfg:
            os.environ["SR_STORE_CONFIG"] = env_cfg
        code = cli.main(["run", "--root", proj, "--out", out])
        return code, _load(os.path.join(out, "combined-results.json"))


class TestSignedScan(SignedBase):
    def test_end_to_end_signed_scan_reports_provenance_and_keeps_semantics(self):
        proj = self.project_dir("stj-8.0.3", "stj-8.0.5")
        before = tree_hash(proj)
        out = os.path.join(self.tmp, "out-e2e")
        code, res = self.run_cli(proj, out, self.cfgfile)
        d = res["components"]["dependency"]
        st = {p["id"]: p["status"] for p in d["projects"]}
        self.assertEqual(st["stj-8.0.3"], FINDINGS)
        self.assertEqual(st["stj-8.0.5"], CLEAN)                 # signed + fresh: CLEAN still reachable, semantics unchanged
        self.assertEqual(code, 1)
        db = d["database"]["NuGet"]
        self.assertTrue(db["signature_verified"])
        self.assertTrue(db["source"].startswith("signed store"))
        self.assertEqual(len(db["sha256"]), 64)
        self.assertEqual(db["freshness"], "ok")
        self.assertTrue(db["snapshot_id"] and db["sequence"] == 1)
        self.assertTrue(db["upstream_last_modified"] and db["last_successful_update"] and db["last_attempt_at"] and db["confirmed_at"])
        self.assertEqual(db["last_attempt_result"], "ok")
        rep = open_text(os.path.join(out, "SECURITY-REPORT.md"))
        for needle in ("Signature verified", "Last successful local update", "Last update attempt", "Confirmation (signed hub heartbeat)", "Freshness", "Snapshot id / sequence", "SHA-256"):
            self.assertIn(needle, rep)
        self.assertTrue(os.path.isfile(os.path.join(out, "evidence", "cve", "engine-config.effective.json")))
        eff = _load(os.path.join(out, "evidence", "cve", "engine-config.effective.json"))
        self.assertEqual(eff["snapshot_store"]["root"], self.root)          # snapshot_store wired into the engine configuration used for the scan
        self.assertEqual(tree_hash(proj), before, "target project changed")
        self.assertEqual(tree_hash(VENDOR), self.vendor_before, "vendored engine changed (incl. bytecode)")

    def test_r2_malformed_restore_assets_never_clean_end_to_end(self):
        """R2 end to end (real engine, signed store): a malformed obj/project.assets.json 'libraries' used to leave a project CLEAN."""
        proj = self.project_dir("stj-8.0.5")
        ap = os.path.join(proj, "stj-8.0.5", "obj", "project.assets.json")
        doc = _load(ap)
        doc["libraries"] = [1]
        write(ap, json.dumps(doc))
        _c, res = self.run_cli(proj, os.path.join(self.tmp, "out-r2"), self.cfgfile)
        d = res["components"]["dependency"]
        self.assertEqual(d["projects"][0]["status"], NOT_ASSESSED)
        self.assertTrue(any(r["code"] == "RESTORE_FAILED" for r in d["projects"][0]["reasons"]), d["projects"][0]["reasons"])
        self.assertNotEqual(res["overall"], CLEAN)

    def test_preflight_uses_the_signed_store(self):
        os.environ["SR_STORE_CONFIG"] = self.cfgfile
        cfg = helpers.product_cfg_without_machine_store()
        eng = os.path.join(VENDOR)
        checks, _e, snaps = cve_mod.prerequisites(cfg, PRODUCT, eng, os.path.join(PRODUCT, "config", "engine.combined.json"), ["nuget"], True)
        by = {c["id"]: c for c in checks}
        self.assertTrue(by["snapshot_store"]["ok"])
        self.assertTrue(by["database_nuget"]["ok"], by["database_nuget"])
        self.assertTrue(snaps["nuget"]["signature_ok"])


class TestNoUnverifiedData(SignedBase):
    def _assert_no_clean(self, res, code_prefix):
        d = res["components"]["dependency"]
        self.assertEqual(d["status"], NOT_ASSESSED)
        self.assertFalse(d["complete"])
        self.assertTrue(any(r["code"].startswith(code_prefix) for r in d["reasons"]), d["reasons"])
        self.assertFalse(any(p["status"] == CLEAN for p in d["projects"]))
        self.assertNotEqual(res["overall"], CLEAN)

    def test_no_store_configured_means_no_dependency_result(self):
        proj = self.project_dir("stj-8.0.5")
        out = os.path.join(self.tmp, "out-nostore")
        _c, res = self.run_cli(proj, out)
        self._assert_no_clean(res, "PREREQUISITE_SNAPSHOT_STORE")
        self.assertFalse(os.path.exists(os.path.join(out, "evidence", "cve", "engine-report.json")), "engine ran without a verified snapshot")

    def test_missing_store_config_file_named_by_env_fails_closed(self):
        proj = self.project_dir("stj-8.0.5")
        _c, res = self.run_cli(proj, os.path.join(self.tmp, "out-envmissing"), os.path.join(self.tmp, "does-not-exist.json"))
        self._assert_no_clean(res, "PREREQUISITE_SNAPSHOT_STORE")

    def test_store_config_without_pinned_trust_fails_closed(self):
        bad = write(os.path.join(self.tmp, "bad-store.json"), json.dumps({"root": self.root}))
        proj = self.project_dir("stj-8.0.5")
        _c, res = self.run_cli(proj, os.path.join(self.tmp, "out-badcfg"), bad)
        self._assert_no_clean(res, "PREREQUISITE_SNAPSHOT_STORE")

    def _copy_store(self, name):
        dst = os.path.join(self.tmp, name)
        shutil.copytree(self.root, dst)
        return dst

    def _version_dir(self, root):
        vd = os.path.join(root, "NuGet", "versions")
        return os.path.join(vd, sorted(os.listdir(vd))[-1])

    def test_tampered_snapshot_is_rejected_never_clean(self):
        root = self._copy_store("tamper-zip")
        zp = os.path.join(self._version_dir(root), "osv-scalibr", "NuGet", "all.zip")
        with open(zp, "r+b") as fh:
            fh.seek(100); b = fh.read(1); fh.seek(100); fh.write(bytes([b[0] ^ 0xFF]))
        proj = self.project_dir("stj-8.0.5")
        _c, res = self.run_cli(proj, os.path.join(self.tmp, "out-tamper"), store_cfg_file(self.tmp, root, self.trust, "tamper.json"))
        self._assert_no_clean(res, "PREREQUISITE_DATABASE_NUGET")
        self.assertFalse(res["components"]["dependency"]["database"]["NuGet"]["ok"])

    def test_unpinned_signer_is_rejected(self):
        from snapdist_helpers import new_keys
        _priv, other_trust, _k = new_keys(self.tmp, "attacker")
        proj = self.project_dir("stj-8.0.5")
        _c, res = self.run_cli(proj, os.path.join(self.tmp, "out-wrongkey"), store_cfg_file(self.tmp, self.root, other_trust, "wrongkey.json"))
        self._assert_no_clean(res, "PREREQUISITE_DATABASE_NUGET")
        self.assertFalse(res["components"]["dependency"]["database"]["NuGet"]["signature_verified"])

    def test_tampered_manifest_is_rejected(self):
        root = self._copy_store("tamper-manifest")
        mp = os.path.join(self._version_dir(root), "manifest.json")
        doc = _load(mp)
        # flip one byte inside the signed payload (base64) so the signature no longer matches
        for k in ("payload", "body", "data"):
            if k in doc and isinstance(doc[k], str):
                s = doc[k]; doc[k] = s[:10] + ("A" if s[10] != "A" else "B") + s[11:]
                break
        else:
            self.fail("unexpected envelope shape: %s" % list(doc))
        write(mp, json.dumps(doc))
        proj = self.project_dir("stj-8.0.5")
        _c, res = self.run_cli(proj, os.path.join(self.tmp, "out-tmanifest"), store_cfg_file(self.tmp, root, self.trust, "tman.json"))
        self._assert_no_clean(res, "PREREQUISITE_DATABASE_NUGET")


class TestStaleAndFallback(SignedBase):
    def test_stale_signed_snapshot_reports_findings_but_never_clean(self):
        now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        root, trust, _p, _h, _r = build_store(self.tmp, "stalestore", self.body, now - 40 * D, now - 40 * D + H, "stalehub")
        proj = self.project_dir("stj-8.0.3", "stj-8.0.5")
        out = os.path.join(self.tmp, "out-stale")
        _c, res = self.run_cli(proj, out, store_cfg_file(self.tmp, root, trust, "stale.json"))
        d = res["components"]["dependency"]
        st = {p["id"]: p["status"] for p in d["projects"]}
        self.assertEqual(st["stj-8.0.3"], FINDINGS)                  # findings are still reported from a stale snapshot
        self.assertNotEqual(st["stj-8.0.5"], CLEAN)                  # but a stale database never yields CLEAN
        db = d["database"]["NuGet"]
        self.assertEqual(db["freshness"], "stale")
        self.assertIn("STALE", db["freshness_reason"].upper())
        self.assertTrue(db["signature_verified"])

    def test_corrupt_active_version_falls_back_to_last_known_good(self):
        from snapdist_helpers import Upstream, mkzip
        from snapdist.common import Clock
        from snapdist.hub import Hub
        now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        up = Upstream(); self.addCleanup(up.stop)
        from snapdist_helpers import new_keys
        priv, trust, _k = new_keys(self.tmp, "fbhub")
        root = os.path.join(self.tmp, "fbstore")
        lim = {"min_records": {"NuGet": 5, "npm": 5}}
        up.set("NuGet", mkzip(20), now - 2 * H, "1", "md5only")
        hub = Hub(root, priv, trust, base_url=up.base, clock=Clock(now), limits=lim)
        self.assertEqual(hub.update("NuGet")["result"], "updated")
        up.set("NuGet", mkzip(22), now - H, "2", "md5only")
        self.assertEqual(Hub(root, priv, trust, base_url=up.base, clock=Clock(now + H), limits=lim).update("NuGet")["result"], "updated")
        vd = os.path.join(root, "NuGet", "versions")
        newest = sorted(os.listdir(vd))[-1]
        os.remove(os.path.join(vd, newest, "osv-scalibr", "NuGet", "all.zip"))           # active snapshot destroyed
        cfg = helpers.product_cfg_without_machine_store()
        os.environ["SR_STORE_CONFIG"] = store_cfg_file(self.tmp, root, trust, "fb.json")
        checks, _e, snaps = cve_mod.prerequisites(cfg, PRODUCT, VENDOR, os.path.join(PRODUCT, "config", "engine.combined.json"), ["nuget"], True)
        info = snaps["nuget"]
        self.assertTrue(info["ok"] and info["signature_ok"])
        self.assertEqual(info["source"], "fallback")
        self.assertEqual(info["sequence"], 1)                                            # last known-good, fully re-verified
        self.assertIn("fallback", info["detail"])


class TestLegacyUnsignedNeverClean(unittest.TestCase):
    """Explicit legacy mode (require_signed=false) with a stub engine: unsigned data can report findings but never CLEAN."""

    def test_unsigned_snapshot_clean_is_downgraded(self):
        e = Env()
        self.addCleanup(e.cleanup)
        e.csproj("src/App/App.csproj")
        e.stub({"snapshot": snapshot(signed=False), "report": report([project("src/App", "CLEAN")], snap_fresh="ok")})
        r = _load(os.path.join(e.eng, "stub.json"))
        r["report"]["snapshots"]["NuGet"]["signature_ok"] = False
        e.stub(r)
        _c, res = e.run()
        d = res["components"]["dependency"]
        self.assertEqual(d["projects"][0]["status"], NOT_ASSESSED)
        self.assertEqual(d["projects"][0]["reasons"][-1]["code"], "COMBINER_GUARD_UNVERIFIED_DB")
        self.assertNotEqual(res["overall"], CLEAN)
        self.assertFalse(d["database"]["NuGet"]["signature_verified"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
