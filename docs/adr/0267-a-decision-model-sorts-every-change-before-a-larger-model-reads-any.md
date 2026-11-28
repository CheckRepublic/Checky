# 0267. A decision model sorts every change before a larger model reads any

## Status
Accepted. Refines 0233.

## Date
2026-11-28

## Context
The words of a title picked the changes that may hold a decision (0233). On Artemis 510 of 6,292 titles matched, and the list was fixed in the code: a decision whose title has none of the words was never seen, and a title with "replace" in it was asked about even when it replaced a typo. Reading every change with the model that writes the drafts would cost a few dollars per thousand changes.

## Decision
- A new thinker `triage.change` asks the decision model (Jev) one choice question per change: architecture decision, feature or product decision, no decision, or unclear.
- The model reads the title, the start of the pull request text (`intent`), the labels, the number of files and the modules. Nothing else.
- The option "architecture" names the four criteria: structure, technology, convention, cross-cutting.
- The answer is a note of the new kind `change.triage`, next to the change, with the sort and the confidence. It is not exported on its own: `adr.coverage` holds the counts a page needs.
- `adr.retro` reads on only what is "architecture" or "unclear". A change sorted as "feature" is counted as a feature decision, not dropped without a trace.
- The fake gateway sorts by the title words of 0233, and calls a pull request with a text "unclear".

## Consequences
- Measured on Artemis: 6,292 changes, 4,168,861 tokens in and 289,464 out, 0.18 USD, 18 minutes 43 seconds. 859 architecture, 1,233 feature, 4,168 none, 32 unclear, no answer refused. So 891 changes (14 percent) go on to the larger model.
- A change the first sort calls "none" or "feature" is never read by the larger model. Of the 4,168 "none", 91 have "migrate", "replace" or "introduce" in the title. The ones looked at were documentation, fixes and renames.
- The token budget of the thinker is 12,000,000. The spending limit of the provider is the real guard.
- A changed change note (a release names it now) is sorted again. That costs 0.00003 USD.
- Without the decision model `adr.retro` has no input and writes no draft.

## Alternatives rejected
- Keep the title words and add more: the list grows with every repository and still reads no text.
- Let the larger model read every change in batches: about 6,300 changes of 700 tokens with the whole pull request text is several dollars per run of the pre-filter alone, and most of it is "no decision".
- Send several changes in one request to the decision model: fewer requests, and one answer would depend on its neighbours.
