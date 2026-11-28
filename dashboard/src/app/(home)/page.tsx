import { AppLink } from "@/components/AppLink";
import { EmptyState } from "@/components/EmptyState";
import { LevelChip } from "@/components/LevelChip";
import { MascotCallout } from "@/components/MascotCallout";
import { PageHeader } from "@/components/PageHeader";
import { getLevelCounts, getManifest, listRepos, resultsDir } from "@/lib/board";
import { formatCost, formatDate, formatInt, headSnapshot, shortCommit, totalNotes } from "@/lib/format";
import type { RepoRef } from "@/lib/types";

import styles from "./page.module.css";

async function RepoCard({ repo }: { repo: RepoRef }) {
  const manifest = await getManifest(repo.name);
  const snapshot = headSnapshot(manifest);
  const levels = manifest ? await getLevelCounts(repo.name) : null;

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

export default async function HomePage() {
  const repos = await listRepos();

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
        text="Open a repository, pick a note and follow its trace down to the code."
      />
      <div className={styles.cards}>
        {repos.map((repo) => (
          <RepoCard key={repo.name} repo={repo} />
        ))}
      </div>
    </div>
  );
}
