import type { ReactNode } from "react";

import { MODEL_FRAME, ModelTag } from "@/components/ModelText";
import { cardTitle } from "@/components/type";
import { cn } from "@/lib/utils";

interface ModelBlockProps {
  /** Who wrote the text: Checky from a model (amber), or Checky's verdict from the decision model (teal, dashed). */
  source: "llm" | "dm";
  /** What the text is, for example "Interpretation". */
  label: string;
  /** Name of the model, from the payload of the note. */
  model?: string | null;
  /** Chips at the right end of the header, for example the verdict. */
  aside?: ReactNode;
  children: ReactNode;
}

/** Frame for everything a model wrote, with Checky's mark, so it is never mistaken for a measurement. */
export function ModelBlock({ source, label, model, aside, children }: ModelBlockProps) {
  const type = source === "llm" ? "llm" : "decision_model";
  return (
    <div className={cn("flex min-w-0 flex-col gap-2.5 rounded-r-lg px-4 py-3", MODEL_FRAME[type])}>
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
        <span className={cardTitle}>{label}</span>
        <ModelTag type={type} model={model ?? undefined} />
        {aside ? <span className="ml-auto inline-flex flex-wrap items-center gap-2">{aside}</span> : null}
      </div>
      <div className="flex min-w-0 flex-col gap-2.5 text-foreground">{children}</div>
    </div>
  );
}
