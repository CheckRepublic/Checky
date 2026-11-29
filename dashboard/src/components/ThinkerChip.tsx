import { THINKER_TYPE_LABEL } from "@/lib/levels";
import type { ThinkerType } from "@/lib/types";

import { Chip, type ChipTone } from "./Chip";

const TONE: Record<ThinkerType, ChipTone> = {
  deterministic: "det",
  llm: "llm",
  decision_model: "dm",
  feeder: "neutral",
};

interface ThinkerChipProps {
  thinker: string;
  /** Type from the runs of the manifest. Unknown thinkers are drawn neutral. */
  type?: ThinkerType;
  className?: string;
  /** Replaces the tooltip that names the type. */
  title?: string;
}

/** Who wrote a note. Grey: deterministic. Amber: a model, which Checky speaks for. Teal dashed: decision model. */
export function ThinkerChip({ thinker, type, className, title }: ThinkerChipProps) {
  return (
    <Chip tone={type ? TONE[type] : "neutral"} mono className={className} title={title === "" ? undefined : (title ?? (type ? `Thinker type: ${THINKER_TYPE_LABEL[type]}` : "Thinker"))}>
      {thinker}
    </Chip>
  );
}

/** The thinker type without a name, for tables and legends. */
export function ThinkerTypeChip({ type, className }: { type: ThinkerType; className?: string }) {
  return (
    <Chip tone={TONE[type]} className={className}>
      {THINKER_TYPE_LABEL[type]}
    </Chip>
  );
}
