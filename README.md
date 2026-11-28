# Checky

Checky reads a Git repository and tells you what to fix first. Every statement it makes
leads back to the lines of code behind it.

It is a blackboard. Feeders write observations (commits, pull requests, files). Thinkers
derive notes from them level by level: models of the code, signals, insights, topics. Each
note records what it was derived from, so a click on any finding walks down to the code.
Most thinkers are deterministic. A model is used only where a deterministic approach
cannot do the job, and never decides the order of the findings.

Built at hackaTUM 2026 for the CHECK24 challenge "Visualise and judge a codebase".

## Quick start

Requirements: Python 3.13, [uv](https://docs.astral.sh/uv/), Git, Node 22 or newer with pnpm.

```sh
uv sync
uv run checky catalog          # the thinkers in run order
uv run pytest
```

## Layout

| Path | Content |
|---|---|
| `src/checky/board` | The board: notes, relations, runs, and the write gate |
| `src/checky/runner` | Thinker contract and the run loop |
| `src/checky/kinds` | One schema per note kind |
| `src/checky/thinkers` | One module per feeder or thinker |
| `config/repos` | One file per analysed repository |
| `dashboard` | The Next.js dashboard, reads `results/` |
| `results` | Exported results per repository |
| `docs/adr` | Architecture decisions |
