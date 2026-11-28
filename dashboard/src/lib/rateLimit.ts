// Counters in the memory of this server process. One process serves the dashboard, so they hold.
// A restart resets them; the spending limit of the model gateway is on disk and does not reset.

const KEY = Symbol.for("checky.rateLimit");

function buckets(): Map<string, number[]> {
  const holder = globalThis as unknown as Record<symbol, Map<string, number[]> | undefined>;
  let map = holder[KEY];
  if (!map) {
    map = new Map();
    holder[KEY] = map;
  }
  return map;
}

/**
 * Counts one event under `key` and says whether it stays within `limit` events per `windowMs`.
 * Returns 0 when allowed, else the milliseconds until the oldest counted event leaves the window.
 * A refused event is not counted.
 */
export function hit(key: string, limit: number, windowMs: number, now = Date.now()): number {
  const map = buckets();
  const times = (map.get(key) ?? []).filter((time) => time > now - windowMs);
  if (times.length >= limit) {
    map.set(key, times);
    return (times[0] ?? now) + windowMs - now;
  }
  times.push(now);
  map.set(key, times);
  if (map.size > 50_000) prune(now);
  return 0;
}

/** Milliseconds until `key` admits one more event, without counting. 0 when it does now. */
export function wait(key: string, limit: number, windowMs: number, now = Date.now()): number {
  const times = (buckets().get(key) ?? []).filter((time) => time > now - windowMs);
  return times.length >= limit ? (times[0] ?? now) + windowMs - now : 0;
}

/** Whether `key` is over its limit, without counting. */
export function over(key: string, limit: number, windowMs: number, now = Date.now()): boolean {
  return (buckets().get(key) ?? []).filter((time) => time > now - windowMs).length >= limit;
}

function prune(now: number): void {
  for (const [key, times] of buckets()) {
    if (times.every((time) => time < now - 60 * 60 * 1000)) buckets().delete(key);
  }
}

/** The address of the visitor. nginx sets X-Real-IP from Cloudflare's CF-Connecting-IP; nothing else reaches the app. */
export function clientIp(headers: Headers): string {
  return headers.get("x-real-ip")?.trim() || "unknown";
}
