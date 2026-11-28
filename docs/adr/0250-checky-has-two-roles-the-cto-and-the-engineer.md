# 0250. Checky has two roles, the CTO and the Engineer, and a role is a set of questions

## Status

Accepted. Refines 0045, 0094, 0102 and 0138.

## Date

2026-11-28

## Context

Checky had four roles: CTO, developer, newcomer and architect. Three of them were drawn from the same
person at different moments. An engineer who works in a module also asks where the code breaks a rule, and
also needs the module map. The three pages showed parts of one answer, and a reader had to switch the role
to see the rest. The role menu also read like a list of permissions, which it never was: every reader can
open every page.

The start page gets a briefing of the day per role (records 0252 to 0254). Each role costs one model call
per comparison, so a role must stand for questions that differ.

## Decision

- There are two roles with the ids `cto` and `engineer`. `config/personas.yaml` holds them with their
  questions. `docs/roles.md` defines them.
- A role is a set of questions, not a set of permissions.
  - CTO: Is the project better than before? Did we break anything? Do we still see the code we ship? What
    do I have to raise with my team?
  - Engineer: What changed in my area? Who uses my module in a new way? Where does the code deviate from
    the rules and decisions? How does the system hang together?
- The ids `developer`, `newcomer` and `architect` are gone from the code, the configuration, the tests and
  the scripts. One place still knows them: `parsePersona` in the dashboard reads them as `engineer`, so an
  old link still works, and the ask page still shows their names for answers written before.
- "Operator" is a disabled entry with the mark "soon" in the role menu. It is not a link and not a role in
  the code.
- The briefing from templates (`briefing.persona`, the `Briefing` view) stays as the page a role sees when
  no briefing of the day exists. The Engineer gets there what the developer had (the module picker and the
  new usages of the chosen module), the module map of the newcomer near the top, and the rule violations
  and the links to Decisions and Drift of the architect.
- `fix_first` is the same selection for both roles: the ranking in its order, at most `max_per_detector`
  findings of one detector. The roles differ in `top_n` (5 and 10). The view of the Engineer opens with a
  `ModuleMap` block that marks the modules of these findings.
- `answer.agent` routes a question without a role to one of the two. The rule "start with the ModuleMap"
  now follows the question (how the system hangs together), not the role.

## Consequences

- `briefing.persona` writes two notes per key snapshot instead of four. Its version is 1.3.0, so the next
  run writes the briefings again, and the briefings of the three earlier roles leave the current board.
  The saved question of each repository file now belongs to the Engineer. A question that was asked
  earlier keeps its role id.
- The hotspot-only list of the newcomer and the "rules first" order of the architect are gone. The cards
  are no longer drawn as warnings ("handle with care"). The rule violations have their own panel on the
  page of the Engineer, cut to the chosen module when one is chosen.
- The text rules of `answer.agent` changed, so its version is 1.3.12 and kept answers are checked again.
- With `?persona=developer`, `newcomer` or `architect` a reader lands on the Engineer, not on the CTO.
- A third role needs its own questions, an entry in `config/personas.yaml` and in
  `dashboard/src/lib/persona.ts`, and one more model call per comparison.

## Alternatives rejected

- Keep four roles: three of them answer parts of the same questions, and each one costs a model call per
  comparison for the briefing of the day.
- One page without roles: the CTO reads on a phone and asks about the project, the Engineer asks about one
  module. One page would answer neither first.
- Build the Operator now: Checky reads the code, not the running platform. A role without data would show
  an empty page.
- Drop the earlier ids without a mapping: an old link would land on the CTO without a word.
