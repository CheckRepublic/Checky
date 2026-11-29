import { CheckIcon, ChevronRightIcon } from "lucide-react";
import type { ReactNode } from "react";

import { AppLink } from "@/components/AppLink";
import { Button } from "@/components/ui/button";
import type { LookFirst, Topic } from "@/lib/briefingRows";
import { sourcesAttr } from "@/lib/checkySources";
import { str } from "@/lib/payload";
import { withParams } from "@/lib/snapshots";
import { shortDay, type Facts } from "@/lib/today";
import type { Note } from "@/lib/types";
import { cn } from "@/lib/utils";

import { LookFirstFacts, TopicExhibit } from "./TopicExhibit";
import { formatCount, signature, tileAnchor } from "./words";

// The rows of the briefing (docs/adr/0325). Every topic has the same anatomy: on the left the sentence, why it
// matters and the one action under it; on the right the chart of the topic. Topics stand under each other.

/** The two zones of a row. The left one holds the text, the right one the chart. */
const ROW = "grid min-w-0 gap-x-10 gap-y-4 px-5 py-4 lg:grid-cols-[minmax(0,36%)_minmax(0,1fr)]";
const STATEMENT = "text-[17px] leading-snug font-semibold [overflow-wrap:anywhere]";
const WHY = "text-[13px] leading-relaxed text-muted-foreground [overflow-wrap:anywhere]";

/** The address of the page of one topic, in the comparison of the briefing. */
export function topicHref(repo: string, key: string, since: string | undefined): string {
  return withParams(`/${repo}/briefing/${key}`, { since });
}

function Action({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Button asChild variant="outline" size="sm" className="mt-2">
      <AppLink href={href}>
        {children}
        <ChevronRightIcon data-icon="inline-end" aria-hidden="true" />
      </AppLink>
    </Button>
  );
}

interface TopicRowProps {
  repo: string;
  topic: Topic;
  facts: Facts;
  /** The search param "since" of the page, or undefined for the comparison shown by default. */
  since: string | undefined;
  /** The note of the briefing the model wrote, when the topic has a tile of it. */
  briefingId?: string;
}

export function TopicRow({ repo, topic, facts, since, briefingId }: TopicRowProps) {
  // What stands behind the row, for Checky (docs/adr/0324): the measured fact, and the tile the model wrote.
  const sources = sourcesAttr(`${facts.note.id}#${topic.key}`, topic.tile && briefingId ? `${briefingId}#${topic.tile.type}` : null);
  return (
    <article
      id={tileAnchor(topic.key)}
      data-checky-target={topic.candidate.type}
      data-checky-sources={sources}
      data-briefing-sig={signature([topic.statement, topic.candidate.value, topic.candidate.of])}
      className={cn(ROW, "scroll-mt-4")}
    >
      <div className="flex min-w-0 flex-col items-start gap-1.5">
        <h3 className={cn(STATEMENT, topic.good && "text-success")}>{topic.statement}</h3>
        {topic.why ? <p className={WHY}>{topic.why}</p> : null}
        <Action href={topicHref(repo, topic.key, since)}>Understand</Action>
      </div>
      <div className="min-w-0">
        <TopicExhibit topic={topic} facts={facts} />
      </div>
    </article>
  );
}

interface TopicGroupProps {
  title: string;
  /** "wrong" colours the heading when the group has a topic. */
  tone?: "wrong";
  /** The sentence of a group without a topic. */
  empty?: string;
  children?: ReactNode;
  /** The number of rows, so an empty group shows its sentence. */
  count: number;
}

/** One question of the briefing as a panel: its heading, then its topics under each other. */
export function TopicGroup({ title, tone, empty, count, children }: TopicGroupProps) {
  return (
    <section className="briefing-in min-w-0 rounded-lg bg-card shadow-card" data-checky-box="" data-checky-title={title}>
      <h2 className={cn("border-b border-border px-5 py-3 text-base leading-snug font-semibold", tone === "wrong" && count > 0 && "text-destructive")}>{title}</h2>
      {count > 0 ? (
        <div className="flex min-w-0 flex-col divide-y divide-border">{children}</div>
      ) : (
        <p className="flex items-center gap-2.5 px-5 py-3.5 text-muted-foreground">
          <CheckIcon className="size-4 shrink-0 text-success" aria-hidden="true" />
          {empty}
        </p>
      )}
    </section>
  );
}

/** The one change to look at first, in the yellow of an alert. Shown only when a change collects the signs for it. */
export function LookFirstPanel({ repo, look, since, factsId }: { repo: string; look: LookFirst; since: string | undefined; factsId?: string }) {
  return (
    <section
      aria-labelledby="look-first"
      data-checky-target="look-first"
      data-checky-box=""
      data-checky-title="Look first"
      // Every measured fact that names this pull request (docs/adr/0324).
      data-checky-sources={factsId ? sourcesAttr(`${factsId}#${look.ref}`) : undefined}
      className={cn(ROW, "briefing-in items-center rounded-lg border border-cta/45 bg-highlight-bg")}
    >
      <div className="flex min-w-0 flex-col items-start gap-1.5">
        <h2 id="look-first" className="text-base leading-snug font-semibold text-warning">
          Look first
        </h2>
        <h3 className={STATEMENT}>
          <span className="font-mono text-[15px]">{look.number}</span> · {look.title}
        </h3>
        <p className="text-[13px] leading-relaxed [overflow-wrap:anywhere]">{look.why}</p>
        <Action href={topicHref(repo, "look-first", since)}>Understand</Action>
      </div>
      <LookFirstFacts look={look} />
    </section>
  );
}

export interface Decided {
  count: number;
  onRecord: number;
  kinds: [string, number][];
  newest: { date: string; title: string }[];
}

/** The decisions dated inside the period, newest first, counted by kind. `notes` are the notes of kind adr. */
export function decidedSince(notes: readonly Note[], from: string): Decided | null {
  const start = from.slice(0, 19);
  const fresh = notes
    .filter((note) => note.status !== "rejected" && note.status !== "superseded" && str(note.payload.date).slice(0, 19) >= start && str(note.payload.date) !== "")
    .sort((a, b) => str(b.payload.date).localeCompare(str(a.payload.date)));
  if (!start || fresh.length === 0) return null;
  const kinds = new Map<string, number>();
  for (const note of fresh) kinds.set(str(note.payload.kind) || "other", (kinds.get(str(note.payload.kind) || "other") ?? 0) + 1);
  return {
    count: fresh.length,
    onRecord: fresh.filter((note) => str(note.payload.adr_status) === "accepted").length,
    kinds: [...kinds.entries()].sort((a, b) => b[1] - a[1]),
    newest: fresh.slice(0, 3).map((note) => ({ date: str(note.payload.date), title: (str(note.payload.title) || note.summary).replace(/`/g, "") })),
  };
}

/** The decisions of the period as one row under "What happened". The agenda for the team is on the Decisions page. */
export function DecidedRow({ repo, decided, since, param, factsId }: { repo: string; decided: Decided; since: string; /** The search param "since" of the page. */ param?: string; factsId?: string }) {
  const max = Math.max(...decided.kinds.map((kind) => kind[1]), 1);
  const record = decided.onRecord === 0 ? "None is on record." : `${formatCount(decided.onRecord)} ${decided.onRecord === 1 ? "is" : "are"} on record.`;
  return (
    <article data-checky-target="decision" data-checky-sources={factsId ? sourcesAttr(`${factsId}#decision`) : undefined} className={ROW}>
      <div className="flex min-w-0 flex-col items-start gap-1.5">
        <h3 className={STATEMENT}>
          {formatCount(decided.count)} decision{decided.count === 1 ? " was" : "s were"} made in code since {since}.
        </h3>
        <p className={WHY}>{record} I read them out of the pull requests, and your team says whether they stand.</p>
        <Action href={`${withParams(`/${repo}/adrs`, { since: param })}#agenda`}>Open the agenda</Action>
      </div>
      <div className="grid min-w-0 items-start gap-x-10 gap-y-4 xl:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-2">
          <p className="text-xs text-muted-foreground">Decisions by kind</p>
          <div className="grid grid-cols-[minmax(0,max-content)_minmax(48px,1fr)_minmax(0,max-content)] items-center gap-x-3.5 gap-y-2 text-[13px] tabular-nums">
            {decided.kinds.map(([kind, count]) => (
              <div key={kind} className="contents">
                <span className="text-muted-foreground">{kind}</span>
                <span className="relative block h-2 rounded-full bg-muted">
                  <span className="absolute inset-y-0 left-0 rounded-full bg-chart-1" style={{ width: `${Math.max(1.5, (count / max) * 100)}%` }} />
                </span>
                <span className="font-semibold">{formatCount(count)}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="flex min-w-0 flex-col gap-2">
          <p className="text-xs text-muted-foreground">The newest ones</p>
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-[13px]">
            {decided.newest.map((entry) => (
              <li key={`${entry.date}|${entry.title}`} className="min-w-0 [overflow-wrap:anywhere]">
                <span className="mr-1.5 text-muted-foreground">{shortDay(entry.date)}</span>
                {entry.title}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </article>
  );
}
