# 0293. A rebuild sets the board aside, and a restore switches back

## Status
Accepted.

## Date
2026-11-28

## Context
A board grows over many runs, with thinkers of several versions and models. Sometimes the whole analysis of a repository should be computed again from nothing, for example after a change of the configuration or to see what a clean run gives and costs. Until now that meant deleting the board file by hand, and the old state was gone. A rebuild of a large repository costs money and can turn out worse, so the old state must stay within reach.

## Decision
- `checky rebuild <repo>` moves the board into a backup folder and then runs one full round: fetch the sources, run every feeder and thinker, ask every model again, write the export. The round has the source `rebuild`.
- What is set aside is all that Checky derived: the board file with its write-ahead files and the folder of its attachments, so every note, relation and run record. It goes to `<data dir>/backup/<repo>/<time>/`. The id of a backup is its time in UTC, `20261128T201500Z`.
- What stays is what Checky did not derive: the clone, the GitHub cache, the review log with the verdicts of humans, and the usage log. The new board reads the verdicts again.
- The export of the old board stays until the new board writes its own. The pages show the old analysis while the new one is built, and the runs page follows the rebuild.
- `checky restore <repo> <id>` puts a backup in the place of the board, sets the current board aside under a new id, and writes the export. It calls no model. Without an id it lists the backups. So a restore is a switch between two boards and loses nothing.
- The export lists the backups (`backups` in `manifest.json`). The runs page shows an admin the button "Rebuild from zero" with a question that states what the board cost so far, and "Switch back" for every backup. Both start the command in the background, like "Run now". An id reaches the command only when it has the form of an id and the export lists it.
- Nothing deletes a backup. Someone removes the folder by hand.
- A command that the page starts ("Run now", "Rebuild from zero", "Switch back") leaves a trace in three places: every line it prints goes to the log of the dashboard server, to `<results>/<repo>.command.log`, and its last lines with the exit code go to `<results>/<repo>.command.json`. The runs page shows an admin that record: the command, when it started, how it ended, and what it printed.
- A rebuild fetches the sources before it sets the board aside. A fetch of a long history takes minutes, and a watcher that finds no board meanwhile would start from zero itself, with its own budget. A fetch that fails does not end the rebuild: it goes on with the clone and the cache that are there.

## Consequences
- A rebuild pays for every model call again, within the budget per day. With a long history the decision record needs several rounds: the watcher goes on after the rebuild.
- Questions typed on the Ask page and their answers are notes of the board. A new board does not have them. They come back with a restore.
- Backups take disk space: one board of Artemis is some hundred megabytes.
- A backup of an older board version cannot be opened. A restore says so before it moves anything.
- A question that runs at the moment of a rebuild writes to the board that was set aside (docs/adr/0290 lets a question run without the lock). Its answer is lost for the new board.
- A rebuild cannot start while a round that the dashboard started is under way.
- A round the page starts counts against the usage log and the budget of the watcher: the app passes `CHECKY_ROUND_USAGE_LOG` and `CHECKY_ROUND_BUDGET_*` on as `CHECKY_USAGE_LOG` and `CHECKY_BUDGET_*`. On the server both have 100 USD in all and 20 USD per day for Anthropic, room for a rebuild of Artemis (about 9 USD) and a day of new commits. The token budget of one run of `adr.retro` is 5 million by default, so a rebuild finishes the record in one round instead of stopping after 400,000 tokens.

## Alternatives rejected
- Delete the board: the old state would be gone, and with it what the models were paid for.
- Reset the verdicts of humans too: they are no result of the analysis, and giving them again is work for people.
- Keep one backup only: the switch back itself needs a second place, and two rebuilds in a row would lose the first board.
- Build the new board beside the old one and swap at the end: every command would need to know which of the two it works on.
