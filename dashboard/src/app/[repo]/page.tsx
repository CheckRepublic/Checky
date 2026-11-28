import type { Metadata } from "next";

import { RepoOverview } from "@/components/RepoOverview";
import { Briefing, getBriefing } from "@/components/views/Briefing";
import { getManifest } from "@/lib/board";
import { parsePersona } from "@/lib/persona";
import { firstParam } from "@/lib/snapshots";

import styles from "./page.module.css";

export async function generateMetadata(props: PageProps<"/[repo]">): Promise<Metadata> {
  const { repo } = await props.params;
  return { title: (await getManifest(repo))?.display_name ?? repo };
}

export default async function RepoPage(props: PageProps<"/[repo]">) {
  const [{ repo }, searchParams] = await Promise.all([props.params, props.searchParams]);
  const persona = parsePersona(searchParams.persona);
  const briefing = await getBriefing(repo, persona);

  // Without a briefing for this persona the page shows the facts of the export.
  if (!briefing) return <RepoOverview repo={repo} persona={persona} />;

  return (
    <div className="stack">
      <Briefing repo={repo} persona={persona} note={briefing.note} module={firstParam(searchParams.module)} />
      <section className={styles.board} aria-label="Board">
        <h2 className={styles.boardTitle}>Board</h2>
        <RepoOverview repo={repo} persona={persona} embedded />
      </section>
    </div>
  );
}
