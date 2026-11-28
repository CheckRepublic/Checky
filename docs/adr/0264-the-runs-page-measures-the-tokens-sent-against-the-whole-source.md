# 0264. The Runs page measures the tokens sent against the whole source

## Status

Accepted. Extends 0130 and 0143.

## Date

2026-11-28

## Context

The brief asks for AI used only where a deterministic approach cannot do the job, and names "put all code into
an LLM" as the naive approach. The Runs page states the tokens and the cost of an analysis (0143), but nothing
says whether 747,818 tokens is a lot. And the manifest lists only the thinkers that ran, so a view cannot say how
many thinkers need no model at all, nor what a model does where one is used.

## Decision

- The manifest gains `head_source`: the size of the source at the last key snapshot, the same snapshot the
  export keeps in full. It is read from the payload of that snapshot's `repo.snapshot` note (`by_language`, the
  sum of the blob sizes of `git ls-tree`). It holds `label`, `commit`, `files`, `bytes`, `languages` and
  `tokens_estimate`, which is the bytes divided by four. Without that note it is null.
- What "every source file" counts, stated in the info tip of the page too: the files of the configured
  languages only (Java, and TypeScript for Artemis), with tests and generated code included, and nothing else
  of the tree (build files, docs, resources). That is close to what the naive approach would send.
- The manifest gains `thinkers`: every thinker of the catalogue with `id`, `type` and `model_use`. `model_use`
  is a new class attribute of `Thinker`: one or two plain sentences on what the model does there and why a rule
  cannot do that job. Every `llm` and `decision_model` thinker has one, no feeder or deterministic thinker does,
  and a test holds that. `checky catalog --json` prints it too.
- The tokens sent are `usage_analysis.input_tokens`, the same number as the tile. `usage.by_thinker` counts
  all runs ever and is not mixed in.
- The Runs page has a panel "Model use" after the tiles. It leads with one figure: the tokens sent as a share of
  the estimate, with one decimal below ten percent, captioned "of the tokens it would take to send every source
  file once". The tokens sent are no part of the source files (a request also holds pull request texts, and the
  same code can be sent in more than one run), so the page compares two amounts and never says that a share of
  the code went to a model. Under the figure one bar: the fill is what was sent, the track is the estimate, and
  its two ends carry the exact count and "about ... tokens in every source file (estimate, tests included)".
  Then the line "No model changes the set or the order of the findings", and the thinkers of the catalogue
  counted as using a model or none. Who uses a model, and why, is folded: the LLM thinkers and the decision
  model thinkers in two groups, in the order of the table "Runs per thinker", each with its `model_use`, and
  last the share of notes written without a model, the same number as the tile. Without `head_source`, or with
  an estimate of zero, the panel drops the figure and the bar. Without `thinkers` it drops the counts and the
  fold. With no tokens sent it says so in words instead of showing a share.

## Consequences

- Artemis: 747,818 tokens sent against about 23.0 million (3.3%). Kafka: 477,035 against 18.7 million (2.5%).
  Hadoop: 372,630 against 27.4 million (1.4%).
- The estimate costs nothing at export time: no blob is read, and the same tree gives the same number.
- A new model thinker that leaves out `model_use` fails the test, so the page cannot list a model without
  a reason.
- The committed results were written before this change. The two fields were added to their manifests with
  `head_source` and `thinker_catalog` of `checky/export.py`, over the exported `repo.snapshot` notes and the
  registry, so the diff holds only the added keys.

## Alternatives rejected

- A real tokenizer: the tokenizer of the model is not public for every model in use, reading every blob of
  a large tree at export time costs minutes, and bytes over four is close enough for a factor of about a
  hundred. The page says "about" and names the estimate.
- Every file of the tree: build files, lock files and images are not what "put all code into an LLM" means,
  and they would make the comparison look better than it is.
- Counting production code only: the naive approach would not leave out tests, so the yardstick does not.
- Computing the catalogue in the dashboard from the runs: thinkers that did not run would be missing, and the
  reasons belong next to the code that calls the model.
