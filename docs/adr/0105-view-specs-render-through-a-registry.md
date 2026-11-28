# 0105. View specs render through a registry

## Status
Accepted

## Date
2026-11-28

## Context
An answer and a briefing are view specs: a title and a list of blocks, each one a component name with props. A model writes the spec. It can name a component that does not exist, leave out a field or nest blocks without end. The page must still load.

## Decision
`ViewRenderer` renders a spec with the components listed in `components/views/registry.ts`. An entry of the registry checks the raw block and builds the element. Three things can go wrong, and each gives a visible box in place of the block:

1. The component name is not in the registry: "Unknown component", the block is skipped.
2. The block cannot be used (missing field, bad query, note not in the export): the entry throws a `BlockError` with the reason. The generic components read their data inside the entry, so their errors are caught there too.
3. A component fails while React draws it: a client error boundary around every block catches it.

A spec has at most 40 blocks per list and 5 levels of nesting. Queries run on the server through `lib/viewQuery.ts` (current notes of one kind, filtered, sorted by `valid_from` and id, 200 notes unless the query sets a limit, never more than 2000). The browser gets rendered HTML, not notes.

## Consequences
- A wrong spec costs one block, not the page.
- A new component is one file plus one line in the registry.
- The order of a query is fixed by the contract. A spec cannot sort by a payload field such as rank.
- Notes that the ask command printed but the export does not hold yet are passed in as `extraNotes`. Only blocks that name notes by id see them. Queries read the export.

## Alternatives rejected
- Validate the whole spec against a JSON schema first and refuse it as a whole: one bad block would hide the good ones.
- Render blocks in the browser from a JSON API: sends notes to the client and needs a second data path.
