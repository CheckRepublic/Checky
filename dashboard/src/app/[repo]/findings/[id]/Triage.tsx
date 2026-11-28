import { ExternalLink } from "lucide-react";
import { headers } from "next/headers";

import { Chip } from "@/components/Chip";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import type { Finding } from "@/lib/findings";
import { findingHref } from "@/lib/links";
import { getDismissals, getOpenIssues, newIssueUrl, triageKey } from "@/lib/triage";
import { currentViewer } from "@/lib/viewer";

import { dismissFinding, restoreFinding } from "./actions";

const DATE = new Intl.DateTimeFormat("en", { dateStyle: "medium" });

/**
 * The two ways out of a finding: an issue a developer works on, or dismissed.
 * Open issues that name the finding are linked for every viewer; creating and dismissing need an admin login.
 */
export async function Triage({ repo, finding, github }: { repo: string; finding: Finding; github: string | undefined }) {
  const key = triageKey(finding);
  const [viewer, issues, head] = await Promise.all([currentViewer(), getOpenIssues(github), headers()]);
  const dismissal = getDismissals(repo)[key];
  const open = issues.byKey.get(key) ?? [];
  const admin = viewer?.role === "admin";

  const issueLinks = open.map((issue) => (
    <Button key={issue.number} asChild variant="outline" size="sm">
      <a href={issue.url} target="_blank" rel="noreferrer" title={issue.title}>
        Issue #{issue.number}
        <ExternalLink />
      </a>
    </Button>
  ));

  if (dismissal) {
    return (
      <div className="flex max-w-60 flex-col items-stretch gap-2">
        {issueLinks}
        <Chip tone="neutral" title={dismissal.reason || undefined}>
          dismissed {DATE.format(new Date(dismissal.at))}
          {dismissal.reason ? `: ${dismissal.reason}` : ""}
        </Chip>
        {admin ? (
          <form action={restoreFinding.bind(null, repo, finding.id)}>
            <Button type="submit" variant="ghost" size="sm" className="w-full">
              Restore
            </Button>
          </form>
        ) : null}
      </div>
    );
  }

  const host = head.get("x-forwarded-host") ?? head.get("host") ?? "localhost:3000";
  const proto = head.get("x-forwarded-proto") ?? "http";
  const findingUrl = `${proto}://${host}${findingHref(repo, finding.id)}`;

  return (
    <div className="flex max-w-60 flex-col items-stretch gap-2">
      {issueLinks}
      {admin && github && open.length === 0 ? (
        <Button asChild size="sm">
          <a href={newIssueUrl(github, finding, findingUrl)} target="_blank" rel="noreferrer" title="Opens GitHub's issue form, filled with this finding">
            Create issue
            <ExternalLink />
          </a>
        </Button>
      ) : null}
      {admin ? (
        <Popover>
          <PopoverTrigger asChild>
            <Button variant="outline" size="sm">
              Dismiss
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="w-80">
            <form action={dismissFinding.bind(null, repo, finding.id)} className="flex flex-col gap-2">
              <label htmlFor="dismiss-reason" className="text-sm font-medium">
                Why is this finding not worth an issue?
              </label>
              <Input id="dismiss-reason" name="reason" maxLength={500} placeholder="Optional, for example: known, accepted" />
              <Button type="submit" size="sm" className="self-end">
                Dismiss finding
              </Button>
            </form>
          </PopoverContent>
        </Popover>
      ) : null}
      {issues.error && admin ? (
        <span className="text-xs text-faint" title={issues.error}>
          open issues not loaded
        </span>
      ) : null}
    </div>
  );
}
