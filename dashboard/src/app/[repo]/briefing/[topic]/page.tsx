import { ChevronLeftIcon } from "lucide-react";
import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { AppLink } from "@/components/AppLink";
import { LookFirstFacts, TopicExhibit } from "@/components/briefing/TopicExhibit";
import { forRole, typeName } from "@/components/briefing/words";
import { NoteLink } from "@/components/NoteLink";
import { PageGrid } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import { RESULT_LINK } from "@/components/ResultCard";
import { Badge } from "@/components/ui/badge";
import { getNoteIndex } from "@/lib/board";
import { changeTitle, lookFirst, measuredTopic, topicKey, topicsOf, type Topic } from "@/lib/briefingRows";
import { findingsHref } from "@/lib/links";
import { parsePersona } from "@/lib/persona";
import { firstParam, withParams } from "@/lib/snapshots";
import { comparisonPhrase, getToday, type Candidate, type FactEntry } from "@/lib/today";

export const metadata: Metadata = { title: "Briefing topic" };

/** The page that shows everything of one type of news, with the words of its link. null: only the items themselves go deeper. */
function deeper(repo: string, candidate: Candidate, pair: string | undefined): { href: string; label: string } | null {
  switch (candidate.type) {
    case "rule-break":
      return { href: findingsHref(repo, { detector: "rule_violation" }), label: "Open the findings of the rule" };
    case "structure":
    case "endpoints":
      return { href: withParams(`/${repo}/drift`, { pair }), label: "Open in Drift" };
    case "findings":
      return { href: findingsHref(repo), label: "Open the findings" };
    case "large-change":
    case "hotspot-change":
    case "bug-reports":
    case "ai-marker":
    case "review":
      return { href: `/${repo}/insights`, label: "Open in Insights" };
    case "team":
      return { href: `/${repo}/team`, label: "Open the team page" };
    default:
      return null;
  }
}

/** One measured item with the one click that leads further: its note in the app, or its page on GitHub. */
function Item({ repo, entry, known }: { repo: string; entry: FactEntry; known: { has(id: string): boolean } }) {
  return (
    <li className="flex flex-wrap items-baseline justify-between gap-x-5 gap-y-1 py-2.5 first:pt-0 last:pb-0">
      <span className="min-w-0 flex-1 basis-[24rem] [overflow-wrap:anywhere]">
        <span className="font-medium">{entry.ref.startsWith("pr:") ? changeTitle(entry.title) : entry.title.replace(/`/g, "")}</span>
        {entry.detail ? <span className="block text-[13px] text-muted-foreground">{entry.detail.replace(/`/g, "")}</span> : null}
      </span>
      {entry.note && known.has(entry.note) ? (
        <NoteLink repo={repo} id={entry.note} className={RESULT_LINK}>
          Open the note
        </NoteLink>
      ) : entry.url ? (
        <a href={entry.url} target="_blank" rel="noreferrer" className={RESULT_LINK}>
          Open on GitHub
        </a>
      ) : null}
    </li>
  );
}

/**
 * One topic of the briefing, one level deeper (docs/adr/0325): the sentence and why it matters, the chart, every
 * measured item with the click that leads further, and the pages that show more. The panels are named by what
 * they hold, not by a question, and nothing says who wrote a sentence.
 */
export default async function BriefingTopicPage(props: PageProps<"/[repo]/briefing/[topic]">) {
  const [{ repo, topic: key }, searchParams] = await Promise.all([props.params, props.searchParams]);
  const role = parsePersona(searchParams.persona);
  const today = await getToday(repo, role, firstParam(searchParams.since));
  if (!today) notFound();
  const { facts, briefing, manifest } = today;
  const since = facts.compare === today.byDefault ? undefined : facts.compare;
  const known = await getNoteIndex(repo);
  const back = (
    <AppLink href={withParams(`/${repo}`, { since })} className="inline-flex items-center gap-1 text-[13px] text-primary no-underline hover:underline">
      <ChevronLeftIcon className="size-4" aria-hidden="true" />
      Briefing, {comparisonPhrase(facts)}
    </AppLink>
  );

  if (key === "look-first") {
    const look = lookFirst(facts);
    if (!look) notFound();
    // Every candidate that names the change, with what it measured about it.
    const signs = facts.candidates.flatMap((candidate) => candidate.entries.filter((entry) => entry.ref === look.ref).map((entry) => ({ candidate, entry })));
    return (
      <div className="flex min-w-0 flex-col gap-5">
        <PageHeader breadcrumb={back} title={`${look.number} · ${look.title}`} description={look.why} />
        <PageGrid>
          <div className="col-span-12 flex min-w-0 flex-col gap-4 lg:col-span-8 lg:gap-5">
            <Panel title="Reach of the change">
              <LookFirstFacts look={look} />
            </Panel>
            <Panel title="Warning signs" description={`${signs.length} warning sign${signs.length === 1 ? "" : "s"} name this change`}>
              <ul className="m-0 flex list-none flex-col divide-y divide-border p-0">
                {signs.map(({ candidate, entry }) => (
                  <li key={candidate.type} className="py-2.5 first:pt-0 last:pb-0">
                    <span className="font-medium">{candidate.title.replace(/`/g, "")}</span>
                    {entry.detail ? <span className="block text-[13px] text-muted-foreground">{entry.detail.replace(/`/g, "")}</span> : null}
                  </li>
                ))}
              </ul>
            </Panel>
          </div>
          {look.url ? (
            <Panel title="Related pages" span={4}>
              <a href={look.url} target="_blank" rel="noreferrer" className={RESULT_LINK}>
                Open the pull request on GitHub
              </a>
            </Panel>
          ) : null}
        </PageGrid>
      </div>
    );
  }

  const topics = topicsOf(forRole(facts.candidates, role), (briefing?.tiles ?? []).filter((tile) => tile.type).slice(0, 3), facts.candidates);
  const candidate = facts.candidates.find((entry) => topicKey(entry) === key);
  const topic: Topic | undefined = [...topics.wrong, ...topics.watch, ...topics.happened].find((entry) => entry.key === key) ?? (candidate ? measuredTopic(candidate) : undefined);
  if (!topic) notFound();
  const pair = manifest.all_pairs.find((entry) => entry.frame === facts.note.frame)?.label;
  const more = deeper(repo, topic.candidate, pair);
  const items = topic.candidate.entries;

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <PageHeader breadcrumb={back} title={topic.statement} description={topic.why || undefined} />
      <PageGrid>
        <div className="col-span-12 flex min-w-0 flex-col gap-4 lg:col-span-8 lg:gap-5">
          <Panel title={typeName(topic.candidate.type)}>
            <TopicExhibit topic={topic} facts={facts} />
          </Panel>
          {topic.rows.length > 0 || items.length > 0 ? (
            <Panel title="Measured items" description={items.length > 0 ? `${items.length} measured item${items.length === 1 ? "" : "s"}${topic.candidate.more > 0 ? `, ${topic.candidate.more} more not listed` : ""}` : undefined}>
              <div className="flex flex-col gap-4">
                {topic.rows.length > 0 ? (
                  <ul className="m-0 flex list-none flex-col divide-y divide-border p-0">
                    {topic.rows.map((row, index) => (
                      <li key={index} className="flex items-start justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
                        {row.note && known.has(row.note) ? (
                          <NoteLink repo={repo} id={row.note} className="min-w-0 text-foreground [overflow-wrap:anywhere] hover:text-primary">
                            {row.text}
                            <span className="text-primary" aria-hidden="true">
                              {" ›"}
                            </span>
                          </NoteLink>
                        ) : (
                          <span className="min-w-0 [overflow-wrap:anywhere]">{row.text}</span>
                        )}
                        <Badge variant={row.tag === "better" ? "success" : row.tag === "watch" ? "warning" : "neutral"}>{row.tag}</Badge>
                      </li>
                    ))}
                  </ul>
                ) : null}
                {items.length > 0 ? (
                  <ul className="m-0 flex list-none flex-col divide-y divide-border p-0">
                    {items.map((entry) => (
                      <Item key={`${entry.ref}|${entry.title}`} repo={repo} entry={entry} known={known} />
                    ))}
                  </ul>
                ) : null}
              </div>
            </Panel>
          ) : null}
        </div>
        <Panel title="Related pages" span={4}>
          <div className="flex flex-col items-start gap-2.5 text-[13px]">
            {more ? (
              <AppLink href={more.href} className={RESULT_LINK}>
                {more.label}
              </AppLink>
            ) : null}
            {briefing ? (
              <NoteLink repo={repo} id={briefing.note.id} className={RESULT_LINK}>
                Source note of the briefing
              </NoteLink>
            ) : null}
          </div>
        </Panel>
      </PageGrid>
    </div>
  );
}
