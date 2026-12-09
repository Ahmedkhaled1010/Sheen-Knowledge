"""Unit and component tests for the combined product (stub engine; no real scanner needed)."""
import json
import os
import unittest

from helpers import Env, finding, project, report, snapshot, source_doc, sfinding, write, rd, PRODUCT  # noqa: F401  (helpers adds tools/ to sys.path)

from srcombined import cli, cve as cve_mod, detect, merge, source
from srcombined.model import CLEAN, FINDINGS, NOT_ASSESSED, SCAN_ERROR, rollup


class TestDetect(unittest.TestCase):
    def setUp(self):
        self.e = Env()

    def tearDown(self):
        self.e.cleanup()

    def test_ecosystems_and_support_flags(self):
        e = self.e
        e.csproj("a/a.csproj")
        write(os.path.join(e.proj, "web/package.json"), "{}")
        write(os.path.join(e.proj, "py/requirements-dev.txt"), "x")
        write(os.path.join(e.proj, "svc/pom.xml"), "")
        write(os.path.join(e.proj, "go/go.mod"), "")
        d = detect.detect(e.proj, {"nuget", "npm"})
        self.assertEqual(d["supported_found"], ["npm", "nuget"])
        self.assertEqual(set(d["unsupported_found"]), {"pypi", "maven", "go"})

    def test_skips_vendor_dirs(self):
        e = self.e
        write(os.path.join(e.proj, "node_modules/x/package.json"), "{}")
        write(os.path.join(e.proj, ".git/x/pom.xml"), "")
        write(os.path.join(e.proj, "obj/a.csproj"), "")
        d = detect.detect(e.proj, {"nuget", "npm"})
        self.assertEqual(d["manifests"], [])
        self.assertIn("node_modules", d["skipped_dirs"])

    def test_component_gaps_detected(self):
        e = self.e
        write(os.path.join(e.proj, "Dockerfile"), "FROM x")
        write(os.path.join(e.proj, ".github/workflows/ci.yml"), "")
        write(os.path.join(e.proj, "infra/main.bicep"), "")
        write(os.path.join(e.proj, "web/libman.json"), "{}")
        kinds = {c["kind"] for c in detect.detect(e.proj, {"nuget"})["components"]}
        self.assertEqual(kinds, {"container-images", "ci-actions", "iac-bicep", "frontend-libman"})

    def test_test_path_classification(self):
        for p in ("tests/UnitTests", "src/Foo.Tests", "PublicApiIntegrationTests", "test/x", "e2e/app"):
            self.assertTrue(detect.is_test_path(p, ["e2e"]), p)
        for p in ("src/Web", "src/latest", "src/Contest.Api", "src/PublicApi"):
            self.assertFalse(detect.is_test_path(p), p)


class TestSourceValidation(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        write(os.path.join(self.e.proj, "a/a.cs"), "line1\nvar token = abc;\nline3\n")

    def tearDown(self):
        self.e.cleanup()

    def val(self, findings, **kw):
        return source.validate(source_doc(findings, **kw), root=self.e.proj)

    def test_valid_finding_with_verified_evidence(self):
        v = self.val([sfinding(line=2, excerpt="var token = abc;")])
        self.assertEqual(len(v["findings"]), 1)
        self.assertEqual(v["findings"][0]["evidence"][0]["check"], "verified")
        self.assertEqual(v["warnings"], [])

    def test_rejections_are_listed_not_dropped(self):
        bad = [
            sfinding("F-02", file="missing.cs"),
            sfinding("F-03", line=99),
            sfinding("F-04", sev="SEVERE"),
            sfinding("F-05", conf="MAYBE"),
            sfinding("F-06", file="../outside.cs"),
            sfinding("F-07", file="/abs/x.cs"),
            {"id": "F-08", "title": "no evidence", "severity": "LOW", "confidence": "CONFIRMED"},
        ]
        v = self.val(bad)
        self.assertEqual(len(v["findings"]), 0)
        self.assertEqual(sorted(r["id"] for r in v["rejected"]), ["F-02", "F-03", "F-04", "F-05", "F-06", "F-07", "F-08"])

    def test_duplicate_id_rejected(self):
        v = self.val([sfinding("F-01"), sfinding("F-01", line=2)])
        self.assertEqual(len(v["findings"]), 1)
        self.assertEqual(v["rejected"][0]["problems"], ["duplicate id F-01"])

    def test_excerpt_mismatch_is_warning_only(self):
        v = self.val([sfinding(line=2, excerpt="completely different text here")])
        self.assertEqual(len(v["findings"]), 1)
        self.assertTrue(any("EXCERPT_MISMATCH" in w for w in v["warnings"]))

    def test_secret_redaction(self):
        v = self.val([sfinding(line=2, excerpt="Password=Sup3rS3cretValue; key", description="uses apikey: abcdef123456 here")])
        f = v["findings"][0]
        self.assertNotIn("Sup3rS3cretValue", json.dumps(f))
        self.assertNotIn("abcdef123456", json.dumps(f))
        self.assertGreaterEqual(f["redactions"], 2)

    def test_already_redacted_not_flagged(self):
        v = self.val([sfinding(line=2, excerpt='JWT_SECRET_KEY = "****";')])
        self.assertEqual(v["findings"][0]["redactions"], 0)

    def test_wrong_schema_is_fatal(self):
        self.assertIsNotNone(source.validate({"schema": "other", "findings": []}, root=self.e.proj)["fatal"])
        self.assertIsNotNone(source.validate({"schema": "sr.source/1", "findings": "x"}, root=self.e.proj)["fatal"])


class TestSourceStatus(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        write(os.path.join(self.e.proj, "a/a.cs"), "x\n")
        self.areas = cli.load_cfg()["required_source_areas"]

    def tearDown(self):
        self.e.cleanup()

    def comp(self, doc, root=True):
        v = source.validate(doc, root=self.e.proj if root else None)
        return source.component(v, root, self.areas)

    def test_not_provided_is_not_assessed(self):
        c = source.component(None, True, self.areas, provided=False)
        self.assertEqual((c["status"], c["complete"]), (NOT_ASSESSED, False))

    def test_findings(self):
        c = self.comp(source_doc([sfinding()]))
        self.assertEqual((c["status"], c["complete"]), (FINDINGS, True))

    def test_clean_requires_full_complete_coverage(self):
        self.assertEqual(self.comp(source_doc([]))["status"], CLEAN)
        self.assertEqual(self.comp(source_doc([], mode="targeted"))["status"], NOT_ASSESSED)
        cov = [{"area": a, "status": "Reviewed", "reason": ""} for a in self.areas]
        cov[0]["status"] = "Partially reviewed"
        c = self.comp(source_doc([], coverage=cov))
        self.assertEqual(c["status"], NOT_ASSESSED)
        self.assertIn("COVERAGE_INCOMPLETE", [r["code"] for r in c["reasons"]])

    def test_clean_not_possible_with_missing_area_or_unexplained_na(self):
        cov = [{"area": a, "status": "Reviewed", "reason": ""} for a in self.areas[1:]]
        self.assertEqual(self.comp(source_doc([], coverage=cov))["status"], NOT_ASSESSED)
        cov = [{"area": a, "status": "Reviewed", "reason": ""} for a in self.areas]
        cov[0] = {"area": self.areas[0], "status": "Not applicable", "reason": ""}
        self.assertEqual(self.comp(source_doc([], coverage=cov))["status"], NOT_ASSESSED)
        cov[0]["reason"] = "no such feature"
        self.assertEqual(self.comp(source_doc([], coverage=cov))["status"], CLEAN)

    def test_no_clean_without_project_root(self):
        self.assertEqual(self.comp(source_doc([]), root=False)["status"], NOT_ASSESSED)

    def test_only_rejected_is_scan_error_and_findings_with_rejects_incomplete(self):
        c = self.comp(source_doc([sfinding(file="nope.cs")]))
        self.assertEqual(c["status"], SCAN_ERROR)
        c = self.comp(source_doc([sfinding(), sfinding("F-02", file="nope.cs")]))
        self.assertEqual((c["status"], c["complete"]), (FINDINGS, False))

    def test_invalid_document_is_scan_error(self):
        v = source.validate({"schema": "bad"}, root=self.e.proj)
        self.assertEqual(source.component(v, True, self.areas)["status"], SCAN_ERROR)


class TestRollup(unittest.TestCase):
    def test_clean_only_when_everything_clean_and_complete(self):
        self.assertEqual(rollup([(CLEAN, True), (CLEAN, True)])[0], CLEAN)
        self.assertEqual(rollup([(CLEAN, True), (CLEAN, False)])[0], NOT_ASSESSED)
        self.assertEqual(rollup([(CLEAN, True), (NOT_ASSESSED, False)])[0], NOT_ASSESSED)
        self.assertEqual(rollup([(CLEAN, True), (SCAN_ERROR, False)])[0], SCAN_ERROR)
        self.assertEqual(rollup([])[0], NOT_ASSESSED)

    def test_findings_win_but_incomplete_is_kept(self):
        head, complete, _ = rollup([(FINDINGS, True), (NOT_ASSESSED, False)])
        self.assertEqual((head, complete), (FINDINGS, False))
        head, complete, _ = rollup([(FINDINGS, True), (SCAN_ERROR, False)])
        self.assertEqual((head, complete), (FINDINGS, False))


class TestCveComponent(unittest.TestCase):
    """The combiner logic around the engine, using a stub engine."""

    def setUp(self):
        self.e = Env()
        self.e.csproj("src/App/App.csproj")
        self.e.csproj("tests/UnitTests/UnitTests.csproj")
        self.e.csproj("src/Other/Other.csproj")

    def tearDown(self):
        self.e.cleanup()

    def go(self, projects, snap_fresh="ok", **kw):
        self.e.stub({"snapshot": snapshot(snap_fresh), "report": report(projects, snap_fresh=snap_fresh, **kw), "scan_exit": 2})
        code, res = self.e.run()
        return code, res

    def test_mixed_statuses_are_preserved_and_never_clean_overall(self):
        code, res = self.go([project("src/App", FINDINGS, [finding()]), project("src/Other", CLEAN),
                             project("tests/UnitTests", NOT_ASSESSED, reasons=[{"code": "NO_LOCKFILE", "detail": "x"}])])
        d = res["components"]["dependency"]
        self.assertEqual(d["summary"], {FINDINGS: 1, CLEAN: 1, NOT_ASSESSED: 1, SCAN_ERROR: 0})
        self.assertEqual(d["status"], FINDINGS)
        self.assertFalse(d["complete"])
        self.assertEqual(code, 1)

    def test_all_clean_is_clean_and_complete(self):
        code, res = self.go([project("src/App", CLEAN), project("src/Other", CLEAN), project("tests/UnitTests", CLEAN)])
        d = res["components"]["dependency"]
        self.assertEqual((d["status"], d["complete"]), (CLEAN, True))
        self.assertEqual(res["overall"], NOT_ASSESSED)  # source review not provided
        self.assertEqual(code, 2)

    def test_clean_overall_needs_source_clean_too(self):
        src = os.path.join(self.e.base, "src.json")
        write(os.path.join(self.e.proj, "a/a.cs"), "x\n")
        write(src, json.dumps(source_doc([])))
        self.e.stub({"snapshot": snapshot(), "report": report([project("src/App", CLEAN), project("src/Other", CLEAN), project("tests/UnitTests", CLEAN)]), "scan_exit": 0})
        code, res = self.e.run(source=src)
        self.assertEqual((res["overall"], res["complete"], code), (CLEAN, True, 0))

    def test_engine_clean_without_db_load_evidence_becomes_scan_error(self):
        _c, res = self.go([project("src/App", CLEAN, db_loaded=False), project("src/Other", CLEAN), project("tests/UnitTests", CLEAN)])
        p = next(p for p in res["components"]["dependency"]["projects"] if p["id"] == "src/App")
        self.assertEqual(p["status"], SCAN_ERROR)
        self.assertEqual(res["components"]["dependency"]["status"], SCAN_ERROR)

    def test_engine_clean_with_zero_packages_or_network_becomes_scan_error(self):
        _c, res = self.go([project("src/App", CLEAN, scanned=0), project("src/Other", CLEAN, net=1), project("tests/UnitTests", CLEAN)])
        st = {p["id"]: p["status"] for p in res["components"]["dependency"]["projects"]}
        self.assertEqual((st["src/App"], st["src/Other"], st["tests/UnitTests"]), (SCAN_ERROR, SCAN_ERROR, CLEAN))

    def test_stale_database_never_accepted_as_clean(self):
        _c, res = self.go([project("src/App", CLEAN), project("src/Other", CLEAN), project("tests/UnitTests", CLEAN)], snap_fresh="stale")
        d = res["components"]["dependency"]
        self.assertNotEqual(d["status"], CLEAN)
        self.assertTrue(all(p["status"] == NOT_ASSESSED for p in d["projects"]))

    def test_findings_status_without_findings_is_scan_error(self):
        _c, res = self.go([project("src/App", FINDINGS, []), project("src/Other", CLEAN), project("tests/UnitTests", CLEAN)])
        p = next(p for p in res["components"]["dependency"]["projects"] if p["id"] == "src/App")
        self.assertEqual(p["status"], SCAN_ERROR)

    def test_engine_failure_modes(self):
        e = self.e
        e.stub({"snapshot": snapshot(), "report": report([project("src/App", CLEAN)]), "scan_exit": 7})
        _c, res = e.run()
        self.assertEqual(res["components"]["dependency"]["status"], SCAN_ERROR)
        self.assertEqual(res["components"]["dependency"]["reasons"][0]["code"], "ENGINE_FAILED")
        # summary mismatch
        bad = report([project("src/App", CLEAN)], summary={FINDINGS: 0, CLEAN: 5, NOT_ASSESSED: 0, SCAN_ERROR: 0})
        e.stub({"snapshot": snapshot(), "report": bad, "scan_exit": 0})
        _c, res = e.run(force=True)
        self.assertEqual(res["components"]["dependency"]["reasons"][0]["code"], "ENGINE_REPORT_INCONSISTENT")
        # not offline
        e.stub({"snapshot": snapshot(), "report": report([project("src/App", CLEAN)], offline=False), "scan_exit": 0})
        _c, res = e.run(force=True)
        self.assertEqual(res["components"]["dependency"]["status"], SCAN_ERROR)
        # unknown schema
        r = report([project("src/App", CLEAN)])
        r["schema_version"] = "2"
        e.stub({"snapshot": snapshot(), "report": r, "scan_exit": 0})
        _c, res = e.run(force=True)
        self.assertEqual(res["components"]["dependency"]["status"], SCAN_ERROR)

    def test_prerequisite_failures_are_not_assessed(self):
        e = self.e
        e.set_engine_cfg(exe=os.path.join(e.base, "does-not-exist.exe"))
        _c, res = e.run()
        d = res["components"]["dependency"]
        self.assertEqual(d["status"], NOT_ASSESSED)
        self.assertEqual(d["reasons"][0]["code"], "PREREQUISITE_SCANNER_PRESENT")
        e.set_engine_cfg(sha_override="00" * 32)
        _c, res = e.run(force=True)
        self.assertIn("PREREQUISITE_SCANNER_HASH", [r["code"] for r in res["components"]["dependency"]["reasons"]])
        e.set_engine_cfg()
        e.stub({"snapshot": snapshot(), "snapshot_exit": 3, "report": report([])})
        _c, res = e.run(force=True)
        self.assertEqual(res["components"]["dependency"]["status"], NOT_ASSESSED)
        self.assertEqual(res["components"]["dependency"]["reasons"][0]["code"], "PREREQUISITE_DATABASE_NUGET")

    def test_database_not_ok_is_not_assessed(self):
        self.e.stub({"snapshot": snapshot(ok=False), "report": report([])})
        _c, res = self.e.run()
        self.assertEqual(res["components"]["dependency"]["status"], NOT_ASSESSED)

    def test_unsupported_ecosystem_makes_clean_incomplete(self):
        write(os.path.join(self.e.proj, "svc/requirements.txt"), "flask")
        _c, res = self.go([project("src/App", CLEAN), project("src/Other", CLEAN), project("tests/UnitTests", CLEAN)])
        d = res["components"]["dependency"]
        self.assertEqual(d["status"], NOT_ASSESSED)
        self.assertFalse(d["complete"])
        self.assertEqual(d["gaps"][0]["code"], "NO_ADAPTER")
        self.assertTrue(any(t["title"].startswith("Cover pypi") for t in res["tasks"]))

    def test_only_unsupported_ecosystem_is_not_assessed_without_running(self):
        e2 = Env()
        try:
            write(os.path.join(e2.proj, "go.mod"), "module x")
            e2.stub({"snapshot": snapshot(), "report": report([]), "scan_exit": 0})
            code, res = e2.run()
            d = res["components"]["dependency"]
            self.assertEqual((d["status"], d["reasons"][0]["code"]), (NOT_ASSESSED, "NO_ADAPTER"))
            self.assertFalse(os.path.exists(os.path.join(e2.out, "evidence", "cve", "engine-report.json")))
        finally:
            e2.cleanup()

    def test_no_manifests_is_not_clean(self):
        e2 = Env()
        try:
            write(os.path.join(e2.proj, "README.md"), "x")
            _c, res = e2.run()
            d = res["components"]["dependency"]
            self.assertEqual((d["status"], d["reasons"][0]["code"]), (NOT_ASSESSED, "NO_MANIFESTS"))
        finally:
            e2.cleanup()

    def test_uncovered_components_disclosed_but_do_not_downgrade_complete_scan(self):
        write(os.path.join(self.e.proj, "Dockerfile"), "FROM x")
        _c, res = self.go([project("src/App", CLEAN), project("src/Other", CLEAN), project("tests/UnitTests", CLEAN)])
        d = res["components"]["dependency"]
        self.assertEqual((d["status"], d["complete"]), (CLEAN, True))
        self.assertEqual([u["name"] for u in d["uncovered"]], ["container-images"])
        self.assertTrue(any(t["title"].startswith("Cover container-images") for t in res["tasks"]))
        report_md = rd(os.path.join(self.e.out, "SECURITY-REPORT.md"))
        self.assertIn("container-images", report_md)

    def test_no_cve_flag_is_not_assessed_never_clean(self):
        code, res = self.e.run(no_cve=True)
        d = res["components"]["dependency"]
        self.assertEqual((d["status"], d["reasons"][0]["code"]), (NOT_ASSESSED, "SKIPPED_BY_USER"))

    def test_test_scope_classification_and_dedupe(self):
        f = finding()
        _c, res = self.go([project("src/App", FINDINGS, [f]), project("src/Other", FINDINGS, [f]), project("tests/UnitTests", FINDINGS, [f])])
        d = res["components"]["dependency"]
        self.assertEqual(len(d["findings"]), 3)
        self.assertEqual(len(d["unique"]), 1)
        self.assertEqual(sorted(d["unique"][0]["projects"]), ["src/App", "src/Other", "tests/UnitTests"])
        self.assertEqual(sorted(d["unique"][0]["scopes"]), ["production", "test"])

    def test_unusual_ids_flagged_never_altered(self):
        f = finding(adv="GHSA-xxxx-yyyy-zzzz", cve="CVE-2026-128081")
        _c, res = self.go([project("src/App", FINDINGS, [f]), project("src/Other", CLEAN), project("tests/UnitTests", CLEAN)])
        u = res["components"]["dependency"]["unique"][0]
        self.assertEqual(u["cve"], ["CVE-2026-128081"])
        self.assertEqual(u["advisory_id"], "GHSA-xxxx-yyyy-zzzz")
        self.assertEqual(len(u["id_notes"]), 2)
        md = rd(os.path.join(self.e.out, "SECURITY-REPORT.md"))
        self.assertIn("CVE-2026-128081", md)
        self.assertIn("unusual", md)

    def test_vendored_manifest_detects_tampering(self):
        ok, probs = cve_mod.verify_manifest(os.path.join(PRODUCT, "vendor", "cve-engine"), os.path.join(PRODUCT, "vendor", "MANIFEST.cve-engine.sha256"))
        self.assertTrue(ok, probs[:3])
        # tamper with a throwaway copy of a tiny tree
        d = os.path.join(self.e.base, "tree")
        write(os.path.join(d, "a.txt"), "one")
        m = os.path.join(self.e.base, "m.sha256")
        write(m, "%s *a.txt\n" % __import__("hashlib").sha256(b"one").hexdigest())
        self.assertTrue(cve_mod.verify_manifest(d, m)[0])
        write(os.path.join(d, "a.txt"), "two")
        self.assertFalse(cve_mod.verify_manifest(d, m)[0])
        write(os.path.join(d, "a.txt"), "one")
        write(os.path.join(d, "extra.txt"), "x")
        self.assertFalse(cve_mod.verify_manifest(d, m)[0])


class TestMergeAndRender(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.e.csproj("src/App/App.csproj")
        self.e.csproj("tests/UnitTests/UnitTests.csproj")
        write(os.path.join(self.e.proj, "a/a.cs"), "var jwt = 1;\nusing Foo.Authentication.Library;\n")
        self.src = os.path.join(self.e.base, "src.json")

    def tearDown(self):
        self.e.cleanup()

    def run_both(self, findings, projects):
        write(self.src, json.dumps(source_doc(findings)))
        self.e.stub({"snapshot": snapshot(), "report": report(projects), "scan_exit": 2})
        return self.e.run(source=self.src)

    def test_priority_ordering_and_tracks_not_summed(self):
        _c, res = self.run_both(
            [sfinding("F-01", "HIGH"), sfinding("F-02", "LOW", line=2), sfinding("F-03", "CRITICAL", line=1)],
            [project("src/App", FINDINGS, [finding("Crit.Pkg", "1.0", "GHSA-crit", "CRITICAL"), finding("Low.Pkg", "1.0", "GHSA-lowx", "LOW")]),
             project("tests/UnitTests", FINDINGS, [finding("Test.Pkg", "1.0", "GHSA-test", "HIGH")])])
        keys = [(r["priority"], r["severity"], r["track"]) for r in res["priority"]]
        self.assertEqual(keys[0][0], "P0")
        self.assertEqual(keys, sorted(keys, key=lambda k: (k[0], ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFORMATIONAL"].index(k[1]), 0 if k[2] == "source" else 1)))
        # production CRITICAL dependency is P0, test-only HIGH is P2
        pr = {r["key"].split(" ")[0]: r["priority"] for r in res["priority"] if r["track"] == "dependency"}
        self.assertEqual(pr["Crit.Pkg@1.0"], "P0")
        self.assertEqual(pr["Test.Pkg@1.0"], "P2")
        self.assertEqual(len(res["components"]["source"]["findings"]), 3)
        self.assertEqual(len(res["components"]["dependency"]["unique"]), 3)
        self.assertEqual(len(res["priority"]), 6)  # one row per item, no double counting

    def test_links_declared_and_name_mention_no_double_count(self):
        pj = [project("src/App", FINDINGS, [finding("Foo.Authentication.Library", "1.0", "GHSA-link", "HIGH"), finding("Declared.Pkg", "2.0", "GHSA-decl", "MEDIUM"), finding("Short", "1", "GHSA-shrt", "LOW")])]
        _c, res = self.run_both([sfinding("F-01", "HIGH", file="a/a.cs", line=2, excerpt="using Foo.Authentication.Library;", related_packages=["Declared.Pkg"]),
                                 sfinding("F-02", "LOW", description="mentions Short in passing")], pj)
        got = {(l["source_id"], l["package"], l["basis"]) for l in res["links"]}
        self.assertIn(("F-01", "Foo.Authentication.Library", "name-mention"), got)
        self.assertIn(("F-01", "Declared.Pkg", "declared"), got)
        self.assertFalse(any(l["package"] == "Short" for l in res["links"]))  # too short for a name-mention link
        self.assertEqual(len(res["components"]["dependency"]["unique"]), 3)  # links add no items

    def test_every_item_maps_to_exactly_one_task(self):
        pj = [project("src/App", FINDINGS, [finding("Pkg.One", "1", "GHSA-one1", "HIGH"), finding("Pkg.One", "1", "GHSA-one2", "LOW", cve="CVE-2024-0002"), finding("Pkg.Two", "1", "GHSA-two1", "MEDIUM")]),
              project("tests/UnitTests", NOT_ASSESSED, reasons=[{"code": "NO_LOCKFILE", "detail": "missing"}])]
        _c, res = self.run_both([sfinding("F-01"), sfinding("F-02", "LOW", conf="PROBABLE", line=2)], pj)
        tasks = res["tasks"]
        ids = [t["id"] for t in tasks]
        self.assertEqual(ids, ["SEC-%03d" % i for i in range(1, len(tasks) + 1)])
        seen = {}
        for t in tasks:
            for it in t["items"]:
                key = (t["track"], it, t["kind"] if t["kind"] != "source-verify" else "source-fix")
                self.assertNotIn(key, seen, "item mapped twice: %s" % (key,))
                seen[key] = t["id"]
        self.assertEqual(sum(1 for t in tasks if t["kind"] == "dependency-upgrade"), 2)  # one per package@version
        self.assertEqual(sum(1 for t in tasks if t["kind"].startswith("source-")), 2)
        self.assertTrue(any(t["kind"] == "source-verify" for t in tasks))
        self.assertTrue(any(t["kind"] == "assessment" and "NO_LOCKFILE" in t["title"] for t in tasks))
        pr = [t["priority"] for t in tasks]
        self.assertEqual(pr, sorted(pr))
        for t in tasks:
            self.assertTrue(os.path.isfile(os.path.join(self.e.out, "tasks", t["id"] + ".md")))

    def test_report_preserves_evidence_and_provenance(self):
        pj = [project("src/App", FINDINGS, [finding("Foo", "1.2.3", "GHSA-prov", "HIGH", cve="CVE-2024-9999", fixed=("1.2.4", "2.0.0"))])]
        _c, res = self.run_both([sfinding("F-01", "HIGH", file="a/a.cs", line=2, excerpt="using Foo.Authentication.Library;")], pj)
        md = rd(os.path.join(self.e.out, "SECURITY-REPORT.md"))
        for needle in ("`a/a.cs:2`", "using Foo.Authentication.Library;", "GHSA-prov", "CVE-2024-9999", "1.2.4, 2.0.0", "Snapshot sha256",
                       "provenance verified: NO", "not production ready", "FINDINGS", "NOT_ASSESSED", "CLEAN", "SCAN_ERROR", "Static analysis only; not dynamically tested"):
            self.assertIn(needle, md, needle)
        t = rd(os.path.join(self.e.out, "tasks", "SEC-001.md"))
        self.assertIn("Acceptance criteria", t)
        idx = rd(os.path.join(self.e.out, "SECURITY-TASKS.md"))
        self.assertIn("no task has been applied", idx)
        for name in ("combined-results.json", "RUN-MANIFEST.json"):
            self.assertTrue(os.path.isfile(os.path.join(self.e.out, name)))
        self.assertTrue(os.path.isfile(os.path.join(self.e.out, "evidence", "cve", "engine-report.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.e.out, "evidence", "source-findings.input.json")))

    def test_project_not_modified(self):
        from helpers import tree_hash
        before = tree_hash(self.e.proj)
        self.run_both([sfinding("F-01")], [project("src/App", FINDINGS, [finding()])])
        self.assertEqual(tree_hash(self.e.proj), before)


class TestGuards(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.e.csproj("a/a.csproj")

    def tearDown(self):
        self.e.cleanup()

    def main(self, out, *extra):
        return cli.main(["run", "--root", self.e.proj, "--out", out, "--engine-dir", self.e.eng, "--engine-config", self.e.cfg_path, "--no-cve", *extra])

    def test_output_inside_project_refused(self):
        self.assertEqual(self.main(os.path.join(self.e.proj, "out")), 64)
        self.assertFalse(os.path.exists(os.path.join(self.e.proj, "out")))

    def test_project_inside_output_refused(self):
        self.assertEqual(cli.main(["run", "--root", self.e.proj, "--out", self.e.base, "--no-cve"]), 64)

    def test_nonempty_foreign_folder_refused_even_with_force(self):
        d = os.path.join(self.e.base, "other")
        write(os.path.join(d, "keep.txt"), "x")
        self.assertEqual(self.main(d, "--force"), 64)
        self.assertTrue(os.path.isfile(os.path.join(d, "keep.txt")))

    def test_rerun_needs_force_and_only_replaces_product_files(self):
        out = self.e.out
        self.main(out)
        write(os.path.join(out, "mine.txt"), "x")
        self.assertEqual(self.main(out), 64)
        self.main(out, "--force")
        self.assertTrue(os.path.isfile(os.path.join(out, "mine.txt")))

    def test_missing_root_refused(self):
        self.assertEqual(cli.main(["run", "--root", os.path.join(self.e.base, "nope"), "--out", self.e.out]), 64)


class TestOutputStaging(unittest.TestCase):
    """Regression: the skill stages the agent JSON outside OUT; the orchestrator initializes OUT and copies the JSON in."""

    def setUp(self):
        self.e = Env()
        self.e.csproj("a/a.csproj")
        write(os.path.join(self.e.proj, "a", "a.cs"), "class A {}")
        self.stage = os.path.join(self.e.base, "stage")
        self.src = write(os.path.join(self.stage, "source-findings.json"), json.dumps(source_doc([sfinding()])))

    def tearDown(self):
        self.e.cleanup()

    def run_cli(self, out, *extra):
        return cli.main(["run", "--root", self.e.proj, "--out", out, "--engine-dir", self.e.eng, "--engine-config", self.e.cfg_path,
                         "--no-cve", "--source-findings", self.src, *extra])

    def test_fresh_output_with_staged_json_works_and_json_preserved(self):
        self.assertFalse(os.path.exists(self.e.out))
        self.assertIn(self.run_cli(self.e.out), (0, 1, 2))
        self.assertTrue(os.path.isfile(os.path.join(self.e.out, cli_marker())))
        kept = os.path.join(self.e.out, "evidence", "source-findings.input.json")
        self.assertTrue(os.path.isfile(kept))
        self.assertEqual(rd(kept), rd(self.src))
        self.assertTrue(os.path.isfile(os.path.join(self.e.out, "SECURITY-REPORT.md")))

    def test_unmarked_nonempty_output_still_refused_even_with_force(self):
        write(os.path.join(self.e.out, "evidence", "source-findings.json"), "{}")  # the old, defective staging
        self.assertEqual(self.run_cli(self.e.out), 64)
        self.assertEqual(self.run_cli(self.e.out, "--force"), 64)
        self.assertFalse(os.path.isfile(os.path.join(self.e.out, cli_marker())))

    def test_marked_output_requires_force(self):
        self.run_cli(self.e.out)
        self.assertEqual(self.run_cli(self.e.out), 64)
        self.assertIn(self.run_cli(self.e.out, "--force"), (0, 1, 2))
        self.assertTrue(os.path.isfile(os.path.join(self.e.out, "evidence", "source-findings.input.json")))

    def test_staged_json_survives_force_rerun_and_stays_outside_output(self):
        self.run_cli(self.e.out)
        self.run_cli(self.e.out, "--force")
        self.assertTrue(os.path.isfile(self.src))
        self.assertFalse(cli._inside(self.src, self.e.out))


def cli_marker():
    return cli.load_cfg()["output"]["marker_file"]


class TestIdNotes(unittest.TestCase):
    def test_notes(self):
        self.assertEqual(cve_mod.id_notes("GHSA-8g4q-xg66-9fp4", ["CVE-2024-43485"]), [])
        self.assertEqual(len(cve_mod.id_notes("GHSA-6vhm-j9h7-f9gh", ["CVE-2026-128082"])), 1)
        self.assertEqual(len(cve_mod.id_notes("GHSA-bad", [])), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
