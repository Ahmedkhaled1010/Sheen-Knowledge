# Behavioral specification and conformance map

Derived from the task requirements and from the lessons of the validated evaluation (Source-Audit, validation pass, CVE audit, integrated report). "Implemented" means code exists and a test or a run exercised it; items marked instruction-only live in `SKILL.md` and have not been run in a live session.

| # | Requirement | Where | Evidence |
|---|---|---|---|
| R1 | One entry point `/security-review` | `.claude/skills/security-review/SKILL.md` | instruction-only; skill discovery untested |
| R2 | Full-repository source review by default (not a diff review) | SKILL.md Step 2 brief; contract `scope.mode = full`; source CLEAN needs `full` | `TestSourceStatus.test_clean_requires_full_complete_coverage` |
| R3 | Dependency scan when prerequisites and valid evidence exist | `cve.prerequisites`, `cve.run` | `TestCveComponent.test_prerequisite_failures_are_not_assessed`, real-engine test |
| R4 | One prioritized report combining both result sets | `merge.priority_list`, `render.render_report` | `TestMergeAndRender.test_priority_ordering_and_tracks_not_summed`, eShop end-to-end run |
| R5 | Generate SECURITY-REPORT.md, SECURITY-TASKS.md, tasks/SEC-###.md | `render.write_all` | `test_report_preserves_evidence_and_provenance`, `test_every_item_maps_to_exactly_one_task` |
| R6 | Distinguish FINDINGS / CLEAN / NOT_ASSESSED / SCAN_ERROR | `model.rollup`, `cve._guard_project`, `source.component` | `TestRollup`, `TestCveComponent` (status matrix) |
| R7 | Preserve file:line evidence (and verify it) | `source.validate`, `_check_evidence` | `TestSourceValidation`; example findings validated 10/10 against the real eShop files |
| R8 | Preserve CVE advisory provenance | `cve.normalize`, `render` | `test_report_preserves_evidence_and_provenance`, `test_findings_carry_provenance` |
| R9 | Never call an incomplete dependency scan CLEAN | `_guard_project`, `rollup`, gaps | `test_stale_database_never_accepted_as_clean`, `test_unsupported_ecosystem_makes_clean_incomplete`, `test_engine_clean_without_db_load_evidence...`, mutation check |
| R10 | Read-only unless a remediation task is explicitly requested | `cli.guard_paths`, SKILL.md rules and Remediation section | `TestGuards`, `test_project_not_modified`, integration `test_nothing_modified`; remediation procedure is instruction-only |
| R11 | Support different project types where the scanners permit | `detect.py` (13 ecosystem rules, 6 component rules); engine adapters limited to NuGet and npm | `TestDetect`, `test_only_unsupported_ecosystem_is_not_assessed_without_running`; other ecosystems are NOT_ASSESSED `NO_ADAPTER` |
| R12 | Separate confirmed from needs-verification | contract `confidence` CONFIRMED / PROBABLE / INFORMATIONAL; report sections | `render_report`, `merge.build_tasks` (source-verify type) |
| R13 | Link related findings without double counting | `merge.links` | `test_links_declared_and_name_mention_no_double_count` |
| R14 | Do not invent or silently correct advisory ids | `cve.id_notes` (flag only) | `test_unusual_ids_flagged_never_altered`, `TestIdNotes` |
| R15 | Disclose engine provenance not verified, engine tests not rerun, no production readiness, no DB distribution | `config.disclosures`, report banner, provenance table | `test_report_preserves_evidence_and_provenance` ("provenance verified: NO", "not production ready") |
| R16 | Redact secrets | `source.redact` | `test_secret_redaction`, `test_already_redacted_not_flagged` |
| R17 | Validate first-pass findings (lesson: severities were overstated until re-read) | evidence check is automated; the second-look pass is SKILL.md Step 2 text only | evidence check tested; second-look pass **not automated, not tested** |
| R18 | Report database freshness and scanner/engine versions | `cve.prerequisites`, report section 6 and 7 | real-engine test, eShop run |
| R19 | Surface blockers instead of hiding them | `docs/INTEGRATION-BLOCKERS.md`; prerequisites become reasons and tasks | `test_prerequisite_failures_are_not_assessed` |
