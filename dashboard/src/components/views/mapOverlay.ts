import "server-only";

import { getNotes } from "@/lib/board";
import type { ModuleGraph } from "@/lib/graph";
import { buildOverlay, parseModuleFacts, type MapOverlay } from "@/lib/moduleFacts";

/**
 * The colours and the co-change chords of the map, from the module.facts note of the snapshot the map shows:
 * the note in the frame of the graph note, or one for its commit. null without such a note: the map stays as it is.
 */
export async function getMapOverlay(repo: string, graph: ModuleGraph, colour: string | undefined, chords: string | undefined): Promise<MapOverlay | null> {
  const notes = (await getNotes(repo, "module.facts")).filter((note) => note.status !== "rejected" && note.status !== "superseded");
  const note =
    notes.find((item) => item.frame === graph.note.frame) ?? (graph.commit ? notes.find((item) => item.payload.commit === graph.commit) : undefined);
  if (!note) return null;
  const facts = parseModuleFacts(note.payload);
  if (!facts) return null;
  return buildOverlay(
    facts,
    note.id,
    graph.modules.map((module) => module.name),
    colour,
    chords,
  );
}
