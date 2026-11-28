// A server process can accept one ask at a time for each repository.
const inFlight = new Set<string>();
const lastStart = new Map<string, number>();
const DEFAULT_INTERVAL_MS = 3000;

function intervalMs(): number {
  const value = process.env.CHECKY_ASK_MIN_INTERVAL_MS?.trim();
  const interval = value ? Number(value) : DEFAULT_INTERVAL_MS;
  return Number.isSafeInteger(interval) && interval >= 0 ? interval : DEFAULT_INTERVAL_MS;
}

/** Admit a question before starting its command. A string describes an admission failure. */
export async function limitAsk<T>(repo: string, run: () => Promise<T>): Promise<T | string> {
  if (inFlight.has(repo)) return "Another question is being answered for this repository.";
  const start = performance.now();
  const interval = intervalMs();
  const remaining = interval - (start - (lastStart.get(repo) ?? -Infinity));
  if (remaining > 0) return `Wait ${Math.ceil(remaining / 1000)} seconds before asking again.`;

  inFlight.add(repo);
  lastStart.set(repo, start);
  try {
    return await run();
  } finally {
    inFlight.delete(repo);
  }
}

/** Whether a question for this repository is being answered now. */
export function isBusy(repo: string): boolean {
  return inFlight.has(repo);
}
