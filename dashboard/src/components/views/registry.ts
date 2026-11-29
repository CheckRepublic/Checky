import { createElement } from "react";

import { AdrTimeline } from "@/components/views/AdrTimeline";
import { DiffGraph } from "@/components/views/DiffGraph";
import { FindingList } from "@/components/views/FindingList";
import { GraphFocus } from "@/components/views/GraphFocus";
import { ModuleMap } from "@/components/views/ModuleMap";
import { getNote } from "@/lib/board";
import { rec, recList, str, strList, type Dict } from "@/lib/payload";
import type { Note } from "@/lib/types";
import { parsePrepare, parseQuery, type ViewQuery } from "@/lib/viewQuery";

import { CalloutBlock, ChartGroup, CodeSpanBlock, Columns, Section, Stack } from "./blocks";
import { Cards } from "./Cards";
import { Chart } from "./Chart";
import { Compare } from "./Compare";
import { BlockError, type BlockRenderer, type ViewContext } from "./context";
import { Graph } from "./Graph";
import { Table } from "./Table";
import { Tabs } from "./Tabs";
import { Text } from "./Text";
import { Timeline } from "./Timeline";

// The catalog of view components. A view spec may name these and nothing else.
// Each entry checks the raw block of the spec and builds the element. A block that
// cannot be used throws a BlockError; the renderer shows its text in a box.

function need(condition: unknown, message: string): asserts condition {
  if (!condition) throw new BlockError(message);
}

function queryOf(block: Dict): ViewQuery {
  const parsed = parseQuery(block.query);
  if ("error" in parsed) throw new BlockError(`Its query cannot be used: ${parsed.error}.`);
  return parsed.query;
}

/** A note by id: from the export, or from the notes the ask command printed. */
async function resolve(ctx: ViewContext, id: string): Promise<Note | null> {
  return (await getNote(ctx.repo, id)) ?? ctx.extra.get(id) ?? null;
}

const optional = (value: unknown): string | undefined => (typeof value === "string" && value.length > 0 ? value : undefined);

function graphFrame(ctx: ViewContext, kind: "snapshot" | "pair", label?: string): string | undefined {
  return label ? optional(ctx.graphFrames[`${kind}:${label}`]) : undefined;
}

/**
 * The frame of a graph block. An answer with a cutoff must show the graph it recorded: an answer written
 * before frames were recorded has none, and the graph of today's label could lie after its cutoff.
 */
function boundFrame(ctx: ViewContext, kind: "snapshot" | "pair", label?: string): string | undefined {
  const frame = graphFrame(ctx, kind, label);
  need(frame || !ctx.decisionBounds?.asOf,
    "This answer has a cutoff and does not record which snapshot its graph showed, so the graph is not shown. Ask the question again.");
  return frame;
}

export const REGISTRY: Record<string, BlockRenderer> = {
  // Domain components
  FindingList: (block, ctx) => {
    const notes = strList(block.notes);
    need(notes.length > 0, 'It needs the ids of ranked findings in "notes".');
    return createElement(FindingList, { repo: ctx.repo, notes, persona: ctx.persona, replaced: ctx.replaced });
  },
  ModuleMap: (block, ctx) => {
    const snapshot = optional(block.snapshot);
    return createElement(ModuleMap, {
      repo: ctx.repo, snapshot, frame: boundFrame(ctx, "snapshot", snapshot), highlight: strList(block.highlight),
    });
  },
  GraphFocus: (block, ctx) => {
    const name = str(block.module);
    need(name, 'It needs the name of a module in "module".');
    const snapshot = optional(block.snapshot);
    return createElement(GraphFocus, { repo: ctx.repo, module: name, snapshot, frame: boundFrame(ctx, "snapshot", snapshot) });
  },
  DiffGraph: (block, ctx) => {
    const pair = optional(block.pair);
    return createElement(DiffGraph, { repo: ctx.repo, pair, frame: boundFrame(ctx, "pair", pair) });
  },
  AdrTimeline: (block, ctx) => createElement(AdrTimeline, {
    repo: ctx.repo, notes: Array.isArray(block.notes) ? strList(block.notes) : undefined, bounds: ctx.decisionBounds,
  }),
  CodeExcerpt: async (block, ctx) => {
    const id = str(block.note);
    need(id, 'It needs the id of a code.span note in "note".');
    const note = await resolve(ctx, id);
    need(note, `The note ${id} is not in the export.`);
    need(typeof note.payload.text === "string", `The note ${id} is a ${note.kind} note and holds no code.`);
    return createElement(CodeSpanBlock, { repo: ctx.repo, note, github: ctx.github });
  },
  MascotCallout: async (block, ctx) => {
    const id = str(block.note);
    need(id, 'It needs the id of a note in "note".');
    const note = await resolve(ctx, id);
    const text = optional(block.text);
    need(note || text, `The note ${id} is not in the export and the block has no text.`);
    return createElement(CalloutBlock, { repo: ctx.repo, note, id, text });
  },

  // Generic components
  Table: (block, ctx) => {
    const columns = strList(block.columns);
    need(columns.length > 0, 'It needs field names in "columns".');
    const show: Record<string, string> = {};
    for (const [field, how] of Object.entries(rec(block.show))) if (typeof how === "string") show[field] = how;
    return Table({
      repo: ctx.repo, query: queryOf(block), columns, thinkerTypes: ctx.thinkerTypes, rows: optional(block.rows), title: optional(block.title),
      prepare: parsePrepare(block.prepare), show,
    });
  },
  Chart: (block, ctx) => {
    const mark = str(block.mark);
    need(mark === "line" || mark === "bar", 'Its "mark" must be "line" or "bar".');
    const x = str(block.x);
    // several measures: a small chart for each, side by side under one heading
    const measures = (Array.isArray(block.y) ? strList(block.y) : [str(block.y)]).filter(Boolean).slice(0, 6);
    need(x && measures.length > 0, 'It needs field names in "x" and "y".');
    const common = { repo: ctx.repo, query: queryOf(block), mark, x, color: optional(block.color), rows: optional(block.rows), prepare: parsePrepare(block.prepare) } as const;
    if (measures.length === 1) return Chart({ ...common, y: measures[0]!, title: optional(block.title) });
    return createElement(ChartGroup, { title: optional(block.title) }, ...measures.map((y) => createElement(Chart, { key: y, ...common, y, color: undefined, compact: true })));
  },
  Compare: (block, ctx) => {
    const label = str(block.label);
    const from = str(block.from);
    const to = str(block.to);
    need(label && from && to, 'It needs field names in "label", "from" and "to".');
    return Compare({ repo: ctx.repo, query: queryOf(block), label, from, to, rows: optional(block.rows), prepare: parsePrepare(block.prepare), title: optional(block.title) });
  },
  Cards: (block, ctx) => {
    const label = str(block.label);
    need(label, 'It needs a field name in "label".');
    return Cards({
      repo: ctx.repo, query: queryOf(block), label, value: optional(block.value), text: optional(block.text),
      rows: optional(block.rows), title: optional(block.title), compare: optional(block.compare), prepare: parsePrepare(block.prepare),
    });
  },
  Graph: (block, ctx) => Graph({ repo: ctx.repo, query: queryOf(block), thinkerTypes: ctx.thinkerTypes }),
  Timeline: (block, ctx) => {
    const at = str(block.at, "valid_from");
    return Timeline({ repo: ctx.repo, query: queryOf(block), at, thinkerTypes: ctx.thinkerTypes });
  },
  Text: async (block, ctx) => {
    const text = str(block.text).trim();
    need(text, 'It needs text in "text".');
    const ids = strList(block.notes).slice(0, 30);
    const notes = await Promise.all(
      ids.map(async (id) => {
        const exported = await getNote(ctx.repo, id);
        return { id, note: exported ?? ctx.extra.get(id) ?? null, exported: exported !== null };
      }),
    );
    return createElement(Text, { repo: ctx.repo, text, notes });
  },
  Stack: (block, ctx) => {
    need(Array.isArray(block.blocks), 'It needs a list in "blocks".');
    return createElement(Stack, null, ctx.render(block.blocks, ctx));
  },
  Columns: (block, ctx) => {
    need(Array.isArray(block.blocks), 'It needs a list in "blocks".');
    return createElement(Columns, null, ctx.render(block.blocks, ctx));
  },
  Section: (block, ctx) => {
    need(Array.isArray(block.blocks), 'It needs a list in "blocks".');
    return createElement(Section, { title: str(block.title) }, ctx.render(block.blocks, ctx));
  },
  Tabs: (block, ctx) => {
    const tabs = recList(block.tabs).slice(0, 12);
    need(tabs.length > 0, 'It needs a list of tabs in "tabs".');
    return createElement(Tabs, {
      tabs: tabs.map((tab, index) => ({ title: str(tab.title, `Tab ${index + 1}`), content: ctx.render(tab.blocks, ctx) })),
    });
  },
};

export const COMPONENT_NAMES: readonly string[] = Object.keys(REGISTRY);
