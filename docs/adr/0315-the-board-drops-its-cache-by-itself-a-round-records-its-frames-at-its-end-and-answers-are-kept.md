# 0315. The board drops its cache by itself, a round records its frames at its end, and answers are kept

## Status
Accepted. Refines 0009, 0012 and 0015.

## Date
2026-11-29

## Context
Three things on the board held only as long as someone remembered them.

- Which notes are current is computed from the runs and cached in the process. Every method that writes had to drop the cache by hand, in six places.
- A round recorded its frames and thinkers at its start. A round that moved the head made every other reader see a head without findings until it ended, and a round that was stopped left the board like that.
- A thinker runs again when its `version` changes. A change of its code without a new version left the old results on the board, and nothing said so. The same holds for a setting that a thinker reads but leaves out of its `fingerprint`.

Besides that a board is rebuilt, not migrated (0019), and a rebuilt board paid again for every answer of a model.

## Decision
- The board drops its cache of current runs and notes when its state changed. The state is `PRAGMA data_version`, which moves when another connection commits, and `total_changes` of the own connection. Only a rollback still drops it by hand, because no counter moves then.
- The runner reads the board with the frames and thinkers of its round from the start (`Board.look_ahead`) and records them in the board when the round has ended. Every other connection reads the frames of the last complete round until then.
- The source of a thinker is part of its input set: the hash of its module and of every module of `checky.thinkers` that module uses, directly or through another one (`manifest.source_hash`).
- A test runs every thinker on the example repository, notes which ranking settings and repo limits it reads, and fails when a change of one of them leaves the fingerprint as it was. A setting that is no input stands in a list with its reason.
- A live answer of a model is kept as a file outside the board, named by the hash of the request: the mode and models of the thinker, the instructions, the input and the schema. The same request gets the kept answer, with no tokens and no cost, and the token budget does not hold it back. A run that failed, or whose output was refused in part, drops the answers it used. `CHECKY_LLM_CACHE` names the folder or switches it off. Fake answers are never kept.
- `Board.outdated` gives the thinkers whose last attempt failed or was skipped while an earlier run is still shown, and `checky status` prints them.

## Consequences
- A new method that writes the board cannot forget the cache.
- A question that is asked while a round moves the head is answered from the last complete round. Runs in the repo frame are current as soon as they end, also for other readers, so those see new repo notes beside the old snapshots until the round ends.
- The first run with this code runs every thinker once, because every input set has a new part. Model thinkers keep the notes whose `input_key` is unchanged, so they ask only for what is new.
- A change in a helper module of `checky.thinkers` runs every thinker again that uses it. A thinker that writes the same notes again starts nothing behind it, because the ids are the same.
- Code outside `checky.thinkers` (the parsers, `gitrepo`, the kinds) is not part of the hash. A change there that alters results still needs a new `version`.
- A model thinker whose prompt changed asks again only with a new `version`: its `input_key` holds the version, not the code.
- 0009 said there is no cache. The runs still decide whether a thinker runs. The kept answers only decide whether a request is paid for.
- The folder of the kept answers only grows.

## Alternatives rejected
- Tables for what is current (`run_outputs`, `current`): a new schema, so every board would be rebuilt, and the table would have to follow each change of a run, which is the hand work this record removes. The check of 0311 already reads the whole bookkeeping.
- One hash over the whole package as the code of every thinker: every change of any file would run all thinkers again, and each run states its relations again.
- A fingerprint that is computed from what a run read: what a run reads is known only after it, so the decision to run would need the reads of the run before it.
- Drop the table `relations` in favour of `run_relations`: since 0290 and the faster export it is the place where each relation stands once, and reading every relation needs it.
- A stable key per note apart from its content: a changed note must start the thinkers behind it again, that is what an input set is for. What has to stay the same over runs has a key already (`finding_key`, `adr_id`).
