import { AppLink } from "@/components/AppLink";
import { Fold } from "@/components/Fold";
import { NoteLink } from "@/components/NoteLink";
import { Panel } from "@/components/Panel";
import { Button } from "@/components/ui/button";
import { pullRequestUrl } from "@/lib/drift";
import { formatInt } from "@/lib/format";
import { num, rec, str } from "@/lib/payload";
import { formatMinutes } from "@/lib/review";
import type { Note } from "@/lib/types";

const plural = (count: number, one: string, many: string) => `${formatInt(count)} ${count === 1 ? one : many}`;

/** Pull requests shown open; the rest of the detector's list is folded. */
const OPEN = 5;

/**
 * The change.review notes a finding cites, in the order the detector weighed them, and anything else after them.
 * detector.review lists its pull requests in `details.pull_requests`, the largest by lines added to the module first.
 */
export function reviewEvidence(evidence: readonly Note[], order: unknown, module: string | undefined): Note[] {
  const position = new Map((Array.isArray(order) ? order : []).map((value, index) => [Number(value), index]));
  const at = (note: Note) => position.get(num(note.payload.pr_number) ?? -1) ?? Number.MAX_SAFE_INTEGER;
  const added = (note: Note) => (module ? (num(rec(note.payload.module_added)[module]) ?? 0) : 0);
  return [...evidence].sort((a, b) => at(a) - at(b) || added(b) - added(a) || (num(a.payload.pr_number) ?? 0) - (num(b.payload.pr_number) ?? 0));
}

interface PullRequestsProps {
  repo: string;
  github: string | undefined;
  /** change.review notes, already in order. */
  reviews: readonly Note[];
  /** How many pull requests the finding counts in all, when it says so. */
  total: number | null;
  /** The module the lines were added to, for the order and the line counts. */
  module?: string;
  /** The review trend of the before/after page, when the export has one. */
  trendHref: string | null;
}

/** The pull requests behind a finding, each with how it was reviewed and a way to GitHub, in the idiom of the drift page. */
export function PullRequests({ repo, github, reviews, total, module, trendHref }: PullRequestsProps) {
  const shown = reviews.length;
  const all = total !== null && total >= shown ? total : shown;
  const order = module ? `the largest by lines added to ${module}` : "the largest first";
  // In the body, not as the panel description: a description is cut to one line, and this one must be read whole.
  const coverage = all > shown ? `${formatInt(shown)} of ${formatInt(all)} shown, ${order}.` : `${all === 1 ? "The one pull request" : `All ${formatInt(all)}`}, ${order}.`;
  const list = (part: readonly Note[]) => <List repo={repo} github={github} module={module} reviews={part} />;
  return (
    <Panel
      id="pull-requests"
      title="Pull requests behind it"
      info="From the change.review notes the detector cites. Approvals and review comments count people, not bots; changed lines are what GitHub reports for the whole pull request, tests included."
      actions={
        trendHref ? (
          <Button asChild variant="outline" size="sm">
            <AppLink href={trendHref}>Review per quarter</AppLink>
          </Button>
        ) : undefined
      }
    >
      <p className="text-[13px] text-muted-foreground">{coverage}</p>
      {list(reviews.slice(0, OPEN))}
      {reviews.length > OPEN ? <Fold summary={`Show ${plural(reviews.length - OPEN, "more pull request", "more pull requests")}`}>{list(reviews.slice(OPEN))}</Fold> : null}
    </Panel>
  );
}

function List({ repo, github, module, reviews }: { repo: string; github: string | undefined; module?: string; reviews: readonly Note[] }) {
  return (
    <ol className="m-0 flex list-none flex-col p-0">
      {reviews.map((note) => {
        const p = note.payload;
        const number = num(p.pr_number);
        const url = pullRequestUrl(github, note);
        const approvals = num(p.approvals);
        const comments = num(p.review_comments);
        const lines = num(p.changed_lines);
        const added = module ? num(rec(p.module_added)[module]) : null;
        const minutes = num(p.minutes_to_merge);
        const facts = [
          approvals !== null ? plural(approvals, "approval", "approvals") : null,
          comments !== null ? plural(comments, "review comment", "review comments") : null,
          lines !== null ? plural(lines, "changed line", "changed lines") : null,
          added !== null && module ? `${formatInt(added)} added to ${module}` : null,
          p.self_merge === true ? "merged by the author" : str(p.merged_by) ? "merged by someone else" : null,
          minutes !== null ? `merged ${formatMinutes(minutes)} after opening` : "time to merge not known",
        ].filter((fact): fact is string => fact !== null);
        return (
          <li key={note.id} className="flex min-w-0 flex-col gap-0.5 border-b py-2 last:border-b-0">
            <span className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5 text-[13px]">
              <NoteLink repo={repo} id={note.id} className="font-mono whitespace-nowrap" title="Open the review note with its trace">
                {number !== null ? `PR #${number}` : note.summary}
              </NoteLink>
              {str(p.title) ? <span className="min-w-0 [overflow-wrap:anywhere]">{str(p.title)}</span> : null}
              {url ? (
                <a href={url} target="_blank" rel="noreferrer" className="whitespace-nowrap">
                  on GitHub
                </a>
              ) : null}
            </span>
            {/* Each fact stays on one line, so "34 min" never splits from what it measures. */}
            <span className="flex flex-wrap gap-x-1.5 text-xs text-muted-foreground tabular-nums">
              {facts.map((fact, index) => (
                <span key={fact} className="whitespace-nowrap">
                  {fact}
                  {index < facts.length - 1 ? " ·" : ""}
                </span>
              ))}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
