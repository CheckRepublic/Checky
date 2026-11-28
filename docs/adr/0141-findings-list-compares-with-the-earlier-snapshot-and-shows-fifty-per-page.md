# 0141. Findings list compares with the earlier snapshot and shows fifty per page

## Status
Accepted

## Date
2026-11-28

## Context
The demo story is a rule violation that exists before pull request 13013 of Artemis and is gone after it. The findings page had a snapshot switch, so a reader could open both lists and compare them by eye. Nothing on the page said what had changed. `rank.score` already marks a finding as `new_since` when its key did not exist at the earlier snapshot of the key pair that ends at the snapshot. A finding that is gone has no note at the later snapshot, so no note can carry that fact.

The page rendered 100 rows and offered "Show all". With real data one row costs about 7 KB of HTML and page data. The list of Artemis was 780 KB, and "Show all" was above 1.5 MB.

## Decision
- The findings page compares the snapshot with the earlier snapshot of the key pair of the manifest that ends at it (`t0..head`, `pre-13013..post-13013`). This is the comparison behind `new_since`. Two findings are the same when their finding key is the same: the detector and the sorted subjects.
- A line above the list says how many findings are new and how many are gone, under the filters in use. A row of a new finding carries "new since <label>". A panel "Gone since <label>" lists the findings of the earlier snapshot that have no match, with their rank there: ten as full rows, the rest one line each.
- The comparison stays visible when the current detector run finished with zero findings.
  An empty snapshot without a completed detector run has its own message.
- The ranked list shows 50 findings per page (search param `page`). "Show all" is removed.
- The snapshot before another one is taken from the order of the manifest. Sorting by date and label put `post-13013` before `pre-13013`, because both have the same date.

## Consequences
- With the detector filter "rule_violation" at `post-13013` the page shows one violation and, below it, the one that is gone.
- A finding whose subjects changed counts as gone and as new. A module cycle that grew by one module is such a case. The line on the page states the rule.
- The first page of the list is between 360 KB and 480 KB for the three repositories.

## Alternatives rejected
- A separate page for the comparison of two snapshots: the reader would leave the list that the filters already narrowed.
- Match findings by title or by overlap of subjects: a second identity next to the finding key.
