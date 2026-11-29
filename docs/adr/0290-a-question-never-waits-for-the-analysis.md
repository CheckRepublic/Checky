# 0290. A question never waits for the analysis

## Status

Accepted. Refines 0160, 0161 and 0238. Refined by 0299 (the answer is printed before the export).

## Date

2026-11-28

## Context

On checky.rocks on 2026-11-28 at 19:34 UTC, `checky ask artemis "Wie gehts so" --json --no-export` printed
"Waiting for another command on artemis." and still waited after 240 seconds. Two things made it wait:

- `checky ask` took the board lock (0160). `checky watch` holds that lock for a whole round: every thinker
  with new input and the export. After a restart or a new commit, a round runs every model thinker and takes
  many minutes. The dashboard stops a question after 90 seconds.
- Without the lock it would still have waited. `Board.start_run` wrote the row of a run and did not commit
  it. Python's sqlite3 module keeps that write transaction open, so it stayed open while the thinker called
  its models. Another process then waits up to the busy timeout of 60 seconds and fails with "database is
  locked". A test with two connections showed this.

The ask action of the dashboard also accepted only one question per repository at a time (0161). Several
jury members who ask at once must all get an answer. Serving the users of the dashboard comes first.

## Decision

- `checky ask` does not take the board lock. `run`, `export`, `review` and each round of `watch` still hold
  it against each other.
- The board is written in short SQLite transactions (WAL, busy timeout 60 seconds). `start_run` commits the
  row of a run before its thinker works. The gate writes the output of a run in one transaction after the
  thinker is done, and writes the attachment files before that transaction. No write transaction stays open
  across a model call.
- `start_run` and `select_run` read the next sequence number and write it in one `BEGIN IMMEDIATE`
  transaction. The step that writes a question reads the earlier questions of `ask.cli` and records the new
  run in one such transaction, so two questions asked at once both stay current.
- `checky ask` runs `answer.agent` for its own question only (the setting `ask_question`). The run keeps the
  fresh answers of the other questions and their current answers, also stale ones, and leaves a question
  without an answer to the command that asked it or to the next round of the analysis. With that setting
  the answers already written are part of the input of the run, so the runner runs the agent once more
  after the answer, without a model, and takes over the answers that other questions got meanwhile. The
  last of several questions asked at once leaves every answer current.
- `checky ask` writes the export only when the board lock is free, and then holds the lock for the export.
  While another command holds it, a round or another question that writes the export, the question skips the
  export with a line on stderr: an export in the middle of a round would show half an analysis. A later
  export holds the answer. The next round of the watcher writes one, because the new question is a new input
  of `answer.agent`; without a watcher, the next `checky export`, run or exporting question does. Until then
  the dashboard shows the answer from the output of the command.
- Every export reads the board in one read transaction, so a question written during an export does not
  mix two states of the board in one export.
- Later, after a review: a question holds the open lock (`<board>.open.lock`) shared from before it opens
  the board until it has closed it. `checky rebuild` and `checky restore` (0293) hold it exclusively while
  they move the files of the board, so they wait for the questions that have it open. SQLite deletes
  `-wal` and `-shm` by name when the last connection closes: a question that closed after the move deleted
  those of the new board (the review found that on Artemis). The question never waits for it: while the files move it
  exits with code 3 and "No completed analysis", so the chat gives the quick answer (0310).
- The ask action of the dashboard accepts up to four running questions per repository. The minimum time
  between two starts per repository (`CHECKY_ASK_MIN_INTERVAL_MS`) is 0 by default, because 3000 ms would
  turn away the second of two people who ask in the same moment. The limits per login, per address and for
  all logins together stay as they are.

## Consequences

- Measured on a copy of the Artemis board (54,327 notes) with `--llm fake`, while another process held the
  board lock and its thinker was working: one question took 1.3 seconds, four at once 2.3 to 2.7 seconds
  each. The round went on working. All four answers were current afterwards. The same question without
  another command took 5.2 seconds; the export alone takes 3.7 seconds on that board.
- The longest write transaction of a run is the output of `feed.github`: 8,784 notes in 0.55 seconds on that
  copy. A question waits at most about that long for SQLite.
- A question during a round after a new commit answers from the notes that are current at that moment. Some
  thinkers of the new head may not have run yet.
- When a round of the watcher reaches `answer.agent` while a question is still being answered, the round
  answers it too. That is one more model call; the board keeps one current answer.
- A question no longer pays for other questions. The first typed question after a change of the models
  (0260) answers only itself; the watcher answers the stored questions again.
- Two questions with the same text, options and login in the same second are one note. Their two commands
  can then run the agent with the same run id at the same time, and the rows of the two runs mix. On the
  public dashboard a login asks at most once every 15 seconds; an admin login and the command line can still
  do it.
- A process that is stopped leaves its run as `running`, as before. Other processes now see that row while
  the run works.

## Alternatives rejected

- A queue or a second lock for questions: the fourth of four questions would wait for three model calls,
  and a round of the watcher that answers stale questions would make every question wait again.
- Questions that always answer every open question: four questions at once would each answer all four,
  with four times the model calls and the time of four answers for the last one.
- Letting the dashboard call `checky ask --no-export`: without a watcher the export would then never show
  the answer.
