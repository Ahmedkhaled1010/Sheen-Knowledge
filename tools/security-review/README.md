# Security Review + CVE 1.0.0-rc1 (release candidate; see INSTALL-AND-USAGE.md)

One `/security-review` entry point that runs a full-repository **source-code security review** (the existing `security-review-agent`) and an offline **dependency CVE scan** (the CVE engine), then writes **one prioritized report**, a task list and one task file per remediation item.

> **Experimental working copy. Not production ready. No production rollout has been performed.**
> Engine provenance is **not verified**, the engine's own tests were **not re-run**, and the database is a local offline snapshot that this product does **not** download, distribute or schedule. See `docs/INTEGRATION-BLOCKERS.md`.

## What it produces (outside the project, read-only)

```
<out>/SECURITY-REPORT.md      one combined, prioritized report (statuses, evidence, provenance, gaps)
<out>/SECURITY-TASKS.md       prioritized task index and item-to-task map
<out>/tasks/SEC-###.md        one actionable task per remediation item
<out>/combined-results.json   machine-readable results
<out>/RUN-MANIFEST.json       versions, hashes, statuses of this run
<out>/evidence/               engine report, scanner output, detection, input findings
```

Statuses are never blurred: **FINDINGS**, **CLEAN**, **NOT_ASSESSED**, **SCAN_ERROR**. An incomplete dependency scan is never CLEAN.

## Layout

```
.claude/skills/security-review/SKILL.md   the /security-review entry point (orchestrates the agent and the tools)
.claude/agents/security-review-agent.md   verbatim copy of the existing agent (not modified)
vendor/cve-engine/                        copy of eval/engine-fixed/src with two documented fixes (R2, R3; docs/MILESTONE-2-R2-R3.md) + hash manifests
config/combined.json                      product configuration (priorities, required areas, disclosures)
config/engine.combined.json               engine configuration (same pinned values as engine-fixed's own config)
tools/sr.py, tools/srcombined/            orchestrator: preflight | validate-source | run
docs/                                     design, usage, behavioral spec, contract, blockers, provenance, status
examples/eshop-source-findings.json       example source findings (from the validated eShopOnWeb report)
tests/                                    unit/component tests, real-engine integration test, mutation check
```

## Quick start

```
python -B -I tools/sr.py preflight --root <project>
python -B -I tools/sr.py run --root <project> --out <output-folder> [--source-findings findings.json] [--no-cve]
python -B -m unittest discover -s tests
```

Inside Claude Code, run `/security-review [path]` from this folder (untested; see blockers). Details: `docs/USAGE.md`.
