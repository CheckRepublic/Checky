import type { Metadata } from "next";

import { NoteLink } from "@/components/NoteLink";
import { OrgMembership } from "@/components/OrgMembership";
import { RepoOverview } from "@/components/RepoOverview";
import { Briefing, getBriefing } from "@/components/views/Briefing";
import { getManifest } from "@/lib/board";
import { parsePersona } from "@/lib/persona";
import { firstParam } from "@/lib/snapshots";

export async function generateMetadata(props: PageProps<"/[repo]">): Promise<Metadata> {
  const { repo } = await props.params;
  return { title: (await getManifest(repo))?.display_name ?? repo };
}

export default async function RepoPage(props: PageProps<"/[repo]">) {
  const [{ repo }, searchParams] = await Promise.all([props.params, props.searchParams]);
  const persona = parsePersona(searchParams.persona);
  const briefing = await getBriefing(repo, persona);

  // Without a briefing for this persona the page shows the facts of the export.
  if (!briefing) {
    return (
      <div className="flex min-w-0 flex-col gap-4">
        <OrgMembership repo={repo} />
        <RepoOverview repo={repo} />
      </div>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-6">
      <OrgMembership repo={repo} />
      <Briefing repo={repo} persona={persona} note={briefing.note} module={firstParam(searchParams.module)} />
      <RepoOverview repo={repo} embedded />
      {/* Provenance of the briefing, kept out of the headline but one click away. */}
      <p className="text-xs text-faint">
        <NoteLink repo={repo} id={briefing.note.id} className="text-faint no-underline hover:text-primary hover:underline">
          Source note
        </NoteLink>
        {briefing.note.thinker ? <span className="font-mono"> · {briefing.note.thinker}</span> : null}
      </p>
    </div>
  );
}
