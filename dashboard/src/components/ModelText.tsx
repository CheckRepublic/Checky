import type { ReactNode } from "react";

import { THINKER_TYPE_LABEL } from "@/lib/levels";
import { cn } from "@/lib/utils";

import { Chip } from "./Chip";

export type ModelKind = "llm" | "decision_model";

interface ModelTextProps {
  /** Who wrote the text. Amber: LLM. Slate dashed: decision model. */
  type?: ModelKind;
  /** Name of the model, shown next to the mark. */
  model?: string;
  /** What kind of text this is, for example "reasoned guess". */
  note?: string;
  /** Lets the text use the full width, for content that brings its own columns. */
  wide?: boolean;
  children: ReactNode;
}

/** The frame of everything a model wrote, shared with ModelBlock so model text looks the same everywhere. */
export const MODEL_FRAME: Record<ModelKind, string> = {
  llm: "border-l-[3px] border-l-llm-strong bg-llm-bg/50",
  decision_model: "border-l-[3px] border-dashed border-l-dm-border bg-dm-bg/70",
};

/**
 * The edge alone, for a dense list where the tinted frame of every entry would drown the text. It runs
 * along what the model wrote, and the entry carries a ModelTag beside it (docs/adr/0109).
 */
export const MODEL_EDGE: Record<ModelKind, string> = {
  llm: "border-l-[3px] border-l-llm-strong pl-3",
  decision_model: "border-l-[3px] border-dashed border-l-dm-border pl-3",
};

/** The mark that names the author of model-written text. */
export function ModelTag({ type = "llm", model, note }: Omit<ModelTextProps, "children" | "wide">) {
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
      <Chip tone={type === "llm" ? "llm" : "dm"} title={`Written by a ${THINKER_TYPE_LABEL[type]} thinker, not measured`}>
        {THINKER_TYPE_LABEL[type]}
        {model ? <span className="font-mono font-normal opacity-80">{model}</span> : null}
      </Chip>
      {note ? <span className="text-xs text-muted-foreground">{note}</span> : null}
    </span>
  );
}

/** Text a model wrote. The tinted frame and the tag set it apart from measurements. */
export function ModelText({ type = "llm", model, note, wide = false, children }: ModelTextProps) {
  return (
    <div className={cn("flex min-w-0 flex-col items-start gap-2 rounded-r-lg px-3.5 py-2.5", MODEL_FRAME[type])}>
      <ModelTag type={type} model={model} note={note} />
      <div className={cn("flex min-w-0 flex-col gap-1.5 text-foreground [overflow-wrap:anywhere]", wide ? "self-stretch" : "max-w-[86ch]")}>{children}</div>
    </div>
  );
}
