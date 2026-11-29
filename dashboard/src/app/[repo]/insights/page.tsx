import type { Metadata } from "next";

import { ChangeTreemap } from "@/components/briefing/ChangeTreemap";
import { FileScatter } from "@/components/briefing/FileScatter";
import { EmptyState } from "@/components/EmptyState";
import { AreaOwners } from "@/components/insights/AreaOwners";
import { WidestMerges } from "@/components/insights/WidestMerges";
import { PageGrid } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { Segmented } from "@/components/Segmented";
import { getInsights } from "@/lib/insights";
import { parsePersona } from "@/lib/persona";
import { firstParam, withParams } from "@/lib/snapshots";
import { comparisonLabel, comparisonPhrase, comparisonTitle, getToday } from "@/lib/today";

export const metadata: Metadata = { title: "Insights" };

/**
 * The analysis charts behind the briefing (docs/adr/0322): which files to be careful with, where the changes
 * landed, the merges that reach the most modules and who carries the busiest areas (docs/adr/0323). The briefing
 * names the topics; this page shows the whole picture, for both roles. What another tab already shows stays
 * there: the module map on Map, the structure over time on Drift, the team on Team.
 */
export default async function InsightsPage(props: PageProps<"/[repo]/insights">) {
  const [{ repo }, searchParams] = await Promise.all([props.params, props.searchParams]);
  const today = await getToday(repo, parsePersona(searchParams.persona), firstParam(searchParams.since));
  if (!today) {
    return (
      <div className="flex min-w-0 flex-col gap-6">
        <PageHeader title="Insights" description="The charts behind the briefing." />
        <EmptyState title="No charts yet">The export of this repository holds no facts of a comparison. They appear after the next run.</EmptyState>
      </div>
    );
  }
  const { facts, comparisons } = today;
  // The export of a run before the thinker insights.facts has no such note: its charts are then not drawn.
  const insights = await getInsights(repo, facts);

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <PageHeader
        title="Insights"
        description={`The charts behind the briefing, for ${comparisonPhrase(facts)}.`}
        actions={
          comparisons.length > 1 ? (
            <Segmented
              label="Compare with"
              showLabel={false}
              options={comparisons.map((entry) => ({
                label: comparisonLabel(entry),
                // The comparison shown by default stays out of the address.
                href: withParams(`/${repo}/insights`, { since: entry.compare === today.byDefault ? undefined : entry.compare }),
                active: entry.compare === facts.compare,
                title: comparisonTitle(entry),
              }))}
            />
          ) : null
        }
      />
      <PageGrid>
        <FileScatter repo={repo} facts={facts} />
      </PageGrid>
      <ChangeTreemap repo={repo} facts={facts} />
      {insights?.widest ? <WidestMerges facts={facts} widest={insights.widest} /> : null}
      {insights?.areas ? <AreaOwners areas={insights.areas} /> : null}
    </div>
  );
}
