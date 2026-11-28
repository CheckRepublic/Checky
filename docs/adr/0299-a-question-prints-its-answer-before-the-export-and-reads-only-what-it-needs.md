# 0299. A question prints its answer before the export and reads only what it needs

## Status

Accepted. Refines 0290.

## Date

2026-11-28

## Context

On checky.rocks on 2026-11-28, a question through the dashboard took 31 seconds until the answer showed. The
Opus call took 4.4 seconds of that. `checky ask artemis "..." --json --no-export` took 19 seconds with a model
call of 4.8 seconds, and 29 seconds with the export and a model call of 2.8 seconds. The start of the command
line takes about 1 second there.

A profile of `checky ask` with `--llm fake` on a copy of the Artemis board with 157 questions showed four
large costs. The command took 6.8 seconds without the export:

- To test whether one note is current, `CurrentNotes` read and decoded every note of its kind. The answer
  agent tests every note it finds, and every answer kept on the board adds to the notes of its kind.
- The runner read every note of the ten kinds that `answer.agent` consumes only to run after their writers
  (`briefing`, `topic`, `finding.ranked`, `rule` and others). The agent never reads them: it finds its notes
  through retrieval. The runner needs only their ids, for the input set.
- Relations of every run (`current_only=False`) were read with one row per run that stated them. Each run of
  `answer.agent` keeps the earlier answers and states their relations again. An answer that the runs of 150
  later questions kept has 150 rows per relation.
- The command wrote the export (3 to 4 seconds on that board) before it printed the answer, and the
  dashboard waited for the end of the command.

## Decision

- `CurrentNotes` tests a note with `Board.is_current`: its id is in the outputs of the current runs. It reads
  no notes for that.
- `after(*kinds)` in the manifest declares optional kinds that a thinker does not read. They place it behind
  their writers and a change in them makes it run again, as with `optional`. The runner loads only their ids
  (`Board.note_ids`), so the input set, the input hash and the run ids stay the same. `ctx.inputs` does not
  give these kinds. `answer.agent` declares its ten end kinds this way.
- Relations of every run come from the `relations` table: each relation once, with the confidence of its
  last statement. Before, it was the confidence of the stating run whose row came last.
- The full-text search filters by kind in the index. The ranks do not change.
- `checky ask` prints the answer first, as one JSON line or as text. Then it writes the export under the
  rules of 0290: only when the board lock is free.
- `runAsk` in the dashboard resolves on the first complete JSON line with an answer and no error. The
  command goes on and writes its export. The time limit of 90 seconds stops only a command that has not
  answered yet. A failure after the answer goes to the server log. A line with an error, or no line, waits
  for the end of the command as before, so the exit code keeps its meaning.

## Consequences

- Measured on copies of the Artemis board with `--llm fake`, median of 3 runs. Old and new ran in turns on a
  loaded machine:

  | Board copy | Old, no export | New, no export | Old, with export | New, answer in `runAsk` | New, export written |
  |---|---|---|---|---|---|
  | 157 questions | 11.7 s | 1.1 s | 15.1 s | 1.0 s | 6.3 s |
  | 8 questions | 1.7 s | 0.7 s | 4.2 s | 0.5 s | 3.3 s |

  On the same machine with less load, the board with 157 questions took 6.8 seconds before and 0.7 seconds
  after, without the export.
- The answers on these copies are the same as before: the blocks, the notes and the relations. The exports
  hold the same files with the same number of notes and relations.
- The limit of four running questions per repository (0290) counts a question until its answer. Its export
  can still run after that. Two exports never run at once: the board lock makes the second one skip.
- The dashboard does not stop a command whose export hangs after the answer.
- The export still takes 3 to 4 seconds on that board, and it grows with the rows per stating run. It no
  longer delays the answer.
- The times on checky.rocks after this change are not measured yet.

## Alternatives rejected

- The dashboard calls `checky ask --no-export`: 0290 rejected this, because without a watcher the export
  would never show the answer.
- Stop the command after its answer: the export would never be written.
- Start the export as a separate process: one more process, and the same result. The command has the board
  open already.
- Cache the notes per kind for a whole run: the first test of each kind would still read and decode all of
  its notes.
