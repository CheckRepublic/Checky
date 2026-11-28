// A server process answers up to four questions at once for each repository. Each question runs in a
// command of its own and does not wait for another one or for the analysis (docs/adr/0290).
export const MAX_ASKS_PER_REPO = 4;
const inFlight = new Map<string, number>();
const lastStart = new Map<string, number>();
const DEFAULT_INTERVAL_MS = 0;

function intervalMs(): number {
  const value = process.env.CHECKY_ASK_MIN_INTERVAL_MS?.trim();
  const interval = value ? Number(value) : DEFAULT_INTERVAL_MS;
  return Number.isSafeInteger(interval) && interval >= 0 ? interval : DEFAULT_INTERVAL_MS;
}

/** Admit a question before starting its command. A string describes an admission failure. */
export async function limitAsk<T>(repo: string, run: () => Promise<T>): Promise<T | string> {
  if (isBusy(repo)) return `${MAX_ASKS_PER_REPO} questions are being answered for this repository.`;
  const start = performance.now();
  const interval = intervalMs();
  const remaining = interval - (start - (lastStart.get(repo) ?? -Infinity));
  if (remaining > 0) return `Wait ${Math.ceil(remaining / 1000)} seconds before asking again.`;

  inFlight.set(repo, (inFlight.get(repo) ?? 0) + 1);
  lastStart.set(repo, start);
  try {
    return await run();
  } finally {
    const left = (inFlight.get(repo) ?? 1) - 1;
    if (left > 0) inFlight.set(repo, left);
    else inFlight.delete(repo);
  }
}

/** Whether this repository answers as many questions as it may at once now. */
export function isBusy(repo: string): boolean {
  return (inFlight.get(repo) ?? 0) >= MAX_ASKS_PER_REPO;
}
