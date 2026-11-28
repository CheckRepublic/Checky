# 0184. Headings follow the rule of a text

## Status

Accepted. Refines 0082. Extended by 0211.

## Date

2026-11-28

## Context

The title of an answer was checked only for pull request numbers, commits and back-ticked names, and a tab
title not at all. "Billing has 37 cycles" passed as an answer title and "Billing has 82 cycles" as a tab title.

## Decision

- The rule of a Text (0082, 0180) holds for every visible text of a spec: the title against the notes the
  whole view names, a tab title against the notes its blocks name, Text and MascotCallout against the notes
  they list.
- The question note counts for every heading as well, so a heading may repeat a year or a number the
  question names (`validate_view(..., context=[question])`). The code citation check uses only the
  notes named by the heading's view or tab (0211).

## Consequences

A heading states no number that no shown note contains. A view that shows numbers only through queries has
a heading without numbers.

## Alternatives rejected

Checking headings against all candidates: a number of a note the view does not show could stand in its title.
