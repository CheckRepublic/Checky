// Safe readers for payload fields. A payload comes from a JSON file and may lack any field.

export type Dict = Record<string, unknown>;

export function isRecord(value: unknown): value is Dict {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function rec(value: unknown): Dict {
  return isRecord(value) ? value : {};
}

export function str(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

/** A finite number, or null. */
export function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

export function strList(value: unknown): string[] {
  return list(value).filter((entry): entry is string => typeof entry === "string");
}

export function recList(value: unknown): Dict[] {
  return list(value).filter(isRecord);
}

/** Reads "a.b.c" from nested objects. A key that contains a dot itself wins over the path. */
export function dig(value: unknown, path: string): unknown {
  if (isRecord(value) && path in value) return value[path];
  let current: unknown = value;
  for (const part of path.split(".")) {
    if (!isRecord(current)) return undefined;
    current = current[part];
  }
  return current;
}

/** A code place as drift items and findings carry it. */
export interface CodeLocation {
  path: string;
  start: number | null;
  end: number | null;
  role: string;
}

export function locations(value: unknown): CodeLocation[] {
  return recList(value)
    .map((entry) => ({ path: str(entry.path), start: num(entry.start), end: num(entry.end), role: str(entry.role) }))
    .filter((entry) => entry.path.length > 0);
}
