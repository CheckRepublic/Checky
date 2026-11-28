# 0080. One catalogue table drives the check of a view spec and the model prompt

## Status
Accepted

## Date
2026-11-28

## Context
A view spec names components with props. The model that writes a spec, the check that accepts it and the dashboard that renders it must agree on the components.

## Decision
- `checky.views.COMPONENTS` is the one table: component name, description, props with type, required or not, and the note kind a prop takes.
- `validate_view` reads this table. The system prompt of `answer.agent` is generated from the same table (`catalogue_text`).
- The check is strict. It refuses unknown components, unknown props, unknown keys of the spec and of a query, missing required props, and nesting deeper than 3 (the top level is depth 1).
- A module name must be the subject of a current note. With the frames of the run, snapshot labels, pair labels and query frames must exist.
- The check returns error texts with the path of the block, so the model can correct its spec.
- `docs/views.md` is the written contract for the dashboard. A test checks that it names every component.

## Consequences
- A new component is one entry in the table plus one row in `docs/views.md`.
- A spec that passes needs no defensive code in the dashboard for unknown props.
- A model that adds a harmless extra prop gets its spec refused and must retry.

## Alternatives rejected
- A JSON Schema file for the catalogue: it cannot express "this id must be a current note of kind X" or "this field must exist for the kind of the query", so a second check would be needed anyway.
- Ignoring unknown props: mistakes such as a `where` on the block instead of in the query would pass and render wrong.
