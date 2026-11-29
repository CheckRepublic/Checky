import { num, rec, recList, str, strList, type Dict } from "./payload";

// The data of the charts on the page "Insights" that the page cannot count from the export: the insights.facts
// note of a comparison (docs/adr/0323). The payload contract is in src/checky/kinds/stage5.py. This file reads
// the payload and builds the sentences of the charts; it loads nothing, so a test can run it.

/** The kinds of warning signs, as the thinker writes them, with the words the page uses. */
export const SIGN_WORDS: Record<string, string> = {
  large: "large change",
  unapproved: "merged without an approval",
  hotspot: "changed a hotspot file",
  "ai-marker": "AI marker",
};

export interface WidestRow {
  /** "pr:14808" or "commit:<sha12>". */
  ref: string;
  title: string;
  url: string;
  files: number;
  /** The modules the merge changed. */
  changed: string[];
  /** The other modules with a file that imports a file the merge changed. */
  uses: string[];
  reach: number;
  signs: string[];
}

export interface ModuleGroup {
  /** "server", "client", or "" when the repository has no groups. */
  name: string;
  modules: string[];
}

export interface Widest {
  groups: ModuleGroup[];
  /** The kinds of warning signs that are measured for this comparison. */
  signKinds: string[];
  rows: WidestRow[];
  rest: { merges: number; reaching: number; reachMin: number | null; reachMax: number | null; noModule: number };
}

export interface Insights {
  compare: string;
  widest: Widest | null;
}

function widest(value: unknown): Widest | null {
  const entry = rec(value);
  const groups: ModuleGroup[] = [];
  for (const item of recList(entry.modules)) {
    const name = str(item.name);
    if (!name) continue;
    const group = str(item.group);
    const last = groups.at(-1);
    if (last && last.name === group) last.modules.push(name);
    else groups.push({ name: group, modules: [name] });
  }
  const rows = recList(entry.rows).flatMap((row): WidestRow[] => {
    const ref = str(row.ref);
    const reach = num(row.reach);
    if (!ref || reach === null) return [];
    return [{ ref, title: str(row.title), url: str(row.url), files: num(row.files) ?? 0, changed: strList(row.changed), uses: strList(row.uses), reach, signs: strList(row.signs) }];
  });
  if (groups.length === 0 || rows.length === 0) return null;
  const rest = rec(entry.rest);
  return {
    groups,
    signKinds: strList(entry.sign_kinds),
    rows,
    rest: { merges: num(rest.merges) ?? 0, reaching: num(rest.reaching) ?? 0, reachMin: num(rest.reach_min), reachMax: num(rest.reach_max), noModule: num(rest.no_module) ?? 0 },
  };
}

/** The payload of an insights.facts note. A missing or empty part is null: its chart is then not drawn. */
export function parseInsights(payload: Dict): Insights {
  return { compare: str(payload.compare), widest: widest(payload.widest) };
}

const many = (count: number, one: string, more = `${one}s`) => `${count.toLocaleString("en")} ${count === 1 ? one : more}`;

/** "#14808" for a pull request, "commit 1a2b3c4" for a change without one. */
export function changeName(ref: string): string {
  const [kind, id = ""] = ref.split(":");
  return kind === "pr" ? `#${id}` : `commit ${id.slice(0, 7)}`;
}

/** "10 more merges: 5 reach 1 to 4 modules, 5 change no module code." Empty when every merge has a row. */
export function restSentence(rest: Widest["rest"]): string {
  if (rest.merges <= 0) return "";
  const parts: string[] = [];
  if (rest.reaching > 0 && rest.reachMin !== null && rest.reachMax !== null) {
    const span = rest.reachMin === rest.reachMax ? many(rest.reachMax, "module") : `${rest.reachMin} to ${many(rest.reachMax, "module")}`;
    parts.push(`${rest.reaching.toLocaleString("en")} ${rest.reaching === 1 ? "reaches" : "reach"} ${span}`);
  }
  if (rest.noModule > 0) parts.push(`${rest.noModule.toLocaleString("en")} ${rest.noModule === 1 ? "changes" : "change"} no module code`);
  return `${many(rest.merges, "more merge")}${parts.length > 0 ? `: ${parts.join(", ")}` : ""}.`;
}

/** One row in words, for a screen reader: what it changed, what imports it, and its warning signs. */
export function rowSentence(row: WidestRow): string {
  const parts = [`${changeName(row.ref)} reaches ${many(row.reach, "module")}`, `it changed ${many(row.changed.length, "module")}`];
  if (row.uses.length > 0) parts.push(`${many(row.uses.length, "more module")} ${row.uses.length === 1 ? "imports" : "import"} a file it changed`);
  const signs = row.signs.map((sign) => SIGN_WORDS[sign] ?? sign);
  parts.push(signs.length > 0 ? `${many(signs.length, "warning sign")}: ${signs.join(", ")}` : "no warning sign");
  return `${parts.join("; ")}.`;
}
