# 0329. The flagged themes of team harmony are a candidate of the briefing for the CTO

## Status
Accepted. Refines 0252, 0253, 0314 and 0325.

## Date
2026-11-29

## Context
The CTO asks "What do I have to raise with my team?". `team.harmony` answers that since 0314, but only on the page Team. 0325 took the card "To raise with your team" off the start page, so the briefing of the day says nothing about how the team works together.

Three things stand against simply handing the note to the briefing.

- The briefing compares two commits, days apart. The themes compare calendar quarters. The same reading would be news every day for three months.
- The note of `team.harmony` changes with every merged pull request: it counts the running quarter and states the end of its window. `news.facts` avoids exactly that (0252), because every new facts note makes `briefing.today` ask its model again.
- 0314 lets no model write a sentence about how people work together, so no text can blame or name anyone. `briefing.today` words its tiles freely.

## Decision
- `news.facts` reads `team.harmony` as an optional input. The themes with the flag `look` or `good` are one candidate of the type `team`: tier 4 (a standing item), not unusual, for the role `cto` alone. Without a flagged theme, or without a full quarter, there is no candidate.
- The candidate is written in the words of the note: its title is "How the team worked together in <quarter>:" and the headline of the note, its facts are the sentences of the flagged themes, and each entry carries the flag and the question of its theme. No entry names the note, and nothing of the running quarter is read, so a note that only counts more pull requests leaves the facts as they are.
- The candidate has the direction `neutral`. No signal behind it has an agreed good direction (0314), so it sets no mood of Checky.
- `briefing.today` lets the model choose whether the team gets a tile and where. The program then builds that tile (`team_tile`): one row per flagged theme with its fixed sentence, tagged `watch` for `look` and `better` for `good`, and as the reason the question of the first theme that needs a look. Another candidate type the model put into the same tile leaves the tiles.
- The prompt says that the candidate compares quarters and that the headline and the detail speak of the practice of the team, never of a person.
- The dashboard names the type "Team", and its topic page links to the page Team.

## Consequences
- The briefing of the CTO can say what to raise with the team, and the Engineer never sees it.
- The headline and the detail are still written by the model. The rules of the prompt and the checks on numbers hold there, and no check reads the tone of those two sentences.
- `news.facts` runs again whenever the note of `team.harmony` changes. It writes the same note unless a flagged theme changed, so nothing behind it runs.
- On the start page the topic stands under "Keep an eye on" (0325), with the entries as the lines behind it and no chart of its own.
- The same reading stays a candidate for a whole quarter. The model may leave it under "usual" on a day with more pressing news.

## Alternatives rejected
- Read `team.harmony` in `briefing.persona`: that briefing exists per snapshot, also for old ones, and the note describes the latest full quarter of today.
- Name the note in the entries, so the model reads all of it: the facts would change with every merged pull request, and the model would be asked again each time.
- Let the model word the tile and check its text: no program can check whether a sentence about people blames.
- Let a theme with the flag `look` set the mood or the rank of findings: 0314 rules out a score.
