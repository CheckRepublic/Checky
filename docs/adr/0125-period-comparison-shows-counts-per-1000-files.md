# 0125. Period comparison shows counts per 1000 files

## Status
Accepted

## Date
2026-11-28

## Context
The bonus view compares the time before and after the cutoff date. A repository grows over twenty months, so more edges and more findings can come from size alone. The `cohort.report` schema names only a few fields of a period and allows more.

## Decision
The page shows every count that grows with the repository both as it is and per 1000 files: module edges, new module edges, references between modules, cycles and findings per detector. It takes `per_1000_files` from the period when the report has it and computes `value / files * 1000` otherwise, and says so in the panel. Rates such as changes per month or files per change are not scaled.

Known fields of a period get a label and a fixed place. Any other numeric field is listed under "Other measures" with its name, so a thinker can add measures without a change to the page. The same holds for the two groups of changes.

The groups are called "with a visible marker" and "without a visible marker". Each states its size, a group below 100 changes gets the remark "small group: a signal, not proof", and the caveats of the report are printed next to the numbers.

## Consequences
- The comparison is fair to a growing repository.
- The page never claims that a change without a marker was written without a tool.
- A report with other field names still shows its numbers, with raw names.

## Alternatives rejected
- Show absolute counts only: a larger repository always looks worse.
- Hide measures the page does not know: a new measure of a thinker would be invisible.
