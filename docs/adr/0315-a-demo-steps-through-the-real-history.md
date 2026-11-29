# 0315. A demo steps through the real history

## Status
Accepted.

## Date
2026-11-29

## Context
The board must be shown in a demo: a commit comes in, the analysis follows, the pages change. A real commit to Artemis cannot be made for a demo, and a made-up commit would give made-up drift and findings. A demo should show what Checky does with real changes, with the real models.

## Decision
- A demo is a repo file of its own. Its `default_ref` names a local branch of the clone, `demo`, and `demo_upstream` names the real ref it follows, for example `origin/develop`. The head snapshot reads the branch. `config/repos/artemis-demo.yaml` is Artemis as a demo: the same clone and GitHub cache, a board and an export of its own, so the analysis of Artemis stays as it is.
- `checky demo-step <repo>` moves the branch one commit forward on the first-parent line of the upstream and runs one round without a fetch. `checky demo-reset <repo> --behind N` puts the branch N commits back, ten by default, and runs one round. Both take `--llm` like `checky run`: live when a key is set. The round has the source `demo`, so the runs page follows it live, and the status file says what moves.
- The manifest states `demo: true` for such a repo. The runs page shows an admin a panel "Demo" with "Next commit" and "Reset the demo". Both ask first and state that the models are asked again for the new head, about 1.50 USD on Artemis. They start the commands like "Run now" and wait while a round runs.
- The branch is made by hand once: `git -C <clone> branch demo origin/develop~10`.

## Consequences
- A step shows real drift, findings and decisions of a real commit, with the real models. It costs what a new head costs the watcher.
- `git fetch` never moves a local branch, so a watcher of the demo leaves its head where the last step put it.
- A demo without the branch, or a repo file without `demo_upstream`, is refused with a message that says what to do.
- A step at the end of the upstream is refused: the demo is reset or the upstream moves on.

## Alternatives rejected
- A made-up commit in the clone: drift and findings would be made up too.
- Moving `origin/develop` in the clone: the next `git fetch` would move it back.
- The same board as Artemis: a demo would change what every other page shows.
