import { Fold } from "@/components/Fold";
import { getNotes } from "@/lib/board";
import type { PairInfo } from "@/lib/drift";
import { causeLines, causeName, causeUrl, coverageSentence, parseDriftCause, pickCauseNote, type CauseEntry, type DriftCauses } from "@/lib/driftCause";

import { dayDate } from "./shared";

/** The changes behind the differences of the pair, or null for an older export or a period added up from steps. */
export async function loadCauses(repo: string, pair: PairInfo): Promise<DriftCauses | null> {
  const note = pickCauseNote(await getNotes(repo, "drift.cause"), pair);
  return note ? parseDriftCause(note.payload) : null;
}

function Cause({ entry, github }: { entry: CauseEntry; github?: string }) {
  const url = causeUrl(github, entry);
  const name = causeName(entry);
  return (
    <>
      {url ? (
        <a href={url} target="_blank" rel="noreferrer" className="whitespace-nowrap" title={`${causeLines(entry)}. Open it on GitHub`}>
          {name}
        </a>
      ) : (
        <span className="whitespace-nowrap text-foreground" title={causeLines(entry)}>
          {name}
        </span>
      )}{" "}
      {entry.title ? <span className="[overflow-wrap:anywhere]">{entry.title}</span> : null}
    </>
  );
}

/** The quiet line of a row: "Introduced by #14808 <title>", the other changes in a fold. Nothing without a cause. */
export function IntroducedBy({ entries, github }: { entries?: readonly CauseEntry[]; github?: string }) {
  const [first, ...rest] = entries ?? [];
  if (!first) return null;
  return (
    <span className="flex min-w-0 flex-col gap-0.5 text-xs text-muted-foreground">
      <span className="line-clamp-2">
        Introduced by <Cause entry={first} github={github} />
      </span>
      {rest.length > 0 ? (
        <Fold tone="quiet" summary={`and ${rest.length} more`} contentClassName="mt-1 gap-0.5">
          <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
            {rest.map((entry) => (
              <li key={entry.change} className="line-clamp-2">
                <Cause entry={entry} github={github} />
              </li>
            ))}
          </ul>
        </Fold>
      ) : null}
    </span>
  );
}

/** Every change behind one difference, for the details of a shift, with the lines and the merge date. */
export function CauseList({ entries, github }: { entries: readonly CauseEntry[]; github?: string }) {
  return (
    <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-xs" aria-label="Changes that last touched the import lines of this difference after the earlier snapshot">
      {entries.map((entry) => {
        const date = dayDate(entry.mergedAt);
        return (
          <li key={entry.change} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-muted-foreground">
            <span>
              <Cause entry={entry} github={github} />
            </span>
            <span className="text-faint tabular-nums">
              {entry.lines} {entry.lines === 1 ? "line" : "lines"}
              {date ? `, merged ${date}` : ""}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/** Once per group: how many of its differences name the change that introduced them. */
export function CauseCoverage({ causes, items }: { causes?: DriftCauses | null; items: Parameters<typeof coverageSentence>[1] }) {
  const sentence = coverageSentence(causes ?? null, items);
  if (!sentence) return null;
  return (
    <p className="px-5 pb-2 text-xs text-muted-foreground" title={causes?.method || undefined}>
      {sentence} Measured with git blame on their import lines.
    </p>
  );
}
