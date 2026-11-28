# 0236. The watcher is a container of the same image

## Status

Accepted. Extends 0227 and 0231.

## Date

2026-11-28

## Context

The presentation should show a new commit of the analysed repository on the public dashboard a few minutes
later. The image held no Git and the server no clone, because a question is answered from the recorded
snapshots (0227). The Ask page stops at 45 of 50 USD, and the image uses the Opus models of
`deploy/models.yaml`: in the export of 2026-11-28 the model thinkers of Artemis cost 1.85 USD, and a new
head asks most of them again.

## Decision

- `deploy/compose.yaml` gets a third container `watch` from the same image. It runs
  `checky watch artemis --fetch-interval 120` with the hardening of the other two, and shares the volume
  `/data` with the app: boards, export, clones.
- The image gets Git. The clones are in `/data/repos/<repo>`. `checky watch` makes a clone that is missing
  from `https://github.com/<github>.git` before its first fetch, so the server needs no clone made by hand.
  The folder `data/repos` must be writable for uid 10001.
- The watcher has a usage log of its own (`/data/watch-usage.jsonl`) with 30 USD in all and 10 USD per day
  (0233). The Ask page keeps its log and its budget.
- The models are those of the image for both containers, so the watcher does not ask a saved question again
  that the Ask page already holds.
- Git in the image trusts every folder (`safe.directory *`): a clone on the volume may belong to another user
  than the one of the container, and the container sees no other repositories.
- `deploy/compose.local.yaml` runs the same image on one machine: the dashboard without login on
  127.0.0.1:3000 and the watcher, with the data in `CHECKY_DATA`. Models are off unless `CHECKY_LLM_MODE` says
  otherwise.
- `deploy/smoke.sh` builds the image, starts that stack on the example repository of the tests and checks that
  a new commit gives a new export that the dashboard serves. The CI job `image` runs it and checks that
  `deploy/compose.yaml` is valid. The deploy starts only after CI is green, so an image that cannot watch is
  not deployed.
- A `GITHUB_TOKEN` in `app.env` is optional. Without it the fetch of the GitHub cache stops at the rate limit
  and the cache stays as it is.

## Consequences

- A new commit on the default branch of Artemis shows after at most two minutes plus one run. How long that
  run takes with Opus at effort xhigh is not measured.
- A question waits for the board lock while a run of the watcher holds it. The Ask page waits at most
  90 seconds (0227), so a question asked during a long run can time out.
- The new compose file is a manual step on the server (0227). Until then the deploy changes nothing.
- The image is larger by Git.
- CI takes a few minutes longer: it builds the image a second time, apart from the build of the deploy.
- Only Artemis is watched. Another repo is one more name in the command.
- The first start clones Artemis with its whole history. That takes minutes and the space of the clone.

## Alternatives rejected

- The watcher on the laptop of the presenter: works without any change, but the public address would not
  show the new commit.
- One budget for both: a few new heads could use up what the Ask page needs during the presentation.
- Cheaper models for the watcher: other models are another input, so the saved questions would be asked
  again and the judgments of the head would differ from the ones in `results/`.
- A second image with Git: two images to build and deploy for one binary.
