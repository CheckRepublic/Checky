import { getManifest, listRepos } from "@/lib/board";
import { formatDate, headSnapshot, shortCommit } from "@/lib/format";

import { AppLink } from "./AppLink";
import { Mascot } from "./Mascot";
import { PersonaSwitch } from "./PersonaSwitch";
import styles from "./TopBar.module.css";

/** Brand, repo switcher, snapshot label and persona switch. */
export async function TopBar({ repo }: { repo?: string }) {
  const [repos, manifest] = await Promise.all([listRepos(), repo ? getManifest(repo) : Promise.resolve(null)]);
  const snapshot = headSnapshot(manifest);

  return (
    <header className={styles.bar}>
      <AppLink href="/" className={styles.brand} title="All repositories">
        <Mascot size={30} still />
        <b>checky</b>
      </AppLink>

      {repos.length > 0 ? (
        <nav className={styles.repos} aria-label="Repository">
          {repos.map((entry) => (
            <AppLink
              key={entry.name}
              href={`/${entry.name}`}
              className={styles.repo}
              aria-current={entry.name === repo ? "page" : undefined}
              title={entry.github}
            >
              {entry.display_name}
            </AppLink>
          ))}
        </nav>
      ) : null}

      <div className={styles.right}>
        {snapshot ? (
          <span className={styles.snapshot} title={`Snapshot ${snapshot.label}, commit ${snapshot.commit}`}>
            <span className={styles.snapshotLabel}>{snapshot.label}</span>
            <span>{shortCommit(snapshot.commit)}</span>
            <span>{formatDate(snapshot.date)}</span>
          </span>
        ) : null}
        <PersonaSwitch />
      </div>
    </header>
  );
}
