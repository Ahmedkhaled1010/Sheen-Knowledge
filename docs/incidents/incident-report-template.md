# <Short title of the incident>, <date>

Severity: SEV<1-5>. Status: draft. This review is blameless: it looks at how our systems and processes allowed this to happen, not at who made a mistake.

## Summary
<Two or three sentences: what happened, for how long, and the effect on customers.>

## Impact
<How big it was, with numbers: customers or users affected, orders or transactions failed, minutes of downtime, money, data affected. If something was NOT affected, say so.>

## Timeline
Every event needs a time zone (Z, UTC or an offset like +04:00). `start`, `detected` and `resolved` are required; `acknowledged` and `mitigated` are used when they apply.

- 2026-12-01T10:05Z [start] <When the impact began, even if nobody knew yet>
- 2026-12-01T10:20Z [detected] <When we knew: an alert, a customer report>
- 2026-12-01T10:25Z [acknowledged] <When someone took ownership>
- 2026-12-01T11:10Z [mitigated] <When customers stopped being hurt>
- 2026-12-01T12:00Z [resolved] <When the cause was fixed>

## Detection
<How we found out and how long it took. What should have told us sooner?>

## Root cause and contributing factors
<Incidents rarely have one cause. List what had to be true for this to happen.>

- <Contributing factor>
- <Contributing factor>
- <Contributing factor>

## Resolution
<What we did to stop the impact and to fix the cause.>

## What went well
<What worked: people, tools, process.>

## What went badly
<What made it worse or slower: missing alerts, unclear runbooks, risky defaults.>

## Action items
Every action needs an owner and a due date. A type helps balance the list: `[prevent]` stops it happening, `[detect]` finds it sooner, `[mitigate]` limits the damage.

- [ ] A-1: [prevent] <A concrete change> | owner: <name> | due: <YYYY-MM-DD>
- [ ] A-2: [detect] <A concrete change> | owner: <name> | due: <YYYY-MM-DD>
- [ ] A-3: [mitigate] <A concrete change> | owner: <name> | due: <YYYY-MM-DD>

## Lessons
<What we now know that we did not before, in a way another team could use.>
