import { AppLink } from "@/components/AppLink";
import { EmptyState } from "@/components/EmptyState";
import { LevelChip } from "@/components/LevelChip";
import { Mascot } from "@/components/Mascot";
import { MascotCallout } from "@/components/MascotCallout";
import { PageHeader } from "@/components/PageHeader";
import { getBriefing } from "@/components/views/Briefing";
import { getLevelCounts, getManifest, listRepos, resultsDir } from "@/lib/board";
import { formatCost, formatDate, formatInt, headSnapshot, shortCommit, totalNotes } from "@/lib/format";
import { findingHref } from "@/lib/links";
import { MASCOT_MOODS, type MascotMood } from "@/lib/mascot";
import { parsePersona, type Persona } from "@/lib/persona";
import type { RepoRef } from "@/lib/types";

import styles from "./page.module.css";

async function RepoCard({ repo, persona }: { repo: RepoRef; persona: Persona }) {
  const manifest = await getManifest(repo.name);
  const snapshot = headSnapshot(manifest);
  const levels = manifest ? await getLevelCounts(repo.name) : null;
  // The first finding of the briefing for this persona, so the overview already says what to fix first.
  const briefing = manifest ? await getBriefing(repo.name, persona) : null;
  const payload = briefing?.note.payload ?? {};
  const fixFirst = Array.isArray(payload.fix_first) ? (payload.fix_first[0] as Record<string, unknown> | undefined) : undefined;
  const firstId = typeof fixFirst?.ranked === "string" ? fixFirst.ranked : typeof fixFirst?.finding === "string" ? fixFirst.finding : "";
  const firstTitle = typeof fixFirst?.title === "string" ? fixFirst.title : "";
  const mood: MascotMood = (MASCOT_MOODS as readonly string[]).includes(String(payload.mood)) ? (payload.mood as MascotMood) : "calm";

  return (
    <article className={styles.card}>
      <header className={styles.cardHead}>
        <h2 className={styles.name}>
          <AppLink href={`/${repo.name}`}>{manifest?.display_name ?? repo.display_name}</AppLink>
        </h2>
        <span className={styles.github}>{manifest?.github ?? repo.github}</span>
      </header>

      {manifest && levels ? (
        <>
          <dl className={styles.facts}>
            <div>
              <dt>Notes</dt>
              <dd>{formatInt(totalNotes(manifest))}</dd>
            </div>
            <div>
              <dt>Findings</dt>
              <dd>{formatInt(manifest.kinds["finding.ranked"] ?? 0)}</dd>
            </div>
            <div>
              <dt>Runs</dt>
              <dd>{formatInt(manifest.runs.length)}</dd>
            </div>
            <div>
              <dt>Model cost</dt>
              <dd>{formatCost(manifest.usage.cost_usd)}</dd>
            </div>
          </dl>
          {briefing ? (
            <div className={styles.first}>
              <Mascot mood={mood} size={38} still />
              <p>
                <span className={styles.firstLabel}>{firstId && firstTitle ? (persona === "newcomer" ? "Know first" : "Fix first") : "Briefing"}</span>
                {firstId && firstTitle ? (
                  <AppLink href={findingHref(repo.name, firstId)}>{firstTitle}</AppLink>
                ) : (
                  <span className="muted">The briefing names no finding to fix first.</span>
                )}
              </p>
            </div>
          ) : null}
          <ul className={styles.levels} aria-label="Notes per level">
            {levels.map((row) => (
              <li key={row.level}>
                <LevelChip level={row.level} />
                <span className="num">{formatInt(row.total)}</span>
              </li>
            ))}
          </ul>
          <footer className={styles.cardFoot}>
            {snapshot ? (
              <span>
                {snapshot.label} {shortCommit(snapshot.commit)} of {formatDate(snapshot.date)}
              </span>
            ) : (
              <span>no snapshot</span>
            )}
            <AppLink href={`/${repo.name}`}>Open</AppLink>
          </footer>
        </>
      ) : (
        <p className={styles.pending}>
          No data yet. Run <code>checky run</code> for this repository.
        </p>
      )}
    </article>
  );
}

export default async function HomePage(props: PageProps<"/">) {
  const [repos, search] = await Promise.all([listRepos(), props.searchParams]);
  const persona = parsePersona(search.persona);

  if (repos.length === 0) {
    return (
      <div className="stack">
        <PageHeader title="Repositories" />
        <EmptyState title="No export found" command="checky run">
          <p>
            The dashboard reads <code>index.json</code> from <code>{resultsDir()}</code> and found no repository there. Run the
            analysis, or set <code>CHECKY_RESULTS_DIR</code> to the folder with the export.
          </p>
        </EmptyState>
      </div>
    );
  }

  return (
    <div className="stack">
      <PageHeader title="Repositories" meta={<span>{repos.length} on the board</span>} />
      <MascotCallout
        mood="calm"
        text={`Each card says what to ${persona === "newcomer" ? "know" : "fix"} first. Open a finding and follow it down to the lines of code.`}
      />
      <div className={styles.cards}>
        {repos.map((repo) => (
          <RepoCard key={repo.name} repo={repo} persona={persona} />
        ))}
      </div>
    </div>
  );
}
