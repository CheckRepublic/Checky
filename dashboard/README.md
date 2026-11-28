# Checky dashboard

Next.js app that reads the JSON export of `checky run`. It needs no Python, no database and no network.

```sh
pnpm install
pnpm dev:sample        # sample data from ./sample-results, http://localhost:3000
pnpm dev               # real export from ../results
pnpm build && pnpm start
pnpm lint && pnpm typecheck
```

- `CHECKY_RESULTS_DIR` sets the folder with `index.json` (default `../results`).
- The ask server action accepts one running question per repository. `CHECKY_ASK_MIN_INTERVAL_MS` sets the minimum time between starts in the same server process (default 3000 ms). Set it to 0 to allow an immediate retry once the previous ask finishes.
- Navigation: `src/lib/nav.ts`. Data access: `src/lib/board.ts`. Tokens: `src/app/globals.css`.
- Mascot: `/checky` shows all drawings. The default is one constant in `src/lib/mascot.ts`.

## Views

| Address | Shows |
|---|---|
| `/<repo>` | The briefing of the persona: what to fix first, then trend, modules or the map. Without a briefing: the overview. |
| `/<repo>/map` | The module graph of one snapshot. Search params: `snapshot`, `highlight` (names, comma separated), `select`, `edge` (`a->b`), `cycles=1`, `min`, `group`, `q`. |
| `/<repo>/map/<module>` | One module: neighbours, file dependencies in path order, metrics, findings. |
| `/<repo>/findings` | All ranked findings of a snapshot. Search params: `snapshot`, `detector`, `category`, `module`, `show=all`. |
| `/<repo>/findings/<id>` | One finding from the statement down to the lines of code. `<id>` is the id of the ranked note or of the candidate. |
| `/api/<repo>/edge?src=&dst=&graph=&snapshot=` | One module edge with its sample references, as JSON. `graph` is the id of the graph note the map was drawn from. Status 409: the snapshot has another graph note now. |

The building blocks are in `src/components/views/`: `ModuleMap`, `GraphFocus`, `FindingList`, and the pieces they share. The joins behind them are in `src/lib/graph.ts` and `src/lib/findings.ts`.

## Sample data

`sample-results/sample/` is written by `pnpm sample` (`scripts/build-sample.mjs`). The script has a fixed seed, so it writes the same files in every run. Change the script, run it, and check in the files.

## Ask regression tests

After `pnpm build`, run `pnpm exec node --experimental-strip-types --test scripts/test-ask.mjs`. The tests start a local server on a temporary copy of the sample export.
