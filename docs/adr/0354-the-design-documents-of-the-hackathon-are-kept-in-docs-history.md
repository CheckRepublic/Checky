# 0354. The design documents of the hackathon are kept in docs/history

## Status
Accepted

## Date
2026-11-30

## Context

During the hackathon the plans for two large features were written outside the repository: the plan for
Checky as a companion with its clickable prototype, and the plan for the briefing of the day. The decisions that came out of them are
records in `docs/adr/`, but the documents show how the design started and why it took its shape. After the
hackathon the folder outside the repository was deleted.

## Decision

- `docs/history/` holds these documents as they were written:
  - `companion/PLAN.md` and `companion/prototype.html`: Checky as a companion. The prototype loads the mascot
    from `dashboard/public/checky/a/`.
  - `role-home/PLAN.md`: the briefing of the day, built by a model on top of measured facts.
- They are history, not documentation of the current state. Where they differ from a record in `docs/adr/` or
  from the code, the record and the code are right.
- The architecture concept of the team and the working notes of the build (task notes, executor briefs, build
  reports with local paths, the team's spoken braindump) stay out of the repository.

## Consequences

- The start of the design can be read next to the code.
- The documents are not updated. A reader checks a statement against the records before relying on it.

## Alternatives

- Keep the documents outside the repository: they would be lost with the machine they are on.
- Rewrite them as current documentation: `docs/` and the records already describe the current state.
