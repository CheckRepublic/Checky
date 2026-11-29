import { AppLink } from "@/components/AppLink";
import { ModelTag } from "@/components/ModelText";
import { NoteLink } from "@/components/NoteLink";
import { LabelChip, RESULT_LINK } from "@/components/ResultCard";
import { Badge } from "@/components/ui/badge";
import { findingsHref } from "@/lib/links";
import { withParams } from "@/lib/snapshots";
import { unitFor, type Candidate, type FactEntry, type RowTag, type Tile } from "@/lib/today";
import { cn } from "@/lib/utils";

import { formatCount, signature, tileAnchor, typeName, usualText } from "./words";

const TAG_VARIANT: Record<RowTag, "success" | "neutral" | "warning"> = { better: "success", same: "neutral", watch: "warning" };

/** The best page there is for one type of news. null: no page shows more than the tile. */
function detailsHref(repo: string, type: string, lead: Candidate | undefined, pair: string | undefined): string | null {
  switch (type) {
    case "rule-break":
      return findingsHref(repo, { detector: "rule_violation" });
    case "structure":
    case "endpoints":
      return withParams(`/${repo}/drift`, { pair });
    case "decision":
      return `/${repo}/adrs`;
    case "findings":
      return findingsHref(repo);
    default:
      // A pull request or an issue: its page on GitHub.
      return lead?.entries.find((entry) => entry.url)?.url ?? null;
  }
}

interface NewsTileProps {
  repo: string;
  tile: Tile;
  /** The candidate of the facts the tile leads with: its number and its usual value are measured. */
  lead: Candidate | undefined;
  /** Place on the page, 0 first. The tiles fade in in this order. */
  index: number;
  /** Label of the pair of the comparison, for the link to the drift page. */
  pair: string | undefined;
  /** The notes the export holds, by id. A row links to its note only when the note can be opened. */
  known: { has(id: string): boolean };
  /** With a module chosen on the Engineer page: the entries of the tile's candidates that name the module. */
  inModule?: { module: string; entries: readonly FactEntry[] };
  className?: string;
}

/**
 * One piece of news in the anatomy every tile has: type, title, the measured number with its usual value,
 * the rows, one link, and why it is here. The top right corner stays free of links: Checky can stand there.
 */
export function NewsTile({ repo, tile, lead, index, pair, known, inModule, className }: NewsTileProps) {
  const details = detailsHref(repo, tile.type, lead, pair);
  const usual = usualText(lead?.usual ?? null);
  return (
    <article
      id={tileAnchor(tile.type)}
      data-checky-target={tile.type}
      data-briefing-sig={signature([tile, lead?.value, lead?.of])}
      className={cn("briefing-in relative flex min-w-0 scroll-mt-4 flex-col rounded-lg bg-card px-5 py-4 shadow-card", className)}
      style={{ animationDelay: `${120 + index * 90}ms` }}
    >
      <header className="flex min-h-[54px] flex-col items-start gap-1.5 pr-[70px]">
        <LabelChip>{typeName(tile.type)}</LabelChip>
        <h2 className="text-[17px] leading-snug font-semibold [overflow-wrap:anywhere]">{tile.title}</h2>
      </header>

      {lead && lead.value !== null ? (
        <p className="mt-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <span className="text-[32px] leading-none font-semibold text-chart-1 tabular-nums">
            {formatCount(lead.value)}
            <span className="text-sm font-medium text-muted-foreground">
              {lead.of !== null ? ` of ${formatCount(lead.of)}` : ""}
              {lead.unit ? ` ${unitFor(lead.unit, lead.of ?? lead.value)}` : ""}
            </span>
          </span>
          {usual ? (
            <span className="text-[13px] text-muted-foreground" title={lead.usual?.basis || undefined}>
              {usual}
            </span>
          ) : null}
        </p>
      ) : null}

      {tile.rows.length > 0 ? (
        <ul className="mt-3 flex list-none flex-col divide-y divide-border p-0">
          {tile.rows.map((row, position) => (
            <li key={position} className="flex items-start justify-between gap-3 py-2.5 first:pt-0">
              {row.note && known.has(row.note) ? (
                <NoteLink repo={repo} id={row.note} className="min-w-0 text-foreground [overflow-wrap:anywhere] hover:text-primary">
                  {row.text}
                  {/* A no-break space keeps the mark of the link on the line of the last word. */}
                  <span className="text-primary" aria-hidden="true">
                    {" ›"}
                  </span>
                </NoteLink>
              ) : (
                <span className="min-w-0 [overflow-wrap:anywhere]">{row.text}</span>
              )}
              <Badge variant={TAG_VARIANT[row.tag]}>{row.tag}</Badge>
            </li>
          ))}
        </ul>
      ) : null}

      {/* The rows above are Checky's text for the repository, written by a model. These are the measured entries of the module. */}
      {inModule && inModule.entries.length > 0 ? (
        <div data-briefing-module={inModule.module} className="mt-3 flex min-w-0 flex-col gap-1.5 rounded-md bg-muted px-3 py-2.5">
          <h3 className="text-xs font-semibold text-muted-foreground">
            Measured in <span className="font-mono [overflow-wrap:anywhere]">{inModule.module}</span>
          </h3>
          <ul className="flex list-none flex-col gap-1.5 p-0 text-[13px]">
            {inModule.entries.map((entry) => (
              <li key={`${entry.ref}|${entry.title}`} className="min-w-0 [overflow-wrap:anywhere]">
                {entry.note && known.has(entry.note) ? (
                  <NoteLink repo={repo} id={entry.note} className="text-foreground hover:text-primary">
                    {entry.title}
                    <span className="text-primary" aria-hidden="true">
                      {" ›"}
                    </span>
                  </NoteLink>
                ) : (
                  entry.title
                )}
                {entry.detail ? <span className="text-muted-foreground"> {entry.detail}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <footer className="mt-auto flex flex-col gap-2.5 pt-3">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
          {details === null ? (
            <span />
          ) : details.startsWith("/") ? (
            <AppLink href={details} className={RESULT_LINK}>
              Details
            </AppLink>
          ) : (
            <a href={details} target="_blank" rel="noreferrer" className={RESULT_LINK}>
              Details
            </a>
          )}
          {tile.measured ? (
            <Badge variant="det" title="The program built this tile from the facts">
              measured
            </Badge>
          ) : (
            <ModelTag title="Checky chose and wrote this tile with a model. The numbers are measured" />
          )}
        </div>
        {tile.why ? (
          <p className="border-t border-dashed border-border pt-2.5 text-xs text-faint">
            <span className="font-semibold text-muted-foreground">Reason:</span> {tile.why}
          </p>
        ) : null}
      </footer>
    </article>
  );
}
