# Triage labels

Default vocabulary, one label per canonical role, label string equal to its name:

| Role | Label | Meaning |
|---|---|---|
| needs triage | `needs-triage` | Arrived raw; not yet categorised or verified |
| needs info | `needs-info` | Cannot proceed without an answer from the reporter |
| ready for agent | `ready-for-agent` | Complete brief; an agent can implement it end to end |
| ready for human | `ready-for-human` | Needs a human decision, credentials, or a physical check |
| won't fix | `wontfix` | Closed as out of scope, by design, or superseded |

Tickets produced by `to-spec`/`to-tickets` are born `ready-for-agent`; do not triage them.