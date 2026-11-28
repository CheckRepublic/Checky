import { authEnabled } from "@/lib/auth";
import { getManifest, listRepos } from "@/lib/board";
import { formatDate, headSnapshot, shortCommit } from "@/lib/format";
import { currentViewer } from "@/lib/viewer";

import { AppLink } from "./AppLink";
import { Mascot } from "./Mascot";
import { PersonaSwitch } from "./PersonaSwitch";
import styles from "./TopBar.module.css";

/** Brand, repo switcher, snapshot label, persona switch and, when login is on, the login with its logout button. */
export async function TopBar({ repo }: { repo?: string }) {
  const [repos, manifest, viewer] = await Promise.all([listRepos(), repo ? getManifest(repo) : Promise.resolve(null), currentViewer()]);
  const role = authEnabled() ? viewer?.role : undefined;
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
        {role ? (
          <form method="post" action="/logout" className={styles.session}>
            <span className={styles.sessionLabel}>Logged in</span>
            <span className={styles.role}>{role}</span>
            <button type="submit" className={styles.logout}>
              Log out
            </button>
          </form>
        ) : null}
      </div>
    </header>
  );
}
