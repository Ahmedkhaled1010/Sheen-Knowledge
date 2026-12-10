# Source findings contract: `sr.source/1`

The source-review agent is read-only (Read, Grep, Glob, Skill) and cannot write files. It returns its result as text. The entry point skill asks it to append one JSON document in this contract and saves it outside the project. `tools/sr.py validate-source` and `run` validate it. Nothing is dropped silently: invalid findings are listed as **rejected** with reasons.

```json
{
  "schema": "sr.source/1",
  "reviewer": {"name": "security-review-agent", "model": "...", "note": "..."},
  "scope": {"mode": "full", "paths_reviewed": ["src/"], "excluded": ["**/obj/**"], "limitations": ["static analysis only"]},
  "profile": {"languages": ["C#"], "frameworks": ["ASP.NET Core"]},
  "coverage": [
    {"area": "authentication", "status": "Reviewed", "reason": ""},
    {"area": "file_handling", "status": "Not applicable", "reason": "no file APIs"},
    {"area": "secrets", "status": "Partially reviewed", "reason": "no git history"}
  ],
  "findings": [
    {
      "id": "F-01",
      "title": "...",
      "severity": "HIGH",
      "confidence": "CONFIRMED",
      "category": "authentication",
      "cwe": ["CWE-798"],
      "evidence": [{"file": "src/App/Config.cs", "line": 11, "end_line": 12, "excerpt": "const string KEY = \"****\";"}],
      "description": "...", "attack_scenario": "...", "impact": "...", "recommendation": "...",
      "acceptance_criteria": ["..."], "verification_needed": ["... (needs approval)"],
      "related_packages": ["System.IdentityModel.Tokens.Jwt"], "mitigations_checked": ["..."], "cvss_vector": "CVSS:3.1/..."
    }
  ]
}
```

## Field rules

| Field | Rule |
|---|---|
| `schema` | must be exactly `sr.source/1`, otherwise the whole input is rejected and the source component is SCAN_ERROR |
| `severity` | CRITICAL, HIGH, MEDIUM, LOW or INFORMATIONAL (INFO and MODERATE are normalized) |
| `confidence` | CONFIRMED (full path visible in code), PROBABLE (needs verification), INFORMATIONAL (hardening). These match the agent definition |
| `evidence` | required, at least one entry; `file` relative, inside the project, no `..`; `line` integer; optional `end_line`, `excerpt` |
| evidence check | when the project root is known, the file must exist and the line range must be inside it, otherwise the finding is **rejected**. If the excerpt (without `****`) is not found within 2 lines of the range, a warning `EXCERPT_MISMATCH` is added (not a rejection) |
| secrets | secret-looking values in any text field are replaced by `****` and counted (`redactions`); report only path, line and type |
| `id` | unique; a missing id is assigned `SRC-###` with a warning; a duplicate is rejected |
| `related_packages` | optional; used for cross-links with dependency advisories (declared basis) |
| coverage `status` | Reviewed, Partially reviewed, Not applicable (needs a reason), Not reviewed |

## Source status rules (implemented in `source.component`)

- No document supplied: **NOT_ASSESSED** (`SOURCE_REVIEW_NOT_PROVIDED`).
- Wrong schema or unreadable document: **SCAN_ERROR** (`SOURCE_INPUT_INVALID`).
- At least one valid finding: **FINDINGS**. `complete` is false if scope is not `full`, a required area is not Reviewed (or Not applicable with a reason), any finding was rejected, or no project root was given.
- No valid findings and some were rejected: **SCAN_ERROR**.
- No findings, scope `full`, every required area Reviewed or Not applicable with a reason, nothing rejected: **CLEAN**. This means only that the stated static review reported nothing within its coverage. It is not a statement that the code is secure, and the product cannot verify that the declared coverage is honest.
- Otherwise: **NOT_ASSESSED** (`SCOPE_NOT_FULL`, `COVERAGE_INCOMPLETE`).

Required areas are listed in `config/combined.json` (`required_source_areas`).
