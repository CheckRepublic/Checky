# 0333. A role is a profile, and the two briefings differ by it

## Status

Accepted. Refines 0250, 0252, 0253 and 0325.

## Date

2026-11-29

## Context

The CTO and the Engineer got almost the same briefing. In 11 pairs of briefings (same repository, same period)
the Engineer had rows of its own in all 11, and the CTO in 8. 18 of the 29 rows of the CTO were also rows of
the Engineer. On the live Artemis page the CTO saw nothing the Engineer did not see in two of three periods.

Three things caused it:

- A role was four questions and nothing else. The model got the title and the questions. It did not know the
  level the reader thinks at, and it did not know what to leave out.
- Five of eleven topic types went to both roles. The topics of the CTO alone (approvals, AI markers) were
  mostly inside the usual range, so they stood in the strip at the end of the page.
- The sentence of a topic was mostly the measured title, which is the same for every reader. Only the reason
  under it was written for the role.

The pitch of the challenge and the team's own talk say the same about the two readers. The CTO asks whether
the project is still under control: "Do we still see the code that we are shipping?", "if we maybe broke
anything". He does not want "50 pull requests merged, and they touch three modules". The Engineer wants to know
where the code he works in moved, down to the module and the endpoint.

## Decision

- A role is a profile. `config/personas.yaml` holds, next to the questions: `reads_for` (what the reader decides
  after reading), `level` (the unit the reader thinks in), `opens_with` (what the headline states), `wants` and
  `skips`. The `persona` note carries them.
- `briefing.today` puts the whole profile into its prompt and tells the model that the other role gets another
  briefing from the same facts. What a role skips stays out of the headline, the statements and the reasons.
- A tile has a `statement`: one sentence that states the whole topic at the level of the role. The page shows it
  as the sentence of the topic. The checks of the answer read it like every other text. A tile the program
  builds has none, and the page then states the measured title, as before.
- A large change is a topic of the Engineer alone. One change is the unit of the Engineer. The CTO meets a
  large change when it went in without an approval: in "Look first" and in the topic about approvals, which
  lists the largest merge first.
- The topics that answer a standing question of the CTO get a row every day, inside the usual range too:
  approvals and AI markers ("Do we still see the code we ship?") and the team ("What do I have to raise with
  my team?"). "As usual" is an answer to these questions.
- The questions of the Engineer are about the work of the day: what changed in the code I work in, which change
  to read first, who uses my module newly, where the code breaks a rule or a decision. "How does the system
  hang together?" is no question of a briefing of the day. The Map tab answers it for both roles.
- The role menu shows the names of the roles and nothing else.
- The prompt says for tier 1 "a written rule is broken or the structure of the modules got worse". It said "a
  written target is broken" for both, and the model then wrote that a rule was broken when none was (0325).

## Consequences

- `news.facts` is 1.5.0 and `briefing.today` is 1.4.0, so the next run writes the facts and both briefings of
  every comparison again: one model call per role and comparison.
- The page of the CTO has up to three rows the Engineer does not have, and loses the row about large changes.
- A briefing written before this record has no statements. The page shows it as before.
- The two briefings share the topics rule breaks, structure and bug reports. They are told twice: as a count for
  the CTO, by name for the Engineer.
- The explanation of a box and the chat still get only the questions of the role.

## Alternatives rejected

- Remove the roles: every question of the page has room for three rows. On one page the topics of the Engineer,
  which are always news, would push the topics of the CTO out.
- Split every shared topic into two candidates in `news.facts`: the facts are the same. Only the telling differs,
  and that is the work of the model.
- Refuse an answer for the CTO that names a file or a module: one module pair as the example is right, and a
  refused answer leaves the role without a briefing.
- Other key figures per role: the figures are measured facts with their usual values. The roles differ in what
  is said about them.
