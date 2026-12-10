# Definition of ready (what `story-lint` checks)

A story is ready for planning when:
- It has a title and a unique id.
- It says who benefits and why ("so that ..."). (warn)
- It has an estimate, and it is not bigger than 8 points. (warn)
- It has acceptance criteria, each one observable and specific. (**required**)
- It does not hide a dependency or prescribe a solution. (info)

The lint checks wording and completeness only. Whether the story is worth building is your call.
