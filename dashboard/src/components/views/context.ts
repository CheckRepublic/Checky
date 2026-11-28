import type { ReactNode } from "react";

import type { DecisionBounds } from "@/lib/decisions";
import type { Dict } from "@/lib/payload";
import type { Persona } from "@/lib/persona";
import type { Note, ThinkerType } from "@/lib/types";

/** What every block of a view gets besides its own props. */
export interface ViewContext {
  repo: string;
  persona: Persona;
  /** "owner/name" on GitHub, for links to code. */
  github: string;
  /** Thinker name to thinker type, from the runs of the manifest. */
  thinkerTypes: Record<string, ThinkerType>;
  /** Notes that the export does not hold yet, by id: the output of the ask command. */
  extra: ReadonlyMap<string, Note>;
  /** Replaced notes explicitly cited by an answer, by id. */
  replaced: ReadonlyMap<string, Note>;
  /** Nesting depth of Stack and Tabs. */
  depth: number;
  decisionBounds?: DecisionBounds;
  graphFrames: Dict;
  /** Renders a list of blocks one level deeper. Stack and Tabs use it. */
  render: (blocks: unknown, ctx: ViewContext) => ReactNode;
}

/** Builds the element of one block from the raw block of the spec. May throw: the renderer shows a box then. */
export type BlockRenderer = (block: Dict, ctx: ViewContext) => ReactNode | Promise<ReactNode>;

/** Thrown by a block renderer when the block of the spec cannot be used. */
export class BlockError extends Error {}
