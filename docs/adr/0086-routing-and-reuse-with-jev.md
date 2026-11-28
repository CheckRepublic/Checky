# 0086. One Jev call routes a question and decides whether an existing answer fits

## Status
Accepted

## Date
2026-11-28

## Context
A call to Claude for a view costs far more than a call to the decision model. Many questions are asked again in other words. The concept puts the decision model at the entrance.

## Decision
- One call to Jev per question that has no fresh answer. It holds a choice question for the intent (`briefing`, `findings`, `module`, `drift`, `decisions`, `history`, `other`), a choice question for the persona when the question has none, and one yes/no question for each of up to 5 existing answers.
- The existing answers come from the full-text search over answer summaries. The summary of an answer is `Answer to "<question>": <title>`, so the words of the earlier question are searchable too.
- Only fresh answers of this thinker to other questions are offered.
- Above a probability of 0.8 the best one is reused: a new `answer` note for the new question with the same title and blocks, `model` `"reused"`, and relations to the same notes.
- An answer of Jev outside the options falls back to intent `other` and persona `cto`.
- The fake for tests decides by key words and reuses only for the same text, scope, time and persona.

## Consequences
- A repeated question costs one Jev call and no Claude call.
- Jev is not deterministic. That is acceptable here: an answer is not a finding, and a reused answer is a checked view.
- A reused answer keeps the queries of the old one, also when the new question has another scope. Jev is told scope and time of both questions.

## Alternatives rejected
- Matching on the title only: a title often shares no word with the question it answers.
- Pointing the new question at the old answer note: the old answer would then answer two questions, and its persona and intent would be wrong for one of them.
