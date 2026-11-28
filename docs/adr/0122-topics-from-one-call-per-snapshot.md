# 0122. Topics come from one model call per snapshot

## Status
Accepted

## Date
2026-11-28

## Context
`topic.cluster` puts judgments and decisions under a few headings. Grouping needs all of them at once.

## Decision
- One call per snapshot with a short entry per note: for a judgment id, verdict, claim and modules, for a decision id, title, decision, origin and modules.
- Judgments are those of the snapshot itself. Decisions are all the frame can see. Fewer than two judgments: no call and no topic.
- At most 6 topics are taken from the answer. A topic without members, with a member outside the pack or with an unknown dimension is refused by the thinker. Title and description are checked by the gate like every model text.
- A topic has a `relates_to` relation to each member, and the members are its sources. Its subject is the modules of its members, or the repo when the members name none.
- The inputs stay as the catalogue lists them: `judgment` and `adr`, both required.

## Consequences
- A repo without any decision on the board gets no topics. Derived decisions fill that gap when `adr.retro` has run.
- The keep rule (0055) covers the whole snapshot: the same judgments and decisions keep all topics.

## Alternatives rejected
- Grouping by module without a model: gives headings, but no description of what the notes have in common.
- `adr` as optional input: differs from the catalogue.
