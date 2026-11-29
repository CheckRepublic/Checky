import { PageGrid } from "@/components/PageGrid";
import { Segmented } from "@/components/Segmented";
import { shellWideAlign } from "@/components/shell";
import { getNoteIndex, getNotes } from "@/lib/board";
import { changepoints } from "@/lib/drift";
import { getModuleGraph } from "@/lib/graph";
import type { Persona } from "@/lib/persona";
import { withParams } from "@/lib/snapshots";
import { besideTiles, cutToModule, MEASURES, measureSeries, withAllStructure, type FactEntry, type MeasureId, type Today, type TodayBriefing } from "@/lib/today";
import { cn } from "@/lib/utils";

import { ChangeTreemap } from "./ChangeTreemap";
import { DependsOn } from "./DependsOn";
import { EngineerMap, ModulePicker } from "./EngineerMap";
import { Figures } from "./Figures";
import { FileScatter } from "./FileScatter";
import { HarmonyCard } from "./HarmonyCard";
import { Hero, ModuleChip } from "./Hero";
import { BriefingMotion } from "./Motion";
import { NewsTile } from "./NewsTile";
import { RaiseCard } from "./RaiseCard";
import { TrendTile } from "./TrendTile";
import { UsesMatrix } from "./UsesMatrix";
import { UsualStrip } from "./UsualStrip";
import { VerdictLedger } from "./VerdictLedger";
import { forRole } from "./words";

const MAX_TILES = 3;

/** Columns of the tile grid by the number of tiles. With three tiles on a tablet the first one takes the full row. */
const TILE_GRID: Record<number, string> = {
  1: "",
  2: "md:grid-cols-2",
  3: "md:grid-cols-2 md:max-lg:[&>*:first-child]:col-span-2 lg:grid-cols-3",
};

interface BriefingTodayProps {
  repo: string;
  role: Persona;
  today: Today & { briefing: TodayBriefing };
  /** Search param "trend": the measure of the trend tile. */
  trend?: string;
  /** Search param "module": the module the Engineer cut the page to. */
  module?: string;
  /** Search param "view": "matrix" shows the "Dependency matrix" in the place of the module map. */
  view?: string;
}

/**
 * The start page of a repository for one role and one comparison (docs/adr/0254): what Checky says, the key
 * figures, the news the model chose, the open decision, the trend, and what stayed in the usual range.
 * The model wrote the hero text and the tiles; every number comes from the facts note.
 */
export async function BriefingToday({ repo, role, today, trend, module, view }: BriefingTodayProps) {
  const { facts, briefing, comparisons, manifest } = today;
  const cto = role !== "engineer";
  const [notes, series, marks, graph, drift] = await Promise.all([
    getNoteIndex(repo),
    cto ? measureSeries(repo) : null,
    cto ? changepoints(repo) : [],
    cto ? null : getModuleGraph(repo),
    cto || !module ? [] : getNotes(repo, "drift.item"),
  ]);

  const mine = forRole(facts.candidates, role);
  // The Engineer can cut the page to one module: a module of the newest snapshot, or one the facts name.
  const moduleNames = cto ? [] : [...new Set([...(graph?.modules ?? []).map((entry) => entry.name), ...mine.flatMap((candidate) => candidate.modules)])].sort((a, b) => a.localeCompare(b));
  const chosen = module && moduleNames.includes(module) ? module : "";
  // The facts keep the largest changes of the module graph. The cut to one module reads all of them.
  const shown = chosen ? cutToModule(withAllStructure(mine, drift, facts.note.frame), briefing.tiles, chosen) : { candidates: mine, tiles: briefing.tiles };

  const tiles = shown.tiles.filter((tile) => tile.type).slice(0, MAX_TILES);
  // The CTO page shows the decision draft in its own card, so the strip does not repeat it.
  const beside = besideTiles(shown.candidates.filter((candidate) => !(cto && candidate.type === "decision")), tiles);
  /** The entries of the chosen module that the candidates of one tile hold, each once. */
  const entriesOf = (types: readonly string[]): FactEntry[] => [
    ...new Map(shown.candidates.filter((candidate) => types.includes(candidate.type)).flatMap((candidate) => candidate.entries.map((entry) => [`${entry.ref}|${entry.title}`, entry] as const))).values(),
  ];

  // While no module is chosen, the map marks the modules the first tile is about.
  const first = tiles[0];
  const marked = first ? [...new Set(mine.filter((candidate) => [first.type, ...first.candidates].includes(candidate.type)).flatMap((candidate) => candidate.modules))] : [];

  const measure: MeasureId = MEASURES.find((entry) => entry.id === trend)?.id ?? MEASURES[0].id;
  // The comparison shown by default and the first measure stay out of the address.
  const since = facts.compare === today.byDefault ? undefined : facts.compare;
  // The Engineer sees the modules as a map or as a matrix. The map is the default and stays out of the address.
  const matrix = !cto && view === "matrix";
  const address = (params: { since?: string; trend?: string; module?: string; view?: string }) =>
    withParams(`/${repo}`, { since, trend: measure === MEASURES[0].id ? undefined : measure, module: chosen || undefined, view: matrix ? "matrix" : undefined, ...params });
  const viewSwitch = (
    <Segmented
      label="Show the modules as"
      showLabel={false}
      options={[
        { label: "Map", href: address({ view: undefined }), active: !matrix, title: "The modules as a graph" },
        { label: "Matrix", href: address({ view: "matrix" }), active: matrix, title: "Dependencies between the largest modules, as a table" },
      ]}
    />
  );
  const pair = manifest.all_pairs.find((entry) => entry.frame === facts.note.frame)?.label;

  return (
    <div data-shell-wide className="flex min-w-0 flex-col">
      <BriefingMotion stamp={manifest.generated_at} view={`${role}|${facts.compare}|${chosen}`} />
      <Hero
        repo={repo}
        facts={facts}
        briefing={briefing}
        comparisons={comparisons}
        hrefFor={(compare) => address({ since: compare === today.byDefault ? undefined : compare })}
        firstTile={tiles[0]?.type}
      >
        {chosen ? <ModuleChip module={chosen} clearHref={address({ module: undefined })} /> : null}
      </Hero>

      <div className={cn(shellWideAlign, "flex min-w-0 flex-col gap-4 lg:gap-5")}>
        <Figures figures={facts.figures} />

        {/* About the whole repository since t0, so it ignores the role and the module filter. */}
        <VerdictLedger repo={repo} />

        {tiles.length > 0 ? (
          <div className={cn("grid gap-4 lg:gap-5", TILE_GRID[tiles.length])}>
            {tiles.map((tile, index) => (
              <NewsTile
                key={tile.type}
                repo={repo}
                tile={tile}
                lead={mine.find((candidate) => candidate.type === tile.type) ?? facts.candidates.find((candidate) => candidate.type === tile.type)}
                index={index}
                pair={pair}
                known={notes}
                inModule={chosen ? { module: chosen, entries: entriesOf([tile.type, ...tile.candidates]) } : undefined}
              />
            ))}
          </div>
        ) : chosen ? (
          <p className="rounded-lg border border-dashed border-border-strong px-5 py-4 text-muted-foreground">
            No news of this comparison names <span className="font-mono text-foreground [overflow-wrap:anywhere]">{chosen}</span>.
          </p>
        ) : null}

        {cto ? null : matrix ? (
          <UsesMatrix
            repo={repo}
            facts={facts}
            module={chosen}
            actions={
              <>
                <ModulePicker modules={moduleNames} module={chosen} />
                {viewSwitch}
              </>
            }
          />
        ) : (
          <EngineerMap repo={repo} modules={moduleNames} module={chosen} marked={marked} actions={viewSwitch} />
        )}

        {/* The files to be careful with and, with a module chosen, who depends on it. */}
        {cto ? null : (
          <PageGrid>
            <FileScatter repo={repo} facts={facts} module={chosen} span={chosen ? 8 : 12} />
            {chosen ? <DependsOn repo={repo} facts={facts} module={chosen} span={4} /> : null}
          </PageGrid>
        )}

        {cto && series ? (
          <div className="grid gap-4 lg:grid-cols-12 lg:gap-5">
            <RaiseCard repo={repo} decision={mine.find((candidate) => candidate.type === "decision")} className="lg:col-span-4" />
            {/* The map of changes sits next to the card, so the trend tile below takes the full row. */}
            <ChangeTreemap repo={repo} facts={facts} className="lg:col-span-8" />
            <HarmonyCard repo={repo} className="lg:col-span-12" />
            <TrendTile
              repo={repo}
              series={series}
              measure={measure}
              hrefFor={(id) => address({ trend: id === MEASURES[0].id ? undefined : id })}
              marks={marks}
              className="lg:col-span-12"
            />
          </div>
        ) : null}

        <UsualStrip facts={facts} news={beside.news} usual={beside.usual} />
      </div>
    </div>
  );
}
