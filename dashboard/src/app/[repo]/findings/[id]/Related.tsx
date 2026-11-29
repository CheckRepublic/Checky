import { Chip } from "@/components/Chip";
import { NoteLink } from "@/components/NoteLink";
import { surface, surfacePad } from "@/components/surface";
import { cardTitle } from "@/components/type";
import { capitalize } from "@/lib/detectors";
import { cn } from "@/lib/utils";

import type { RelatedNote } from "./evidence";
import { joinWords, kindName } from "./words";

/** The related notes as plain links, each with one line on how it is tied to the finding. */
export function Related({ repo, items }: { repo: string; items: readonly RelatedNote[] }) {
  return (
    <section id="related" aria-labelledby="related-heading" className={cn(surface, surfacePad, "flex scroll-mt-24 flex-col gap-3")}>
      <h2 id="related-heading" className={cardTitle}>
        Related
      </h2>
      <ul className="m-0 flex list-none flex-col gap-3.5 p-0">
        {items.map((item) => (
          <li key={item.note.id} className="flex min-w-0 flex-col gap-0.5">
            <NoteLink repo={repo} id={item.note.id} className="text-sm leading-snug [overflow-wrap:anywhere]">
              {item.note.summary || capitalize(kindName(item.note.kind))}
            </NoteLink>
            <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted-foreground">
              {item.broken ? <Chip tone="danger">Broken</Chip> : null}
              <span>
                {capitalize(kindName(item.note.kind))}, {joinWords(item.ties)}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
