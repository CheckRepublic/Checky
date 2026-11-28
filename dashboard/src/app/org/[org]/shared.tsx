import { EmptyState } from "@/components/EmptyState";
import { PageGrid } from "@/components/PageGrid";
import { PageHeader } from "@/components/PageHeader";
import { listRepos } from "@/lib/board";
import { listOrgs } from "@/lib/org";
import type { OrgRef } from "@/lib/types";

/** The org of the address as index.json lists it. The layout already sent unknown orgs to the not-found page. */
export async function orgRef(org: string): Promise<OrgRef | undefined> {
  return (await listOrgs()).find((entry) => entry.name === org);
}

/** Names of the repos with a page of their own: a member without one is shown, but not linked. */
export async function linkedRepos(): Promise<Set<string>> {
  return new Set((await listRepos()).map((repo) => repo.name));
}

/** "acme-corp" as a link to the GitHub owner, or nothing. */
export function GithubOwner({ github }: { github: string | null | undefined }) {
  if (!github) return null;
  const owner = github.replace(/^https?:\/\/(www\.)?github\.com\//, "");
  return (
    <a href={`https://github.com/${owner}`} target="_blank" rel="noreferrer" className="font-mono text-primary hover:underline">
      github.com/{owner}
    </a>
  );
}

/** Shown on every org page while index.json names the org but its summary file is missing. */
export function NoRollup({ title, org, name }: { title: string; org: string; name: string }) {
  return (
    <PageGrid>
      <PageHeader title={title} description={name} />
      <EmptyState title="No summary for this organisation yet" command={`checky org export ${org}`}>
        <p>
          The export lists the organisation, but <code>_orgs/{org}.json</code> is missing. It is written after its repositories were analysed.
        </p>
      </EmptyState>
    </PageGrid>
  );
}
