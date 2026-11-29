import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

import { Chip } from "./Chip";
import { Mascot } from "./Mascot";

export type ModelKind = "llm" | "decision_model";

interface ModelTextProps {
  /** Who wrote the text. Amber: Checky, a model wrote it. Teal dashed: Checky's verdict, from the decision model. */
  type?: ModelKind;
  /** Name of the model, added to the tooltip of the mark. */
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

/** What the mark says on pointing at it. A model wrote what Checky says, from measured facts. */
export const MODEL_SAYS: Record<ModelKind, string> = {
  llm: "Checky wrote this with a model, from measured facts",
  decision_model: "Checky's verdict, from the decision model",
};

/** The tooltip of a mark: its sentence, with the model name when it is known. */
export function modelTitle(type: ModelKind = "llm", model?: string, title?: string): string {
  const line = title ?? MODEL_SAYS[type];
  return model ? `${line}. Model: ${model}` : line;
}

interface ModelTagProps {
  type?: ModelKind;
  model?: string;
  note?: string;
  /** Replaces the tooltip sentence, for a mark that has to say more, for example that the numbers are measured. */
  title?: string;
  className?: string;
}

/**
 * The mark of model-written text: Checky's small face and his name. Checky says what a model wrote from
 * measured facts, so the mark names him, and the tooltip says how he knows it (docs/adr/0109).
 */
export function ModelTag({ type = "llm", model, note, title, className }: ModelTagProps) {
  const line = modelTitle(type, model, title);
  return (
    <span className={cn("inline-flex flex-wrap items-center gap-x-2 gap-y-1", className)}>
      <Chip tone={type === "llm" ? "llm" : "dm"} title={line} className="gap-1 pl-0.5">
        <Mascot still size={18} />
        <span aria-hidden="true">Checky</span>
        <span className="sr-only">{line}</span>
      </Chip>
      {note ? <span className="text-xs text-muted-foreground">{note}</span> : null}
    </span>
  );
}

/** Text a model wrote. The tinted frame and Checky's mark set it apart from measurements. */
export function ModelText({ type = "llm", model, note, wide = false, children }: ModelTextProps) {
  return (
    <div className={cn("flex min-w-0 flex-col items-start gap-2 rounded-r-lg px-3.5 py-2.5", MODEL_FRAME[type])}>
      <ModelTag type={type} model={model} note={note} />
      <div className={cn("flex min-w-0 flex-col gap-1.5 text-foreground [overflow-wrap:anywhere]", wide ? "self-stretch" : "max-w-[86ch]")}>{children}</div>
    </div>
  );
}
