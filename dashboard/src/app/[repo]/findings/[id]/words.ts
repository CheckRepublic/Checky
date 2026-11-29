// Plain words for the finding page, so the default view never prints a detector id or a note kind.

/** What a note of a kind is, singular and plural. */
const KIND: Record<string, [string, string]> = {
  adr: ["decision record", "decision records"],
  answer: ["answer to a question", "answers to questions"],
  "api.spec": ["API description", "API descriptions"],
  "api.surface": ["public API", "public APIs"],
  briefing: ["briefing", "briefings"],
  change: ["change", "changes"],
  "code.dependency_graph": ["dependency graph", "dependency graphs"],
  "code.span": ["code excerpt", "code excerpts"],
  "code.symbols": ["symbol table", "symbol tables"],
  "code.test_map": ["map of the tests", "maps of the tests"],
  "cohort.report": ["cohort report", "cohort reports"],
  "deploy.event": ["deployment", "deployments"],
  "drift.changepoint": ["change point", "change points"],
  "drift.item": ["drift item", "drift items"],
  "drift.verdict": ["drift verdict", "drift verdicts"],
  "finding.candidate": ["measurement", "measurements"],
  "finding.ranked": ["ranked finding", "ranked findings"],
  "finding.triage": ["pre-sorting", "pre-sortings"],
  "git.commit": ["commit", "commits"],
  "github.issue": ["issue", "issues"],
  "github.pull_request": ["pull request", "pull requests"],
  "history.churn": ["change history", "change histories"],
  "history.cochange": ["record of files that change together", "records of files that change together"],
  "history.ownership": ["record of who wrote the code", "records of who wrote the code"],
  judgment: ["review by Checky", "reviews by Checky"],
  "metric.value": ["measured value", "measured values"],
  "module.map": ["module map", "module maps"],
  persona: ["reading role", "reading roles"],
  question: ["question", "questions"],
  "repo.snapshot": ["repository snapshot", "repository snapshots"],
  rule: ["rule", "rules"],
  "rule.check": ["rule check", "rule checks"],
  "scan.finding": ["scanner report", "scanner reports"],
  topic: ["topic", "topics"],
};

export function kindName(kind: string, count = 1): string {
  const entry = KIND[kind];
  if (entry) return count === 1 ? entry[0] : entry[1];
  return kind.replace(/[._]/g, " ");
}

export const plural = (count: number, one: string, many: string): string => `${count.toLocaleString("en-US")} ${count === 1 ? one : many}`;

/** 1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st. */
export function ordinal(value: number): string {
  const tens = value % 100;
  if (tens >= 11 && tens <= 13) return `${value}th`;
  const suffix = ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[value % 10] ?? "th";
  return `${value}${suffix}`;
}

/** "a, b and c". */
export function joinWords(items: readonly string[]): string {
  if (items.length <= 1) return items[0] ?? "";
  return `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

/** The name of a file, with its folder when another file of the list has the same name. */
export function fileLabel(file: string, all: readonly string[]): string {
  const parts = file.split("/");
  const name = parts.at(-1) ?? file;
  return all.filter((other) => other.split("/").at(-1) === name).length > 1 ? parts.slice(-2).join("/") : name;
}

export const text = (value: unknown): string => (typeof value === "string" ? value : "");
