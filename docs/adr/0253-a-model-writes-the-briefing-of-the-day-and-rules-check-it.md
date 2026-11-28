# 0253. A model writes the briefing of the day from the measured facts, and rules check it

## Status

Accepted. Extends 0153, 0180, 0186 and 0196.

## Date

2026-11-28

## Context

The start page of a repository showed a briefing that a program builds from the ranked findings of one snapshot.
It answers "what is wrong in this code", and it reads the same on every day. A CTO asks other questions: is the
project better than before, did we break anything, what do I raise with my team. The answer depends on what
happened since a comparison point, and on which of these things matter to the reader. Weighing and connecting
items is a job a model does well and fixed rules do badly. Counting, and catching a wrong number or an invented
cause, is a job rules do well and a model does badly.

`news.facts` (0252) holds the measured side: per comparison that ends at the newest snapshot the key figures and
one candidate per thing that happened, each with a tier, a direction, its roles and its entries.

## Decision

- A new thinker `briefing.today` (`type = "llm"`, level 4, stage 5, frame `pair`) reads the `news.facts` note of a
  pair and the `persona` notes, and writes one note of the kind `briefing.today` per role (`cto`, `engineer`). So
  one call per role and comparison. It works on a pair whose newer snapshot is named in the limit
  `model_snapshots`.
- A model reads, weighs, connects and writes. One call gets the role with its questions, the window, the key
  figures, the candidates of that role, the standing facts and the coverage. For each entry that names a note,
  the request holds a cut text of that note (at most 1,200 characters): title and body of an issue or a pull
  request, the intent of a change, the title of a finding, context and decision of a decision. The evidence pack
  is the facts note plus these notes.
- The answer is a strict JSON schema: `headline` (at most 140 characters), `detail` (at most 320), up to three
  `tiles` (candidate types, title, 1 to 4 rows with text, note and tag, one reason) and `usual`. A tile can name
  only candidate types of the role, and a row only a note of the pack.
- Rules catch errors. The program checks each answer and asks once more with the reason. When the second answer
  fails too, it writes no note for that role and records the refusal:
  1. the checks of the write gate on every text (`gate_problem`): pull requests, issues, commits, files and
     back-ticked names come from the pack;
  2. every number with two or more digits is a number of the facts note or of a pack note, compared by value;
  3. a text with a cause word ("because", "caused", "due to", "led to", "after #12" and the like) is refused,
     unless it names a pull request and an issue that one `change` note links through `issue_numbers`;
  4. the answer fits the schema, and no candidate type is in two tiles;
  5. a candidate of tier 1 with the direction `worse` is in the first tile.
- Point 5 is repaired after the second answer, not refused: the program moves that tile to the front. When no
  tile holds the candidate, the program adds a tile built from the candidate alone (its title, its facts as rows,
  `measured: true`) and drops the last tile when there are then four. When two candidates have tier 1 and are
  worse, the first one in the order of the facts leads, so a rule break comes before a change of the structure.
  Its type is the first type of the first tile.
- The program sets what must not depend on a model: `mood` and `mood_reason` come from the candidate that leads
  the first tile (a new rule break: alarmed; a change for the better: happy; an unusual candidate of tier 1, 2 or
  3: attentive; else calm), and `usual` is completed with every candidate type of the role that is in no tile.
- A row that cites a note gets an `evidence` relation to it, so the export holds the issue, pull request or
  change behind the row.
- Same input, no new call: the input key covers the pack and everything that was sent. An earlier note with the
  same key and role is kept. Both roles are checked for a note to keep before the first call.
- The model is a line in the model configuration (0153): `claude-sonnet-5-5` in `config/models.yaml`,
  `claude-opus-5-5` in `deploy/models.yaml`.
- In fake mode the answer is built from the request alone: the first candidate title as headline, up to three
  tiles from the candidates in their order, their facts as rows.

## Consequences

- A repository with three comparisons costs six calls when the facts change, and none when they do not.
- In mode `off` no briefing of the day exists. The page then shows the briefing of the snapshot (0045, 0102), as
  before.
- A refused role has no briefing of the day for that comparison until the next run asks again (the run is
  `partial`). The other role keeps its note.
- The number check compares values, not units: "38%" passes when any note of the pack holds a 38. It catches a
  number the model made up or computed, not a number used for the wrong thing.
- The cause check reads words. A model that quotes an issue title with "because" in it is refused as well, so
  the prompt tells the model to use its own words.
- The write gate checks headline, detail, titles and row texts again when the run ends. The reason of a tile
  (`why`), the numbers and the causes are checked by the thinker alone.

## Alternatives rejected

- Rules that choose and order the tiles: they cannot tell which of five unusual things matters to a CTO today.
- A model that also counts and sets the mood: a wrong count or a calm face over a broken rule is the error a
  reader forgives least.
- One call for both roles: a refused answer would cost both briefings, and the roles ask different questions.
- Refusing an answer that puts the rule break second: the fact is measured and the order is easy to repair, so
  the reader keeps the model text.
- A template briefing without a model: the briefing of the snapshot already is that page.
