# 0154. A drift verdict comes from one yes/no question per stated goal

## Status

Accepted. Refines 0059. Refined by 0204.

## Date

2026-11-28

## Context

classify.drift asked Jev one choice question per drift item (intended, incidental, against_goal,
goal_unknown) with the changes and decisions of the modules as context. A first live run on Artemis gave
8 of 42 items "against the goal", often for a worsening metric and a decision that only shared a module
name. With one choice question the model does not say which goal is contradicted, so the basis listed
every change and decision read. The fake answer did the same: a worse item and a documented note titled
"billing" with an empty decision gave against_goal at 0.7. Mode `off` wrote no verdict at all, although
the verdicts without context need no model.

## Decision

- The part without a model comes first. An item without any change or decision gets goal_unknown with no
  model call, also in mode `off`. In mode `off` the items with context are left out, and the run record
  says so with one entry under `rejected`.
- A decision is read only when it states a decision (its `decision` text is not empty), is neither
  superseded nor rejected, and is not dated after the end of the pair. Compare full timestamps when both sides have them (0204). A module-name match alone is no goal.
- One Jev call per item with yes/no questions: `intended` (does a change say it wanted this difference),
  `against_change_<i>` per change and `against_decision_<i>` per decision (does the difference go against
  the goal this note states). The state names the dates of the pair and when changes merged. A metric difference also shows the series within the pair (0204).
- against_goal needs one of the `against_` probabilities at 0.7 or more and above the probability of
  `intended`. A first live run on Artemis with 0.6 gave five verdicts between 0.60 and 0.68, three of them for
  a rising fan-in of core next to a change that wanted to "declutter core", which does not contradict it. Its `basis` names exactly the
  contradicted notes, and the confidence is the highest of them. Else intended at 0.5 or more. Else
  incidental when changes were read, goal_unknown when only decisions were.
- When every contradicted note is a derived decision, `against_derived_adr` is true and the summary says
  "against a derived decision, not confirmed".
- The generic fake answer gives a low probability to every contradiction question (0204).
- The probabilities stand in the payload (`probabilities`), so a reader sees what the verdict was drawn from.

## Consequences

A verdict "against the goal" always cites the note whose goal it contradicts. The call has more questions
(two to eleven) but stays one call per item. Verdicts of version 1 are replaced: the version is 2.1.0.

## Alternatives rejected

One choice question with a stricter text: the basis would still not say what is contradicted.
One call per change and decision: up to eleven times the calls for the same answers.
