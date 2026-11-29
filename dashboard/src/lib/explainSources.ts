import { parseRef } from "./checkySources";
import type { Note, Relation } from "./types";

// What stands behind a box, as text for the model (docs/adr/0324). The page names notes (lib/checkySources.ts);
// this module reads them from the export of the repository and writes a bounded context: per note its kind,
// its summary and the few fields that carry its content, and one level of what it was built from. It also
// gives the links the reader can open and an answer without a model. Pure: the caller hands in the notes.

/** The most text the model gets as sources, in characters. `checky explain --context` takes no more. */
export const MAX_CONTEXT = 6000;
/** The most text of one source. */
const MAX_BLOCK = 2200;
/** The most notes that are described, the ones behind a source included. */
const MAX_NOTES = 16;
/** The entries of a measured fact that are listed, and how many of their notes are read. */
const MAX_ENTRIES = 8;
const MAX_BEHIND = 3;
/** The longest answer without a model, in characters. */
const MAX_FALLBACK = 460;

export interface SourceLink {
  title: string;
  /** The page of the note in the dashboard, or the page of the item on GitHub. */
  href: string;
  external: boolean;
  /** Words that name this source in an answer: "#14840", a module. A link he named comes first. */
  names: string[];
}

export interface BoxSources {
  /** The sources as text, at most MAX_CONTEXT characters. "" when no source was found. */
  context: string;
  /** Every source of the context that has a page, the most important first. */
  links: SourceLink[];
  /** What he says without a model, built from the same sources. null when no source was found. */
  fallback: string | null;
}

export interface NoteLookup {
  note(id: string): Note | undefined;
  /** The relations that start at the note: what it was built from. */
  outgoing(id: string): readonly Relation[];
  /** The relations that end at the note. */
  incoming(id: string): readonly Relation[];
}

type Dict = Record<string, unknown>;

const rec = (value: unknown): Dict => (typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Dict) : {});
const str = (value: unknown): string => (typeof value === "string" ? value : "");
const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const strings = (value: unknown): string[] => list(value).filter((entry): entry is string => typeof entry === "string");

function oneLine(text: string): string {
  return text
    .replace(/`/g, "")
    .replace(/[\u0000-\u001f\u007f]+/g, " ")
    .replace(/\s*[\u2014\u2013]\s*/g, ", ")
    .replace(/\s+/g, " ")
    .trim();
}

function cut(text: string, max: number): string {
  const value = oneLine(text);
  if (value.length <= max) return value;
  const head = value.slice(0, max - 1);
  return `${head.slice(0, Math.max(head.lastIndexOf(" "), 1)).replace(/[\s,;:]+$/, "")}…`;
}

const withStop = (text: string): string => (/[.!?…]$/.test(text) ? text : `${text}.`);

function some(items: readonly string[], max: number): string {
  const shown = items.slice(0, max).join(", ");
  return items.length > max ? `${shown} (+${items.length - max} more)` : shown;
}

// ---- people ---------------------------------------------------------------------------------------

/** The names of people a note carries: he never says them, so the model never gets them. */
function people(note: Note): string[] {
  const payload = note.payload_omitted ? {} : note.payload;
  const names = [
    ...note.subject.filter((subject) => subject.type === "person").map((subject) => subject.ref),
    str(payload.author),
    str(payload.merged_by),
    ...strings(payload.authors),
  ];
  return [...new Set(names.filter((name) => name.length >= 2))].sort((a, b) => b.length - a.length);
}

function withoutPeople(text: string, names: readonly string[]): string {
  let out = text;
  for (const name of names) {
    const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    out = out.replace(new RegExp(`\\s+by @?${escaped}(?![\\w-])`, "g"), "").replace(new RegExp(`(?<![\\w-])@?${escaped}(?![\\w-])`, "g"), "they");
  }
  // A mention in the text of an issue or a pull request names an account.
  return out.replace(/(^|[\s(])@[A-Za-z0-9][A-Za-z0-9-]{1,38}/g, "$1they");
}

// ---- one note -------------------------------------------------------------------------------------

/** The fields of a payload that carry content, in the order they are written. Other fields are left out. */
const FIELDS = [
  "title",
  "headline",
  "detail",
  "verdict",
  "claim",
  "impact",
  "action",
  "decision",
  "context",
  "consequences",
  "reason",
  "description",
  "why",
  "intent",
  "body",
  "state",
  "category",
  "detector",
  "rank",
  "score",
  "files",
  "approvals",
  "approved",
  "review_comments",
  "changed_lines",
  "thin",
  "self_merge",
  "labels",
  "modules",
  "measures",
] as const;

function fieldText(value: unknown): string {
  if (typeof value === "string") return cut(value, 340);
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) return some(strings(value).map(oneLine), 6);
  if (typeof value === "object" && value !== null) return cut(JSON.stringify(value), 240);
  return "";
}

/** One note as text: its kind, its summary, then its content fields, at most `max` characters. */
export function describeNote(note: Note, max: number = MAX_BLOCK): string {
  const names = people(note);
  const summary = cut(withoutPeople(note.summary, names), 340);
  const lines = [`[${note.kind}] ${summary}`];
  const payload = note.payload_omitted ? {} : note.payload;
  for (const key of FIELDS) {
    const text = withoutPeople(fieldText(payload[key]), names);
    // The summary often is the title already.
    if (!text || (key === "title" && summary.includes(text.replace(/…$/, "")))) continue;
    lines.push(`  ${key}: ${text}`);
  }
  return cutBlock(lines, max);
}

/** Whole lines while they fit, so a block never ends inside a word. */
function cutBlock(lines: readonly string[], max: number): string {
  const kept: string[] = [];
  let size = 0;
  for (const line of lines) {
    if (size + line.length + 1 > max) break;
    kept.push(line);
    size += line.length + 1;
  }
  return kept.length > 0 ? kept.join("\n") : (lines[0] ?? "").slice(0, max);
}

const notePage = (repo: string, id: string): string => `/${encodeURIComponent(repo)}/notes/${encodeURIComponent(id)}`;

function noteLink(repo: string, note: Note): SourceLink {
  const payload = note.payload_omitted ? {} : note.payload;
  const title = withoutPeople(str(payload.title) || str(payload.headline) || note.summary, people(note));
  return { title: cut(title, 64), href: notePage(repo, note.id), external: false, names: [] };
}

// ---- a measured fact of the briefing (kind news.facts) ---------------------------------------------

interface Entry {
  ref: string;
  note: string;
  title: string;
  date: string;
  detail: string;
  url: string;
  labels: string[];
  modules: string[];
}

interface Candidate {
  key: string;
  type: string;
  title: string;
  facts: string[];
  usual: string;
  modules: string[];
  entries: Entry[];
  more: number;
}

function candidates(note: Note): Candidate[] {
  return list(note.payload.candidates).map((value) => {
    const entry = rec(value);
    const usual = rec(entry.usual);
    const type = str(entry.type);
    return {
      // The good side of a type has its own key, as the page of a topic has (lib/briefingRows.ts topicKey).
      key: str(entry.direction) === "better" ? `${type}-better` : type,
      type,
      title: oneLine(str(entry.title)),
      facts: strings(entry.facts).map(oneLine),
      usual: typeof usual.value === "number" ? `${usual.value.toLocaleString("en")}${str(usual.basis) ? ` in ${str(usual.basis)}` : ""}` : "",
      modules: strings(entry.modules),
      entries: list(entry.entries).map((item) => {
        const one = rec(item);
        return {
          ref: str(one.ref),
          note: str(one.note),
          title: oneLine(str(one.title)),
          date: str(one.date).slice(0, 10),
          detail: oneLine(str(one.detail)),
          url: str(one.url),
          labels: strings(one.labels),
          modules: strings(one.modules),
        };
      }),
      more: typeof entry.more === "number" ? entry.more : 0,
    };
  });
}

/** "pr:14808" as a reader names it: "#14808". A module, a file or a rule keeps its name. */
function refName(ref: string): { name: string; what: string } {
  const [kind = "", ...rest] = ref.split(":");
  const value = rest.join(":");
  if (kind === "pr") return { name: `#${value}`, what: "pull request" };
  if (kind === "issue") return { name: `#${value}`, what: "issue" };
  if (kind === "adr") return { name: value, what: "decision" };
  return { name: value, what: kind };
}

const numbered = (entry: Entry): boolean => /^(pr|issue):/.test(entry.ref);

function entryLine(entry: Entry): string {
  const { name, what } = refName(entry.ref);
  const parts = [`${name} (${what}${entry.date ? `, ${entry.date}` : ""}): ${cut(entry.title, 120)}`];
  if (entry.detail && entry.detail !== entry.title) parts.push(cut(entry.detail, 140));
  if (numbered(entry) && entry.labels.length > 0) parts.push(`labels: ${some(entry.labels, 4)}`);
  if (entry.modules.length > 2) parts.push(`${entry.modules.length} modules`);
  return `- ${parts.join(" | ")}`;
}

function entryLink(repo: string, entry: Entry): SourceLink | null {
  const { name } = refName(entry.ref);
  const title = numbered(entry) ? `${name} ${cut(entry.title, 56)}` : cut(entry.title, 64);
  const names = numbered(entry) ? [name] : entry.modules.slice(0, 2);
  if (/^https:\/\//.test(entry.url)) return { title, href: entry.url, external: true, names };
  return entry.note ? { title, href: notePage(repo, entry.note), external: false, names } : null;
}

function window(note: Note): string {
  const range = rec(note.payload.window);
  const from = str(range.from_day) || str(range.from_date).slice(0, 10);
  const to = str(range.to_day) || str(range.to_date).slice(0, 10);
  return from && to ? `${from} to ${to}` : "";
}

/** The sentence of a candidate and its first two entries: what he says about it without a model. */
function candidateFallback(candidate: Candidate): string {
  // A fact that opens like the sentence says it once more in other words ("25 of 292 pull requests ...").
  const opening = (text: string) => text.split(" ").slice(0, 3).join(" ");
  const more = candidate.facts.filter((fact) => !candidate.title.includes(fact) && opening(fact) !== opening(candidate.title));
  const first = candidate.usual ? `${candidate.title}, against a usual ${candidate.usual}` : candidate.title;
  const parts = [withStop(first)];
  if (!candidate.usual && more[0]) parts.push(withStop(more[0]));
  const shown = candidate.entries.slice(0, 2).map((entry) => (numbered(entry) ? `${refName(entry.ref).name} "${cut(entry.title, 70)}"` : `"${cut(entry.title, 80)}"`));
  if (shown.length > 0) {
    const lead = shown.length === 1 ? (candidate.entries[0]?.date ? "The newest:" : "For example:") : candidate.entries[0]?.date ? "The two newest:" : "Two of them:";
    parts.push(`${lead} ${shown.join(" and ")}.`);
  }
  const rest = candidate.entries.length - shown.length + candidate.more;
  if (shown.length > 0 && rest > 0) parts.push(`${rest.toLocaleString("en")} more stand behind this.`);
  return parts.join(" ");
}

// ---- the sources of a box --------------------------------------------------------------------------

/** Kinds that are raw material of the analysis: their summary says nothing a reader can use. */
const RAW = new Set(["code.dependency_graph", "code.symbols", "code.test_map", "metric.value", "repo.snapshot", "module.map", "persona", "api.spec"]);

interface Part {
  text: string;
  links: SourceLink[];
  fallback: string;
  /** Notes to describe after all sources, in short. */
  behind: string[];
}

function factsPart(repo: string, note: Note, part: string): Part | null {
  const all = candidates(note);
  const span = window(note);
  const page: SourceLink = { title: "The measured facts of this comparison", href: notePage(repo, note.id), external: false, names: [] };
  if (!part) {
    const figures = list(note.payload.figures).map((value) => {
      const figure = rec(value);
      const usual = rec(figure.usual);
      const against = typeof usual.value === "number" ? `, usual ${usual.value}${str(usual.basis) ? ` in ${str(usual.basis)}` : ""}` : "";
      return `- ${str(figure.label)}: ${figure.value === null || figure.value === undefined ? "not measured" : String(figure.value)}${typeof figure.of === "number" ? ` of ${figure.of}` : ""}${against}`;
    });
    const lines = [`[news.facts] The measured facts${span ? `, ${span}` : ""}. ${oneLine(note.summary)}`, ...figures, ...strings(note.payload.known).map((line) => `- ${oneLine(line)}`), ...all.map((candidate) => `- ${candidate.title}`)];
    return { text: cutBlock(lines, MAX_BLOCK), links: [page], fallback: "", behind: [] };
  }
  if (part.includes(":")) {
    // Every measured fact that names one pull request or issue.
    const found = all.flatMap((candidate) => candidate.entries.filter((entry) => entry.ref === part).map((entry) => ({ candidate, entry })));
    const first = found[0]?.entry;
    if (!first) return null;
    const { name, what } = refName(part);
    const lines = [`[news.facts] ${name} (${what}${first.date ? `, ${first.date}` : ""}): ${cut(first.title, 160)}`, ...found.map(({ candidate, entry }) => `- Named by the fact "${cut(candidate.title, 140)}"${entry.detail ? `: ${cut(entry.detail, 160)}` : ""}`)];
    if (first.modules.length > 0) lines.push(`- Modules: ${some(first.modules, 8)}`);
    if (first.labels.length > 0) lines.push(`- Labels: ${some(first.labels, 8)}`);
    const details = [...new Set(found.map(({ entry }) => entry.detail).filter(Boolean))].slice(0, 2);
    const fallback = `${name} "${cut(first.title, 90)}" is named by ${found.length} measured ${found.length === 1 ? "fact" : "facts"}${details.length > 0 ? `: ${details.join("; ")}` : ""}.`;
    const link = entryLink(repo, first);
    return { text: cutBlock(lines, MAX_BLOCK), links: [...(link ? [link] : []), page], fallback, behind: [...new Set(found.map(({ entry }) => entry.note).filter(Boolean))].slice(0, MAX_BEHIND) };
  }
  const candidate = all.find((entry) => entry.key === part) ?? all.find((entry) => entry.type === part);
  if (!candidate) return null;
  const shown = candidate.entries.slice(0, MAX_ENTRIES);
  const hidden = candidate.entries.length - shown.length + candidate.more;
  const lines = [`[news.facts] Measured${span ? `, ${span}` : ""}: ${candidate.title}`, ...candidate.facts.filter((fact) => fact !== candidate.title).map((fact) => `- ${fact}`)];
  if (candidate.usual) lines.push(`- Usual value: ${candidate.usual}`);
  if (candidate.modules.length > 0) lines.push(`- Modules named: ${some(candidate.modules, 10)}`);
  if (shown.length > 0) lines.push(`Items behind it${shown[0]?.date ? ", newest first" : ""} (${shown.length} listed${hidden > 0 ? `, ${hidden} more not listed` : ""}):`, ...shown.map(entryLine));
  return {
    text: cutBlock(lines, MAX_BLOCK),
    links: [...shown.flatMap((entry) => entryLink(repo, entry) ?? []), page],
    fallback: candidateFallback(candidate),
    behind: shown.map((entry) => entry.note).filter(Boolean).slice(0, MAX_BEHIND),
  };
}

function briefingPart(repo: string, note: Note, part: string): Part | null {
  const payload = note.payload;
  const link: SourceLink = { title: "The briefing a model wrote from the facts", href: notePage(repo, note.id), external: false, names: [] };
  if (!part) {
    const lines = [`[briefing.today] ${oneLine(str(payload.headline) || note.summary)}`, cut(str(payload.detail), 500)].filter(Boolean);
    return { text: lines.join("\n"), links: [link], fallback: cut([str(payload.headline), str(payload.detail)].filter(Boolean).join(" "), MAX_FALLBACK), behind: [] };
  }
  const tile = list(payload.tiles)
    .map(rec)
    .find((entry) => str(entry.type) === part || strings(entry.candidates).includes(part));
  if (!tile) return null;
  const rows = list(tile.rows).map(rec);
  const lines = [`[briefing.today] A model wrote this from the facts: ${oneLine(str(tile.title))}`, ...rows.map((row) => `- ${cut(str(row.text), 200)}`), str(tile.why) ? `  why: ${cut(str(tile.why), 240)}` : ""].filter(Boolean);
  const said = [str(tile.why), str(rows[0]?.text)].filter(Boolean).map((text) => withStop(oneLine(text)));
  return { text: cutBlock(lines, MAX_BLOCK), links: [link], fallback: said.join(" "), behind: rows.map((row) => str(row.note)).filter(Boolean).slice(0, MAX_BEHIND) };
}

/** A finding has a judgment that says what it means: the note behind it that helps most. */
function judgmentOf(note: Note, lookup: NoteLookup): string[] {
  if (note.kind !== "finding.ranked" && note.kind !== "finding.candidate") return [];
  const finding = note.kind === "finding.ranked" ? str(note.payload.finding) : note.id;
  return [note.id, finding]
    .filter(Boolean)
    .flatMap((id) => lookup.incoming(id).map((relation) => relation.from))
    .filter((id) => lookup.note(id)?.kind === "judgment")
    .slice(0, 1);
}

function notePart(repo: string, note: Note, lookup: NoteLookup): Part {
  const built = lookup
    .outgoing(note.id)
    .filter((relation) => relation.type === "derived_from" || relation.type === "evidence")
    .map((relation) => relation.to)
    .filter((id) => !RAW.has(lookup.note(id)?.kind ?? "repo.snapshot"));
  const judged = judgmentOf(note, lookup);
  // Without a model he says the summary, and what the judgment of a finding says it means.
  const judgment = judged[0] ? lookup.note(judged[0]) : undefined;
  const meaning = judgment && !judgment.payload_omitted ? str(judgment.payload.impact) || str(judgment.payload.claim) : "";
  const said = [cut(withoutPeople(note.summary, people(note)), 280), meaning ? cut(oneLine(meaning).split(/(?<=[.!?])\s+/)[0] ?? "", 220) : ""].filter(Boolean).map(withStop);
  return {
    text: describeNote(note),
    links: [noteLink(repo, note)],
    fallback: said.join(" "),
    behind: [...new Set([...judged, ...built])].slice(0, MAX_BEHIND),
  };
}

/**
 * The sources of a box as text, as links and as an answer without a model. `refs` are the sources the page
 * named, already checked by cleanRefs; a source without a note in this repository is skipped. Every note is
 * described once, and the whole stays within MAX_CONTEXT characters and MAX_NOTES notes.
 */
export function buildSources(repo: string, refs: readonly string[], lookup: NoteLookup): BoxSources {
  const blocks: string[] = [];
  const links: SourceLink[] = [];
  const behind: string[] = [];
  const described = new Set<string>();
  let fallback: string | null = null;
  let size = 0;
  const add = (text: string): boolean => {
    if (!text || blocks.length >= MAX_NOTES || size + text.length + 2 > MAX_CONTEXT) return false;
    blocks.push(text);
    size += text.length + 2;
    return true;
  };

  for (const ref of refs) {
    const parsed = parseRef(ref);
    const note = parsed ? lookup.note(parsed.id) : undefined;
    if (!parsed || !note) continue;
    const structured = !note.payload_omitted && (note.kind === "news.facts" || note.kind === "briefing.today");
    // A facts note is read once per part; every other note once.
    const key = structured ? ref : note.id;
    if (described.has(key)) continue;
    described.add(key);
    const part = !structured ? notePart(repo, note, lookup) : note.kind === "news.facts" ? factsPart(repo, note, parsed.part) : briefingPart(repo, note, parsed.part);
    if (!part || !add(part.text)) continue;
    links.push(...part.links);
    behind.push(...part.behind);
    fallback ??= part.fallback || null;
  }

  // One level of what the sources were built from, in short, while there is room.
  for (const id of behind) {
    const note = lookup.note(id);
    if (!note || described.has(id)) continue;
    described.add(id);
    const short = note.kind === "judgment" || note.kind === "github.issue" || note.kind === "change" ? 620 : 420;
    add(`Behind it: ${describeNote(note, short)}`);
  }

  const seen = new Set<string>();
  const unique = links.filter((link) => (seen.has(link.href) ? false : (seen.add(link.href), true)));
  return { context: blocks.join("\n\n"), links: unique, fallback: fallback ? cut(fallback, MAX_FALLBACK) : null };
}

/** The sources shown under an answer: the ones he named first, then the first of the context, at most `max`. */
export function pickLinks(links: readonly SourceLink[], line: string, max: number = 3): SourceLink[] {
  // A link between two modules is named when he said both of them.
  const named = (link: SourceLink) => link.names.length > 0 && link.names.every((name) => new RegExp(`(^|[^\\w#-])${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\w-])`).test(line));
  return [...links.filter(named), ...links.filter((link) => !named(link))].slice(0, max);
}
