# 0185. The decisions page counts rule violations from rule.check notes

## Status

Accepted. Refines 0147.

## Date

2026-11-28

## Context

The decisions page counted violations of earlier snapshots from the findings in the export. The export
keeps the detail of only the first 20 findings of an earlier snapshot, so Artemis showed "2 at t0" where the
ranking has 40 and the board 201 violating imports. The bars of "Rule violations per snapshot" had a cap in
CSS: every count above about 58 percent of the largest was drawn at the same length.

## Decision

- The page reads the true numbers of each rule and snapshot from `rule.check` (0155): module pairs, imports,
  findings written. It names how many of the pairs are findings.
- In a current export, a rule without a check is shown as “not checked” (0208). In a legacy export the page counts the ranked findings of the rule (`finding_key` "rule_violation:<rule id>|...").
  The ranking is exported in full. That count is exact below the cap and "at least" at it. The imports are then
  "at least" when a ranked finding has no detail in the export.
- The bar has a lane of its own with fixed columns for the number and the imports, so its length is linear in
  the count in every row.

## Consequences

The counts of the page match the board. A lower bound says "at least".

## Alternatives rejected

Exporting the detail of every rule finding: the export would grow for a count.
