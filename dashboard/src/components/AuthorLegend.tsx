"use client";

import { PenLineIcon } from "lucide-react";

import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";

import { Mascot } from "./Mascot";
import { brandFocus, brandGhost, headerItem, headerItemLabel } from "./shell";

// Same author tokens as the thinker chips and the edge on model-written text, so the legend is a key to both.
const AUTHORS = [
  { id: "det", name: "Measured", line: "Computed from the code. Same input, same note.", mark: "border-l-[3px] border-det", checky: false },
  { id: "llm", name: "Checky", line: "A model writes what Checky says, from measured facts. Read it as a draft.", mark: "border-l-[3px] border-llm-strong", checky: true },
  {
    id: "dm",
    name: "Checky's verdict",
    line: "A decision model answers fixed, typed questions. Checky gives its answer as his verdict.",
    mark: "border-l-[3px] border-dashed border-dm-border",
    checky: true,
  },
] as const;

/** Key to the three author marks, on demand instead of a permanent sidebar legend. Checky speaks what a model wrote. */
export function AuthorLegend() {
  return (
    <Popover>
      <PopoverTrigger aria-label="Authors: key to the author marks" title="Key to the author marks" className={cn(headerItem, brandGhost, brandFocus)}>
        <PenLineIcon aria-hidden="true" />
        <span className={headerItemLabel}>Authors</span>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 gap-3 p-4">
        <p className="text-[15px] font-semibold">Author marks</p>
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {AUTHORS.map((author) => (
            <li key={author.id} className="flex gap-3">
              <span aria-hidden="true" className={cn("my-0.5 shrink-0 self-stretch", author.mark)} />
              <span className="flex flex-col gap-0.5">
                <span className="inline-flex items-center gap-1.5 font-medium">
                  {author.checky ? <Mascot still size={18} /> : null}
                  {author.name}
                </span>
                <span className="text-[13px] leading-snug text-muted-foreground">{author.line}</span>
              </span>
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
