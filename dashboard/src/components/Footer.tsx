import { formatDate, headSnapshot } from "@/lib/format";
import { getManifest, listRepos } from "@/lib/board";
import { navFor, orgNavFor } from "@/lib/nav";
import { getOrg } from "@/lib/org";

import { AppLink } from "./AppLink";
import { shellContainer } from "./shell";

const link = "text-foreground no-underline hover:underline";

/**
 * Closing band, the way check24.de ends its pages: link columns, then one
 * legal-style line behind a hairline. Inside a repo or an org the second column
 * lists its views, on the home routes it lists the repositories.
 */
export async function Footer({ repo, org }: { repo?: string; org?: string }) {
  const [repos, manifest, rollup] = await Promise.all([listRepos(), repo ? getManifest(repo) : Promise.resolve(null), org ? getOrg(org) : Promise.resolve(null)]);
  const links = repo ? navFor(repo, manifest?.kinds ?? {}) : org ? orgNavFor(org) : [];
  const snapshot = headSnapshot(manifest);
  const exported = formatDate(snapshot?.date ?? manifest?.generated_at ?? rollup?.generated_at);
  const inside = Boolean(repo || org);

  return (
    <footer className="mt-auto border-t border-border bg-surface-hover text-sm">
      <div className={shellContainer}>
        <div className="grid gap-8 py-8 sm:grid-cols-2">
          <section>
            <h2 className="mb-3 text-base font-bold">About Checky</h2>
            <p className="m-0 max-w-prose text-muted-foreground">
              {org
                ? "Checky reads each repository of a group on its own, ranks what to fix first in each, and finds where one uses another. Every statement leads back to the lines of code behind it."
                : "Checky reads a Git repository and ranks what to fix first. Every statement leads back to the lines of code behind it."}
            </p>
          </section>
          <nav aria-label={inside ? "Views" : "Repositories"}>
            <h2 className="mb-3 text-base font-bold">{inside ? "Views" : "Repositories"}</h2>
            <ul className="m-0 flex list-none flex-wrap gap-x-6 gap-y-2 p-0">
              {inside
                ? links.map((item) => (
                    <li key={item.id}>
                      <AppLink href={item.href} className={link}>
                        {item.label}
                      </AppLink>
                    </li>
                  ))
                : repos.map((entry) => (
                    <li key={entry.name}>
                      <AppLink href={`/${entry.name}`} className={link}>
                        {entry.display_name}
                      </AppLink>
                    </li>
                  ))}
            </ul>
          </nav>
        </div>
        <p className="m-0 border-t border-border py-4 text-xs text-muted-foreground">
          Built at hackaTUM 2026 for the CHECK24 challenge &quot;Visualise and judge a codebase&quot;
          {exported ? ` · ${rollup && !repo ? "Summary updated" : "Export of"} ${exported}` : ""}
        </p>
      </div>
    </footer>
  );
}
