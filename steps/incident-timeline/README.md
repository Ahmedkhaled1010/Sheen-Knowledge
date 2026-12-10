# incident-timeline step

Reads the timeline in a post-incident report and computes how long the incident took to detect, acknowledge, mitigate and resolve.

## Event format
One event per line, in the report's Timeline section (template: [docs/incidents/incident-report-template.md](../../docs/incidents/incident-report-template.md)):

```
- 2026-12-01T10:05Z [start] Checkout error rate began to rise
- 2026-12-01 10:20 UTC [detected] Alert fired
- 2026-12-01T14:25:00+04:00 [acknowledged] On-call acknowledged
- 2026-12-01T11:10Z [mitigated] Traffic moved to the standby region
- 2026-12-01T12:00Z [resolved] Fix deployed
- 2026-12-01T11:30Z [note] Any other kind is kept as a note
```
Kinds with a meaning: `start` (impact began), `detected`, `acknowledged`, `mitigated`, `resolved`.

## Usage

```yaml
steps:
  - id: timeline
    type: incident-timeline
    report: docs/incidents/report.md
    # required_events: [start, detected, resolved]     # default
    # max_gap_minutes: 60                              # silent gaps longer than this are noted
    # targets: {detect: 15, resolve: 240}              # minutes; going over is a warning
    # fail_on: high                                    # none | high | warn
```

## Metrics (minutes, from the first event of each kind)
`time_to_detect_min` (start to detected), `time_to_acknowledge_min` (detected to acknowledged), `time_to_mitigate_min` (start to mitigated), `time_to_resolve_min` (start to resolved).

## Findings

| Severity | Rule |
|---|---|
| high | no events; an invalid date or time; **an event with no time zone**; a required event is missing; an impossible order (for example detected before the start) |
| warn | events out of time order; a duration over a `targets` limit; durations not computed |
| info | a long silent gap between events |

## Never guesses
A time zone is required on every event. Without one the step does **not** assume UTC: that event carries no time, no durations are computed, and the finding says which line to fix.
Local-time timelines are a classic source of wrong incident metrics.

## Output
`events`, `metrics`, `missing_events`, `findings`, `counts`, `first` (the event used for each kind), `computed`, `summary`.

## Limits
- Durations are only as good as the timestamps people wrote down.
- "Start" is when impact began, which is often only known afterwards; a timeline that sets it equal to detection hides detection delay.
- It checks form and arithmetic, not whether the events really happened in that order.

## Status
Version 0.1.0, pilot.
