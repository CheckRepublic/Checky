# 0342. adr.retro reads the whole pull request text and knows the decisions on record

## Status
Accepted. Refines 0268 and 0269.

## Date
2026-11-29

## Context
A look at what `adr.retro` sends to the model for Artemis showed four weak points.
- The board holds the first 4,000 characters of a pull request text as `body` and what follows as `body_rest`. `adr.retro` read only `body` and removed the comments and check boxes of the template after that. The template of Artemis opens with a long checklist: 4,539 of 6,597 pull request texts reach the 4,000 characters, and after the cleaning a median of 1,530 characters was left. So the model often read a description that was cut off. 28 percent of what it did read were the sections "Steps for Testing" and "Testserver States".
- A batch held the changes of one quarter sorted by the first module name. A batch had changes of 6 first modules in the median, up to 13.
- The model did not see the decisions already on record, so it could not say that a change continues one, and two occasions could give the same decision twice. `relate.adr` had to find that afterwards.
- Every draft opened with "The changes suggest that the team decided". The page marks a draft as a guess already.

## Decision
- The model reads `body` and `body_rest` together, without comments, check boxes and the sections whose heading says how to test or review (`test…`, `screenshot`, `review progress`, `coverage`, `checklist`). The text is cut to 3,000 characters after that.
- A batch keeps the changes of one module together, and changes that link the same issue count as one module. A module with 20 changes or more fills batches of its own. What is left shares a batch with the next modules, and no module is split to fill one.
- The oldest quarter is asked first. The occasions of one quarter are asked at the same time (0336), so they do not know each other's drafts; a later quarter knows them. Each request carries `known`: up to 15 decisions already on record that are about a module of the occasion or share a title word with one of its changes. These are the records the team wrote, decisions a human confirmed and the drafts of earlier occasions.
- A choice a known decision states gets no second draft. The model lists the changes that only carry out such a decision under `repeats`, and they count as architecture in the coverage. A draft that extends, changes or replaces a known decision names it in `continues`. The answer schema allows only the ids of `known` there.
- `relate.adr` puts a pair that `continues` names before all others, so the limit on pairs cannot cut it.
- The fixed opening sentence is gone. `adr.retro` has version 4.0.0, `relate.adr` 1.4.0.

## Consequences
- Every occasion is asked again once: about 5 USD for Artemis.
- Measured on the eight oldest occasions of Artemis (97 changes, 0.44 USD): 33 drafts instead of 29, 24 of them with the same id as before, and three name a decision they continue. A request has 13,800 input tokens on average instead of 23,800, because the testing sections are gone.
- A run that stops at its token budget now leaves the newest quarters open, not the oldest.
- Four of the five full batches returned the most decisions a batch may give (7). That limit may cut real decisions. It is unchanged here.
- The list of headings fits the template of Artemis. Another template needs other words.
- The first module of a change is the first by name of the modules it touches, and 217 of the 888 changes of Artemis that reach the model touch no module at all. For these the cut is by quarter and date only, as before.

## Alternatives rejected
- Cut later in the feeder (`feed.github`): the board already holds the rest of the text, and a changed feeder would make every thinker behind the pull requests ask again.
- Send the diff of a change: it multiplies the size of a request. First see what the whole text gives.
- Put the known decisions into the evidence pack: then a draft could cite them as a source and take names from them, and a guess would rest on a guess.
