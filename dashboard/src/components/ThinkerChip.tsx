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
}

/** Who wrote a note. Blue: deterministic. Amber: LLM. Grey dashed: decision model. */
export function ThinkerChip({ thinker, type }: ThinkerChipProps) {
  return (
    <Chip tone={type ? TONE[type] : "neutral"} title={type ? `Written by a ${THINKER_TYPE_LABEL[type]} thinker` : "Thinker"}>
      {thinker}
    </Chip>
  );
}

/** The thinker type without a name, for tables and legends. */
export function ThinkerTypeChip({ type }: { type: ThinkerType }) {
  return <Chip tone={TONE[type]}>{THINKER_TYPE_LABEL[type]}</Chip>;
}
