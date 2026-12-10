# Design

## Data flow

```
/security-review (SKILL.md)
   |
   |-- preflight ------------------ tools/sr.py preflight           (detect ecosystems, evidence presence, prerequisites)
   |
   |-- source review --------------- security-review-agent (verbatim copy; read-only; returns text)
   |        '--> sr.source/1 JSON saved outside the project by the skill (agent cannot write)
   |
   '-- tools/sr.py run
          1 guard paths (output outside project, marker file)
          2 detect (manifests, components)         detect.py
          3 source component: validate + status    source.py        (file:line checked against real files; secrets redacted)
          4 CVE component: prerequisites, engine   cve.py           (vendored engine CLI, offline; validates and guards its report)
          5 merge: priority list, links, tasks     merge.py         (one item once; links are pointers)
          6 render + write                         render.py        (report, task index, task files, JSON, manifest)
```

## Components and reuse

| Component | Origin | Treatment |
|---|---|---|
| security-review-agent | `~\.claude\agents\security-review-agent.md` | verbatim copy; unchanged; the structured-output contract is requested in the delegation brief, not by editing the agent |
| CVE engine | `eval\engine-fixed\src` | verbatim copy under `vendor/cve-engine`; called only through its CLI (`snapshot-info`, `scan`); never imported, never modified |
| Scanner and database | `Security-Review-Lab\cve-engine\tools` and `\db` | shared, referenced in place through `config/engine.combined.json`; read only; hashes checked |
| Orchestrator | new | `tools/srcombined` |
| Entry point | new | `.claude/skills/security-review/SKILL.md` |

## Status model

Both components and every dependency project end in exactly one of FINDINGS, CLEAN, NOT_ASSESSED, SCAN_ERROR.

- **Dependency CLEAN** is accepted only if the engine says CLEAN **and** the combiner's own guards agree: no engine reasons, database load evidence, zero network attempts, more than zero packages scanned, database present and not stale. A contradiction becomes SCAN_ERROR; a stale or not-ok database becomes NOT_ASSESSED. The component is CLEAN only if every project is CLEAN and no unsupported ecosystem or discovery limit exists.
- **Source CLEAN** needs scope `full`, every required area Reviewed (or Not applicable with a reason), no rejected findings, and a known project root. It means only "nothing reported within the stated coverage"; the combiner cannot verify that the declared coverage is honest.
- **Headline rule** (`model.rollup`): FINDINGS if any finding exists, else SCAN_ERROR, else NOT_ASSESSED, else CLEAN. Completeness is tracked separately and shown wherever the headline appears, so FINDINGS never hides an incomplete assessment.
- **Uncovered components** (container images, CI actions, front-end libraries, IaC) are disclosed prominently and become tasks, but do not by themselves downgrade a complete scan of the supported ecosystems. Unsupported dependency ecosystems do downgrade it.

## Prioritization

Configured in `config/combined.json`. Source: CRITICAL and HIGH are P0, MEDIUM P1, LOW P2, INFORMATIONAL P3. Dependency in production projects: CRITICAL P0, HIGH P1, MEDIUM P2, LOW P3; in test-only projects each step is lower. Assessment gaps are P1 (production or errors) or P2. Ties are ordered by severity, then source before dependency. Test projects are recognized from path segments (`tests`, `*Tests`, `*.Tests`, configured markers).

## No double counting

Source findings and dependency advisories are separate tracks and are never summed. The priority list has one row per item. A cross-link (declared by the agent through `related_packages`, or a verbatim package-name mention in the finding text for names of 8+ characters) is a pointer shown in both places, labelled "related, not causal". Dependency tasks are one per package and installed version (all advisories and projects together). Assessment tasks are one per reason code or gap. Each item maps to exactly one task (tested).

## Evidence and provenance

- Source: every finding keeps `file:line` (and range, redacted excerpt); each is checked against the real file. Missing file or out-of-range line rejects the finding (listed, not scored). Excerpt not found within 2 lines is a warning.
- Dependency: each advisory keeps id, aliases (CVE), summary, severity label/score/vector/basis, affected ranges, fixed versions, references, published/modified, snapshot sha256 and last-modified, and the lockfile and raw scanner output references. Identifiers are shown exactly as reported; unusual shapes are flagged, never altered.
- Run: `RUN-MANIFEST.json` records the product version, agent definition hash, engine manifest hash, engine and scanner versions, database snapshot data and statuses.

## Not designed (deliberately out of scope)

Remediation automation, database download or distribution or scheduling, new ecosystem adapters (would change the engine), dynamic testing, cross-run task tracking, packaging and signing, CI.
