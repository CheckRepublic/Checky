# Roles

A role is a profile of a reader. It is not a set of permissions. Every reader can open every page and every
note in any role. The role decides what the briefing says first, at which level it speaks and what it leaves
out. Who may log in and who may ask is a different matter (ADR 0228).

The role is the search param `persona` (ADR 0094). The ids are `cto` and `engineer`. The default is `cto`.
The profiles are in `config/personas.yaml`. The role menu shows the names only (ADR 0333).

## Profile

A profile has six parts. The briefing of the day is written from all of them (`briefing.today`).

| Part | Meaning |
|---|---|
| `implicit_question` | The questions the reader has without asking them. |
| `reads_for` | What the reader decides after reading. |
| `level` | The unit the reader thinks in. |
| `opens_with` | What the headline states. |
| `wants` | What the briefing says to this reader. |
| `skips` | What the briefing leaves to the other role. |

## CTO

The CTO leads the project and reads the page on a phone in the morning. The CTO decides whether the project is
under control today, and what to raise with the team. The level is the whole project and the team: counts,
shares and directions over the period. A file, an endpoint or a single finding is not at this level.

| Question | Answered by |
|---|---|
| Is the project better than before? | The headline opens with a verdict. The key figures show each count with its usual value. |
| Did we break anything? | New rule breaks, a worse structure and more bug reports than usual, under "What is wrong". |
| Do we still see the code we ship? | Merges without an approval and pull requests with an AI marker. Both have a row every day, inside the usual range too. |
| What do I have to raise with my team? | The flagged themes of how the team works together, with the question to ask. The agenda is on Decisions. |

## Engineer

The Engineer works in the code. The Engineer decides which code to read before the next change, and where to be
careful today. The level is the module, the file, the endpoint and the single change, each by its name. A share
of the whole project or a verdict on it is not at this level.

| Question | Answered by |
|---|---|
| What changed in the code I work in? | The headline names the modules or files. The module picker cuts the page to one module. |
| Which change do I read before I touch that code? | Large changes and changes to hotspot files, each with its number. |
| Who uses my module in a new way? | New dependencies between modules and modules that joined or left a cycle, by name. Endpoints that were added, removed or moved. |
| Where does the code break a rule or a decision? | New rule breaks with the modules they are between, and new findings. |

The Engineer replaces three earlier roles: developer, newcomer and architect. A link or a note that still
names one of them is read as the Engineer. How the system hangs together is on the Map tab, for both roles.

## Topics of each role

`news.facts` gives every topic type to the roles that read it.

| Topic type | CTO | Engineer |
|---|---|---|
| `rule-break`, `structure`, `bug-reports`, `decision` | yes | yes |
| `review`, `ai-marker`, `team` | yes, with a row every day | no |
| `large-change`, `findings`, `endpoints`, `hotspot-change` | no | yes |

A topic both roles read is still told twice. The CTO gets the count for the project. The Engineer gets the
names. "Look first" is the same for both: one pull request that is large and went in without an approval.

When no briefing of the day exists, the page shows the briefing from templates (`briefing.persona`).

## Not built yet

- **Operator.** A role for the person who runs the platform. The role menu names it as a disabled entry
  marked "soon". It is not a role in the code or in the configuration.
- **Operations.** Checky watches the code, not the running platform. The briefing shows this as
  "Operations · coming soon".
