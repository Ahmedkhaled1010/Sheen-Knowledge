# report-lint step

Checks an analysis report (Markdown) for what it forgot to say.

## Usage

```yaml
steps:
  - id: lint
    type: report-lint
    report: analysis/report.md
    # required_sections: [Purpose, Data, Method, Assumptions, Limitations, Findings]   # the default
    # min_words: 15                 # words each required section needs
    # fail_on: high                 # none | high | warn
    # require_confidentiality: false
    # target: "."
```
Use `docs/analysis/analysis-report-template.md` as a starting point.

## Checks

| Rule | Severity | Meaning |
|---|---|---|
| `missing-section` | high | a required section (matched by heading text, any level) is not there |
| `empty-section` | high | the section has fewer than `min_words` words |
| `causal-wording` | warn | causes, leads to, drives, due to, because of, impact of ... and **no study design** is stated |
| `causal-wording` | info | same wording, but a design (randomized, A/B test, causal analysis ...) is mentioned; check it supports the claim |
| `no-sample-size` | warn | percentages appear but no sample size (n =, records, sample size ...) |
| `no-confidentiality-label` | warn | `require_confidentiality` is on and no label is found |

Headings are not checked for causal wording.

## Output
`findings` (`severity`, `rule`, `line`, `detail`), `counts`, `sections`. Fails according to `fail_on`.

## Limits
Heuristics on wording and structure. They cannot judge whether the analysis is correct or whether a stated design really
supports a causal claim. Correlation is not causation: a report that avoids causal words can still imply them.

## Status
Version 0.1.0, pilot. Tested with sample reports and a stub of Spec Kit's imports.
