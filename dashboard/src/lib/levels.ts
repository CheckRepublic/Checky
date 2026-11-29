import type { Level, RelationType, ThinkerType } from "./types";

export const LEVELS: readonly Level[] = [4, 3, 2, 1, 0];

export const LEVEL_NAME: Record<Level, string> = {
  0: "Observation",
  1: "Model",
  2: "Signal",
  3: "Insight",
  4: "Topic",
};

export const LEVEL_HINT: Record<Level, string> = {
  0: "What a source reports, unchanged. Only these notes point out of the board.",
  1: "Structure computed from observations.",
  2: "A place that stands out, with a measured value and a rank.",
  3: "A judged statement about the code.",
  4: "Several insights under one heading.",
};

export const THINKER_TYPE_LABEL: Record<ThinkerType, string> = {
  deterministic: "deterministic",
  decision_model: "decision model",
  llm: "model",
  feeder: "feeder",
};

export const RELATION_LABEL: Record<RelationType, { out: string; in: string }> = {
  derived_from: { out: "derived from", in: "source of" },
  evidence: { out: "evidence", in: "evidence for" },
  supersedes: { out: "supersedes", in: "superseded by" },
  patches: { out: "patches", in: "patched by" },
  violates: { out: "violates", in: "violated by" },
  relates_to: { out: "relates to", in: "related from" },
  answers: { out: "answers", in: "answered by" },
};
