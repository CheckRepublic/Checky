# 0145. The drift page leads with the largest differences and folds the rest

## Status

Accepted. Refined by 0275.

## Date

2026-11-28

## Context

The first drift page was built on sample data with a dozen items. The real export of Artemis has 1,370 drift items for t0..head, 1,163 of them endpoints. The page was 4.6 MB of HTML, and the reader had to scroll past a table per type to find what mattered. The changepoints never showed: they sit in the repo frame and name a step between two quarterly snapshots, and the page looked for them in the frame of the key pair. The item type `edge_targets` (0062) was unknown to the page, so the pair pre-13013..post-13013 showed one metric and nothing else. `payload.changes` of a drift item is always empty (0062), so "introduced by" never showed a pull request.

## Decision

- The page opens with the ten largest items by `magnitude`. Each one is the summary of its note as one sentence, without the leading "Between a and b", which the page title states. Next to it: type, direction, the share of the system it touches, its modules, the verdict with its basis, and for the first code place the line of code itself from the `code.span` note, with a link to the line on GitHub.
- The changes of an item come from the basis of its verdict: `classify.drift` collects the changes merged between the two snapshots in the modules of the item. The page calls them "linked changes" and links the note and the pull request on GitHub. It does not say "introduced by", because the link is by module and date.
- An `edge_targets` item shows which imports came and which went.
- Below the lead: tiles, the module graph, the history, improvements and regressions next to each other, then one table per type with its six largest items. A link in the panel header lists all items of one group (`show=<group>`). The page is rendered again for it, so the items that are not shown are not in the HTML.
- Endpoints are counted per module (added, removed, moved). The ten modules with the most differences show, `show=api` lists all, and `api=<module>` lists the endpoints of one module.
- "Over time" belongs to the repository, not to the pair: one small line chart per repo metric (modules, module edges, references between modules, module cycles, lines of code) with one point per snapshot, light quarterly ones included. The date of a point is the date of its snapshot in the manifest. Changepoints are bands, the two snapshots of the chosen pair are dashed lines. All changepoints of the repository are listed below the charts, each with its window, its score against the median step, its largest items and the draft decision that was derived from it.
- `magnitude` is shown as a percentage ("3.6%", "<0.1%"), because it is a share and 0.00 said nothing.

## Consequences

- Measured on the built app: the page of Artemis t0..head has 472 KB of HTML (51 KB compressed) and is answered in 0.02 to 0.08 seconds. The largest variant, the 184 endpoints of the module core, has 904 KB.
- The demo story is on the page of pre-13013..post-13013: item 1 is "exercise changed which files of text it imports", with the import line 44 of ExerciseVersionService.java and pull request 13013.
- A reader without JavaScript still gets every list, because expanding is a link.
- The ten largest items of a long pair are mostly repo metrics that grew. They are measured, not judged, and the panel says so.
- The verdict of an item outside the 40 largest reads "not classified".

## Alternatives rejected

- `details` elements that hold all rows: no reload, but all rows stay in the HTML. The first version rendered all rows and had 4.6 MB.
- Changepoints filtered by the chosen pair: Kafka has its one changepoint before t0, so the page would show none.
- A lead list by direction (worse first): only 24 of 1,370 items have a direction, and the largest structural changes are neutral.
