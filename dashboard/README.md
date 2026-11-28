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
- Navigation: `src/lib/nav.ts`. Data access: `src/lib/board.ts`. Tokens: `src/app/globals.css`.
- Mascot: `/checky` shows all drawings. The default is one constant in `src/lib/mascot.ts`.
