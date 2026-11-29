import { Suspense, type ReactNode } from "react";

import { NoteLink } from "@/components/NoteLink";
import { subTitle } from "@/components/type";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { getManifest } from "@/lib/board";
import type { DecisionBounds } from "@/lib/decisions";
import { thinkerTypes } from "@/lib/format";
import { isRecord, rec, str } from "@/lib/payload";
import { DEFAULT_PERSONA, type Persona } from "@/lib/persona";
import type { Note } from "@/lib/types";

import { BlockBoundary } from "./BlockBoundary";
import { BlockEmpty } from "./blocks";
import { BlockProblem } from "./BlockProblem";
import { BlockError, type ViewContext } from "./context";
import { REGISTRY } from "./registry";

interface ViewRendererProps {
  repo: string;
  /** A view spec: {"title": string, "blocks": [{"component": name, ...props}]}. Anything else gives a box, not a crash. */
  spec: unknown;
  persona?: Persona;
  /** Notes that are not in the export yet, for example from the output of the ask command. */
  extraNotes?: readonly Note[];
  /** Replaced notes the answer still shows. Other views leave this empty. */
  replacedNotes?: readonly Note[];
  decisionBounds?: DecisionBounds;
  /** Shows the title of the spec above the blocks. */
  showTitle?: boolean;
}

const MAX_BLOCKS = 40;
const MAX_DEPTH = 5;

async function Block({ raw, ctx }: { raw: unknown; ctx: ViewContext }) {
  if (!isRecord(raw)) return <BlockProblem component="" kind="invalid" reason="A block must be an object with a component name." />;
  const name = str(raw.component);
  const renderer = Object.hasOwn(REGISTRY, name) ? REGISTRY[name] : undefined;
  if (!renderer) return <BlockProblem component={name} kind="unknown" />;
  // The renderer reads the data of the block. What fails there is caught here; what fails later,
  // while React draws the element, is caught by the boundary.
  let node: ReactNode;
  let problem: string | null = null;
  try {
    node = await renderer(raw, ctx);
  } catch (error) {
    if (!(error instanceof BlockError)) console.warn(`[view] block ${name} failed: ${error instanceof Error ? error.message : String(error)}`);
    problem = error instanceof BlockError ? error.message : "The data of this block could not be read.";
  }
  if (problem !== null) return <BlockProblem component={name} kind="invalid" reason={problem} />;
  return (
    <BlockBoundary component={name}>
      {/* The name of the block is for debugging only: on screen it reads as an internal word. */}
      <Suspense
        fallback={
          <p className="text-xs text-faint" data-block={name}>
            Drawing this part…
          </p>
        }
      >
        {node}
      </Suspense>
    </BlockBoundary>
  );
}

function renderBlocks(blocks: unknown, ctx: ViewContext): ReactNode {
  if (!Array.isArray(blocks)) return <BlockProblem component="blocks" kind="invalid" reason="There is no list of blocks here." />;
  if (ctx.depth > MAX_DEPTH) return <BlockProblem component="blocks" kind="invalid" reason={`Blocks are nested deeper than ${MAX_DEPTH} levels.`} />;
  if (blocks.length === 0) return <BlockEmpty>This part of the view is empty.</BlockEmpty>;
  return (
    <>
      {blocks.slice(0, MAX_BLOCKS).map((raw, index) => (
        <Block key={index} raw={raw} ctx={ctx} />
      ))}
      {blocks.length > MAX_BLOCKS ? (
        <BlockProblem component="blocks" kind="invalid" reason={`The view has ${blocks.length} blocks. The first ${MAX_BLOCKS} are shown.`} />
      ) : null}
    </>
  );
}

/** The replaced notes an answer still shows, named above its view, so the reader knows which parts are older. */
function ReplacedNotes({ repo, notes }: { repo: string; notes: readonly Note[] }) {
  return (
    <Alert variant="warning" role="note">
      <AlertTitle className="font-medium">
        {notes.length === 1
          ? "1 of the notes this answer shows was replaced since it was written."
          : `${notes.length} of the notes this answer shows were replaced since it was written.`}
      </AlertTitle>
      <AlertDescription>
        <ul className="m-0 mt-1 flex list-none flex-col gap-0.5 p-0">
          {notes.map((note) => (
            <li key={note.id}>
              <NoteLink repo={repo} id={note.id}>
                {note.summary}
              </NoteLink>
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}

/** Renders a view spec with the components of the registry. A bad spec or block gives a visible box. */
export async function ViewRenderer({ repo, spec, persona = DEFAULT_PERSONA, extraNotes = [], replacedNotes = [], decisionBounds, showTitle = false }: ViewRendererProps) {
  const manifest = await getManifest(repo);
  const view = isRecord(spec) ? spec : null;
  const ctx: ViewContext = {
    repo,
    persona,
    github: manifest?.github ?? "",
    thinkerTypes: thinkerTypes(manifest),
    extra: new Map(extraNotes.map((note) => [note.id, note])),
    replaced: new Map(replacedNotes.map((note) => [note.id, note])),
    depth: 0,
    decisionBounds,
    graphFrames: rec(view?.graph_frames),
    render: (blocks, parent) => renderBlocks(blocks, { ...parent, depth: parent.depth + 1 }),
  };
  const title = view ? str(view.title) : "";

  return (
    <div className="flex min-w-0 flex-col gap-5">
      {showTitle && title ? <h3 className={subTitle}>{title}</h3> : null}
      {replacedNotes.length > 0 ? <ReplacedNotes repo={repo} notes={replacedNotes} /> : null}
      {view ? renderBlocks(view.blocks, ctx) : <BlockProblem component="view" kind="invalid" reason="The view spec is not an object with a title and blocks." />}
    </div>
  );
}
