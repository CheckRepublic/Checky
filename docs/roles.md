# Roles

A role is a set of questions. It is not a set of permissions. Every reader can open every page and every
note in any role. The role only decides which questions the start page answers first. Who may log in and
who may ask is a different matter (ADR 0228).

The role is the search param `persona` (ADR 0094). The ids are `cto` and `engineer`. The default is `cto`.
The questions are in `config/personas.yaml`, and the dashboard holds the same text in
`dashboard/src/lib/persona.ts`.

## CTO

The CTO leads the project and reads the page on a phone. The CTO asks four questions. Each one has a page
element that answers it.

| Question | Answered by |
|---|---|
| Is the project better than before? | The key figures, each with its usual value, and the strip "Within the usual range". |
| Did we break anything? | New rule breaks and changes of the structure since the last check. |
| Do we still see the code we ship? | Pull requests opened with an AI marker, and pull requests merged without an approval. |
| What do I have to raise with my team? | The card "To raise with your team". |

## Engineer

The Engineer works in the code. The Engineer asks:

- What changed in my area?
- Who uses my module in a new way?
- Where does the code deviate from the rules and decisions?
- How does the system hang together?

The start page answers them with the briefing of the day for the Engineer, then the module map with the
module picker. When no briefing of the day exists, the page shows the module picker, the module map, what
to fix first, the new usages of the chosen module, and the rule violations with links to Decisions and
Drift.

The Engineer replaces three earlier roles: developer, newcomer and architect. A link or a note that still
names one of them is read as the Engineer.

## Not built yet

- **Operator.** A role for the person who runs the platform. The role menu names it as a disabled entry
  marked "soon". It is not a role in the code or in the configuration.
- **Operations.** Checky watches the code, not the running platform. The briefing shows this as
  "Operations · coming soon".
