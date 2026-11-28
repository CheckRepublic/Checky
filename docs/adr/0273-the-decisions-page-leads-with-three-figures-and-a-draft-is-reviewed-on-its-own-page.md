# 0273. The Decisions page leads with three figures, and a draft is reviewed on its own page

## Status

Accepted. Refines 0234 and 0269.

## Date

2026-11-28

## Context

The Decisions page put the method before the decisions. On Artemis with two drafts it opened with a note of about 60 words, five tiles (three of them 0 or "no signals"), three tabs, a time strip with three lanes, zoom buttons and a legend of four entries, then search and sort. The first decision sat about three screens down, inside a year fold and a second fold for guesses. On a phone the strip began after two and a half screens. Tiles repeated the counts of the tabs, and some contradicted each other ("Rules: checked per snapshot" next to "Violations at head: n/a, not checked"). One idea had five names: draft, derived, not confirmed, guess, LLM. Rules and the violations per snapshot were two tabs over the same counts.

## Decision

- The page shows, top to bottom: three figures, the history, the rules, and drift against decisions when there is some. No tabs.
- The figures are the rule violations at head with the count at the first snapshot, the rules kept at head, and the drafts to review with the decisions on record. A figure of rules reads "n/a, not checked" when no rule was checked at head. The figures use `Tiles`.
- The history is one line from the oldest date to the newest, a mark per decision and per snapshot, then one row per decision. Up to 8 decisions each mark carries its month. A row shows a chip (Draft, Confirmed, Documented), the month, whether a reason is stated, the title and two lines of the decision. Opened, it shows the sources first, then why, the kind, the alternatives and three lines of the consequences.
- Decisions are no longer grouped by year. Search and sort appear above 8 decisions.
- A rule is one row: its name with how it is checked behind an info icon, its origin, a bar per snapshot and the first and the last count, and "holds" or the violations at head, which open the findings.
- The coverage of `adr.coverage` moves from its own panel to the info of the history.
- Every decision has a page of its own, `/<repo>/adrs/<id>`: what was decided, what it was written from, why and what follows, and next to it the review. Confirm, Reject and Not architecture are there and no longer in the list. A row has a button to that page: "Review" for a draft when the viewer may review, "Open" otherwise. The page leads on to the previous and the next draft.
- The anchor `#adr-<id>` stays on every row and opens it, so links from the drift page and the briefing still land.

## Consequences

- On Artemis the first decision is on the first screen, on desktop and on a phone.
- A reviewer reads a draft and its sources on one page and goes on to the next draft without the list.
- Rejected drafts keep their form in the list, under "rejected drafts", to take a verdict back.
- With hundreds of decisions (0269 measured 285 on Artemis) the list is one long list without year folds. Search and sort help, paging does not exist yet.
- The time line of a page with many decisions shows marks without labels. The zoomable strip of 0269 stays for the other views that use `AdrTimeline`.

## Alternatives rejected

- Keep Confirm and Reject in each row: a verdict without the sources in view, and a list that reads like a form.
- A review inbox above the history: the drafts would stand twice.
- Rules first and decisions second: the page is about decisions, and the rules have their own figures at the top.
