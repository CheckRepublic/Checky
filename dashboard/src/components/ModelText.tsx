import type { ReactNode } from "react";

import { THINKER_TYPE_LABEL } from "@/lib/levels";

import { Chip } from "./Chip";
import styles from "./ModelText.module.css";

export type ModelKind = "llm" | "decision_model";

interface ModelTextProps {
  /** Who wrote the text. Amber: LLM. Grey dashed: decision model. */
  type?: ModelKind;
  /** Name of the model, shown next to the mark. */
  model?: string;
  /** What kind of text this is, for example "reasoned guess". */
  note?: string;
  /** Lets the text use the full width, for content that brings its own columns. */
  wide?: boolean;
  children: ReactNode;
}

/** The mark that names the author of model-written text. */
export function ModelTag({ type = "llm", model, note }: Omit<ModelTextProps, "children" | "wide">) {
  return (
    <span className={styles.tag}>
      <Chip tone={type === "llm" ? "llm" : "dm"} title={`Written by a ${THINKER_TYPE_LABEL[type]} thinker, not measured`}>
        {THINKER_TYPE_LABEL[type]}
        {model ? ` ${model}` : ""}
      </Chip>
      {note ? <span className={styles.note}>{note}</span> : null}
    </span>
  );
}

/** Text a model wrote. The coloured edge and the tag set it apart from measurements. */
export function ModelText({ type = "llm", model, note, wide = false, children }: ModelTextProps) {
  return (
    <div className={`${styles.text} ${styles[type]}`}>
      <ModelTag type={type} model={model} note={note} />
      <div className={`${styles.body} ${wide ? styles.wide : ""}`}>{children}</div>
    </div>
  );
}
