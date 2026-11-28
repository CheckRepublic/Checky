# 0268. Steps and batches are the occasions, and a draft names which kind of architecture decision it is

## Status
Accepted. Refines 0231, 0233 and 0266.

## Date
2026-11-28

## Context
With a marker per occasion (0266) and a first sort of every change (0267) the occasions can cover the whole history. Two things were open. Which occasions: the changepoints are the three or four steps with the most restructuring, and a single change per request costs the fixed part of a request 891 times on Artemis. And what is an architecture decision: the drafts so far mixed structure with product choices, and nothing told a reader which is which.

## Decision
- An occasion is a step or a batch.
  - Step: the time between two neighbouring snapshots with differences in the module graph. The pack holds the changepoint note when the step is one, the 20 largest differences, and up to 8 passed changes merged in the step that touch the modules of the differences, with their pull requests and issues. Up to 3 decisions.
  - Batch: up to 20 passed changes of one quarter, sorted by first module and merge date, with their pull requests and issues. One decision per three changes, at most 7. Before the first snapshot there is no module graph, so there every draft rests on such texts.
- The step that ends at the newest snapshot is open and is not asked while there is another step: the newest snapshot moves with every commit. Its changes are read in batches. A repository with one step asks that step.
- A change belongs to the first marker that names it and is put into no later batch. One exception: a step that closes after its changes were read in batches reads up to 8 of them once more, as what happened in that time. They stay with their batch markers, and a decision the batch already gave is not written twice, because both start from the same change. The marker is found in the history of the board by kind, not by note id: a change note gets a new id when a release names it, and that must not cost a second request. A marker counts for the thinker version and the models that wrote it (`asked_by`).
- The models get four criteria. structure: which modules exist, what they may know of each other, where boundaries lie. technology: a framework, a library, a build or runtime means is chosen or replaced. convention: a rule later code must follow. cross-cutting: a property of the whole system. A choice that meets none is a feature or product decision.
- A draft has `kind` (one of the four) and `kind_reason` (one sentence). An entry without them is refused. The answer may hold no decision, also for a step.
- The answer lists the changes that are feature decisions under `features`. The marker keeps the sort of every change it read: architecture (a decision cites it), feature, none.
- Two signals are measured without a model. `moved_graph`: the change was merged in a compared step and changed a file with a new import between modules, or touched both modules of an edge that appeared or went away. `build_files`: it changed a build file, by a fixed list of names. The model gets them as hints. A draft of the kind "structure" without a measured change of the graph has `kind_unsure`.
- One note of the new kind `adr.coverage` says how far the record is: changes, sorted, read, waiting, architecture, feature, none, decisions, per quarter, and the steps. It is written also when the budget ends the run.
- The text of a pull request is sent without the comments and check boxes of its template. A change is sent without its intent when its pull request is in the pack.
- A draft is derived from the notes it cites, the ones its text names (a pull request, an issue of a change, a commit), and the differences of its step. Not from every note of a batch. `checky review` reads the references a frozen decision may cite from there.
- A change that would lead a reviewed decision is not asked about. `adr.coverage` counts it by the verdict: architecture when confirmed, feature when rejected as no architecture topic, else none.
- `checky review` sets the limit `adr_ask` to false: `adr.retro` then keeps and freezes and asks no open occasion. The run is partial, so the next `checky run` asks them.
- `adr.coverage` is derived from one triage note, not from the markers: an export must not follow it to every change a model read.
- A relative snapshot (0251) is no step, as for the changepoints: it moves with the head and would split a step in two, so the record would change with every new commit.

## Consequences
- Measured on Artemis: 61 occasions, 11 steps and 50 batches for 891 passed changes, in two runs. The first run stopped at a spending limit after 10 steps: 338,717 tokens in, 19,909 out, 0.88 USD, 164 seconds, 24 drafts. The second run kept them and read one step and 50 batches: 1,500,916 tokens in, 176,959 out, 4.77 USD, 19 minutes 51 seconds, 266 drafts, one entry refused. Together 5.65 USD and 290 drafts. A third run asked nothing and kept all 290.
- A batch costs about 30,000 tokens in and 3,700 out, 0.10 USD and 24 seconds.
- Of the 290 drafts 285 name a reason that a pull request or issue states. 82 are conventions, 85 cross-cutting, 74 technology, 49 structure, and 27 of the 49 are marked as unsure. By year: 25, 50, 70, 145.
- Of the 891 changes read, 554 stand behind a decision, 81 are feature decisions and 256 none. With the first sort: 1,314 feature decisions and 4,424 changes without a decision.
- 290 drafts is one per three passed changes. Nobody has reviewed them yet, so how many a reviewer would keep is not known.
- `moved_graph` is generous for a wide change: it touches both modules of some new edge. It is a hint, and only "structure" depends on it.
- The same decision can come from a step and from a batch with other first changes. Such a pair has two ids. `relate.adr` finds it (0269).
- A new version of `adr.retro` asks every occasion again.
- `history_since` of Artemis stays at 2023-01-01. The years before were not fetched, see the pull request.

## Alternatives rejected
- One request per passed change: 891 requests on Artemis, and a decision spread over three pull requests becomes three drafts.
- Batches by quarter and module as separate groups: about 400 groups on Artemis, most with one or two changes.
- Ask the open step again whenever the newest snapshot moves: one large request per round of `checky watch`.
- A list of feature decisions of its own: the task of this tool is the architecture, and the count says what was left out.
- Ask the model whether the graph moved: it is measured.
