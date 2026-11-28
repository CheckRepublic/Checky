"use client";

import { PenLineIcon } from "lucide-react";

import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";

import { brandFocus, brandGhost, headerItem, headerItemLabel } from "./shell";

// Same author tokens as the thinker chips and the edge on model-written text, so the legend is a key to both.
const AUTHORS = [
  { id: "det", name: "Deterministic", line: "Computed from the code. Same input, same note.", mark: "border-l-[3px] border-det" },
  { id: "llm", name: "LLM", line: "Written by a language model. Read it as a draft.", mark: "border-l-[3px] border-llm-strong" },
  { id: "dm", name: "Decision model", line: "Judged by a decision model that answers fixed, typed questions.", mark: "border-l-[3px] border-dashed border-dm-border" },
] as const;

/** Key to the three author marks, on demand instead of a permanent sidebar legend. */
export function AuthorLegend() {
  return (
    <Popover>
      <PopoverTrigger aria-label="Who wrote this? Key to the author marks" title="Who wrote this?" className={cn(headerItem, brandGhost, brandFocus)}>
        <PenLineIcon aria-hidden="true" />
        <span className={headerItemLabel}>Authors</span>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 gap-3 p-4">
        <p className="text-[15px] font-semibold">Who wrote a note</p>
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {AUTHORS.map((author) => (
            <li key={author.id} className="flex gap-3">
              <span aria-hidden="true" className={cn("my-0.5 shrink-0 self-stretch", author.mark)} />
              <span className="flex flex-col gap-0.5">
                <span className="font-medium">{author.name}</span>
                <span className="text-[13px] leading-snug text-muted-foreground">{author.line}</span>
              </span>
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
