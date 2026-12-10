# incident-lint step

Checks a post-incident (blameless postmortem) report for structure and wording. Heuristics only.

## Usage

```yaml
steps:
  - id: lint
    type: incident-lint
    report: docs/incidents/report.md
    # required_sections: [...]      # default below; "A|B" accepts either name
    # min_words: 10                 # words each required section needs
    # fail_on: high                 # none | high | warn
```
Template: [docs/incidents/incident-report-template.md](../../docs/incidents/incident-report-template.md). Guide: [docs/incidents/blameless-guide.md](../../docs/incidents/blameless-guide.md).

Default required sections: Summary, Impact, Timeline, Detection, Root cause|Contributing factors, Resolution, What went well, What went badly|What went wrong, Action items, Lessons.

## Findings

| Severity | Rule |
|---|---|
| high | a required section is missing or has fewer than `min_words` words; no action items |
| warn | no severity stated (`SEV2`, `P1`, `Severity: ...`); Impact has no number; **blame language** (human error, careless, "failed to notice", "should have known", "his mistake", "to blame" ...) |
| info | only one cause is described; all typed action items are one type (`[prevent]`, `[detect]`, `[mitigate]`) |

Blame language is reported once per line with every phrase found. The word "blameless" is not flagged, and headings are not checked.

## Output
`findings` (`severity`, `rule`, `line`, `detail`), `counts`, `sections`, `summary`.

## Limits
- Wording and structure only. It cannot tell whether the analysis is right, and blame can hide in polite words ("the engineer chose not to ...").
- The blame list is English only and will miss some phrasings and flag the occasional harmless sentence.
- A report that satisfies the lint can still be shallow. A person has to read it.

## Status
Version 0.1.0, pilot. Tested with sample reports (52 checks together with `incident-timeline`).
